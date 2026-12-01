import datetime as dt,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
import requests
from fetch_imax_price import ROOT,collect,document,load,save


def fixture():
    stamp=lambda day:int(dt.datetime.fromisoformat(day+'T14:30:00+00:00').timestamp())
    return dict(chart=dict(error=None,result=[dict(meta=dict(symbol='IMAX',currency='USD',instrumentType='EQUITY',dataGranularity='1d',exchangeTimezoneName='America/New_York',currentTradingPeriod=dict(regular=dict(end=int(dt.datetime(2026,12,1,21,tzinfo=dt.timezone.utc).timestamp())))),timestamp=[stamp('2026-11-27'),stamp('2026-11-30'),stamp('2026-12-01')],indicators=dict(quote=[dict(close=[40,41,99])]))]))


class IMAXPriceTests(unittest.TestCase):
    def test_intraday_bar_is_excluded_until_the_actual_close(self):
        payload=fixture();before=dt.datetime(2026,12,1,18,tzinfo=dt.timezone.utc)
        doc=document(payload,before)
        self.assertEqual(doc['updated'],'2026-11-30')
        self.assertEqual(doc['series']['종가'],[['2026-11-27',40.0],['2026-11-30',41.0]])
        self.assertEqual(document(payload,before+dt.timedelta(hours=4))['updated'],'2026-12-01')

    def test_issuer_currency_and_security_identity_are_validated(self):
        for field,value in [('symbol','1970.HK'),('currency','HKD'),('instrumentType','ETF'),('exchangeTimezoneName','Asia/Hong_Kong')]:
            payload=fixture();payload['chart']['result'][0]['meta'][field]=value
            with self.assertRaises(ValueError):document(payload,dt.datetime(2026,12,1,18,tzinfo=dt.timezone.utc))

    def test_network_failure_preserves_prices_and_last_success_date(self):
        now=dt.datetime(2026,12,1,18,tzinfo=dt.timezone.utc);old=document(fixture(),now)
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder)/'price.json';save(out,old)
            with patch('fetch_imax_price.OUT',out),patch('fetch_imax_price.requests.get',side_effect=requests.ConnectionError('test outage')):
                result=collect(now+dt.timedelta(days=1))
            for field in ('series','fetched','updated'):self.assertEqual(result[field],old[field])
            self.assertFalse(result['collection_status']['ok'])
            self.assertNotEqual(result['collection_status']['checked'],old['collection_status']['checked'])
        with tempfile.TemporaryDirectory() as folder,patch('fetch_imax_price.OUT',Path(folder)/'absent.json'),patch('fetch_imax_price.requests.get',side_effect=requests.ConnectionError()):
            with self.assertRaises(RuntimeError):collect(now)

    def test_regressing_history_is_not_published_as_new_success(self):
        now=dt.datetime(2026,12,1,18,tzinfo=dt.timezone.utc);old=document(fixture(),now)
        payload=fixture();result=payload['chart']['result'][0];result['timestamp']=result['timestamp'][1:];result['indicators']['quote'][0]['close']=[41,99]
        response=Mock();response.json.return_value=payload
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder)/'price.json';save(out,old)
            with patch('fetch_imax_price.OUT',out),patch('fetch_imax_price.CACHE',Path(folder)/'raw.json'),patch('fetch_imax_price.requests.get',return_value=response):
                published=collect(now)
            self.assertEqual(published['series'],old['series']);self.assertFalse(published['collection_status']['ok'])

    def test_published_price_history_and_independent_daily_job(self):
        doc=load(ROOT/'data/movies/imax_price.json',{});rows=doc['series']['종가']
        self.assertEqual(doc['unit'],'USD');self.assertEqual(doc['ticker'],'IMAX');self.assertEqual(doc['frequency'],'daily')
        self.assertGreater(len(rows),3000);self.assertLessEqual(rows[0][0],'2014-01-03')
        self.assertEqual([r[0] for r in rows],sorted({r[0] for r in rows}))
        self.assertEqual(doc['updated'],rows[-1][0]);self.assertTrue(all(v>0 for _,v in rows))
        movies=next(i for i in load(ROOT/'data/catalog.json',{})['industries'] if i['id']=='movies')
        imax=[s for s in movies['sections'] if s['tab']=='imax']
        self.assertEqual(imax[0]['indicators'],['imax_price'])
        self.assertTrue(any(s.get('table_kind')=='imax_model' for s in imax))
        workflow=(ROOT/'.github/workflows/update-movies.yml').read_text(encoding='utf-8')
        self.assertIn('  prices:',workflow);self.assertIn('prices_only',workflow)
        self.assertIn('git add data/movies/imax_price.json',workflow)


if __name__=='__main__':unittest.main()
