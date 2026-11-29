import copy,datetime as dt,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch

from fetch_cpu_companies import load,save
from fetch_gnc_energy import ROOT,META,financial_documents,backlog_document,watch_document,source_state,run
from gnc_energy import parse_backlog,parse_contract,group_contracts,category
from fetch_rings import validate

FIXTURE=ROOT/'scripts/fixtures/gnc_energy'
OUT=ROOT/'data/datacenter'


class GNCEnergyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state=load(OUT/'gnc_source_state.json',{})
        cls.financial=load(OUT/'gnc_financial_state.json',{})
        cls.meta=load(META,{})

    def test_original_backlog_period_unit_and_scope(self):
        record=parse_backlog((FIXTURE/'backlog-2026q3.html').read_text(encoding='utf-8'),dict(rcept_no='20261112000485',report_nm='분기보고서 (2026.09)'))
        self.assertEqual(record['period'],'2026-09-30')
        self.assertEqual(record['value_krw'],726400000000)
        self.assertEqual(record['basis'],'별도')
        self.assertIn('별도 기준',record['excerpt'])

    def test_backlog_whitespace_money_units_missing_and_ambiguity(self):
        entry=dict(rcept_no='20140826000136',report_nm='반기보고서 (2014.06)')
        self.assertEqual(parse_backlog('<p>현재 수주잔고 는 226억 원입니다.</p>',entry)['value_krw'],22600000000)
        self.assertEqual(parse_backlog('<p>수주 잔고: 1,234 천원</p>',entry)['value_krw'],1234000)
        self.assertIsNone(parse_backlog('<p>신규수주 9,999억원. 수주잔고는 미공개.</p>',entry)['value_krw'])
        with self.assertRaises(ValueError):parse_backlog('<p>수주잔고 10억원, 수주잔고 20억원</p>',entry)

    def test_backlog_table_uses_amount_not_quantity(self):
        raw='<p>(단위 : 백만원)</p><table><tr><th rowspan="2">품목</th><th colspan="2">수주잔고</th></tr><tr><th>수량</th><th>금액</th></tr><tr><td>합계</td><td>999</td><td>1,234</td></tr></table>'
        r=parse_backlog(raw,dict(rcept_no='20140826000136',report_nm='반기보고서 (2014.06)'))
        self.assertEqual(r['value_krw'],1234000000)

    def test_correction_uses_final_body_and_explicit_filing_chain(self):
        entry=dict(corp_code='00626464',stock_code='119850',rcept_no='20260730900138',report_nm='단일판매ㆍ공급계약체결')
        first=parse_contract((FIXTURE/'contract-original.html').read_text(encoding='utf-8'),entry)
        amended=parse_contract((FIXTURE/'contract-correction.html').read_text(encoding='utf-8'),dict(entry,rcept_no='20260730900172',report_nm='[기재정정]단일판매ㆍ공급계약체결'))
        self.assertEqual(first['amount_krw'],95960987584)
        self.assertEqual(amended['amount_krw'],35960987584)
        # The original body has no link; DART's filing-family selector supplies it.
        amended['related_receipts']=['20260730900138']
        grouped=group_contracts([first,amended],'2026-11-30')
        self.assertEqual(len(grouped),1)
        self.assertEqual(len(grouped[0]['history']),2)
        self.assertEqual(grouped[0]['latest']['amount_krw'],35960987584)
        # Identical dates/description/amount alone must never merge contracts.
        unrelated=dict(first,receipt='20260730900199',related_receipts=[])
        self.assertEqual(len(group_contracts([first,unrelated],'2026-11-30')),2)
        with self.assertRaises(ValueError):parse_contract('<p/>',dict(entry,stock_code='000000'))

    def test_classification_does_not_turn_equity_or_treasury_filings_into_orders(self):
        for title,expected in [('단일판매ㆍ공급계약체결','공급계약'),('분기보고서 (2026.09)','정기보고서'),('주요사항보고서(자기주식취득신탁계약체결결정)','자본·주주환원'),('타법인주식및출자증권취득결정','투자·사업'),('임원ㆍ주요주주특정증권등소유상황보고서','지분·임원')]:
            self.assertEqual(category(title),expected)

    def test_published_financials_reconcile_and_preserve_statement_scope(self):
        co=self.financial['companies']['gnc'];validate(co,self.financial['checked'])
        self.assertLessEqual(co['annual'][0]['date'],'2014-12-31')
        self.assertGreaterEqual(co['rows'][-1]['date'],'2026-09-30')
        quarter=next(r for r in co['rows'] if r['date']=='2026-09-30')
        self.assertAlmostEqual(quarter['revenue'],83565.695426)
        self.assertAlmostEqual(quarter['profit'],7502.305524)
        for row in co['rows']:
            for metric,ref in row['refs'].items():
                parts=ref['components']
                if len(parts)==2 and all(p.get('ytd') is not None for p in parts):
                    self.assertAlmostEqual(row[metric],parts[0]['ytd']-parts[1]['ytd'])
                    self.assertEqual(parts[0]['fs_div'],parts[1]['fs_div'])
        for identifier,doc in financial_documents(self.meta,self.financial).items():
            self.assertEqual(doc,load(OUT/(identifier+'.json'),{}))
            self.assertEqual(doc['unit'],'KRW 백만')
            self.assertIn('quarter',doc['series_views']);self.assertIn('annual',doc['series_views'])

    def test_published_backlog_and_disclosures_rebuild_without_estimates(self):
        self.assertEqual(backlog_document(self.state),load(OUT/'gnc_backlog.json',{}))
        watch=load(OUT/'gnc_disclosures.json',{})
        self.assertEqual(watch_document(self.state,watch['asof']),watch)
        self.assertGreaterEqual(len(watch['filings']),519)
        self.assertIn('20261127900213',{r['receipt'] for r in watch['filings']})
        values={r['period']:r['value_krw'] for r in self.state['business_reports']}
        self.assertEqual(values['2026-09-30'],726400000000)
        original=next(c for c in watch['contracts'] if any(r['receipt']=='20260730900138' for r in c['history']))
        self.assertEqual(original['latest']['receipt'],'20260730900172')
        self.assertEqual(original['latest']['amount_krw'],35960987584)
        self.assertFalse(original['unlinked_correction'])
        encoded=json.dumps(self.state)+json.dumps(self.financial)
        self.assertNotIn('crtfc_key',encoded)

    def test_source_failure_preserves_backlog_contracts_and_last_success_date(self):
        with tempfile.TemporaryDirectory() as folder:
            cache=Path(folder);save(cache/'status.json',dict(checked='2026-12-01',list_ok=False,reports=[],errors=[]))
            with patch('fetch_gnc_energy.CACHE',cache):result=source_state(self.state,'2026-12-01')
        for key in ('filings','contracts','business_reports','fetched'):self.assertEqual(result[key],self.state[key])
        self.assertFalse(result['list_ok']);self.assertEqual(result['checked'],'2026-12-01')

    def test_total_refresh_outage_preserves_confirmed_financials_and_flags_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder);cache=out/'cache';save(out/'sources.json',self.state);save(out/'financial.json',self.financial)
            with patch('fetch_gnc_energy.CACHE',cache),patch('fetch_gnc_energy.OUT',out),patch('fetch_gnc_energy.STATE',out/'sources.json'),patch('fetch_gnc_energy.FINANCIAL',out/'financial.json'),patch('fetch_gnc_energy.collect_sources',side_effect=ValueError('test outage')):
                docs=run(refresh=True)
            after=load(out/'financial.json',{})['companies']['gnc'];before=self.financial['companies']['gnc']
            for key in ('rows','annual','reports','fetched'):self.assertEqual(after[key],before[key])
            self.assertFalse(docs['company_gnc_revenue']['collection_status']['ok'])
            self.assertFalse(docs['gnc_disclosures']['collection_status']['ok'])

    def test_korea_navigation_and_daily_collection_registration(self):
        dc=next(i for i in load(ROOT/'data/catalog.json',{})['industries'] if i['id']=='datacenter')
        self.assertEqual([v['id'] for v in dc['tabs'][0]['views']],['market','gnc'])
        self.assertEqual(len([s for s in dc['sections'] if s['tab']=='korea' and s['view']=='market']),5)
        ids=[i for s in dc['sections'] if s['tab']=='korea' and s['view']=='gnc' for i in s['indicators']]
        self.assertEqual(ids,['company_gnc_revenue','company_gnc_profit','company_gnc_capex','gnc_backlog','gnc_disclosures'])
        for identifier in ids:self.assertTrue((OUT/(identifier+'.json')).exists())
        for filename in ('.github/workflows/publish-data.yml','scripts/actions_digest.py','assets/refresh.js'):
            self.assertIn('update-gnc-energy',(ROOT/filename).read_text(encoding='utf-8'))


if __name__=='__main__':unittest.main()
