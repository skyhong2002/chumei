import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build_site


class FreeMealTests(unittest.TestCase):
    def event(self, text, **changes):
        src = {'source_id': 'club', 'post_id': 'p', 'url': 'https://example.org/p'}
        event = dict(id='evt_test', title='講座', start_at='2026-12-12T12:00:00+08:00',
                     organizer='社團', venue='教室', fee='free', source=src, **changes)
        with patch('chumei_lib.iter_inbox', return_value=[dict(src, text=text)]):
            build_site.attach_source_post_times([event])
        return event

    def test_requires_explicit_offer_in_single_event_source(self):
        for text in ('免費供餐', '報名即享免費餐盒！', '現場免費提供便當', '午餐免費', '供應免費便當', '免費供餐，入場費100元。', '免費供餐。\n入場收費100元。'):
            with self.subTest(text=text):
                self.assertTrue(self.event(text).get('free_meal'))
        for text in ('免費入場，供應餐點', '便當另購', '午餐自費', '提供餐盒', '不提供免費便當',
                     '免費入場但未供餐', '沒有免費餐盒', '免費餐點已取消', '有免費便當嗎？', '免費餐具',
                     '免費供餐。更新：午餐供應便當，每份100元。', '免費供餐。更新：便當每份NT$80。',
                     '免費供餐。更正：餐費一百元。', '免費供餐。餐盒每份１００元。', '免費供餐。改為每份80元。',
                     '最後一場免費供餐。', '最後一個場次免費供餐。', '免費供餐。更新：午餐供應便當，費用另計。',
                     '講座主題：\n免費供餐\n講者：測試', '首場免費供餐。次場為實作課。',
                     '免費供餐。更正：本場供餐不免費。', '免費供餐。餐點不免費。',
                     '每週三社課免費供餐。12/30 另辦期末會員大會。', '講座主題：學校應提供免費午餐',
                     '現場免費供餐！\n更新：本場不供餐。', '免費供餐。\n更正：未供餐。', '分兩場，第一場免費供餐。',
                     '現場免費供餐！\n更新：餐點改為自費。', '分享如何申請免費午餐補助。', '演講主題：免費便當的代價'):
            with self.subTest(text=text):
                self.assertIsNone(self.event(text, description='免費供餐').get('free_meal'))

    def test_meal_price_corrections_are_distinct_from_attendance_fees(self):
        for text in ('現場免費供餐（入場費100元）。', '免費供餐，參加費100元。', '免費供餐(參加費新臺幣100)'):
            with self.subTest(text=text):
                self.assertTrue(self.event(text).get('free_meal'))
        for text in ('免費供餐。更正：便當每份新臺幣100。', '免費供餐。更正：便當每份新台幣100。',
                     '免費供餐，參加費100元。更正：餐盒每份新臺幣100。', '免費供餐（每份100元）。'):
            with self.subTest(text=text):
                self.assertIs(self.event(text)['source'].get('free_meal'), False)

    def test_shared_post_does_not_label_every_session(self):
        events = [self.event('') for _ in range(2)]
        with patch('chumei_lib.iter_inbox', return_value=[dict(events[0]['source'], text='首場免費供餐')]):
            build_site.attach_source_post_times(events)
        self.assertFalse(any(e.get('free_meal') for e in events))

    def test_recurring_and_refreshed_announcements(self):
        self.assertFalse(self.event('每週社課免費供餐', post_recurrings=[{'title': '社課'}]).get('free_meal'))
        event = self.event('免費供餐')
        event['source']['source_id'] = 'nycu_life_api'
        event['description'] = '現在請自備午餐'
        with patch('chumei_lib.iter_inbox', return_value=[dict(event['source'], text='免費供餐')]):
            build_site.attach_source_post_times([event])
        self.assertFalse(event.get('free_meal'))

        event['title'] = '新生說明會（現場免費供餐）'
        event['description'] = '請自備餐具'
        with patch('chumei_lib.iter_inbox', return_value=[]):
            build_site.attach_source_post_times([event])
        self.assertTrue(event.get('free_meal'))

    def test_session_and_conflicting_announcement(self):
        for other_time, text, end, venue in [
                ('12:00', '更新：午餐供應便當，每份100元。', None, '教室'),
                ('12:00', '更新：午餐供應便當，費用另計。', None, '教室'),
                ('12:00', '', None, '活動中心'),
                ('18:00', '', None, '教室'), ('12:00', '更正：餐點改為自費', None, '教室'),
                ('12:00', '供餐不免費', None, '教室'), ('12:00', '', None, None),
                ('12:00', '', '2026-12-12T17:00:00+08:00', '教室')]:
            main = self.event(text)
            main.update(extraction={'confidence': 1.0}, start_at='2026-12-12T' + other_time + ':00+08:00')
            main['source'].update(platform='api', url='https://example.org/main')
            announcement = self.event('提供免費餐盒')
            announcement.update(id='evt_2', extraction={'confidence': .9})
            if venue == '活動中心':
                main['campus'], announcement['campus'] = 'nycu-guangfu', 'nycu-yangming'
            main.update(end_at=end, venue=venue)
            announcement.update(end_at='2026-12-12T13:00:00+08:00' if end else None, venue=venue)
            announcement['source'].update(platform='instagram', post_id='other')
            with patch('chumei_lib.iter_inbox', return_value=[]):
                merged = build_site.dedupe([main, announcement])
            self.assertFalse(merged[0].get('free_meal'))

    def test_merged_announcement_retains_the_actual_offer_link(self):
        main = self.event('')
        announcement = self.event('提供免費餐盒')
        main.update(extraction={'confidence': 1.0})
        main['source'].update(platform='api', url='https://example.org/main')
        announcement.update(id='evt_2', extraction={'confidence': .9})
        announcement['source'].update(platform='instagram', post_id='other')
        with patch('chumei_lib.iter_inbox', return_value=[]):
            merged = build_site.dedupe([main, announcement])
        self.assertEqual(len(merged), 1)
        self.assertTrue(merged[0].get('free_meal'))
        rows = build_site.meal_rows(merged, datetime.fromisoformat('2026-12-11T10:00:00+08:00'))
        self.assertIn('href="https://example.org/p"', rows)

    def test_results_expire_and_link_to_evidence_without_placeholder(self):
        event = self.event('免費便當')
        now = datetime.fromisoformat('2026-12-11T10:00:00+08:00')
        rows = build_site.meal_rows([event], now)
        for expected in ('講座', '教室', '社團', '12/12', 'href="https://example.org/p"'):
            self.assertIn(expected, rows)
        self.assertNotIn('<img', rows)
        event['poster_image'] = '/assets/posters/original.jpg'
        self.assertIn(event['poster_image'], build_site.meal_rows([event], now))
        self.assertFalse(build_site.meal_rows([event], now.replace(day=13)))
        for url in ('', 'javascript:alert(1)'):
            event['source']['url'] = url
            self.assertFalse(build_site.meal_rows([event], now))
