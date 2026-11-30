"""Completed UTC crypto candles and listed crypto company financials."""
from concurrent.futures import ThreadPoolExecutor
import copy
import datetime as dt
import math
from pathlib import Path
import time

import requests

from drone_sources import METRICS, accounts, prices
from fetch_cpu_companies import load, save
from fetch_drone import comparison, financial_document, price_document
from oil_sources import financial_soup, html_row

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/bitcoin'
CONFIG = ROOT / 'manual/crypto_universe.json'
SEC_HEADERS = {'User-Agent': 'industry-dashboard personal research wkorotk@gmail.com'}
BASE_PRICE_DATE = '2021-01-01'
RECENT_FORMS = {'10-K', '10-K/A', '10-Q', '10-Q/A'}
CLEANSPARK_ROWS = (r'^Total (?:net )?revenues?(?:, net)?(?:\s|$)', r'^(?:Bitcoin|Digital currency) mining revenues?(?:, net)?(?:\s|$)')


def crypto_closes(payload, symbol, now):
    chart = payload['chart']
    if chart.get('error'):
        raise ValueError('Yahoo chart error')
    data = chart['result'][0]
    meta = data['meta']
    identity = (meta['symbol'], meta['instrumentType'], meta['currency'], meta['dataGranularity'])
    if identity != (symbol,'CRYPTOCURRENCY','USD','1d'):
        raise ValueError('Crypto price symbol, currency or daily interval mismatch')
    closes = data['indicators']['quote'][0]['close']
    days = {}
    for stamp,close in zip(data['timestamp'],closes,strict=True):
        day = dt.datetime.fromtimestamp(stamp,dt.timezone.utc).date()
        if day >= now.astimezone(dt.timezone.utc).date():
            continue
        if close is not None and math.isfinite(close) and close > 0:
            days[day.isoformat()] = round(close,9)
    if not days:
        raise ValueError('No completed UTC candles')
    return [[day,days[day]] for day in sorted(days)]


def crypto_card(key, meta, rows, asof):
    ticker = meta['ticker']
    return dict(id='coin_'+key,name=meta['name']+' · '+ticker,unit='USD',frequency='daily',
                frequency_label='일별 · UTC 마감',source='Yahoo Finance · '+meta['symbol'],
                source_url=f'https://finance.yahoo.com/quote/{meta["symbol"]}/history/',
                updated=rows[-1][0],fetched=asof,series={ticker:rows},default_series=[ticker],
                span_gaps=False,compact_ticks=True,subunit_decimals=5,
                collection_status=dict(ok=True,checked=asof,message='가격 조회 완료'))


def get_price(key, meta, is_coin, now, asof, prior):
    symbol = meta['symbol'] if is_coin else meta['ticker']
    floor = max(BASE_PRICE_DATE,meta.get('inception',BASE_PRICE_DATE))
    start = dt.datetime.fromisoformat(floor).replace(tzinfo=dt.timezone.utc)
    params = dict(period1=int(start.timestamp()),period2=int(now.timestamp()),interval='1d',events='splits,div')
    last_error = None
    for host in ('query1.finance.yahoo.com','query2.finance.yahoo.com'):
        try:
            req = requests.get(f'https://{host}/v8/finance/chart/{symbol}',params=params,
                               headers={'User-Agent':'Mozilla/5.0'},timeout=20)
            req.raise_for_status()
            raw = req.json()
            if is_coin:
                doc = crypto_card(key,meta,crypto_closes(raw,symbol,now),asof)
            else:
                if raw['chart']['result'][0]['meta']['instrumentType']!='EQUITY':
                    raise ValueError('Expected equity quote')
                points = [r for r in prices(raw,symbol,asof,now.timestamp()) if r[0]>=floor]
                doc = price_document('price_'+key,meta['name'],symbol,points,asof,True,meta['source_url'],'')
                doc.pop('description',None)
                doc['name'] = meta['name']+' · 주가'
            if doc['updated'] < prior.get('updated',''):
                raise ValueError('Price history regressed')
            return doc
        except (requests.RequestException,ValueError,KeyError,TypeError,IndexError) as error:
            last_error = error
    if prior.get('series'):
        return dict(prior,collection_status=dict(ok=False,checked=asof,message='가격 조회 실패 · 기존 이력 유지'))
    raise RuntimeError(f'{symbol}: 가격 이력 조회 실패') from last_error


def get_sec(session,url):
    time.sleep(.14)
    result = session.get(url,timeout=35)
    result.raise_for_status()
    return result


def cleanspark_facts(content, filing):
    """Use the consolidated statement's revenue row, including issuer tags."""
    soup = financial_soup(content)
    for table in soup.find_all('table'):
        if not table.find('ix:nonfraction', attrs={'name':'us-gaap:OperatingIncomeLoss'}):
            continue
        for pattern in CLEANSPARK_ROWS:
            facts,_ = html_row(soup,pattern,table=table)
            if facts and any(f['end']==filing['report_date'] and f['val']>0 for f in facts):
                return [dict(f,form=filing['form'],accn=filing['accession'],filed=filing['filed']) for f in facts]
    raise ValueError('CleanSpark consolidated revenue row is missing')


def with_cleanspark_revenue(payload, submissions, meta, asof, previous, session):
    recent = submissions['filings']['recent']
    inline = dict(previous)
    for accession,form,filed,end,doc in zip(recent['accessionNumber'],recent['form'],recent['filingDate'],
                                             recent['reportDate'],recent['primaryDocument']):
        if form not in RECENT_FORMS or not meta['minimum_start']<end<=filed<=asof or accession in inline:
            continue
        url = f'https://www.sec.gov/Archives/edgar/data/{meta["cik"]}/{accession.replace("-","")}/{doc}'
        filing = dict(accession=accession,form=form,filed=filed,report_date=end)
        inline[accession] = cleanspark_facts(get_sec(session,url).content,filing)
    adjusted = copy.deepcopy(payload)
    allowed = meta['tags']['revenue']
    for tag in allowed:
        ns,concept = tag.split(':',1) if ':' in tag else ('us-gaap',tag)
        values = [f for group in inline.values() for f in group if f['source_tag']==f'{ns}:{concept}']
        adjusted['facts'].setdefault(ns,{})[concept] = dict(units={'USD':values})
    return adjusted,inline


def financial_cards(key, meta, asof, prior, session):
    cik = meta['cik']
    try:
        sub = get_sec(session,f'https://data.sec.gov/submissions/CIK{cik:010d}.json').json()
        facts = get_sec(session,f'https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json').json()
        inline = prior.get('inline_revenue',{})
        if key=='clsk':
            facts,inline = with_cleanspark_revenue(facts,sub,meta,asof,inline,session)
        rows = accounts(facts,sub,meta,asof)
        for kind in ('quarter','annual'):
            for metric in METRICS:
                observed = max((r['date'] for r in rows if r['kind']==kind and metric in r),default='')
                before = max((r['date'] for r in prior.get('rows',[]) if r['kind']==kind and metric in r),default='')
                if not observed or observed < before:
                    raise ValueError(f'{kind} {metric}: incomplete or regressed')
        fresh = dict(rows=rows,checked=asof,fetched=asof,ok=True)
        if inline:
            fresh['inline_revenue'] = inline
    except (requests.RequestException,ValueError,KeyError,IndexError,TypeError) as error:
        if not prior.get('rows'):
            raise RuntimeError(f'{meta["ticker"]}: 실적 수집 실패') from error
        fresh = dict(prior,checked=asof,ok=False)
        print(meta['ticker'],'retained accounts',str(error),flush=True)
    docs = []
    for metric in METRICS:
        doc = financial_document(key,metric,dict(meta,scope=''),fresh)
        doc.pop('description',None)
        doc['basis_details'][1]['value'] = (
            '미국 SEC 연결 손익계산서의 USD 기준입니다. 지배기업 귀속 순손익을 우선하며, '
            '공시가 연결 전체 순손익으로만 제공된 기간은 포인트의 원문 태그로 확인할 수 있습니다. '
            '4분기는 단독 공시 또는 동일 회계연도의 연간 누적에서 9개월 누적을 차감한 값입니다. '
            '코인 공정가치 변동과 일회성 회계손익이 포함될 수 있습니다.')
        docs.append(doc)
    print(meta['ticker'],len(fresh['rows']),'financial periods',fresh['rows'][-1]['date'],flush=True)
    return fresh,docs


def major_comparison(docs,asof):
    histories = {ticker:[[d,v,v] for d,v in docs['coin_'+ticker.lower()]['series'][ticker]]
                 for ticker in ('BTC','ETH')}
    doc = comparison('coin_comparison','BTC·ETH · 같은 날=100',histories,asof)
    doc.update(source='Yahoo Finance · UTC 일봉',frequency_label='일별 · 첫 공통 관측일=100',compact_ticks=True,
               description=f'두 코인에 일봉이 있는 첫 공통일 {doc["baseline_date"]}의 가격을 각각 100으로 환산했습니다.')
    return doc


def collect():
    now = dt.datetime.now(dt.timezone.utc)
    asof = now.astimezone(dt.timezone(dt.timedelta(hours=9))).date().isoformat()
    universe = load(CONFIG,{})
    state = load(OUT/'state.json',dict(companies={}))
    jobs = [(k,m,True) for k,m in universe['coins'].items()]
    jobs += [(k,m,False) for k,m in universe['companies'].items()]
    docs = {}
    with ThreadPoolExecutor(max_workers=5) as pool, requests.Session() as session:
        session.headers.update(SEC_HEADERS)
        pending = {}
        for key,meta,is_coin in jobs:
            identifier = ('coin_' if is_coin else 'price_')+key
            pending[identifier] = pool.submit(get_price,key,meta,is_coin,now,asof,load(OUT/(identifier+'.json'),{}))
        for key,meta in universe['companies'].items():
            entry,finance = financial_cards(key,meta,asof,state['companies'].get(key,{}),session)
            state['companies'][key] = entry
            docs.update({doc['id']:doc for doc in finance})
        for key,future in pending.items():
            docs[key] = future.result()
            print(key,docs[key]['updated'],docs[key]['collection_status']['ok'],flush=True)
    docs['coin_comparison'] = major_comparison(docs,asof)
    for key,doc in docs.items():
        save(OUT/(key+'.json'),doc)
    state['updated'] = now.isoformat(timespec='seconds')
    save(OUT/'state.json',state)
    return state


if __name__=='__main__':
    collect()
