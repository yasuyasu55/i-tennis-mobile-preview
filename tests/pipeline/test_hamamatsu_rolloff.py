import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'pipeline'))
import run_update as ru


class RolloffTests(unittest.TestCase):
    def setUp(self):
        self.old = [{'id': 'past', 'periods': [{'normalized': '2026-12-05'}]}]
        self.out = {'records': [{'id': 'future', 'periods': [{'normalized': '2027-01-31'}]}],
                    'raw': {'page': {'tables_found': ['guidelines', 'predraw', 'results']}}}

    def test_complete_tables_with_only_past_missing(self):
        self.assertTrue(ru.hamamatsu_past_rolloff(self.out, self.old, '2026-12-27'))

    def test_missing_future_or_unknown_date_does_not_bypass_drop_guard(self):
        for periods in ([], [{'normalized': None}], [{'normalized': '2027-01-01'}],
                        [{'normalized': '2026-12-01/2027-01-01'}]):
            old = [{'id': 'missing', 'periods': periods}]
            self.assertFalse(ru.hamamatsu_past_rolloff(self.out, old, '2026-12-27'))

    def test_incomplete_table_or_no_upcoming_records_is_rejected(self):
        out = copy.deepcopy(self.out)
        out['raw']['page']['tables_found'] = ['guidelines']
        self.assertFalse(ru.hamamatsu_past_rolloff(out, self.old, '2026-12-27'))
        out = copy.deepcopy(self.out)
        out['records'][0]['periods'] = []
        self.assertFalse(ru.hamamatsu_past_rolloff(out, self.old, '2026-12-27'))

    def test_minimum_count_and_schema_guards_still_apply(self):
        self.assertTrue(ru.sanity({'key': 'hamamatsu', 'min_records': 3}, [], self.old, True))


if __name__ == '__main__':
    unittest.main()
