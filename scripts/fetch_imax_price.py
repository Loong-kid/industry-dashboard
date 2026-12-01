"""Completed NYSE:IMAX daily closing prices for the movie dashboard."""
import copy,datetime as dt,json
from pathlib import Path
import requests
from semicon_valuation_sources import price_rows

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'data/movies/imax_price.json'
CACHE=ROOT/'.cache/movies/imax_price_raw.json'
SINCE='2014-01-01'


def load(path,fallback):return json.loads(path.read_text(encoding='utf-8')) if path.exists() else fallback


def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8');temporary.replace(path)


def document(payload,now):
    checked=now.astimezone(dt.timezone(dt.timedelta(hours=9))).date().isoformat()
    prices,splits,meta=price_rows(payload,'IMAX','USD',checked,int(now.timestamp()),SINCE)
    if meta.get('instrumentType')!='EQUITY' or meta.get('exchangeTimezoneName')!='America/New_York':
        raise ValueError('Unexpected IMAX security type or exchange timezone')
    return dict(id='imax_price',name='IMAX · 주가',ticker='IMAX',unit='USD',frequency='daily',
                updated=prices[-1][0],fetched=checked,stale_days=4,wide_card=True,compact_ticks=True,compact_tooltip=True,span_gaps=False,
                source='Yahoo Finance · NYSE: IMAX',source_url='https://finance.yahoo.com/quote/IMAX/history/',
                series={'종가':prices},default_series=['종가'],splits=splits,
                description='뉴욕증권거래소 IMAX 보통주의 일별 확정 종가입니다. USD 기준이며 장중 시세는 제외합니다. 분할 반영 가격으로 배당 재투자 수익률과는 다릅니다.',
                basis_details=[dict(label='종목',value='NYSE: IMAX · IMAX Corporation 보통주. 홍콩 상장 자회사 IMAX China(1970.HK)와 구분합니다.'),
                    dict(label='가격 기준',value='2014년 이후 확보한 일봉 종가(quote.close)입니다. 정규장 마감 전의 당일 일봉은 제외하며 휴장일이나 누락일을 0으로 채우지 않습니다. 공급자의 기업행동 반영으로 과거 가격이 재작성될 수 있습니다.'),
                    dict(label='갱신',value='기존 영화 갱신 작업에서 매일 09:05(KST)에 확인합니다. 수집 실패 시 마지막 성공 이력을 보존하고 실패 상태를 표시합니다.')],
                collection_status=dict(ok=True,checked=checked,message='확정 종가 확인 완료'))


def collect(now=None):
    now=now or dt.datetime.now(dt.timezone.utc);old=load(OUT,{})
    checked=now.astimezone(dt.timezone(dt.timedelta(hours=9))).date().isoformat()
    try:
        response=requests.get('https://query1.finance.yahoo.com/v8/finance/chart/IMAX',
            params={'period1':int(dt.datetime(2014,1,1,tzinfo=dt.timezone.utc).timestamp()),'period2':int(now.timestamp()),'interval':'1d','events':'splits,div'},
            headers={'User-Agent':'Mozilla/5.0'},timeout=(10,45))
        response.raise_for_status();payload=response.json();doc=document(payload,now)
        previous=old.get('series',{}).get('종가',[]);current=doc['series']['종가']
        if previous and (current[0][0]>previous[0][0] or current[-1][0]<previous[-1][0] or len(current)<len(previous)):
            raise ValueError('IMAX price history regressed')
        save(CACHE,payload)
    except Exception as error:
        if not old.get('series',{}).get('종가'):raise RuntimeError('No successful IMAX price history') from error
        doc=copy.deepcopy(old)
        doc['collection_status']=dict(ok=False,checked=checked,message='수집 실패 · 마지막 성공 종가 이력 유지',error_type=type(error).__name__)
    save(OUT,doc)
    print('IMAX price:',len(doc['series']['종가']),'completed closes;',doc['updated'],';',doc['collection_status']['message'],flush=True)
    return doc


if __name__=='__main__':collect()
