import json
import unittest

from build_process_surface_specs import OUT, snapshots


class TestProcessSurfaceSpecs(unittest.TestCase):
    def test_public_snapshots_match_verified_source_rows(self):
        for doc in snapshots():
            with self.subTest(indicator=doc['id']):
                path = OUT / f"{doc['id']}.json"
                self.assertEqual(json.loads(path.read_text(encoding='utf-8')), doc)
                self.assertEqual(set(doc['groups']), {row['group'] for row in doc['rows']})
                self.assertEqual(set(doc['company_order']), {row['company'] for row in doc['rows']})
                self.assertEqual(len(doc['rows']), len({row['id'] for row in doc['rows']}))
                for row in doc['rows']:
                    review_sources = {value['source'] for value in row['reviews'].values()}
                    self.assertTrue(review_sources <= doc['sources'].keys(), row['id'])
                    self.assertEqual(row['reviews']['page']['value'], doc['sources'][row['reviews']['page']['source']]['url'])

    def test_catalog_connects_overview_matrix_and_process_detail_table(self):
        catalog = json.loads((OUT.parent / 'catalog.json').read_text(encoding='utf-8'))
        sections = next(i for i in catalog['industries'] if i['id'] == 'semicon')['sections']
        for route in ('ashing', 'cleaning'):
            routed = {(s['tab'], s['table_kind']) for s in sections if s['indicators'] == [f'process_{route}_specs']}
            self.assertEqual(routed, {('process_detail', 'process_matrix'),
                                      (f'process_{route}', 'process_matrix'), (f'process_{route}', 'gpu_specs')})


if __name__ == '__main__':
    unittest.main()
