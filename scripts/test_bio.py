# -*- coding: utf-8 -*-
"""바이오 탭: 약 이름 묶기, 시험약·대조약 가르기, 공개 자료 형식."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bio_build
import bio_past
import bio_sales
from bio_names import Aliases, clean, drugs_of, parts
from fetch_bio import company_of, company_table, diff, outcome_table

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data' / 'bio'
load = lambda name: json.loads((DATA / f'{name}.json').read_text(encoding='utf-8'))
drug = lambda name, *other: {'type': 'DRUG', 'name': name, 'otherNames': list(other)}


class Names(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(clean('Orforglipron 36 mg tablet'), 'orforglipron')
        self.assertEqual(clean('LY 3502970'), 'ly-3502970')
        self.assertEqual(clean('Placebo (matched to X)'), 'placebo')
        self.assertEqual(parts('eloralintide and tirzepatide'), ['eloralintide', 'tirzepatide'])

    def test_codes_join_but_different_drugs_do_not_chain(self):
        a = Aliases()
        for _ in range(3):
            a.add(drug('Survodutide', 'BI 456906'))
            a.add(drug('Zongertinib', 'BI 1810631', 'Hernexeos'))
        a.add(drug('Survodutide', 'BI 1810631'))  # 잘못 적힌 항목 하나가 두 약을 잇지 않아야 한다
        a.build()
        self.assertEqual(a.canon('bi-456906'), 'survodutide')
        self.assertEqual(a.canon('bi-1810631'), 'zongertinib')
        self.assertNotEqual(a.canon('survodutide'), a.canon('zongertinib'))

    def test_arms(self):
        a = Aliases(); a.build()
        arm = lambda kind, *names: {'type': kind, 'interventionNames': ['Drug: ' + n for n in names]}
        head = {'interventions': [drug('Retatrutide'), drug('Tirzepatide')], 'armGroups': [arm('EXPERIMENTAL', 'Retatrutide'), arm('ACTIVE_COMPARATOR', 'Tirzepatide')]}
        self.assertEqual(drugs_of(head, a), (['retatrutide'], ['tirzepatide'], []))
        add = {'interventions': [drug('Abemaciclib'), drug('Abiraterone'), drug('Placebo')], 'armGroups': [arm('EXPERIMENTAL', 'Abemaciclib', 'Abiraterone'), arm('ACTIVE_COMPARATOR', 'Abiraterone', 'Placebo')]}
        self.assertEqual(drugs_of(add, a), (['abemaciclib'], [], ['abiraterone']))

    def test_companies(self):
        t = company_table()
        self.assertEqual(company_of('Seagen, a wholly owned subsidiary of Pfizer', t)[0], 'pfizer')
        self.assertEqual(company_of('Merck KGaA, Darmstadt, Germany', t)[0], 'merckkgaa')
        self.assertEqual(company_of('Merck Sharp & Dohme LLC', t)[0], 'merck')
        self.assertEqual(company_of('Jiangsu HengRui Medicine Co., Ltd.', t)[0], 'hengrui')
        self.assertEqual(company_of('Viking Therapeutics, Inc.', t)[1], 'Viking Therapeutics')


class Records(unittest.TestCase):
    def test_diff(self):
        old = {'A': {'id': 'A', 's': 'R', 'pc': '2027-01'}, 'B': {'id': 'B', 's': 'R', 'pc': '2027-01-05'}}
        new = {'A': {'id': 'A', 's': 'A', 'pc': '2027-07'}, 'B': {'id': 'B', 's': 'R', 'pc': '2027-01-20'}, 'C': {'id': 'C', 's': 'N', 'fp': '2026-12-20'}, 'D': {'id': 'D', 's': 'N', 'fp': '2020-01-01'}}
        got = {(e['id'], e['k'], e.get('m')) for e in diff(old, new, '2026-12-26')}
        self.assertEqual(got, {('A', 'status', None), ('A', 'date', 6), ('C', 'new', None)})

    def test_outcome_table_keeps_groups_aligned(self):
        m = {'title': 'x', 'groups': [{'id': 'G1', 'title': 'a'}, {'id': 'G2', 'title': 'b'}], 'denoms': [{'counts': [{'groupId': 'G2', 'value': '9'}]}],
             'classes': [{'categories': [{'measurements': [{'groupId': 'G2', 'value': '-5', 'spread': '1'}]}]}]}
        t = outcome_table(m)
        self.assertEqual((t['n'], t['rows']), (['', '9'], [['', '—', '-5 ±1']]))


class PastPhase3(unittest.TestCase):
    def test_p_value(self):
        self.assertEqual(bio_past.p_value('<0.001'), (0.001, False))
        self.assertEqual(bio_past.p_value('0,03'), (0.03, False))
        self.assertTrue(bio_past.p_value('>0.05')[1])
        self.assertIsNone(bio_past.p_value('<0.0249'))  # 결과가 아니라 미리 정한 기준값
        self.assertIsNone(bio_past.p_value('NS'))

    def test_verdict(self):
        def study(*ps, kind='SUPERIORITY'):
            return {'resultsSection': {'outcomeMeasuresModule': {'outcomeMeasures': [{'type': 'PRIMARY', 'title': f'Pain {i}', 'analyses': [{'pValue': p, 'nonInferiorityType': kind}]} for i, p in enumerate(ps)]}}}
        self.assertEqual(bio_past.verdict(study('<0.001', '0.01'))['v'], 'W')
        self.assertEqual(bio_past.verdict(study('0.01', '0.4'))['v'], 'P')
        self.assertEqual(bio_past.verdict(study('0.4'))['v'], 'L')
        self.assertEqual(bio_past.verdict(study('0.4', kind='NON_INFERIORITY'))['v'], 'N')
        self.assertEqual(bio_past.verdict({}), {})

    def entities(self):
        a = Aliases()
        a.build()
        def p(brand, ing, src='FDA', date='2010-01-01', on=True):
            return {'brand': brand, 'ing': ing, 'date': date, 'on': on, 'src': src, 'novel': True, 'cder': src == 'FDA', 'co': ''}
        return bio_past.Entities([p('Pradaxa', ['dabigatran etexilate']), p('Glucophage', ['metformin'], on=False), p('Janumet', ['metformin', 'sitagliptin']), p('Prezista', ['darunavir']), p('Shingrix', ['zoster vaccine recombinant, adjuvanted']),
                                 p('Shingrix', ['herpes zoster vaccine'], 'EMA', '2018-03-21'), p('Herceptin', ['trastuzumab'])], a, {frozenset(['metformin'])}, {'same': [['prezista', 'drv']], 'new': ['fasiglifam'], 'drop': ['once']})

    def test_trial_names_reach_the_approved_drug(self):
        e = self.entities()
        self.assertEqual(e.of_trial(['dabigatran']), ['dabigatran'])
        self.assertEqual(e.of_trial(['pradaxa']), ['dabigatran'])
        self.assertEqual(e.of_trial(['drv', 'once']), ['darunavir'])
        self.assertEqual(e.of_trial(['metformin', 'sitagliptin']), ['metformin + sitagliptin'])
        self.assertEqual(e.of_trial(['metformin sr']), ['metformin'])
        self.assertEqual(e.of_trial(['trastuzumab duocarmazine']), ['trastuzumab duocarmazine'])  # 항체에 약을 붙인 새 약
        self.assertEqual(e.of_trial(['fasiglifam']), ['fasiglifam'])
        self.assertEqual({p['src'] for p in e.items[e.brand['shingrix'][0]]['products']}, {'FDA', 'EMA'})

    def test_generic_keeps_a_drug_on_the_market(self):
        e = self.entities()
        self.assertEqual(bio_past.approval(e.items['metformin'], 'FDA')[2], 1)

    def test_sales_reading(self):
        m = bio_sales.Members({'eliquis', 'fluenz', 'prevnar'}, {})
        self.assertEqual(m.find('EliquisMember'), ['eliquis'])
        self.assertEqual(m.find('InfluenzaVaccinesMember'), [])
        year = ('2012-01-01', '2012-12-31')
        rows = [('Revenue', *year, {'ProductAxis': 'EliquisMember'}, 'USD', 39e8), ('Decrease', *year, {'ProductAxis': 'EliquisMember'}, 'USD', 56e8), ('Revenue', *year, {'ProductAxis': 'PrevnarMember'}, 'USD', 1e8)]
        self.assertEqual(bio_sales.condense(rows, m)['eliquis'][year]['t'], 39e8)  # 여러 약에 쓰인 항목이 매출이다
        geo = [('Revenue', *year, {'ProductAxis': 'EliquisMember', 'StatementGeographicalAxis': g}, 'USD', v) for g, v in (('US', 5e8), ('NonUsMember', 2e8))]
        self.assertEqual(bio_sales.condense(geo, m)['eliquis'][year], {'t': 7e8, 'us': 5e8, 'cur': 'USD'})

    def test_headline_does_not_add_partners_or_join_stub_years(self):
        big = {'가': {'y': {2020: 9e9, 2021: 10e9}}, '나': {'y': {2020: 4e9, 2021: 5e9}}}
        self.assertEqual(bio_build.headline(big), ({2020: 9e9, 2021: 10e9}, '가', []))
        bought = {'옛 주인': {'y': {2017: 8e9, 2018: 9.7e9}}, '새 주인': {'y': {2019: 1.3e9, 2020: 12e9}}}
        self.assertEqual(bio_build.headline(bought), ({2017: 8e9, 2018: 9.7e9, 2020: 12e9}, '새 주인', [2019]))
        royalty = {'가': {'y': {2022: 8e8, 2023: 9e8}}, '나': {'y': {2024: 1e8}}}
        self.assertEqual(bio_build.headline(royalty), ({2022: 8e8, 2023: 9e8}, '가', [2024]))


class Published(unittest.TestCase):
    def test_past_drugs(self):
        doc = load('past')
        rows = {r['k']: r for r in doc['drugs']}
        self.assertEqual(len(rows), len(doc['drugs']))
        self.assertGreater(doc['counts']['trials'], 20000)
        self.assertGreater(doc['counts']['sales'], 550)
        for r in doc['drugs']:
            self.assertIn(r['o'], ('sold', 'pulled', 'met', 'missed'))
            self.assertEqual(r['o'] in ('sold', 'pulled'), bool(r.get('fda') or r.get('ema')), r['k'])
            if 's' in r:
                self.assertEqual(max(r['s']['y'].values()), r['s']['pk'][1], r['k'])
                self.assertLess(r['s']['pk'][1], 90000, r['k'])
        # 회사가 발표한 값과 견준 표본 (백만 달러)
        for name, year, value in (('pembrolizumab', '2025', 31641), ('adalimumab', '2022', 21237), ('atorvastatin', '2012', 3948), ('sofosbuvir + velpatasvir', '2017', 3510), ('semaglutide', '2024', 29291)):
            self.assertAlmostEqual(rows[name]['s']['y'][year] / value, 1, delta=.01, msg=name)
        self.assertNotIn('2019', rows['lenalidomide']['s']['y'])
        for name, brand in (('shingrix', 'Shingrix'), ('dabigatran', 'Pradaxa')):
            self.assertEqual((rows[name]['fda'][1], rows[name]['o']), (brand, 'sold'))
        self.assertEqual(rows['rofecoxib']['o'], 'pulled')
        self.assertEqual(rows['semagacestat']['o'], 'missed')
        self.assertTrue({r['sh'] for r in doc['drugs']} <= {f.stem for f in (DATA / 'past').glob('*.json')})

    def test_trials_and_drugs(self):
        trials, drugs, state = load('trials')['trials'], load('drugs'), load('state')
        ids = {t['id'] for t in trials}
        self.assertEqual(len(ids), len(trials))
        self.assertGreater(state['counts']['active'], 5000)
        self.assertGreater(state['counts']['bigpharma'], 800)
        for d in drugs['drugs']:
            self.assertTrue(set(d['ids']) <= ids, d['name'])
            if 'sh' in d and (d.get('ne') or d.get('nl')):
                self.assertTrue((DATA / 'evidence' / f"{d['sh']}.json").exists(), d['name'])
        approved = {d['name']: d.get('fda') for d in drugs['drugs']}
        self.assertTrue(approved['tirzepatide'])
        self.assertFalse(approved.get('retatrutide') and approved['retatrutide'][0] < '2026-12')
        big = [c for c in drugs['companies'].values() if c.get('group') == 'bigpharma']
        self.assertGreaterEqual(len(big), 20)

    def test_no_generic_word_became_a_drug(self):
        names = {d['name'] for d in load('drugs')['drugs']}
        self.assertFalse(names & {'treatment', 'formulation', 'active', 'single', 'placebo', 'part', 'capsule', 'investigational product'})

    def test_benchmarks(self):
        for g in load('benchmarks')['groups']:
            for r in g['rows']:
                self.assertRegex(r['pmid'], r'^\d{8}$')
                self.assertTrue(any(k in r for k in ('value', 'diff', 'hr')), r['drug'])
                if 'diff' in r and 'value' in r and g['id'] != 'igan':  # IgA 신장병은 비율의 비라 빼기와 다르다
                    self.assertLess(abs(r['value'] - r['control'] - r['diff']), 5, r['trial'])
                if 'hr' in r:
                    self.assertTrue(r['lo'] < r['hr'] < r['hi'])


if __name__ == '__main__':
    unittest.main()
