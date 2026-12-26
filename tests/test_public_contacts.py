"""Synthetic data only. No provider, delivery, inbox writes or account access."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build_site
import extract_events
import publish_telegram


class PublicContactsTests(unittest.TestCase):
    def test_post_and_telegram_excerpts(self):
        for private in ('0912-345-678', '0912 345 678', '+886 912 345 678', '0912345678',
                        'sample.person+club@gmail.com', 'LINE ID：example_123', 'Line ID: @sample.name',
                        '聯絡電話：(02) 2345-6789', '參加者名單：測試甲、測試乙', '@student_123'):
            with self.subTest(private=private):
                raw = '講者：公開講師。' + private
                for text in (build_site._org_api_text({'text': raw}),
                             publish_telegram.attach_original('公告', raw, 4096)[0]):
                    self.assertIn('公開講師', text)
                    self.assertNotIn(private, text)
                    self.assertIn('詳見主辦單位頁面', text)

    def test_does_not_replace_dates_or_public_links(self):
        text = '2026-09-12 09:00 至 12:00。https://example.org/@club/event/abc'
        self.assertEqual(build_site.display_text(text), text)

    def test_model_response_is_minimized_before_caching(self):
        event = dict(title='分享會', summary='聯絡 0912-345-678', description='講師：陳老師，LINE ID: example_123',
                     source_timezone='Asia/Taipei', start_at='2026-09-12T09:00:00+08:00',
                     registration_url='mailto:sample@gmail.com')
        item = dict(source_id='club', post_id='post', source_name='club', posted_at='2026-09-01T12:00:00+08:00', text='', school='nthu',
                    org_type='club', platform='instagram', url='https://example.org/post')
        with patch.object(extract_events, 'call_llm', return_value=(json.dumps({'events': [event]}), 'fixture')):
            output = extract_events._extract_item({}, item)[2]['events'][0]
        self.assertNotIn('0912', output['summary'])
        self.assertNotIn('example_123', output['description'])
        self.assertIn('陳老師', output['description'])
        self.assertIsNone(output['registration_url'])
