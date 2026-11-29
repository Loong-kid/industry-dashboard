import copy,json,math,unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from fetch_us_datacenter import ROOT,document,fiscal_payload,merge_business,extra_capex
from us_datacenter_sources import parse_instance,field_for
from us_datacenter_sources import parse_spacex_bootstrap
from us_datacenter_xai import BOOTSTRAP,periods
from us_datacenter_presentations import comparison_document
from us_datacenter_extra_presentations import rpo_document,proxy_margin_document
from us_datacenter_financials import financial_document
from us_datacenter_contracts import parse_instance as parse_contracts,snapshots,fiscal_snapshots,segment_income


class HyperscalerTests(unittest.TestCase):
    def setUp(self):
        self.meta=json.loads((ROOT/'manual/us-datacenter/companies.json').read_text(encoding='utf8'))

    def test_native_cloud_facts_exclude_broader_software_and_azure_proxies(self):
        expected={'amzn':(45984000000,17773000000),'msft':(63900000000,None),'googl':(30709000000,11121000000),'orcl':(11607000000,None)}
        for key,(revenue,profit) in expected.items():
            filing=dict(filingDate='2026-10-30',accessionNumber='fixture',form='10-Q',url='https://www.sec.gov/fixture')
            raw=(ROOT/f'scripts/fixtures/us_datacenter/{key}.xml').read_bytes()
            fields=parse_instance(raw,key,self.meta[key],filing,'2026-10-31')
            end='2026-08-31' if key=='orcl' else '2026-09-30'
            r=next(r for r in fields['cloud_revenue'] if r['end']==end and r['start'] in ('2026-07-01','2026-06-01'))
            self.assertEqual(r['val'],revenue)
            if profit is None:self.assertNotIn('cloud_profit',fields)
            else:self.assertTrue(any(r['end']==end and r['val']==profit for r in fields['cloud_profit']))
            wrong=dict(self.meta[key],cik=1)
            with self.assertRaises(ValueError):parse_instance(raw,key,wrong,filing,'2026-10-31')
            self.assertEqual(parse_instance(raw,key,self.meta[key],filing,'2026-10-29'),{})
        self.assertIsNone(field_for('orcl','OperatingIncomeLoss',['orcl:CloudAndSoftwareBusinessMember']))
        self.assertIsNone(field_for('msft','OperatingIncomeLoss',['msft:AgentsAndInfraMember']))
        self.assertIsNone(field_for('msft','RevenueFromContractWithCustomerExcludingAssessedTax',['msft:AzureMember']))
        self.assertEqual(field_for('googl','OperatingIncomeLoss',['goog:GoogleCloudSegmentMember','us-gaap:OperatingSegmentsMember']),'cloud_profit')

    def test_ttm_is_not_a_fiscal_annual_and_cash_lease_basis_is_exact(self):
        annual=dict(start='2025-01-01',end='2025-12-31',val=100)
        ttm=dict(start='2025-04-01',end='2026-03-31',val=200)
        payload={'facts':{'us-gaap':{'PaymentsToAcquirePropertyPlantAndEquipment':{'units':{'USD':[annual,ttm]}}}}}
        filtered=fiscal_payload(payload,self.meta['amzn'])
        self.assertEqual(filtered['facts']['us-gaap']['PaymentsToAcquirePropertyPlantAndEquipment']['units']['USD'],[annual])
        self.assertEqual(len(payload['facts']['us-gaap']['PaymentsToAcquirePropertyPlantAndEquipment']['units']['USD']),2)
        r=dict(capex=10,lease_principal=3,refs={'capex':dict(start='2026-01-01',end='2026-03-31'),'lease_principal':dict(start='2026-01-01',end='2026-06-30')})
        extra_capex([r],self.meta['meta']);self.assertNotIn('capex_extra',r)
        r['refs']['lease_principal']['end']='2026-03-31';extra_capex([r],self.meta['meta']);self.assertEqual(r['capex_extra'],13)

    def test_cloud_ratio_requires_same_period_and_uses_revenue_weighting(self):
        base=dict(start='2025-01-01',date='2025-12-31',revenue=400,refs={'revenue':dict(start='2025-01-01',end='2025-12-31',filed='2026-02-01')})
        cloud=dict(start='2025-01-01',date='2025-12-31',cloud_revenue=130,refs={'cloud_revenue':dict(start='2025-01-01',end='2025-12-31',filed='2026-02-01')})
        self.assertEqual(merge_business([base],[cloud])[0]['cloud_share'],32.5)
        self.assertNotIn('cloud_share',merge_business([base],[dict(cloud,start='2025-04-01')])[0])

    def test_published_history_financial_views_sources_and_capex(self):
        state=json.loads((ROOT/'data/datacenter/us_hyperscalers_state.json').read_text(encoding='utf8'))
        anchors={'amzn':(201944,28076,77259),'msft':(92279,45915,39367),'googl':(127577,40576,51355),'orcl':(19345,6728,28499),'meta':(64601,12988,33942),'xai':(14575,2791,19593)}
        for key,c in state['companies'].items():
            self.assertEqual(len(c['rows']),len({(r['year'],r['quarter']) for r in c['rows']}))
            self.assertTrue(c['rows'][0]['date'].startswith('2025' if key=='xai' else '2014'))
            # Pin a verified historical period, not the latest row: a newly
            # reported quarter must be able to pass the daily postcheck.
            anchor_date='2026-08-31' if key=='orcl' else '2026-09-30'
            r=next(r for r in c['rows'] if r['date']==anchor_date)
            self.assertEqual(tuple(r[m] for m in ('revenue','profit','capex')),anchors[key])
            self.assertGreaterEqual(c['rows'][-1]['date'],anchor_date)
            for kind in ('rows','annual'):
                for r in c[kind]:
                    self.assertLessEqual(r['date'],c['checked'])
                    if 'cloud_share' in r:self.assertAlmostEqual(r['cloud_share'],r['cloud_revenue']/r['revenue']*100)
                    for metric,ref in r['refs'].items():
                        self.assertLessEqual(ref['filed'],c['checked']);self.assertTrue(ref['url'].startswith('https://www.sec.gov/'))
            for path in (ROOT/'data/datacenter').glob('us_dc_'+key+'_*.json'):
                metric=path.stem[len('us_dc_'+key+'_'):];d=json.loads(path.read_text(encoding='utf8'))
                expected=financial_document(key,self.meta[key],c) if metric=='financials' else rpo_document(key,self.meta[key],c) if metric=='rpo' else proxy_margin_document(metric[:2],c) if key=='msft' and metric in ('ic_margin','ai_margin') else document(key,metric,self.meta[key],c)
                self.assertEqual(d,expected)
                if d.get('disclosure_status')=='not_disclosed':
                    self.assertNotIn('series',d);continue
                self.assertIn('annual',d['series_views']);self.assertFalse(d['span_gaps'])
                for view_name,view in d['series_views'].items():
                    valid=any(v is not None for series in view['series'].values() for day,v in series)
                    if metric=='ai_margin' and view_name=='annual':self.assertEqual(valid,bool(c['contracts']['segments']['ai']['annual']))
                    else:self.assertTrue(valid)
        for key,value in [('msft',44559),('meta',34906)]:
            r=next(r for r in state['companies'][key]['rows'] if r['date']=='2026-09-30')
            self.assertEqual(r['capex_extra'],value)
        self.assertTrue(any(r.get('cloud_profit',1)<0 for r in state['companies']['googl']['rows']))

    def test_countries_keep_korea_tables_and_all_us_cards(self):
        catalog=json.loads((ROOT/'data/catalog.json').read_text(encoding='utf8'))
        dc=next(i for i in catalog['industries'] if i['id']=='datacenter')
        self.assertEqual([(t['id'],t['name']) for t in dc['tabs']],[('korea','한국'),('us','미국'),('ai_overview','AI Overview'),('ai_companies','AI 기업')])
        korea=[s for s in dc['sections'] if s['tab']=='korea' and s.get('view')=='market'];us=[s for s in dc['sections'] if s['tab']=='us' and s['view']=='hyperscalers']
        self.assertEqual([v['id'] for v in dc['tabs'][1]['views']],['hyperscalers','neocloud'])
        self.assertEqual(len(korea),5);self.assertEqual({s.get('table_kind') for s in korea if s.get('type')=='table'},{'dc_summary','dc_facilities','dc_changes'})
        self.assertEqual([len(s['indicators']) for s in us],[5,4,7,4,4,3,4])
        ids=[i for s in us for i in s['indicators']];self.assertEqual(len(set(ids)),31)
        self.assertEqual(len([i for i in ids if i.endswith('_financials')]),6)
        self.assertFalse(any(i.endswith(('_revenue','_profit')) and not i.startswith('us_dc_compare_') for i in ids))
        self.assertFalse(any(i.endswith('_summary') for i in ids))
        for id in ids:self.assertTrue((ROOT/f'data/datacenter/{id}.json').exists())

    def test_margin_uses_actual_annual_totals_and_does_not_fill_missing_profit(self):
        companies=json.loads((ROOT/'data/datacenter/us_hyperscalers_state.json').read_text(encoding='utf8'))['companies']
        r=companies['amzn']['annual'][-1];r.update(cloud_revenue=400,cloud_profit=-80)
        d=comparison_document('margin',self.meta,companies)
        self.assertEqual(dict(d['series_views']['annual']['series']['Amazon · AWS'])[r['date']],-20)
        self.assertTrue(d['series']['Microsoft · IC(대리)'])
        self.assertTrue(d['series']['Microsoft · Agents & Infra(대리)'])
        self.assertEqual(d['series']['Oracle Cloud'],[])
        self.assertEqual(d['series']['Meta'],[])
        self.assertNotIn('xAI · AI/SI',d['default_series'])
        r['cloud_revenue']=0
        d=comparison_document('margin',self.meta,companies)
        self.assertNotIn(r['date'],dict(d['series_views']['annual']['series']['Amazon · AWS']))

    def test_four_company_comparisons_preserve_fiscal_periods_and_capex_scope(self):
        companies=json.loads((ROOT/'data/datacenter/us_hyperscalers_state.json').read_text(encoding='utf8'))['companies']
        for metric in ('revenue','profit','margin','capex','rpo'):
            doc=comparison_document(metric,self.meta,companies)
            saved=json.loads((ROOT/f'data/datacenter/us_dc_compare_{metric}.json').read_text(encoding='utf8'))
            self.assertEqual(doc,saved);self.assertTrue(doc['company_comparison'])
            self.assertEqual(doc['chart_type'],'bar' if metric=='capex' else 'line')
            self.assertEqual(len(doc['series']),7 if metric in ('margin','rpo') else 6)
            self.assertFalse(doc['span_gaps'])
        revenue=comparison_document('revenue',self.meta,companies)
        self.assertEqual(dict(revenue['series']['Oracle Cloud'])['2026-09-30'],11607)
        ref=revenue['series_sources']['Oracle Cloud']['2026-09-30']
        self.assertEqual((ref['period_start'],ref['observed_date'],ref['period']),('2026-06-01','2026-08-31','FY2027 Q1'))
        ref=revenue['series_sources']['Microsoft Cloud']['2026-09-30']
        self.assertEqual((ref['observed_date'],ref['period']),('2026-09-30','FY2027 Q1'))
        capex=comparison_document('capex',self.meta,companies)
        self.assertEqual(dict(capex['series']['Amazon · 전사'])['2026-09-30'],77259)
        self.assertEqual(dict(capex['series']['xAI · AI/SI'])['2026-09-30'],16444)
        self.assertIn('전사 현금 PP&E',capex['note'])
        companies['googl']['rows']=[r for r in companies['googl']['rows'] if r['date']!='2026-03-31']
        self.assertIsNone(dict(comparison_document('revenue',self.meta,companies)['series']['Google Cloud'])['2026-03-31'])

    def test_native_rpo_scopes_reject_parent_totals_related_party_and_wrong_issuer(self):
        anchors={'amzn':578000,'msft':677000,'googl':560800,'orcl':664000}
        for key,value in anchors.items():
            raw=(ROOT/f'scripts/fixtures/us_datacenter/contracts_{key}.xml').read_bytes()
            date='2026-08-31' if key=='orcl' else '2026-09-30'
            filing=dict(form='10-Q',filingDate='2026-10-30',accessionNumber='fixture',url='https://www.sec.gov/fixture')
            fields=parse_contracts(raw,key,self.meta[key],filing,'2026-10-31')
            rows=snapshots(fields['rpo'],self.meta[key],'2026-10-31')
            self.assertEqual(next(r['rpo'] for r in rows if r['date']==date),value)
            if key=='msft':
                total=snapshots(fields['rpo_total'],self.meta[key],'2026-10-31')
                self.assertEqual(next(r['rpo'] for r in total if r['date']==date),683000)
            if key=='googl':
                total=snapshots(fields['rpo_total'],self.meta[key],'2026-10-31')
                self.assertEqual(next(r['rpo'] for r in total if r['date']==date),567700)
            self.assertEqual(parse_contracts(raw,key,self.meta[key],filing,'2026-10-29'),{})
            with self.assertRaises(ValueError):parse_contracts(raw,key,dict(self.meta[key],cik=1),filing,'2026-10-31')

    def test_rpo_snapshots_are_not_summed_or_differenced_and_margin_basis_is_consistent(self):
        companies=json.loads((ROOT/'data/datacenter/us_hyperscalers_state.json').read_text(encoding='utf8'))['companies']
        ms=companies['msft']['contracts'];ic=next(r for r in ms['segments']['ic']['rows'] if r['date']=='2026-06-30');ai=next(r for r in ms['segments']['ai']['rows'] if r['date']=='2026-09-30')
        self.assertEqual((ic['date'],ic['revenue'],ic['profit']),('2026-06-30',39306,15955))
        self.assertAlmostEqual(ic['margin'],15955/39306*100)
        self.assertAlmostEqual(ai['margin'],40558/76795*100)
        self.assertTrue(all(r['date']>'2026-09-30' for r in ms['segments']['ai']['annual']))
        margin=comparison_document('margin',self.meta,companies)
        self.assertNotIn('2026-09-30',dict(margin['series']['Microsoft · IC(대리)']))
        self.assertIn('2026-09-30',dict(margin['series']['Microsoft · Agents & Infra(대리)']))
        original=next((r.get('margin') for r in ms['segments']['ai']['rows'] if r['date']=='2026-06-30'),None)
        self.assertEqual(dict(margin['series']['Microsoft · Agents & Infra(대리)'])['2026-06-30'],original)
        annual=ms['rpo']['annual'];r=next(r for r in annual if r['date']=='2026-06-30')
        self.assertEqual(r['rpo'],678000)
        self.assertTrue(all(r['date'].endswith('06-30') for r in annual))
        google=companies['googl']['contracts']
        self.assertEqual(len([r for r in google['rpo']['rows'] if r['date']<='2026-09-30']),3)
        self.assertTrue(all(r['date']>'2026-09-30' for r in google['rpo']['annual']))
        self.assertGreater(len(google['rpo_total']['rows']),20)
        rpo=comparison_document('rpo',self.meta,companies)
        self.assertEqual(dict(rpo['series']['Google Cloud RPO'])['2026-09-30'],560800)
        self.assertEqual(dict(rpo['series']['Alphabet 전사 RPO'])['2026-09-30'],567700)
        self.assertEqual(rpo['series']['Meta'],[]);self.assertEqual(rpo['series']['xAI · AI/SI'],[])
        oracle=rpo_document('orcl',self.meta['orcl'],companies['orcl'])
        self.assertEqual(oracle['comparison_dates']['2026-08-31']['quarter_ago'],'2026-05-31')

    def test_ic_q4_never_subtracts_old_nine_months_from_later_recast_annual(self):
        fields=json.loads((ROOT/'scripts/fixtures/us_datacenter/contracts_msft_recast.json').read_text(encoding='utf8'))
        history=segment_income(fields,'ic',self.meta['msft'],'2026-10-31')
        q4=next(r for r in history['rows'] if r['date']=='2023-06-30')
        annual=next(r for r in history['annual'] if r['date']=='2023-06-30')
        self.assertEqual((q4['revenue'],q4['profit']),(23993,10526))
        self.assertAlmostEqual(q4['margin'],10526/23993*100)
        self.assertEqual(q4['refs']['profit']['filed'],'2023-07-27')
        self.assertEqual((annual['revenue'],annual['profit']),(72944,28411))
        self.assertEqual(annual['refs']['profit']['filed'],'2025-07-30')

    def test_unified_financial_series_keep_values_losses_and_undisclosed_scopes(self):
        companies=json.loads((ROOT/'data/datacenter/us_hyperscalers_state.json').read_text(encoding='utf8'))['companies']
        amzn=financial_document('amzn',self.meta['amzn'],companies['amzn'])
        self.assertEqual([dict(s)['2026-09-30'] for s in amzn['series'].values()],[201944,28076,45984,17773])
        self.assertEqual(len(amzn['default_series']),4)
        msft=financial_document('msft',self.meta['msft'],companies['msft'])
        self.assertEqual(dict(msft['series']['클라우드 매출'])['2026-09-30'],63900)
        self.assertEqual(msft['series']['클라우드 영업이익'],[])
        self.assertEqual(msft['series_status']['클라우드 영업이익'],'미공개')
        meta=financial_document('meta',self.meta['meta'],companies['meta'])
        self.assertEqual(meta['series']['클라우드 매출'],[])
        self.assertEqual(meta['series_status']['클라우드 매출'],'해당 없음')
        goog=financial_document('googl',self.meta['googl'],companies['googl'])
        self.assertTrue(any(v<0 for _,v in goog['series']['클라우드 영업이익'] if v is not None))
        xai=financial_document('xai',self.meta['xai'],companies['xai'])
        self.assertEqual([dict(s)['2026-09-30'] for s in xai['series'].values()],[14575,2791,7560,431])
        self.assertNotIn('클라우드 매출',xai['series'])
        for key,c in companies.items():
            d=financial_document(key,self.meta[key],c)
            for kind in ('quarter','annual'):
                for refs in d['series_views'][kind]['series_sources'].values():
                    self.assertTrue(all(r['url'].startswith('https://www.sec.gov/') for r in refs.values()))

    def test_spacex_public_native_and_ipo_history_keep_ai_scope(self):
        raw=(ROOT/'scripts/fixtures/us_datacenter/xai.xml').read_bytes()
        filing=dict(form='10-Q',filingDate='2026-10-22',accessionNumber='0001628280-26-066880',url='https://www.sec.gov/Archives/edgar/data/1181412/000162828026066880/spcx-20260930.htm')
        fields=parse_instance(raw,'xai',self.meta['xai'],filing,'2026-10-31')
        rows,_=periods(fields,1181412,'2026-10-31');r=next(r for r in rows if r['date']=='2026-09-30')
        self.assertEqual((r['revenue'],r['segment_revenue'],r['segment_profit'],r['segment_capex']),(14575,7560,431,16444))
        self.assertIsNone(field_for('xai','RevenueFromContractWithCustomerExcludingAssessedTax',['spcx:SIMember','spcx:SISolutionsAndInfrastructureMember']))
        self.assertEqual(field_for('xai','OperatingIncomeLoss',['spcx:AIMember','us-gaap:OperatingSegmentsMember']),'segment_profit')
        html=(ROOT/'scripts/fixtures/us_datacenter/spacex_ipo.html').read_bytes()
        boot=parse_spacex_bootstrap(html,BOOTSTRAP,'2026-10-31')
        _,annual=periods(boot,1181412,'2026-10-31')
        r=next(r for r in annual if r['year']==2025)
        self.assertEqual((r['revenue'],r['segment_revenue'],r['segment_profit'],r['segment_capex']),(18674,3201,-6355,12727))
        self.assertEqual(parse_spacex_bootstrap(html,BOOTSTRAP,'2026-05-31'),{})
        with self.assertRaises(ValueError):parse_spacex_bootstrap(b'<html></html>',BOOTSTRAP,'2026-10-31')


if __name__=='__main__':unittest.main()
