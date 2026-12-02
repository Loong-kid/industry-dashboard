"""Completed-session stock prices for shipbuilding and containment issuers."""
import ast,copy,datetime as dt,json,time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests
from semicon_valuation_sources import price_rows
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
META=ROOT/'manual/shipbuilding-prices/companies.json'
OUT=ROOT/'data/shipbuilding';CACHE=ROOT/'.cache/shipbuilding-prices'
YAHOO_MARKETS = {
    'jp': ('Asia/Tokyo', dt.time(15, 30)),
    'fr': ('Europe/Paris', dt.time(17, 35)),
    'cn': ('Asia/Shanghai', dt.time(15)),
    'hk': ('Asia/Hong_Kong', dt.time(16, 10)),
    'sg': ('Asia/Singapore', dt.time(17, 6)),
}


def load(path,default):return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default
def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n',encoding='utf-8');temporary.replace(path)


def parse_prices(payload,spec,now,since):
    if spec['market']=='kr':
        meta=payload['basic'];code,venue=spec['symbol'].split('.')
        if meta.get('itemCode')!=code or meta.get('stockExchangeType',{}).get('code')!=venue:raise ValueError('Korean issuer or exchange mismatch')
        data=ast.literal_eval(payload['daily_text'].strip())
        if data[0][0]!='날짜' or data[0][4]!='종가':raise ValueError('Unexpected NAVER daily column order')
        local=now.astimezone(dt.timezone(dt.timedelta(hours=9)))
        last=(local.date()-dt.timedelta(days=1)).isoformat() if local.hour<18 else local.date().isoformat()
        values={}
        for row in data[1:]:
            date=dt.datetime.strptime(row[0],'%Y%m%d').date().isoformat();close=row[4]
            if since<=date<=last and isinstance(close,(float,int)) and close>0:values[date]=close
        prices=[[date,value] for date,value in sorted(values.items())];name=meta.get('stockName')
        if not prices:raise ValueError('No completed Korean daily closes')
        if meta.get('stockEndType')!='stock' or spec['currency']!='KRW':raise ValueError('Korean security type or currency mismatch')
        names=[spec['name']]+spec.get('aliases',[])
        if meta.get('stockName') not in names:raise ValueError('Korean listed issuer name needs review')
        return prices,[],name
    checked=now.astimezone(dt.timezone(dt.timedelta(hours=9))).date().isoformat()
    prices,splits,meta=price_rows(payload,spec['symbol'],spec['currency'],checked,int(now.timestamp()),since)
    if meta.get('instrumentType')!='EQUITY' or meta.get('exchangeTimezoneName')!=YAHOO_MARKETS[spec['market']][0]:
        raise ValueError('Security type or exchange timezone mismatch')
    return prices,splits,meta.get('longName') or meta.get('shortName')


def latest_close_missing(payload,now,market='jp'):
    raw=payload['chart']['result'][0];stamps=raw.get('timestamp',[]);values=raw['indicators']['quote'][0]['close']
    if not stamps or not values or values[-1] is not None:return False
    timezone, close_time = YAHOO_MARKETS[market]
    zone = ZoneInfo(timezone)
    day=dt.datetime.fromtimestamp(stamps[-1],zone).date();local=now.astimezone(zone)
    # Yahoo can advance currentTradingPeriod to tomorrow while today's final
    # close is still null. Use the missing bar's own local date, not tomorrow.
    return day<local.date() or day==local.date() and local.time()>=close_time


def document(key,spec,prices,splits,name,checked):
    provider='NAVER 일봉' if spec['market']=='kr' else 'Yahoo Finance'
    source_url='https://finance.naver.com/item/fchart.naver?code='+spec['symbol'].split('.')[0] if spec['market']=='kr' else 'https://finance.yahoo.com/quote/'+spec['symbol']+'/history/'
    return dict(id='stock_price_'+key,name=spec['name']+' · 주가',ticker=spec['symbol'],unit=spec['currency'],frequency='daily',
        updated=prices[-1][0],fetched=checked,stale_days=4,wide_card=True,compact_ticks=True,compact_tooltip=True,span_gaps=False,
        source=provider+' · '+spec['symbol'],source_url=source_url,series={'종가':prices},default_series=['종가'],splits=splits,quote_name=name,
        description=spec['note']+' '+spec['currency']+' 기준 확정 종가이며 배당 재투자는 포함하지 않습니다.',
        basis_details=[dict(label='상장 종목',value=spec['name']+' · '+spec['symbol']+' · '+spec['note']),
            dict(label='가격 기준',value=('한국은 NAVER 수정주가를 사용합니다.' if spec['market']=='kr' else 'Yahoo Finance의 분할 반영 quote.close를 사용합니다.') + ' 공급자가 기업행동을 반영한 과거 가격을 재작성할 수 있으며 수동으로 분할 비율을 다시 적용하지 않습니다.'),
            dict(label='확보 기간',value=prices[0][0]+' ~ '+prices[-1][0]+'. 2014년 이후와 실제 확보한 상장 이력만 표시합니다. 상장 전·거래정지·누락 일자를 0 또는 다른 날 가격으로 채우지 않습니다.'),
            dict(label='통화·범위',value=spec['currency']+' 기준 상장 보통주 전사 가격입니다.'),
            dict(label='갱신',value='매일 18:40(KST) 확인. 정규장 마감 전 일봉을 제외하며 한국 당일 일봉은 18시 이후에만 사용합니다. 파리는 정기 수집 시점에 직전 거래일 종가를 사용합니다. 실패 시 마지막 성공 자료를 유지합니다.')],
        collection_status=dict(ok=True,checked=checked,message='확정 종가 확인 완료'))


def fetch(key,spec,now,since):
    path=OUT/('stock_price_'+key+'.json');old=load(path,{})
    checked=now.astimezone(dt.timezone(dt.timedelta(hours=9))).date().isoformat()
    try:
        error=None
        for attempt in range(2):
            try:
                if spec['market']=='kr':
                    code=spec['symbol'].split('.')[0]
                    basic=requests.get('https://m.stock.naver.com/api/stock/'+code+'/basic',headers={'User-Agent':'Mozilla/5.0'},timeout=(10,35));basic.raise_for_status()
                    chart=requests.get('https://api.finance.naver.com/siseJson.naver',params={'symbol':code,'timeframe':'day','requestType':'1','startTime':since.replace('-',''),'endTime':checked.replace('-','')},headers={'User-Agent':'Mozilla/5.0'},timeout=(10,35));chart.raise_for_status()
                    try:text=chart.content.decode('utf-8')
                    except UnicodeDecodeError:text=chart.content.decode('cp949')
                    payload=dict(basic=basic.json(),daily_text=text)
                else:
                    response=requests.get('https://query'+str(attempt+1)+'.finance.yahoo.com/v8/finance/chart/'+spec['symbol'],
                        params={'period1':int(dt.datetime.fromisoformat(since).replace(tzinfo=dt.timezone.utc).timestamp()),'period2':int(now.timestamp()),'interval':'1d','events':'splits,div'},headers={'User-Agent':'Mozilla/5.0'},timeout=(10,35))
                    response.raise_for_status();payload=response.json()
                prices,splits,name=parse_prices(payload,spec,now,since);error=None;break
            except (requests.RequestException,ValueError) as caught:
                error=caught
                if not attempt:time.sleep(.7)
        if error:raise error
        previous=old.get('series',{}).get('종가',[])
        if previous and (prices[0][0]>previous[0][0] or prices[-1][0]<previous[-1][0] or len(prices)<len(previous)):raise ValueError('Price history regressed')
        doc=document(key,spec,prices,splits,name,checked)
        if spec['market'] in YAHOO_MARKETS and latest_close_missing(payload,now,spec['market']):
            doc['collection_status'].update(ok=False,message='공급처의 최근 거래일 종가 미제공 · 확인된 종가까지만 표시',error_type='LatestCloseUnavailable')
        save(CACHE/(key+'.json'),payload)
    except Exception as error:
        if not old.get('series',{}).get('종가'):raise RuntimeError(key+': no successful listed price history') from error
        doc=copy.deepcopy(old);doc['collection_status']=dict(ok=False,checked=checked,message='조회 실패 · 마지막 성공 종가 이력 유지',error_type=type(error).__name__)
    print(key,len(doc['series']['종가']),'closes;',doc['updated'],doc['collection_status']['ok'],flush=True)
    return doc


def collect():
    meta=load(META,{});now=dt.datetime.now(dt.timezone.utc);items=list(meta['companies'].items())
    with ThreadPoolExecutor(max_workers=4) as pool:
        docs = list(pool.map(lambda item: fetch(*item, now, item[1].get('price_since', meta['history_since'])), items))
    for doc in docs:save(OUT/(doc['id']+'.json'),doc)
    index=dict(id='shipbuilding_price_index',name='조선 기업 주가 수집 현황',updated=max(d['updated'] for d in docs),fetched=min(d['fetched'] for d in docs),
        checked=now.astimezone(dt.timezone(dt.timedelta(hours=9))).date().isoformat(),
        companies=[dict(key=key,**spec,updated=doc['updated'],fetched=doc['fetched'],first_date=doc['series']['종가'][0][0],count=len(doc['series']['종가']),ok=doc['collection_status']['ok']) for (key,spec),doc in zip(items,docs)],
        collection_status=dict(ok=all(d['collection_status']['ok'] for d in docs)))
    save(OUT/'shipbuilding_price_index.json',index);print('Published',len(docs),'shipbuilding issuer price histories',flush=True)
    return index


if __name__=='__main__':collect()
