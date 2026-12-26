# -*- coding: utf-8 -*-
"""바이오 탭: 약 이름 묶기, 시험약·대조약 가르기, 공개 자료 형식."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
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


class Published(unittest.TestCase):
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
