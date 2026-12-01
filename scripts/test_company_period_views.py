import json
from pathlib import Path
import unittest

from company_period_views import add_period_views
from aggregate_semicon_companies import build

ROOT=Path(__file__).resolve().parents[1]


class PeriodViews(unittest.TestCase):
    def test_only_complete_fiscal_year_and_preserve_zero(self):
        dates=['2024-12-28','2025-03-29','2025-06-28','2025-09-27','2025-12-27']
        doc=dict(series={'매출':list(zip(dates,[0,2,3,4,99])),'CAPEX':list(zip(dates,[1,None,3,4,99]))},
                 period_labels={date:f'FY{2025+(i==4)} Q{i%4+1}' for i,date in enumerate(dates)},
                 point_sources={d:dict(url='https://example.com/'+d) for d in dates})
        add_period_views(doc)
        annual=doc['series_views']['annual']
        self.assertEqual(doc['default_view'],'quarter')
        self.assertEqual(annual['series']['매출'],[['2025-09-27',9]])
        self.assertEqual(annual['series']['CAPEX'],[['2025-09-27',None]])
        self.assertEqual(annual['period_labels']['2025-09-27'],'FY2025')
        self.assertEqual(len(annual['point_sources']['2025-09-27']['supporting_sources']),4)
        self.assertFalse(annual['quarter_labels'])

    def test_all_memory_foundry_ssd_cards_and_known_annual_totals(self):
        docs=build(json.loads((ROOT/'manual/semicon_companies.json').read_text(encoding='utf-8')))
        self.assertEqual(len(docs),27)
        for doc in docs.values():self.assertEqual(set(doc['series_views']),{'quarter','annual'})
        def values(key):return {label:{year[:4]:value for year,value in points} for label,points in docs[key]['series_views']['annual']['series'].items()}
        tsmc=values('company_tsmc_revenue')
        self.assertAlmostEqual(next(iter(tsmc.values()))['2024'],2894.30,delta=.003)
        micron=values('company_micron_revenue')
        self.assertAlmostEqual(next(iter(micron.values()))['2024'],25111,delta=2)
        gf=values('company_globalfoundries_revenue')
        self.assertNotIn('2020',next(iter(gf.values())))
        self.assertAlmostEqual(next(iter(gf.values()))['2024'],6750,delta=.01)

    def test_2026_q3_uses_quarterly_actuals_and_preserves_review_scope(self):
        snapshot=json.loads((ROOT/'manual/semicon_companies.json').read_text(encoding='utf-8'))
        docs=build(snapshot)
        date='2026-09-30'
        facts={
            'samsung':(195.253209,107.440482,(58153127-31234818)/1e6),
            'hynix':(104.615483,83.333818,(30998642-18328836)/1e6),
            'tsmc':(1494.24,876.45,443.21),
        }
        for company,values in facts.items():
            for metric,label,value in zip(('revenue','profit','capex'),('연결 매출','연결 영업이익','CAPEX'),values):
                doc=docs[f'company_{company}_{metric}']
                self.assertEqual(dict(doc['series'][label])[date],value)
                self.assertEqual(doc['comparison_dates'][date],
                                 {'year_ago':'2025-09-30','quarter_ago':'2026-06-30'})
                self.assertNotIn(date,doc['series_views']['annual']['period_labels'])
            if company!='tsmc':
                ref=docs[f'company_{company}_capex']['point_sources'][date]
                self.assertEqual(len(ref['supporting_sources']),2)
        for company in ('samsung','smic'):
            expected=snapshot['companies'][company].get('reviewed',snapshot['reviewed'])
            self.assertEqual(docs[f'company_{company}_revenue']['fetched'],expected)


if __name__=='__main__':unittest.main()
