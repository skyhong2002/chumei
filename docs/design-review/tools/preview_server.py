#!/usr/bin/env python3
"""Read-only preview of one build from build_preview.py, for screenshots.

  CHUMEI_PREVIEW_NOW=2026-11-12T15:30:00+08:00 PYTHONPATH=docs/design-review/tools/frozen \
    /tmp/cm-review/venv/bin/python docs/design-review/tools/preview_server.py OUT PORT

Serves OUT/src/site like Caddy does (static files, /404.html on misses) and
mounts that build's own auth service on its routes (/auth/*, /account*,
/submit*, /contribute*, /@*). The auth database lives in OUT/src/state and is
seeded with fictional accounts; their session tokens are written to
OUT/session.txt (JSON) for capture.py. /bots/ renders the build's own Telegram
and LINE replies in a neutral chat frame (bot_preview.py); nothing is sent. OAuth providers are configured with dummy
client IDs so the login buttons render, but no login flow is ever followed.
Web Push endpoints are mocked. Nothing outside OUT is read or written.
"""
import json
import mimetypes
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs

OUT = Path(sys.argv[1]).resolve()
PORT = int(sys.argv[2])
SRC = OUT / 'src'
SITE = SRC / 'site'
sys.path.insert(0, str(SRC / 'scripts'))
os.chdir(SRC)
for key in [k for k in os.environ if k.startswith('CHUMEI_') and k != 'CHUMEI_PREVIEW_NOW']:
    del os.environ[key]
os.environ['CHUMEI_BUILD_DIR'] = str(SITE)
os.environ['CHUMEI_APIFY_CONTRIBUTION_KEY'] = 'preview-only-not-a-secret'

import uvicorn  # noqa: E402
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse  # noqa: E402

import auth_server  # noqa: E402  (this build's own copy)
sys.path.insert(1, str(Path(__file__).resolve().parent))
import bot_preview  # noqa: E402

AUTH_PREFIXES = ('/auth/', '/account', '/submit', '/contribute', '/@', '/feeds/custom.', '/feeds/s/')
ASSET_SUFFIXES = ('.js', '.css', '.json', '.xml', '.ics', '.png', '.jpg', '.jpeg', '.webp', '.svg', '.ico', '.woff', '.woff2', '.map')


def seed(store, submissions):
    """Fictional people only. The same rows go into every build under review."""
    sources = [e for e in json.loads((SITE / 'data/sources.json').read_text())['entries'] if e.get('events')]
    events = json.loads((SITE / 'data/events.json').read_text())['events']
    now = os.environ.get('CHUMEI_PREVIEW_NOW', '')
    upcoming = [e for e in events if e['start_at'] >= now]
    past = [e for e in events if e['start_at'] < now][-1:]

    user = store.get_or_create_user('google', 'preview-user', 'mei.lin@example.com', display_name='林小美')
    store.update_profile(user['id'], '林小美', 'mei_lin', False)
    for entry in sources[:3]:
        store.set_user_follow(user['id'], entry['id'], entry['name'], True)
    for event in upcoming[:2] + past:
        store.set_user_event(user['id'], event['id'], True)
    for name, rule in (('清大演講與工作坊', {'school': 'nthu', 'categories': ['talk', 'workshop']}),
                       ('追蹤的單位', {'school': 'all', 'followed': True})):
        if name not in {feed['name'] for feed in store.saved_feeds_for_user(user['id'])}:  # restarts reuse the database
            store.create_saved_feed(user['id'], name, auth_server._normalize_feed_rule(rule))

    public = store.get_or_create_user('google', 'preview-public', 'zhu.chen@example.com', display_name='陳小竹')
    store.update_profile(public['id'], '陳小竹', 'zhu_chen', True)
    for entry in sources[3:9]:
        store.set_user_follow(public['id'], entry['id'], entry['name'], True)
    for event in upcoming[2:6]:
        store.set_user_event(public['id'], event['id'], True)

    # A second public profile, so desktop and phone checks can change consent at the same time.
    second = store.get_or_create_user('google', 'preview-public-2', 'mei.li@example.com', display_name='李小梅')
    store.update_profile(second['id'], '李小梅', 'li_mei', True)

    fresh = store.get_or_create_user('google', 'preview-new', 'new.user@example.com', display_name='新同學')
    store.update_profile(fresh['id'], '新同學', 'new_user', False)

    if not submissions.list_for_user(user['id']):
        event_url = f"/event/{upcoming[0]['id']}/"
        for owner, url, note, status, reason, link in (
                (public, 'https://www.instagram.com/example_star_club/', '', 'source_added', '確認為校內社團，之後會自動收錄新貼文。', ''),
                (public, 'https://www.facebook.com/example.unit/posts/1002', '', 'not_event', '內容是得獎公告，沒有活動時間。', ''),
                (user, 'https://www.threads.net/@example_unit/post/1003', '', 'manual', '時間不明確，等待站長確認。', ''),
                (user, 'https://www.instagram.com/p/example1004/', '主辦是天文社', 'existing', '已對上收錄的活動。', event_url),
                (user, 'https://www.instagram.com/example_club/', '新成立的社團帳號，每週有社課公告', 'pending', '', '')):
            row = submissions.create(owner['id'], url, note)
            row = row.get('submission', row)
            if status != 'pending':
                submissions.update(row['id'], status, reason, **({'event_url': link} if link else {}))
    return {'in': store.create_session(user['id']), 'new': store.create_session(fresh['id']), 'public': store.create_session(public['id']), 'public2': store.create_session(second['id'])}


def fictional_contributions():
    """Contribution board with made-up people, accounts and amounts."""
    end = '2026-12-01T00:00:00+08:00'
    people = [('陳小竹', 'zhu_chen', '社團帳號', 4.62, True), ('匿名貢獻者', None, 'EXAMPLE-02', 3.1, True), ('匿名貢獻者', None, 'EXAMPLE-03', 0.0, False)]
    return {
        'accounts': [{'accountLabel': label, 'contributor': name, 'handle': handle, 'limitUsd': 5, 'usedUsd': 5 - left, 'remainingUsd': left,
                      'cycleEnd': end, 'checkedAt': end, 'createdAt': end, 'usable': ok} for name, handle, label, left, ok in people],
        'scoreboard': [{'name': name, 'handle': handle, 'accounts': 1, 'usableAccounts': int(ok), 'limitUsd': 5, 'remainingUsd': left, 'priorityBonus': 3}
                       for name, handle, _, left, ok in people],
        'totals': {'accounts': 2, 'registeredAccounts': 3, 'contributors': 3, 'limitUsd': 15, 'remainingUsd': 7.72, 'extraSlots': 6}}


def main():
    config = auth_server.AuthConfig(
        client_id='preview-nycu', client_secret='preview-secret', google_client_id='preview-google',
        google_client_secret='preview-secret', feed_signing_key='preview-feed-key',
        public_base_url=f'http://127.0.0.1:{PORT}', database_path=SRC / 'state/auth.sqlite3', cookie_secure=False)
    store = auth_server.AuthStore(config.database_path)
    submissions = auth_server.SubmissionStore(config.database_path)
    auth_server.crawl_schedule_snapshot = lambda *a, **k: {
        'sources': [{'kind': 'instagram_profile', 'targetIntervalHours': 76}], 'usableApifyAccounts': 2,
        'instagramBatchSize': 12, 'generatedAt': '2026-11-12T15:03:00+08:00'}
    auth_server.apify_dashboard = lambda *a, **k: fictional_contributions()
    auth_server.EVENTS_DATA_PATH = SITE / 'data/events.json'
    auth_app = auth_server.create_app(config, store=store, submissions=submissions)
    (OUT / 'session.txt').write_text(json.dumps(seed(store, submissions)))

    def static(path):
        target = (SITE / path.lstrip('/')).resolve()
        if SITE.resolve() not in target.parents and target != SITE.resolve():
            return None
        if target.is_dir():
            target = target / 'index.html'
        return target if target.is_file() else None

    async def push(scope, receive, send):
        path = scope['path']
        if path == '/push/config':
            body = {'ok': True, 'publicKey': 'BPreviewOnlyPublicKeyNotUsedForDelivery000000000000000000000000000000000000000000000000'}
        elif path == '/push/stats':
            body = {'ok': True, 'devices': 128, 'subscribers': 128, 'total': 128}
        else:
            body = {'ok': True, 'subscribed': False}
        await JSONResponse(body)(scope, receive, send)

    async def app(scope, receive, send):
        if scope['type'] != 'http':
            return await auth_app(scope, receive, send)
        path = scope['path']
        if path.startswith(AUTH_PREFIXES):
            return await auth_app(scope, receive, send)
        if path.startswith('/push/'):
            return await push(scope, receive, send)
        if path == '/bots/':
            query = parse_qs(scope.get('query_string', b'').decode())
            page = bot_preview.page(SITE, (query.get('platform') or ['telegram'])[0], (query.get('case') or ['results'])[0])
            return await HTMLResponse(page)(scope, receive, send)
        found = static(path)
        if found:
            media = mimetypes.guess_type(found.name)[0] or 'application/octet-stream'
            return await FileResponse(found, media_type=media, headers={'Cache-Control': 'no-store'})(scope, receive, send)
        if path.startswith(('/assets/', '/data/', '/api/', '/feeds/')) or path.endswith(ASSET_SUFFIXES):
            return await PlainTextResponse('Not found', status_code=404)(scope, receive, send)
        return await FileResponse(SITE / '404.html', status_code=404, media_type='text/html')(scope, receive, send)

    uvicorn.run(app, host='127.0.0.1', port=PORT, log_level='warning')


if __name__ == '__main__':
    main()
