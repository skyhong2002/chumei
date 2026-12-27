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
    def test_club_attribution_uses_only_confirmed_roster_names(self):
        import public_contacts as contacts
        contacts._club_names.cache_clear()
        self.addCleanup(contacts._club_names.cache_clear)
        club = dict(school='nthu', active='true', org_type='club', name='清大合成音樂社')
        rows = {
            'club_roster_nthu.csv': [{'club_name': name} for name in ('合成音樂社', 'Demo 社', 'fixture.example')],
            'ig_accounts.csv': [dict(club, username='fixture_music'),
                                dict(club, username='former', active='false'),
                                dict(club, username='auto', notes='使用者回報'),
                                dict(club, username='second', name='Demo 社'),
                                dict(club, username='url', name='fixture.example'),
                                dict(club, username='shared', name='Demo 社'),
                                dict(club, username='SHARED'),
                                dict(club, username='unlisted', name='清大測試社')],
        }
        with patch('chumei_lib.read_sources_csv', side_effect=lambda name: rows.get(name, [])):
            raw = '主辦：@fixture_music 協辦：@unlisted'
            expected = '主辦：清大合成音樂社 協辦：' + contacts.NOTICE
            self.assertEqual(build_site._org_api_text({'text': raw}), expected)
            self.assertIn(expected, publish_telegram.attach_original('公告', raw, 4096)[0])
            self.assertEqual(contacts.public_text('協辦：　@second'), '協辦：　Demo 社')
            self.assertEqual(contacts.public_text('地點　@NTHU　合勤廳'), '地點　清大　合勤廳')
            for private in ('主辦：@former', '協辦：@auto', '學生 @fixture_music', '主辦：@fixture_music_2',
                            '承辦：@shared', '主辦：@url', '非主辦：@fixture_music', '聯絡請加 Line ideas workshop 報名'):
                self.assertIn(contacts.NOTICE, contacts.public_text(private))

    def test_keep_place_and_english_words_but_not_personal_fields(self):
        from public_contacts import minimize_contacts, NOTICE
        for url in ('https://example.org/form?prefill=user%40fixture.edu.tw',
                    'https://page.line.me/?accountId=@fixture'):
            record = minimize_contacts(dict(title='Line ideas workshop', venue='地點 @NTHU 合勤廳',
                organizer='staff@fixture.edu.tw', description='Line ID：fixture_user', registration_url=url))
            self.assertEqual(record['title'], 'Line ideas workshop')
            self.assertEqual(record['venue'], '地點 清大 合勤廳')
            self.assertEqual(record['organizer'], NOTICE)
            self.assertEqual(record['description'], NOTICE)
            self.assertIsNone(record['registration_url'])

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

    def test_landline_area_code_parentheses_preserve_non_contact_text(self):
        from public_contacts import minimize_contacts, NOTICE, public_text
        from urllib.parse import quote
        for phone in ('電話：（０２）００００－００００', '電話：(０２)００００－００００',
                      'TEL:（02)0000-0000', '聯絡人：(03）000-0000'):
            with self.subTest(phone=phone):
                self.assertEqual(public_text('講座（Ａ） ' + phone + '。'), '講座（Ａ） ' + NOTICE + '。')
                url = 'https://example.org/?contact=' + quote(phone)
                self.assertIsNone(minimize_contacts(dict(registration_url=url))['registration_url'])
        for text in ('場次（０２）００００－００００', '電話：（０２）分機', '報名（2026-09-12）'):
            self.assertEqual(public_text(text), text)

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

    def test_fullwidth_contacts_are_removed_before_clipping_and_url_output(self):
        from public_contacts import minimize_contacts, NOTICE
        prefix = 'Ａ講座' + '文' * 111
        text = prefix + 'ｕｓｅｒ＠example．org，ＬＩＮＥ　ＩＤ：ｄｅｍｏ，＠student'
        record = minimize_contacts(dict(source={'source_id': 'nycu_life_api'}, description=text,
                                        summary=text[:120], registration_url='https://example.org/?id=user%EF%BC%A0example.org'))
        self.assertEqual(record['description'], prefix + '，'.join([NOTICE] * 3))
        self.assertEqual(record['summary'], record['description'][:120])
        self.assertIsNone(record['registration_url'])

    def test_fullwidth_handle_boundaries(self):
        from public_contacts import minimize_contacts, public_text
        from urllib.parse import quote
        self.assertNotIn('ｂｏｂ', public_text('https://line.me/ti/p/~demoｂｏｂ'))
        for label in ('@alice／@bob', '＠ａｌｉｃｅ／＠ｂｏｂ', '@alice．@bob', '聯絡ＩＧ@alice', 'ＩＧ／＠ｂｏｂ'):
            self.assertNotRegex(public_text(label), '[@＠]')
            url = 'https://example.org/?contact=' + quote(label)
            self.assertIsNone(minimize_contacts(dict(registration_url=url))['registration_url'])

    def test_fullwidth_line_label_boundaries(self):
        from public_contacts import public_text, NOTICE
        for first in ('@alice', 'alice@example.org', 'LINE ID: alice', 'https://line.me/ti/p/~alice'):
            self.assertEqual(public_text(first + '．LINE ID：bob'), NOTICE + '．' + NOTICE)
        for title in ('ＯＮＬＩＮＥ：Zoom', 'Ｌｉｎｅ ideas workshop'):
            self.assertEqual(public_text(title), title)

    def test_fullwidth_separator_before_another_contact(self):
        from public_contacts import public_text, NOTICE
        for second in ('bob＠example．org', 'line.me/ti/p/~bob', 'TEL：(02) 2345-6789'):
            self.assertEqual(public_text('＠alice．' + second), NOTICE + '．' + NOTICE)
        self.assertEqual(public_text('參加者名單：甲．LINE ID：bob、乙'), NOTICE)
        self.assertEqual(public_text('alice．bob＠example．org'), NOTICE)

    def test_fullwidth_line_label_does_not_clip_contact_values(self):
        from public_contacts import public_text, NOTICE
        for value in ('0912 345 678', 'sample+club＠example．org', '0912345678abc', '0912345678@example.org'):
            self.assertEqual(public_text('ＬＩＮＥ：' + value), NOTICE)
        for suffix in ('https://example.org/register', '2026-09-12 09:00', '2026-09-12截止', '2026/09/12'):
            self.assertEqual(public_text('@alice．' + suffix), NOTICE + '．' + suffix)

    def test_phone_shaped_line_ids_keep_nearby_public_text_only(self):
        from public_contacts import public_text, NOTICE
        for value in ('0912345678-demo', '0912-345-678.test_2', '０９１２３４５６７８－Ａ１', '0912 345 678．ａｂｃ'):
            with self.subTest(value=value):
                self.assertEqual(public_text('ＬＩＮＥ：' + value + '，講座'), NOTICE + '，講座')
        for suffix in ('.https://example.org/register', '．line.me/R/ti/p/@club', '．2026/09/12', '-2026-09-12', '．'):
            self.assertEqual(public_text('LINE ID: 0912345678' + suffix), NOTICE + suffix)
        self.assertEqual(public_text('LINE: 0912345678-demo．2026-09-12'), NOTICE + '．2026-09-12')
        self.assertEqual(public_text('LINE: 0912345678.LINE ID: bob'), NOTICE + '.' + NOTICE)
        self.assertEqual(public_text('0912345678-demo'), NOTICE + '-demo')

    def test_personal_line_links_and_fullwidth_phone(self):
        from public_contacts import minimize_contacts
        link = 'https://line.me/ti/p/~fixture_meet'
        record = minimize_contacts(dict(title='Ａ講座 ０９１２－３４５－６７８', description='LINE ID：' + link,
                                        registration_url=link))
        self.assertEqual(record['title'], 'Ａ講座 詳見主辦單位頁面')
        self.assertNotIn('fixture_meet', record['description'])
        self.assertIsNone(record['registration_url'])
        link = 'https://line.me/R/ti/p/~fixture_meet'
        record = minimize_contacts(dict(description='LINE ID：' + link, registration_url=link))
        self.assertNotIn('fixture_meet', record['description'])
        self.assertIsNone(record['registration_url'])
        bare = minimize_contacts(dict(description='LINE ID：line.me/R/ti/p/~fixture_meet'))
        self.assertNotIn('fixture_meet', bare['description'])
        official = 'https://line.me/R/ti/p/@club'
        self.assertEqual(minimize_contacts(dict(registration_url=official))['registration_url'], official)

    def test_redaction_does_not_collapse_distinct_posts(self):
        posts = [dict(text='社課場次報名 ' + phone, platform='instagram', source_id='club',
                      post_id=str(i), url=f'https://example.org/{i}')
                 for i, phone in enumerate(('0912-345-678', '0988-888-888'))]
        items = build_site.org_api_items(posts, lambda p: '2026-09-12T09:00:00+08:00', lambda p: [])
        self.assertEqual(len(items), 2)
        self.assertNotIn('09', str([i['excerpt'] for i in items]))

    def test_media_only_posts_remain_separate(self):
        posts = [dict(text='（純圖片貼文，內容見海報）', platform='instagram', source_id='club',
                      post_id=str(i), url=f'https://example.org/{i}') for i in range(2)]
        items = build_site.org_api_items(posts, lambda p: '2026-09-12T09:00:00+08:00',
                                         lambda p: [dict(type='image', url='/' + p['post_id'])])
        self.assertEqual(len(items), 2)
