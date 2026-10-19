"""Synthetic regression: an ended event's PDF is intentionally not fetched."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / p) for p in ('tools', 'pipeline', 'data-source')]
import build_tournaments_json as bt
import validate
import release_guard


class SkippedPdfTests(unittest.TestCase):
    def setUp(self):
        self.provider, self.previous = bt.PROVIDER, bt.PREVIOUS_RECORDS
        bt.PROVIDER = {'hamamatsu_tournament.html': b'<html>synthetic listing</html>'}
        bt.configure(snapshot_dates={'hamamatsu': '2026-10-20'})
        self.event = {
            'title': '2026年 架空シングルス(10/17)', 'folder_year': 2026,
            'origin': 'guidelines', 'date_text': '2026/10/17(土)',
            'periods': [{'raw': '2026/10/17(土)', 'normalized': '2026-10-17',
                         'year': 2026, 'weekday_check': 'ok', 'warnings': []}],
            'venue': '架空コート', 'predraw_urls': [], 'entry_url': None,
            'guideline_url': 'https://www.h-ta.jp/tournament/2026/fiction/info.pdf',
        }
        self.old = bt.make_record(
            title=self.event['title'], source_id=bt.hm.SOURCE_ID,
            guideline_url=self.event['guideline_url'], source_snapshot_date='2026-10-12',
            deadline_text='10月2日', deadline_date='2026-10-02', deadline_time='18:00',
            fee_text='3,500円', eligibility_text='オープン・戦績条件あり',
            eligibility_status='その他の条件あり', eligibility_note='公式要項の条件',
            audience_types=['ベテラン', '一般'],
            classification_basis=[
                {'field': 'audience', 'value': 'ベテラン', 'matched': '45歳以上', 'source': '要項PDFの種目欄'},
                {'field': 'audience', 'value': '一般', 'matched': '一般', 'source': '要項PDFの種目欄'},
                {'field': 'eligibility', 'value': 'その他の条件あり', 'matched': '戦績条件', 'source': '要項PDFの資格欄'},
            ], notes=['要項PDFの確認日: 2026-10-12'], acquisition={'method': 'http', 'pdf_state': 'parsed'})
        bt.PREVIOUS_RECORDS = [self.old]

    def tearDown(self):
        bt.PROVIDER, bt.PREVIOUS_RECORDS = self.provider, self.previous

    def build(self):
        page = {'fatal_error': None, 'events': [self.event], 'excluded_result_tables': 0}
        with patch.object(bt.hm, 'parse_tournament_page', return_value=page):
            return bt.build_source('hamamatsu')['records'][0]

    def test_skipped_pdf_keeps_verified_classification_and_details(self):
        row = self.build()
        self.assertEqual(set(row['audience_types']), {'一般', 'ベテラン'})
        for field in ('deadline_text', 'deadline_date', 'deadline_time', 'fee_text', 'eligibility_text'):
            self.assertEqual(row[field], self.old[field])
        self.assertEqual(row['acquisition']['pdf_state'], 'not_attempted')
        self.assertIn('stale', row['acquisition'])
        self.assertIn('再確認していません', row['acquisition']['stale']['reason'])
        self.assertEqual(row['parse_status'], 'partial')
        self.assertEqual(validate.validate_records([row]), [])

    def test_release_guard_accepts_preserved_classification_without_weakening_checks(self):
        row = self.build()
        old = dict(self.old, id=row['id'])
        summary = {'results': {key: {'status': 'failed'} for key in release_guard.EXPECTED_SOURCES}}
        summary['results']['hamamatsu'] = {'status': 'ok', 'records': 1}
        self.assertEqual(release_guard.check_release(
            {'tournaments': [old]}, {'tournaments': [row]}, summary), [])
        broken = dict(row, audience_types=['不明'])
        self.assertTrue(any('audience_types' in err for err in release_guard.check_release(
            {'tournaments': [old]}, {'tournaments': [broken]}, summary)))

    def test_changed_pdf_or_different_title_does_not_borrow_old_classification(self):
        for field in ('guideline_url', 'title'):
            original = self.event[field]
            self.event[field] += '-new'
            row = self.build()
            self.assertEqual(row['audience_types'], ['不明'])
            self.assertNotIn('stale', row['acquisition'])
            self.event[field] = original

    def test_no_previous_record_does_not_invent_details(self):
        bt.PREVIOUS_RECORDS = []
        row = self.build()
        self.assertEqual(row['audience_types'], ['不明'])
        self.assertIsNone(row['deadline_date'])
        self.assertIsNone(row['fee_text'])

    def test_repeated_skips_keep_original_confirmation_and_no_note_growth(self):
        first = self.build()
        bt.PREVIOUS_RECORDS = [first]
        second = self.build()
        self.assertEqual(first['classification_basis'], second['classification_basis'])
        self.assertEqual(first['notes'], second['notes'])
        self.assertEqual(first['acquisition']['stale'], second['acquisition']['stale'])

    def test_successfully_parsed_pdf_replaces_previous_values(self):
        parsed = {'ok': True, 'problems': [], 'events_text': ['一般シングルス'],
                  'eligibility_lines': ['オープン'], 'dates': [{'normalized': '2026-10-17'}],
                  'deadline': {'month': 10, 'day': 3, 'weekday': '土', 'time': '17:00'},
                  'fee_lines': ['2,000円'], 'venue': '架空コート', 'entry_to_lines': ['窓口']}
        key = bt.url_key(self.event['guideline_url'])
        bt.PROVIDER['hamamatsu_%s_youkou.txt' % key] = b'synthetic pdf text'
        with patch.object(bt.hm, 'parse_youkou_text', return_value=parsed):
            row = self.build()
        self.assertEqual(row['audience_types'], ['一般'])
        self.assertEqual(row['fee_text'], '2,000円')
        self.assertNotIn('stale', row['acquisition'])


if __name__ == '__main__':
    unittest.main()
