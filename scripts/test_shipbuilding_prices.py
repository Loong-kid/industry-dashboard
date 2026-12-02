import datetime as dt,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import requests
from fetch_shipbuilding_prices import ROOT,META,OUT,load,save,parse_prices,latest_close_missing,document,fetch


def jp_payload(close=999):
    zone=dt.timezone(dt.timedelta(hours=9))
    stamp=lambda day:int(dt.datetime.fromisoformat(day+'T09:00:00+09:00').timestamp())
    return dict(chart=dict(error=None,result=[dict(meta=dict(symbol='7011.T',currency='JPY',instrumentType='EQUITY',exchangeTimezoneName='Asia/Tokyo',dataGranularity='1d',currentTradingPeriod=dict(regular=dict(end=int(dt.datetime(2026,12,1,15,30,tzinfo=zone).timestamp())))),timestamp=[stamp('2026-11-30'),stamp('2026-12-01')],indicators=dict(quote=[dict(close=[2800,close])]))]))


class ShipbuildingPriceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.registry=load(META,{})['companies']

    def test_korean_close_column_identity_and_conservative_closing_buffer(self):
        spec=self.registry['samsung_heavy']
        payload=dict(basic=dict(itemCode='010140',stockExchangeType=dict(code='KS'),stockEndType='stock',stockName='삼성중공업'),daily_text="[['날짜','시가','고가','저가','종가','거래량'],['20261201',10,50,5,20,300],['20261202',20,70,10,30,400]]")
        before=dt.datetime(2026,12,2,8,tzinfo=dt.timezone.utc)
        rows,_,_=parse_prices(payload,spec,before,'2014-01-01');self.assertEqual(rows,[['2026-12-01',20]])
        self.assertEqual(parse_prices(payload,spec,before+dt.timedelta(hours=2),'2014-01-01')[0][-1],['2026-12-02',30])
        payload['basic']['stockName']='다른 법인'
        with self.assertRaises(ValueError):parse_prices(payload,spec,before,'2014-01-01')

    def test_japanese_market_clock_currency_and_missing_final_close(self):
        spec=self.registry['mhi'];before=dt.datetime(2026,12,1,4,tzinfo=dt.timezone.utc)
        self.assertEqual(parse_prices(jp_payload(),spec,before,'2014-01-01')[0],[['2026-11-30',2800]])
        self.assertFalse(latest_close_missing(jp_payload(None),before))
        after=before+dt.timedelta(hours=12);payload=jp_payload(None)
        # The next-session metadata must not conceal the previous missing close.
        payload['chart']['result'][0]['meta']['currentTradingPeriod']['regular']['end']+=86400
        self.assertTrue(latest_close_missing(payload,after))
        self.assertEqual(parse_prices(payload,spec,after,'2014-01-01')[0],[['2026-11-30',2800]])
        payload['chart']['result'][0]['meta']['currency']='USD'
        with self.assertRaises(ValueError):parse_prices(payload,spec,after,'2014-01-01')

    def test_paris_price_uses_its_exchange_clock(self):
        spec = self.registry['gtt']
        payload = jp_payload()
        raw = payload['chart']['result'][0]
        end = dt.datetime(2026, 12, 1, 16, 35, tzinfo=dt.timezone.utc)
        raw['meta'].update(symbol='GTT.PA', currency='EUR', exchangeTimezoneName='Europe/Paris',
                           currentTradingPeriod={'regular': {'end': int(end.timestamp())}})
        raw['timestamp'] = [int(dt.datetime(2026, 11, 30, 8, tzinfo=dt.timezone.utc).timestamp()),
                            int(dt.datetime(2026, 12, 1, 8, tzinfo=dt.timezone.utc).timestamp())]
        before = end - dt.timedelta(hours=1)
        self.assertEqual(len(parse_prices(payload, spec, before, '2014-01-01')[0]), 1)
        self.assertEqual(len(parse_prices(payload, spec, end, '2014-01-01')[0]), 2)
        raw['indicators']['quote'][0]['close'][-1] = None
        self.assertFalse(latest_close_missing(payload, before, 'fr'))
        self.assertTrue(latest_close_missing(payload, end, 'fr'))

    def test_source_failure_retains_historical_prices_and_success_date(self):
        spec=self.registry['mhi'];old=document('mhi',spec,[['2026-11-30',2800]],[],'MHI','2026-11-30')
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder);save(out/'stock_price_mhi.json',old)
            with patch('fetch_shipbuilding_prices.OUT',out),patch('fetch_shipbuilding_prices.requests.get',side_effect=requests.ConnectionError('test outage')),patch('fetch_shipbuilding_prices.time.sleep'):
                result=fetch('mhi',spec,dt.datetime(2026,12,2,1,tzinfo=dt.timezone.utc),'2014-01-01')
            for key in ('series','fetched','updated'):self.assertEqual(result[key],old[key])
            self.assertFalse(result['collection_status']['ok'])
            self.assertEqual(result['collection_status']['checked'],'2026-12-02')

    def test_all_listed_issuers_have_ordered_native_currency_history(self):
        self.assertEqual(len(self.registry),22)
        index=load(OUT/'shipbuilding_price_index.json',{});self.assertEqual(len(index['companies']),22)
        for key,spec in self.registry.items():
            doc=load(OUT/('stock_price_'+key+'.json'),{});rows=doc['series']['종가']
            self.assertEqual(doc['ticker'],spec['symbol']);self.assertEqual(doc['unit'],spec['currency'])
            self.assertEqual([r[0] for r in rows],sorted({r[0] for r in rows}));self.assertTrue(all(v>0 for _,v in rows))
            self.assertEqual(doc['updated'],rows[-1][0]);self.assertGreater(len(rows),250 if key=='hengli' else 500)
            if 'price_since' in spec:self.assertGreaterEqual(rows[0][0],spec['price_since'])
            elif key not in ('hhi','hd_marine_solution','gtt'):self.assertLessEqual(rows[0][0],'2014-01-06')
        self.assertEqual(load(OUT/'stock_price_hhi.json',{})['series']['종가'][0][0],'2021-09-17')
        self.assertEqual(load(OUT/'stock_price_hd_marine_solution.json',{})['series']['종가'][0][0],'2024-05-08')

    def test_existing_equipment_and_new_shipbuilder_price_placements(self):
        ship=next(i for i in load(ROOT/'data/catalog.json',{})['industries'] if i['id']=='shipbuilding')
        placements=[i for s in ship['sections'] for i in s['indicators'] if i.startswith('stock_price_')]
        self.assertEqual(len(placements),23);self.assertEqual(len(set(placements)),22)
        for key,spec in self.registry.items():
            for tab in spec['tabs']:self.assertTrue(any(s['tab']==tab and 'stock_price_'+key in s['indicators'] for s in ship['sections']))
        for section in [s for s in ship['sections'] if s.get('layout')=='financial' and not s.get('data_industry')]:
            self.assertTrue(section['indicators'][0].startswith('stock_price_'))
            self.assertTrue(any(i.endswith('_revenue') for i in section['indicators']))

    def test_scheduler_and_publication_are_registered(self):
        for path in ('.github/workflows/publish-data.yml','scripts/actions_digest.py','assets/refresh.js'):
            self.assertIn('update-shipbuilding-prices',(ROOT/path).read_text(encoding='utf-8'))
        source=(ROOT/'.github/workflows/update-shipbuilding-prices.yml').read_text(encoding='utf-8')
        self.assertIn("'40 9 * * *'",source);self.assertIn('group: ${{ github.workflow }}',source)
        self.assertIn('git add data/shipbuilding/stock_price_*.json',source)


if __name__=='__main__':unittest.main()
