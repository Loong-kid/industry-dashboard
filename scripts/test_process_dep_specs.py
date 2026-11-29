import json
import unittest

import build_amat_dep_specs as amat
from build_process_dep_specs import COMPANIES, GROUPS, OUT, ROOT, build


class ProcessDepSpecsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = build()
        cls.rows = {r['id']: {k: v['value'] for k, v in r['reviews'].items()} for r in cls.doc['rows']}

    def test_generated_file_matches_builder(self):
        self.assertEqual(self.doc, json.loads(OUT.read_text(encoding='utf-8')))

    def test_every_value_cites_a_maker_source(self):
        columns = {c['id'] for c in self.doc['columns']}
        for view in self.doc['views']:
            self.assertTrue(set(view['keys']) <= columns)
        for sid, source in self.doc['sources'].items():
            self.assertTrue(source['url'].startswith('https://'), sid)
            self.assertIn(source['kind'], ('page', 'release', 'history', 'filing', 'user'))
        for row in self.doc['rows']:
            self.assertIn(row['group'], GROUPS)
            self.assertIn(row['company'], COMPANIES)
            self.assertEqual(row['reviews']['country']['value'], COMPANIES[row['company']])
            for key in ('method', 'status', 'figures', 'adoption', 'apps', 'page'):
                self.assertIn(key, row['reviews'], (row['id'], key))
            for key, review in row['reviews'].items():
                self.assertIn(key, columns)
                self.assertIn(review['source'], self.doc['sources'], (row['id'], key))
        self.assertEqual(len(self.rows), len(self.doc['rows']), 'row ids must be unique')

    def test_launch_dates_are_sortable(self):
        for row_id, row in self.rows.items():
            if 'launched' in row:
                self.assertRegex(row['launched'], r'^\d{4}(-\d{2}(-\d{2})?)?$', row_id)

    def test_price_only_from_user_and_throughput_from_maker_or_user(self):
        for row in self.doc['rows']:
            if 'price' in row['reviews']:
                self.assertEqual(self.doc['sources'][row['reviews']['price']['source']]['kind'], 'user', row['id'])
            if 'throughput' in row['reviews']:
                self.assertIn('WPH', row['reviews']['throughput']['value'], row['id'])

    def test_covers_all_regions_groups_and_amat_rows(self):
        countries = {COMPANIES[r['company']] for r in self.doc['rows']}
        self.assertEqual(countries, {'미국', '일본', '네덜란드', '중국', '한국'})
        self.assertEqual(len([r for r in self.doc['rows'] if r['company'] == 'Applied Materials']), len(amat.PRODUCTS))
        self.assertEqual(self.doc['groups'], GROUPS)
        self.assertEqual({r['group'] for r in self.doc['rows']}, set(GROUPS))
        self.assertEqual(self.doc['company_order'], list(COMPANIES))

    def test_key_facts(self):
        self.assertEqual(self.rows['lam-altus-halo']['launched'], '2025-02-19')
        self.assertIn('50%', self.rows['lam-altus-halo']['figures'])
        self.assertIn('70%', self.rows['lam-teos3d']['figures'])
        self.assertEqual(self.rows['tel-lexia']['throughput'], '최대 100 WPH (TEL 공개)')
        self.assertIn('200장', self.rows['tel-evaros']['config'])
        self.assertEqual(self.rows['asm-qcm']['launched'], '2019-01-23')
        self.assertEqual(self.rows['kok-tsurugi-c2']['launched'], '2020')
        self.assertIn('260', self.rows['pio-px']['throughput'])
        self.assertEqual(self.rows['naura-sn302d2']['launched'], '2026-07-31')
        self.assertIn('1,000대', self.rows['naura-evictor']['adoption'])
        self.assertEqual(self.rows['wonik-noa']['launched'], '2018-02')
        self.assertIn('±500', self.rows['tes-keid']['figures'])
        self.assertEqual(self.rows['amat-trillium-ald']['launched'], '2026-04-08')
        self.assertEqual(self.rows['tes-keid']['launched'], '2022')
        self.assertEqual(self.rows['tes-challenger']['launched'], '2013')
        self.assertEqual(self.rows['eugene-harrier-m']['launched'], '2020')
        self.assertEqual(self.doc['sources']['dart_tes']['kind'], 'filing')

    def test_catalog_places_matrix_and_table(self):
        catalog = json.loads((ROOT / 'data/catalog.json').read_text(encoding='utf-8'))
        semicon = next(i for i in catalog['industries'] if i['id'] == 'semicon')
        sections = [s for s in semicon['sections'] if s['indicators'] == ['process_dep_specs']]
        kinds = {(s['tab'], s['table_kind']) for s in sections if 'process_family' not in s}
        self.assertEqual(kinds, {('process_detail', 'process_matrix'), ('process_deposition', 'process_matrix'),
                                 ('process_deposition', 'gpu_specs')})
        self.assertEqual({(s['tab'], s['process_family'], s['table_kind']) for s in sections if 'process_family' in s},
                         {(f'process_{f.lower()}', f, kind) for f in ('CVD', 'PVD', 'ALD')
                          for kind in ('process_matrix', 'gpu_specs')})
        tab = next(t for t in semicon['tabs'] if t['id'] == 'process_deposition')
        self.assertEqual(tab['parent_tab'], 'process_detail')

    def test_process_family_uses_each_tool_method(self):
        families = {row['id']: row['process_families'] for row in self.doc['rows']}
        for indicator, expected in {
            'lam-altus-halo': ['ALD'], 'lam-altus-extremefill': ['CVD'], 'tel-lexia': ['PVD'],
            'pio-saf': ['CVD'], 'naura-sn302p': ['ALD'], 'amat-cubs-ims': ['CVD', 'PVD', 'ALD'],
            'naura-ascella': ['CVD', 'ALD'], 'lam-sola': [], 'lam-sabre': [], 'asm-intrepid': [], 'tel-episode2': [],
        }.items():
            self.assertEqual(families[indicator], expected, indicator)


if __name__ == '__main__':
    unittest.main()
