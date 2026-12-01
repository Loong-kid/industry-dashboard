"""EIA and KREI petroleum series with NYMEX continuous front-month daily closes."""
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import math
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests
import xlrd

from fetch_cpu_companies import load, save

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/oil-market'
EIA = 'https://www.eia.gov/dnav/pet'
EIA_REPORT = 'https://www.eia.gov/petroleum/supply/weekly/'
EIA_SPOT = 'https://www.eia.gov/petroleum/prices/'
KREI_DUBAI_PAGE = 'https://www.krei.re.kr/grain/page/342'
KREI_DUBAI_DATA = 'https://www.krei.re.kr/grain/grain/oilAjax.do'
# Older KREI observations frequently disagree with Opinet on the trading date.
DUBAI_HISTORY_START = '2013-01-01'
NY = ZoneInfo('America/New_York')
KST = ZoneInfo('Asia/Seoul')
PRICE_UNIT = 'USD/배럴'
STOCK_UNIT = '백만 배럴'
FLOW_UNIT = '백만 배럴/일'
FUTURE_START = dt.datetime(2010,1,1,tzinfo=dt.timezone.utc)

SOURCE = {
    'wti_spot': ('RWTC', 'd', 'Dollars per Barrel', 'WTI 현물 · 쿠싱', PRICE_UNIT),
    'brent_spot': ('RBRTE', 'd', 'Dollars per Barrel', '브렌트 현물 · 유럽', PRICE_UNIT),
    'commercial_crude': ('WCESTUS1', 'w', 'Thousand Barrels', '미국 상업용 원유 재고', STOCK_UNIT),
    'cushing_crude': ('W_EPC0_SAX_YCUOK_MBBL', 'w', 'Thousand Barrels', '쿠싱 원유 재고', STOCK_UNIT),
    'spr_crude': ('WCSSTUS1', 'w', 'Thousand Barrels', '미국 전략비축유(SPR)', STOCK_UNIT),
    'gasoline_stocks': ('WGTSTUS1', 'w', 'Thousand Barrels', '미국 휘발유 재고', STOCK_UNIT),
    'distillate_stocks': ('WDISTUS1', 'w', 'Thousand Barrels', '미국 증류유 재고', STOCK_UNIT),
    'crude_production': ('WCRFPUS2', 'w', 'Thousand Barrels per Day', '미국 원유 생산', FLOW_UNIT),
    'crude_imports': ('WCRIMUS2', 'w', 'Thousand Barrels per Day', '수입', FLOW_UNIT),
    'crude_exports': ('WCREXUS2', 'w', 'Thousand Barrels per Day', '수출', FLOW_UNIT),
    'refinery_input': ('WCRRIUS2', 'w', 'Thousand Barrels per Day', '미국 정유시설 원유 투입', FLOW_UNIT),
    'refinery_utilization': ('WPULEUS3', 'w', 'Percent', '미국 정제 가동률', '%'),
}
FUTURES = {
    'wti_futures': ('CL=F', 'WTI 선물 · NYMEX CL'),
    'brent_futures': ('BZ=F', '브렌트 선물 · NYMEX BZ'),
}
DETAILS = {
    'wti_spot': '미국 오클라호마주 쿠싱 기준 WTI 현물 가격(FOB)입니다.',
    'brent_spot': '유럽 브렌트 현물 가격(FOB)입니다.',
    'commercial_crude': '미국 상업용 원유 기말 재고이며 전략비축유(SPR)는 제외합니다.',
    'cushing_crude': '오클라호마주 쿠싱 지역의 원유 기말 재고입니다. 미국 상업용 재고에 포함됩니다.',
    'spr_crude': '미국 전략비축유에 보관된 원유의 주간 기말 재고입니다.',
    'gasoline_stocks': '완제품 휘발유와 휘발유 혼합기재를 포함한 총 휘발유 기말 재고입니다.',
    'distillate_stocks': '경유·난방유 등을 포함하는 증류유의 주간 기말 재고입니다.',
    'crude_production': 'EIA의 미국 원유 생산 추정치이며 해당 주의 일평균입니다.',
    'refinery_input': '미국 정유시설에 순투입된 원유의 주간 일평균입니다.',
    'refinery_utilization': '미국 정유시설 가동 가능 용량 대비 실제 투입 비율입니다.',
}


def finite_number(value):
    return type(value) in (int,float) and math.isfinite(value)


def workbook_rows(raw, key, unit, asof):
    book = xlrd.open_workbook(file_contents=raw)
    sheet = book.sheet_by_name('Data 1')
    if sheet.ncols < 2 or sheet.nrows < 3 or sheet.cell_value(1,1) != key:
        raise ValueError(f'EIA source key mismatch for {key}')
    if f'({unit})' not in sheet.cell_value(2,1):
        raise ValueError(f'EIA source unit mismatch for {key}')
    divisor = 1000 if unit.startswith('Thousand Barrels') else 1
    result = {}
    for row in range(3,sheet.nrows):
        cell = sheet.cell(row,0)
        value = sheet.cell_value(row,1)
        if cell.ctype != xlrd.XL_CELL_DATE or not finite_number(value):
            continue
        date = xlrd.xldate_as_datetime(cell.value,book.datemode).date().isoformat()
        if date <= asof:
            result[date] = round(value/divisor,3)
    if len(result) < 52:
        raise ValueError(f'EIA history incomplete for {key}')
    return [[date,result[date]] for date in sorted(result)]


def futures_rows(payload, ticker, now):
    chart = payload['chart']
    if chart.get('error'):
        raise ValueError('Yahoo Futures chart unavailable')
    data = chart['result'][0]
    meta = data['meta']
    identity = (meta['symbol'],meta['currency'],meta['instrumentType'],meta['dataGranularity'],
                meta['exchangeName'],meta['exchangeTimezoneName'])
    if identity != (ticker,'USD','FUTURE','1d','NYM','America/New_York'):
        raise ValueError(f'Unexpected futures identity for {ticker}')
    session_end = meta['currentTradingPeriod']['regular']['end']
    session_date = dt.datetime.fromtimestamp(session_end,NY).date()
    local_date = now.astimezone(NY).date()
    dates = {}
    for stamp, value in zip(data['timestamp'],data['indicators']['quote'][0]['close'],strict=True):
        day = dt.datetime.fromtimestamp(stamp,NY).date()
        if day > local_date or day.weekday() > 4 or not finite_number(value):
            continue
        if day == local_date and (day != session_date or now.timestamp() < session_end):
            continue
        dates[day.isoformat()] = round(value,2)
    if not dates:
        raise ValueError(f'No completed futures candles for {ticker}')
    return [[day,dates[day]] for day in sorted(dates)]


def dubai_rows(payload, asof):
    prices = {}
    for item in payload['list']:
        price = item['dubai']
        if not finite_number(price) or price == 0:
            continue
        day = dt.datetime.strptime(item['date'], '%Y%m%d').date().isoformat()
        if not DUBAI_HISTORY_START <= day <= asof:
            continue
        if day in prices and prices[day] != price:
            raise ValueError(f'Conflicting KREI Dubai prices for {day}')
        prices[day] = price
    return [[day, price] for day, price in sorted(prices.items())]


def get_dubai_card(asof):
    response = requests.get(KREI_DUBAI_DATA, params={'type': 'grid'}, timeout=22)
    response.raise_for_status()
    rows = dubai_rows(response.json(), asof)
    if len(rows) < 2500 or rows[0][0] > '2013-01-07':
        raise ValueError('KREI Dubai history is incomplete')
    name = '두바이유 현물'
    return card(
        'dubai_spot', name, PRICE_UNIT, {name: rows}, 'daily',
        '한국석유공사 · 한국농촌경제연구원', KREI_DUBAI_PAGE, asof,
        '싱가포르에서 거래된 두바이유의 현물 가격 추정치입니다. '
        '한국농촌경제연구원이 공개한 한국석유공사 자료 중 2013년 이후 거래일을 표시합니다.',
        frequency_label='일별 · 현물',
    )


def get_eia(key, asof):
    code, freq, unit, *_ = SOURCE[key]
    url = f'{EIA}/hist_xls/{code}{freq}.xls'
    response = requests.get(url,timeout=22)
    response.raise_for_status()
    return workbook_rows(response.content,code,unit,asof)


def get_futures(ticker, now):
    params = dict(period1=int(FUTURE_START.timestamp()),period2=int(now.timestamp()),interval='1d')
    error = None
    for host in ('query1.finance.yahoo.com','query2.finance.yahoo.com'):
        try:
            url = f'https://{host}/v8/finance/chart/{quote(ticker,safe="")}'
            r = requests.get(url,params=params,headers={'User-Agent':'Mozilla/5.0'},timeout=18)
            r.raise_for_status()
            return futures_rows(r.json(),ticker,now)
        except (requests.RequestException,ValueError,KeyError,TypeError,IndexError) as exc:
            error = exc
    raise ValueError(f'Futures quote unavailable for {ticker}') from error


def weekly_change(rows):
    return [[day,round(value-prev_value,3)]
            for (prev_day,prev_value),(day,value) in zip(rows,rows[1:])
            if (dt.date.fromisoformat(day)-dt.date.fromisoformat(prev_day)).days==7]


def price_spread(high, low):
    a, b = dict(high),dict(low)
    return [[date,round(a[date]-b[date],2)] for date in sorted(a.keys() & b.keys())]


def eia_url(key):
    code,freq,*_ = SOURCE[key]
    return f'{EIA}/hist/LeafHandler.ashx?n=PET&s={code}&f={freq.upper()}'


def card(key, name, unit, series, frequency, source, url, fetched, detail, **extra):
    recent = min(points[-1][0] for points in series.values())
    return dict(id=key,name=name,unit=unit,series=series,default_series=list(series),
                frequency=frequency,source=source,source_url=url,updated=recent,fetched=fetched,
                compact_ticks=True,description=detail,
                collection_status=dict(ok=True,checked=fetched,message='공개 원문 조회 완료'),**extra)


def safe_update(key, make, asof, days):
    prior = load(OUT/(key+'.json'),{})
    try:
        doc = make()
        if (dt.date.fromisoformat(asof)-dt.date.fromisoformat(doc['updated'])).days > days:
            raise ValueError('upstream observation is stale')
        if doc['updated'] < prior.get('updated',''):
            raise ValueError('upstream history regressed')
        return doc
    except (requests.RequestException,ValueError,xlrd.XLRDError,KeyError,TypeError,IndexError) as error:
        if not prior.get('series'):
            raise RuntimeError(f'{key}: no verified data') from error
        print(f'::warning::{key}: source update failed ({type(error).__name__}); retained verified history',flush=True)
        return dict(prior,collection_status=dict(ok=False,checked=asof,message='조회 지연 · 마지막 확인 이력 표시'))


def eia_card(key, rows, asof):
    code,freq,_,name,unit = SOURCE[key]
    return card(key,name,unit,{name:rows},'weekly' if freq=='w' else 'daily',f'EIA · {code}',eia_url(key),asof,
                DETAILS[key],frequency_label='주간 · 집계 종료일' if freq=='w' else '일별 · 현물')


def collect():
    now = dt.datetime.now(dt.timezone.utc)
    asof = now.astimezone(KST).date().isoformat()
    docs = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs = {key:pool.submit(get_eia,key,asof) for key in SOURCE}
        futures = {key:pool.submit(get_futures,ticker,now) for key,(ticker,_) in FUTURES.items()}
        dubai = pool.submit(get_dubai_card, asof)
        for key in SOURCE:
            if key in ('crude_imports','crude_exports'):
                continue
            docs[key] = safe_update(key,lambda:eia_card(key,jobs[key].result(),asof),asof,21 if SOURCE[key][1]=='w' else 14)
        docs['crude_trade'] = safe_update('crude_trade',lambda:card(
            'crude_trade','미국 원유 수출입',FLOW_UNIT,{'수입':jobs['crude_imports'].result(),'수출':jobs['crude_exports'].result()},
            'weekly','EIA · WCRIMUS2 / WCREXUS2',EIA_REPORT,asof,'해당 주의 일평균 수입량과 수출량입니다.',
            frequency_label='주간 · 집계 종료일',
            basis_details=[dict(label='원유 수입',value=eia_url('crude_imports')),dict(label='원유 수출',value=eia_url('crude_exports'))]),
            asof,21)
        for key,(ticker,name) in FUTURES.items():
            docs[key] = safe_update(key,lambda:card(key,name,PRICE_UNIT,{ticker:futures[key].result()},'daily',
                f'Yahoo Finance · {ticker}',f'https://finance.yahoo.com/quote/{quote(ticker,safe="")}/history/',asof,
                'Yahoo Finance 일봉 종가를 사용합니다. 만기에 따라 표시 월물이 바뀌는 근월물 연속 시세입니다.',
                frequency_label='일별 · 근월물 연속 종가'),asof,10)
        docs['dubai_spot'] = safe_update('dubai_spot', dubai.result, asof, 10)
    stocks = next(iter(docs['commercial_crude']['series'].values()))
    wti = next(iter(docs['wti_spot']['series'].values()))
    brent = next(iter(docs['brent_spot']['series'].values()))
    changes = weekly_change(stocks)
    docs['commercial_change'] = safe_update('commercial_change',lambda:card(
        'commercial_change','상업용 원유 재고 전주비',STOCK_UNIT,{'전주 대비 증감':changes},'weekly',
        'EIA · WCESTUS1 계산',eia_url('commercial_crude'),asof,'7일 간격으로 연속 공개된 주의 상업용 원유 재고 차이입니다.',
        chart_type='bar',change_mode='none',zero_baseline=True,frequency_label='주간 · 전주 대비'),asof,21)
    spread = price_spread(brent,wti)
    docs['brent_wti_spread'] = safe_update('brent_wti_spread',lambda:card(
        'brent_wti_spread','브렌트 − WTI 현물',PRICE_UNIT,{'브렌트 − WTI':spread},'daily','EIA · RBRTE / RWTC 계산',
        EIA_SPOT,asof,'같은 관측일의 브렌트 현물에서 WTI 현물 가격을 뺀 값입니다.',frequency_label='일별 · 공통 관측일'),asof,14)
    for key, inputs in {'commercial_change':('commercial_crude',),'brent_wti_spread':('wti_spot','brent_spot')}.items():
        if not all(docs[item]['collection_status']['ok'] for item in inputs):
            docs[key]['collection_status'] = dict(ok=False,checked=asof,message='원자료 조회 지연 · 마지막 확인 이력 표시')
    for key,doc in sorted(docs.items()):
        save(OUT/(key+'.json'),doc)
        print(key,doc['updated'],doc['collection_status']['ok'],flush=True)
    save(OUT/'status.json',{'updated':now.isoformat(timespec='seconds'),'fetched':asof,
                           'sources':{key:doc['collection_status']['ok'] for key,doc in sorted(docs.items())}})


if __name__ == '__main__':
    collect()
