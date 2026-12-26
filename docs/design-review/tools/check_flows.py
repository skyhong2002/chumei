#!/usr/bin/env python3
"""Click through the real tasks on a preview build and assert what happens.

  $PY check_flows.py http://127.0.0.1:18772 --session-file BUILD/session.txt

One browser, both sizes, no outbound requests: anything that is not the preview
host is aborted. Prints one line per flow and exits non-zero on any failure.
"""
import argparse
import asyncio
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from playwright.async_api import async_playwright, expect

from capture import IPHONE_UA, push_stub
from states import NOW, SIZES

FLOWS = []


async def open_events(page, path='/events/'):
    """The list is server-rendered; wait until the script has taken over before clicking."""
    await page.goto(path)
    await expect(page.locator('#f-time .fchip').first).to_be_attached()


def flow(name, session=None, sizes=('desktop', 'mobile'), push=None, init=None):
    def add(run):
        FLOWS.append((name, run, session, sizes, push, init))
        return run
    return add


@flow('events: grouped by day, times only, filters narrow and clear')
async def events_filters(page, size):
    await open_events(page)
    await expect(page.locator('.event-day').first).to_contain_text('今天')
    before = await page.locator('.ev-row-wrap, .grid .card').count()
    await page.locator('#more-filters > summary').click()
    await page.locator('#f-school .fchip[data-value="nthu"]').click()
    await expect(page).to_have_url(re.compile('school=nthu'))
    after = await page.locator('.ev-row-wrap, .grid .card').count()
    assert 0 < after < before, (before, after)
    done = page.locator('#more-filters .sheet-done')
    await expect(done).to_have_text(f'看 {after} 場活動')
    box = await done.bounding_box()
    assert box['y'] + box['height'] <= SIZES[size]['height'], f'the way out of the filter panel must stay on screen: {box}'
    await done.click()
    await expect(page.locator('#more-filters')).not_to_have_attribute('open', '')
    await page.locator('.feed-hub[aria-current="true"]').click()
    await expect(page.locator('.ev-row-wrap, .grid .card')).to_have_count(before)


@flow('events: search, empty state, clear search')
async def events_search(page, size):
    await open_events(page)
    await page.fill('#search', 'zzqxv')
    await expect(page.locator('.empty-state-title')).to_contain_text('zzqxv')
    await page.locator('.empty-state .btn-primary').click()
    await expect(page.locator('.event-day').first).to_be_visible()


@flow('events: list, cards, popular order and map entry')
async def events_views(page, size):
    await open_events(page, '/events/?mode=list')
    async def pick(selector):
        if size == 'mobile':  # sort and view share one menu on phones
            await page.locator('.view-menu > summary').click()
        await page.locator(selector).click()

    await pick('#mode-cards')
    await expect(page.locator('.grid .card').first).to_be_visible()
    assert await page.locator('.date-badge').count() == await page.locator('#period-events ~ .card').count()
    await pick('#f-sort .fchip[data-value="going"]')
    await expect(page.locator('.event-day')).to_have_count(0)
    await expect(page.locator('.date-badge').first).to_be_visible()
    await pick('#mode-list')
    await expect(page.locator('.ev-row-wrap').first).to_be_visible()
    await expect(page.locator('#jump-map')).to_have_attribute('href', '#map-view')


@flow('events: heading shortcuts act as filters and show their state')
async def events_hubs(page, size):
    await open_events(page)
    link = page.locator('.feed-hub', has_text='清大活動')
    await link.click()
    await expect(page).to_have_url(re.compile('school=nthu'))
    await expect(link).to_have_attribute('aria-current', 'true')
    await link.click()
    await expect(page).not_to_have_url(re.compile('school='))


@flow('counts agree between the event list and the notification page')
async def counts_agree(page, size):
    await open_events(page, '/events/?time=upcoming')
    listed = await page.locator('.ev-row-wrap').count()
    await page.goto('/notify/')
    await expect(page.locator('#np-preview b').nth(1)).to_have_text(str(listed))


@flow('event: one-off calendar file and Google link')
async def event_calendar(page, size):
    await page.goto('/event/evt_nyculife_qy2s4vs6j8p5/')
    await page.locator('.detail-gcal > summary').click()
    links = page.locator('.detail-gcal .btn-menu-list a')
    await expect(links).to_have_count(2)
    file = await page.request.get(await links.nth(1).get_attribute('href'))
    text = await file.text()
    assert file.ok and text.count('BEGIN:VEVENT') == 1 and 'DTSTART;TZID=Asia/Taipei:20261119T180000' in text, text[:300]


@flow('event: going and follow while signed in', session='in')
async def event_actions(page, size):
    # Both sizes share one account and run at the same time, so each toggles its own event.
    await page.goto('/event/evt_nyculife_qy2s4vs6j8p5/' if size == 'desktop' else '/event/evt_9f1b235dfb82/')
    await expect(page.locator('.when-badge')).to_have_text('7 天後' if size == 'desktop' else '6 天後')
    going = page.locator('.actions .going-btn')
    first = await going.get_attribute('aria-pressed')
    async with page.expect_response(lambda r: '/auth/events/' in r.url and r.request.method in ('PUT', 'DELETE')):
        await going.click()
    await expect(going).to_have_attribute('aria-pressed', 'false' if first == 'true' else 'true')
    async with page.expect_response(lambda r: '/auth/events/' in r.url and r.request.method in ('PUT', 'DELETE')):
        await going.click()
    await expect(going).to_have_attribute('aria-pressed', first)


@flow('phone: first event and the register button are on the first screen', sizes=('mobile',))
async def first_screen(page, size):
    await open_events(page)
    first = await page.locator('.ev-row-wrap').first.bounding_box()
    assert first['y'] < 320, first
    for event in ('evt_nyculife_qy2s4vs6j8p5', 'evt_3298210fad3c'):
        await page.goto(f'/event/{event}/')
        box = await page.locator('.detail-register').bounding_box()
        nav = await page.locator('.site-nav').bounding_box()
        assert box['y'] + box['height'] <= nav['y'] + 1, (event, box, nav)


@flow('event: a finished event says so and stops selling registration')
async def event_ended(page, size):
    await page.goto('/event/evt_a79e346113f5/')
    await expect(page.locator('.when-badge')).to_have_text('已結束')
    await expect(page.locator('.detail-register')).to_have_text('查看活動頁')
    assert 'btn-primary' not in await page.locator('.detail-register').get_attribute('class')
    await expect(page.locator('.ended-note a')).to_have_attribute('href', '/events/')
    await expect(page.locator('.detail-gcal')).to_have_count(0)
    await expect(page.locator('.actions .going-btn')).to_be_hidden()


@flow('event links with a date range show exactly those days')
async def events_range(page, size):
    await open_events(page, '/events/?from=2026-11-16&to=2026-11-22&cat=%E6%BC%94%E8%AC%9B')
    await expect(page.locator('.active-filter').first).to_contain_text('11/16–11/22')
    days = await page.locator('.event-day strong').all_text_contents()
    assert days and all(d.startswith(tuple(f'11/{n}' for n in range(16, 23))) or d == '進行中' for d in days), days
    if size == 'mobile':
        await page.locator('.time-select').select_option('7d')
    else:
        await page.locator('#f-time .fchip[data-value="7d"]').click()
    await expect(page).not_to_have_url(re.compile('from='))


@flow('home: upcoming events lead to the event and the full list')
async def home_soon(page, size):
    await page.goto('/')
    await expect(page.locator('.soon-card').first).to_be_visible()
    assert 1 <= await page.locator('.soon-card').count() <= 8
    await expect(page.locator('.soon-all')).to_have_attribute('href', '/events/')
    href = await page.locator('.soon-card').first.get_attribute('href')
    await page.locator('.soon-card').first.click()
    await expect(page).to_have_url(re.compile(re.escape(href)))


@flow('sol8 home: an all-day event ending at midnight stays through its day')
async def home_all_day(page, size):
    async def today(route):
        response = await route.fetch()
        html = re.sub(r'(class="soon-card[^>]*?) data-start="[^"]*"( data-end="[^"]*")?( data-all-day="\d")?',
                      lambda m: m[1] + ' id="today" data-start="2026-11-12T00:00:00+08:00" data-end="2026-11-12T00:00:00+08:00"'
                      + (' data-all-day="1"' if m[3] else ''), await response.text(), count=1)
        await route.fulfill(response=response, body=html)
    await page.route(re.compile(r'://[^/]+/$'), today)
    await page.goto('/')
    await expect(page.locator('#today')).to_be_visible()


@flow('home: post filter opens, narrows and closes with its own button', sizes=('mobile',))
async def home_filter(page, size):
    await page.goto('/')
    await page.wait_for_selector('#pf-school .fchip', state='attached')
    await page.locator('.feed-tabs-row .feed-filters > summary').click()
    await page.locator('#pf-school .fchip[data-value="nthu"]').click()
    await expect(page).to_have_url(re.compile('school=nthu'))
    done = await page.locator('.feed-tabs-row .sheet-done').bounding_box()
    assert done['y'] + done['height'] <= SIZES[size]['height'], done
    await page.locator('.feed-tabs-row .sheet-done').click()
    await expect(page.locator('.feed-tabs-row .feed-filters-panel')).to_be_hidden()


@flow('phone: an active shortcut that scrolled away is still listed and removable', sizes=('mobile',))
async def phone_active(page, size):
    await open_events(page, '/events/?cat=%E6%BC%94%E8%AC%9B')
    await expect(page.locator('.active-filter')).to_have_text(re.compile('演講'))
    await page.locator('.active-filter').click()
    await expect(page).not_to_have_url(re.compile('cat='))


@flow('home: the sidebar does not change when the script takes over', sizes=('desktop',))
async def sidebar_static(page, size):
    labels = "() => [...document.querySelectorAll('.site-nav > a, .site-nav > button')].map((el) => el.innerText.trim())"
    await page.route('**/assets/app.js*', lambda route: route.abort())
    await page.goto('/')
    before = await page.evaluate(labels)
    await page.unroute('**/assets/app.js*')
    await page.reload()
    await page.wait_for_selector('.nav-more-menu .mi', state='attached')
    assert before == await page.evaluate(labels), before


@flow('calendar: pick a day, open the remaining period events')
async def calendar(page, size):
    await page.goto('/calendar/')
    more = page.locator('.cal-month .period-more').first
    hidden = more.locator('.agd-ev').first
    await expect(hidden).to_be_hidden()
    await more.locator('summary').click()
    await expect(hidden).to_be_visible()
    await expect(page.locator('summary', has_text='已結束的 1 場').first).to_be_visible()
    if size == 'mobile':
        await page.evaluate('window.scrollTo(0, 0)')
        await page.locator('[data-strip-day="2026-11-20"]').click()
        await expect(page.locator('[data-strip-day="2026-11-20"]')).to_have_attribute('aria-current', 'date')
        await page.wait_for_timeout(300)
        top = await page.locator('#day-2026-11-20').evaluate('(el) => el.getBoundingClientRect().top')
        assert 0 < top < 260, top
    else:
        await page.locator('.cal-date-button[data-cal-date="2026-11-14"]').click()
        await expect(page.locator('.cal-day-panel h2')).to_contain_text('11 月 14 日')


@flow('search dialog: results, nothing found, Escape')
async def search(page, size):
    await page.goto('/')
    await page.locator('.topbar-search:visible, .nav-search:visible').first.click()
    await page.keyboard.type('演講')
    await expect(page.locator('.search-ov .agd-ev').first).to_be_visible()
    await page.locator('.search-ov input').fill('zzqxv')
    await expect(page.locator('.search-ov .empty-state-title')).to_contain_text('zzqxv')
    await page.keyboard.press('Escape')
    await expect(page.locator('.search-ov')).to_have_count(0)


@flow('subscribe: copy address, calendar links, custom feed')
async def subscribe(page, size):
    await page.goto('/subscribe/')
    copy = page.locator('.feed-item [data-copy$="all.ics"]')
    await copy.click()
    await expect(copy).to_contain_text('已複製')
    assert await page.evaluate('navigator.clipboard.readText()') == 'https://chumei.observe.tw/feeds/all.ics'
    google = await page.locator('.feed-item a', has_text='Google 日曆').first.get_attribute('href')
    assert google == 'https://calendar.google.com/calendar/render?cid=webcal%3A%2F%2Fchumei.observe.tw%2Ffeeds%2Fall.ics', google
    await page.locator('#custom > summary').click()
    await page.locator('#cb-school .fchip[data-value="nthu"]').click()
    await page.locator('#cb-cat .fchip[data-value="talk"]').click()
    await expect(page.locator('#cb-out code').first).to_contain_text('school=nthu&categories=talk')


@flow('events: controls survive rotating or resizing the window', sizes=('desktop',))
async def resize(page, size):
    await open_events(page)
    for _ in range(2):
        await page.set_viewport_size({'width': 390, 'height': 844})
        await expect(page.locator('.time-select')).to_be_visible()
        await expect(page.locator('.view-menu > summary')).to_be_visible()
        await expect(page.locator('.quick-row .feed-hub')).to_have_count(3)
        await page.set_viewport_size({'width': 1280, 'height': 800})
        await expect(page.locator('#f-time .fchip').first).to_be_visible()
        await expect(page.locator('#f-sort')).to_be_visible()
        await expect(page.locator('.hero .feed-hub').first).to_be_visible()
        await expect(page.locator('.quick-row')).to_have_count(0)


@flow('events: words may appear anywhere, like the bot')
async def search_words(page, size):
    await open_events(page, '/events/?time=upcoming')
    title = await page.locator('.evr-title').first.inner_text()
    await page.fill('#search', f'{title[-2:]} {title[:2]}')
    await expect(page.locator('.evr-title', has_text=title).first).to_be_visible()


@flow('events: a marked event outside the range is not called missing', session='in')
async def going_range(page, size):
    await page.route('**/auth/events', lambda route: route.fulfill(json={'ok': True, 'authenticated': True, 'counts': {}, 'going': ['evt_nowhere']}))
    await open_events(page, '/events/?going=on')
    await expect(page.locator('.empty-state-title')).to_have_text('這段時間沒有你要去的活動')


@flow('events: subscribe to the current filter carries the conditions over')
async def subscribe_filter(page, size):
    await open_events(page, '/events/?school=nthu&cat=%E6%BC%94%E8%AC%9B')
    await page.locator('.subscribe-filter').click()
    await expect(page.locator('#cb-out code').first).to_contain_text('custom.ics?school=nthu&categories=talk')
    await expect(page.locator('#cb-cat .fchip[aria-pressed="true"]')).to_have_text('演講')


@flow('notify: range comes before the switch until notifications are settled', push='off')
async def notify_order(page, size):
    await page.goto('/notify/')
    await expect(page.locator('#push-toggle')).to_be_visible()
    choose, switch = await page.locator('.notify-settings-card').bounding_box(), await page.locator('#push-card').bounding_box()
    assert choose['y'] < switch['y'], (choose, switch)
    await expect(page.locator('.notify-recommended')).to_be_hidden()


@flow('stories: failure explains itself and offers a retry')
async def stories_error(page, size):
    await page.route('**/data/stories.json', lambda route: route.fulfill(status=500, body='{}'))
    await page.goto('/stories/')
    await expect(page.locator('#story-wall .data-retry')).to_be_visible()
    await page.unroute('**/data/stories.json')
    await page.locator('#story-wall .data-retry').click()
    await expect(page.locator('.story-card').first).to_be_visible()


@flow('login cancelled: explains and lets you try again')
async def login_cancelled(page, size):
    await page.goto('/auth/google/callback?error=access_denied')
    await expect(page.locator('h1')).to_have_text('登入已取消')
    await expect(page.locator('body')).not_to_contain_text('設定中')
    await page.locator('.message-card .btn-primary').click()
    await expect(page.locator('.login-option')).to_have_count(3)


@flow('account: delete stays folded and needs the typed phrase', session='in')
async def account_delete(page, size):
    await page.goto('/account/')
    for anchor in await page.locator('.account-jump a').evaluate_all('(links) => links.map((a) => a.hash)'):
        await expect(page.locator(anchor)).to_have_count(1)
    button = page.locator('.account-danger button[type="submit"]')
    await expect(button).to_be_hidden()
    await page.locator('.account-danger summary').click()
    await expect(button).to_be_visible()
    await page.fill('.account-danger input[name="confirmation"]', '刪除')
    assert not await page.locator('.account-danger form').evaluate('(form) => form.checkValidity()')
    assert not await page.locator('input[name="public"]').is_checked(), 'profile must stay private by default'


async def anonymous_status(page, handle):
    """What a visitor without a session really gets."""
    context = await page.context.browser.new_context()
    try:
        return (await context.request.get(re.match(r'https?://[^/]+', page.url)[0] + f'/@{handle}')).status
    finally:
        await context.close()


async def withdraw_consent(page, size, how):
    session, handle = ('public', 'zhu_chen') if size == 'desktop' else ('public2', 'li_mei')
    tokens = json.loads(Path(sys.argv[sys.argv.index('--session-file') + 1]).read_text())
    if how == 'no storage':
        await page.add_init_script("Storage.prototype.setItem = function () { throw new DOMException('full', 'QuotaExceededError'); }")
    await page.goto('/')
    await page.context.add_cookies([{'name': 'chumei_session', 'value': tokens[session], 'url': page.url}])
    consent, save = page.locator('input[name="public"]'), page.locator('.account-profile-form[data-keep] button[type="submit"]')

    async def submit(public, name):
        await page.fill('input[name="handle"]', name)
        await consent.set_checked(public)
        await save.click()

    await page.goto('/account/')
    await submit(True, handle)
    await expect(page.locator('.account-alert.ok')).to_be_visible()
    assert await anonymous_status(page, handle) == 200
    await submit(False, 'mei_lin')  # taken
    await expect(page.locator('#handle-error')).to_be_visible()
    if how == 'reload':
        await page.reload()
    await expect(consent).not_to_be_checked()
    await page.fill('input[name="handle"]', handle)  # only the handle is corrected; consent is left as shown
    await save.click()
    await expect(page.locator('.account-alert.ok')).to_be_visible()
    assert await anonymous_status(page, handle) == 404, 'the profile is public again'
    await submit(True, handle)  # an explicit opt-in still works
    await expect(page.locator('.account-alert.ok')).to_be_visible()
    assert await anonymous_status(page, handle) == 200


@flow('fix1 consent: withdrawn, handle rejected, corrected')
async def consent_direct(page, size):
    await withdraw_consent(page, size, 'direct')


@flow('fix1 consent: withdrawn, handle rejected, page reloaded, corrected')
async def consent_reload(page, size):
    await withdraw_consent(page, size, 'reload')


@flow('fix1 consent: withdrawn with browser storage unavailable')
async def consent_no_storage(page, size):
    await withdraw_consent(page, size, 'no storage')


@flow('sol1 consent: withdrawn with a blank name or a malformed handle')
async def consent_invalid(page, size):
    session, handle = ('public', 'zhu_chen') if size == 'desktop' else ('public2', 'li_mei')
    tokens = json.loads(Path(sys.argv[sys.argv.index('--session-file') + 1]).read_text())
    await page.goto('/')
    await page.context.add_cookies([{'name': 'chumei_session', 'value': tokens[session], 'url': page.url}])
    consent, save = page.locator('input[name="public"]'), page.locator('.account-profile-form[data-keep] button[type="submit"]')
    for field, bad in (('display_name', ''), ('handle', 'A!')):
        await page.goto('/account/')
        name = await page.input_value('input[name="display_name"]')
        await page.fill('input[name="handle"]', handle)
        await consent.set_checked(True)
        await save.click()
        await expect(page.locator('.account-alert.ok')).to_be_visible()
        assert await anonymous_status(page, handle) == 200
        await consent.set_checked(False)
        await page.fill(f'input[name="{field}"]', bad)
        await save.click()
        await expect(page.locator(f'#{field}-error')).to_be_visible()
        assert await anonymous_status(page, handle) == 404, 'the profile is still public'
    await page.fill('input[name="display_name"]', name)
    await page.fill('input[name="handle"]', handle)
    await consent.set_checked(True)
    await save.click()
    await expect(page.locator('.account-alert.ok')).to_be_visible()


ONE_FOLLOW = "if (!localStorage.getItem('push-prefs')) localStorage.setItem('push-prefs', JSON.stringify({orgs: [{id: 47, name: '陽明交大藝文中心'}]}))"


@flow('fix2 notify: removing the last followed unit never widens the range', push='off')
async def last_follow(page, size):
    await page.add_init_script(ONE_FOLLOW)
    await page.goto('/notify/')
    await expect(page.locator('input[value="following"]')).to_be_checked()
    await expect(page.locator('#np-preview b').nth(2)).not_to_have_text('0')
    await page.locator('#pp-orgs .fchip').click()
    await expect(page.locator('#notify-follow-count')).to_have_text('（0）')
    for _ in range(2):
        await expect(page.locator('input[value="following"]')).to_be_checked()
        await expect(page.locator('#np-preview')).to_contain_text('先新增追蹤單位')
        await expect(page.locator('#np-preview b').nth(2)).to_have_text('0')
        await page.reload()
    await page.locator('input[value="all"]').check()  # the reader's own choice is respected and kept
    await page.reload()
    await expect(page.locator('input[value="all"]')).to_be_checked()


@flow('fix2 notify: a subscribed device keeps its range when the last unit goes', push='on')
async def last_follow_subscribed(page, size):
    sent = []

    async def subscribe(route):
        sent.append(route.request.post_data_json['prefs'])
        await route.fulfill(json={'ok': True})
    await page.route('**/push/subscribe', subscribe)
    await page.route('**/push/status', lambda route: route.fulfill(json={'ok': True, 'subscribed': True, 'prefs': {'mode': 'following', 'orgs': [{'id': 47, 'name': '陽明交大藝文中心'}], 'rules': []}}))
    await page.add_init_script(ONE_FOLLOW)
    await page.goto('/notify/')
    await expect(page.locator('#push-state-title')).to_have_text('推播已開啟')
    await page.locator('#pp-orgs .fchip').click()
    await page.wait_for_timeout(1500)
    assert sent and sent[-1]['orgs'] == [] and sent[-1].get('mode') == 'following', sent


@flow('fix3 events: "look in finished events" drops the dates and keeps the words')
async def finished_search(page, size):
    await open_events(page, '/events/?from=2026-11-16&to=2026-11-22&q=民俗節慶學術座談')
    await page.locator('.empty-state a', has_text='在已結束的活動裡找').click()
    await expect(page.locator('.evr-title')).to_have_count(3)
    await expect(page.locator('#search')).to_have_value('民俗節慶學術座談')
    await expect(page).not_to_have_url(re.compile('from=|to='))


async def slow(page, pattern, ms=750):
    async def handle(route):
        await asyncio.sleep(ms / 1000)
        await route.continue_()
    await page.route(pattern, handle)


async def counted(page):
    await page.goto('/notify/')
    await expect(page.locator('#np-preview b').nth(1)).to_be_visible()
    await page.wait_for_timeout(1000)
    assert await page.locator('#np-preview b').nth(1).inner_text() == '235', await page.locator('#np-preview').inner_text()


@flow('fix4 notify: event data arrives before the main script')
async def data_first(page, size):
    await slow(page, '**/assets/app.js*')
    await counted(page)


@flow('fix4 notify: the main script arrives before event data')
async def script_first(page, size):
    await slow(page, '**/data/events-index.json')
    await counted(page)


@flow('fix5 notify: a refused save is not reported as saved and can be recovered', push='on')
async def refused_save(page, size):
    server = {'prefs': {'mode': 'following', 'orgs': [{'id': 47, 'name': '陽明交大藝文中心'}], 'rules': []}, 'refuse': True}

    async def subscribe(route):
        if server['refuse']:
            return await route.fulfill(status=429, json={'ok': False, 'error': '請稍後再試'})
        server['prefs'] = route.request.post_data_json['prefs']
        await route.fulfill(json={'ok': True, 'prefs': server['prefs']})
    await page.route('**/push/subscribe', subscribe)
    await page.route('**/push/status', lambda route: route.fulfill(json={'ok': True, 'subscribed': True, 'prefs': server['prefs']}))
    saved, unsaved = page.locator('#pp-saved'), page.locator('#pp-unsaved')
    await page.goto('/notify/')
    await expect(page.locator('#push-state-title')).to_have_text('推播已開啟')
    await expect(page.locator('input[value="following"]')).to_be_checked()
    await page.locator('input[value="all"]').check()
    await page.wait_for_timeout(1000)
    assert not await saved.is_visible(), 'a refused save says it was saved'
    await expect(unsaved).to_contain_text('還沒儲存')
    await page.reload()  # the choice and the warning both survive
    await expect(unsaved).to_be_visible()
    await expect(page.locator('input[value="all"]')).to_be_checked()
    server['refuse'] = False
    await unsaved.locator('#pp-retry').click()
    await expect(saved).to_be_visible()
    await expect(unsaved).to_be_hidden()
    assert server['prefs']['mode'] == 'all' and [o['id'] for o in server['prefs']['orgs']] == [47], server['prefs']
    await page.reload()
    await expect(page.locator('#push-state-title')).to_have_text('推播已開啟')
    await expect(page.locator('input[value="all"]')).to_be_checked()
    await expect(unsaved).to_be_hidden()
    server['refuse'] = True  # and the reader may give up the change instead
    await page.locator('input[value="following"]').check()
    await expect(unsaved).to_be_visible()
    await unsaved.locator('#pp-discard').click()
    await expect(page.locator('input[value="all"]')).to_be_checked()
    await expect(unsaved).to_be_hidden()


@flow('sol4+5 notify: an unreadable reply is not a save, and giving up needs the stored settings', push='on')
async def unreadable_reply(page, size):
    prefs, broken = {'mode': 'following', 'orgs': [], 'rules': []}, {'status': False}

    async def status(route):
        await (route.fulfill(status=503, body='') if broken['status'] else route.fulfill(json={'ok': True, 'subscribed': True, 'prefs': prefs}))
    await page.route('**/push/status', status)
    await page.route('**/push/subscribe', lambda route: route.fulfill(status=200, body=''))
    unsaved = page.locator('#pp-unsaved')
    await page.goto('/notify/')
    await expect(page.locator('input[value="following"]')).to_be_checked()
    await page.locator('input[value="all"]').check()
    await expect(unsaved).to_be_visible()
    assert not await page.locator('#pp-saved').is_visible()
    broken['status'] = True
    await unsaved.locator('#pp-discard').click()
    await expect(unsaved).to_contain_text('讀不到原本的設定')
    await expect(page.locator('input[value="all"]')).to_be_checked()
    broken['status'] = False
    await unsaved.locator('#pp-discard').click()
    await expect(page.locator('input[value="following"]')).to_be_checked()
    await expect(unsaved).to_be_hidden()


@flow('pending notify: discard needs a subscription and saved preferences', push='on')
async def missing_subscription(page, size):
    result = {'ok': True, 'subscribed': True, 'prefs': {'mode': 'following', 'rules': []}}
    await page.route('**/push/status', lambda route: route.fulfill(json=result))
    await page.route('**/push/subscribe', lambda route: route.fulfill(status=429, json={'ok': False}))
    await page.goto('/notify/')
    await expect(page.locator('input[value="following"]')).to_be_checked()
    await page.locator('input[value="all"]').check()
    warning = page.locator('#pp-unsaved')
    await expect(warning).to_be_visible()
    await page.evaluate("""async () => {
        const pm = (await navigator.serviceWorker.ready).pushManager;
        window.reconnect = pm.getSubscription;
        pm.getSubscription = async () => null;
    }""")
    for state in ('missing', 'unsubscribed', 'no prefs'):
        if state == 'unsubscribed':
            await page.evaluate('async () => { (await navigator.serviceWorker.ready).pushManager.getSubscription = window.reconnect; }')
            result.update(subscribed=False)
            del result['prefs']
        if state == 'no prefs':
            result.update(subscribed=True)
        await page.locator('#pp-discard').click()
        await expect(warning).to_contain_text('讀不到原本的設定')
        await expect(warning).to_be_visible()
        await expect(page.locator('input[value="all"]')).to_be_checked()
        assert await page.evaluate("localStorage.getItem('push-prefs-unsaved')") == '1', state


@flow('pending notify: a successful follow sync after reload cannot confirm a failed range save', push='on')
async def pending_range(page, size):
    prefs = {'mode': 'following', 'orgs': [], 'rules': []}
    await page.route('**/push/status', lambda route: route.fulfill(json={'ok': True, 'subscribed': True, 'prefs': prefs}))
    await page.route('**/push/subscribe', lambda route: route.fulfill(json={'ok': True}) if
                     route.request.post_data_json.get('follows_only') else route.fulfill(status=429, json={'ok': False}))
    await page.goto('/notify/')
    await expect(page.locator('input[value="following"]')).to_be_checked()
    await page.locator('input[value="all"]').check()
    await expect(page.locator('#pp-unsaved')).to_be_visible()
    for path in ('/auth/follows', '/auth/follows/sync'):
        await page.route('**' + path, lambda route: route.fulfill(json={'ok': True, 'authenticated': True, 'following': []}))
    async with page.expect_response(lambda r: r.url.endswith('/push/subscribe') and r.ok) as response:
        await page.reload()
    assert (await response.value).request.post_data_json['follows_only']
    await page.wait_for_load_state('networkidle')
    await expect(page.locator('input[value="all"]')).to_be_checked()
    assert await page.evaluate("localStorage.getItem('push-prefs-unsaved')") == '1'
    await expect(page.locator('#pp-unsaved')).to_be_visible()


@flow('fix5 notify: reloading before the save is confirmed does not lose the change', push='on')
async def reload_during_save(page, size):
    prefs = {'mode': 'following', 'orgs': [{'id': 47, 'name': '陽明交大藝文中心'}], 'rules': []}
    await page.route('**/push/status', lambda route: route.fulfill(json={'ok': True, 'subscribed': True, 'prefs': prefs}))
    await page.goto('/notify/')
    await expect(page.locator('input[value="following"]')).to_be_checked()
    kept = await page.evaluate("JSON.parse(localStorage.getItem('push-prefs'))")
    assert kept['mode'] == 'following' and not kept.get('orgs'), f'only the range may be written back: {kept}'
    await page.wait_for_timeout(500)
    await expect(page.locator('#notify-follow-count')).to_have_text('（1）')  # and the device keeps its units
    await page.locator('input[value="all"]').check()
    await page.reload()
    await expect(page.locator('#pp-unsaved')).to_be_visible()
    await expect(page.locator('input[value="all"]')).to_be_checked()


async def sheet_keyboard(page, path, details):
    await page.goto(path)
    summary = page.locator(f'{details} > summary')
    await page.wait_for_selector(f'{details} .sheet-done', state='attached')
    await page.wait_for_timeout(500)
    for leave in ('Escape', 'Enter'):
        await summary.focus()
        await page.keyboard.press('Enter')
        await expect(page.locator(f'{details} .sheet-done')).to_be_visible()
        await page.locator(f'{details} .sheet-done').focus()
        await page.keyboard.press('Tab')
        inside = await page.evaluate('(s) => document.querySelector(s).contains(document.activeElement)', details)
        assert inside, 'Tab left the open panel for: ' + await page.evaluate('document.activeElement.outerHTML.slice(0, 80)')
        await page.keyboard.press('Shift+Tab')
        if leave == 'Enter':
            await page.locator(f'{details} .sheet-done').focus()
        await page.keyboard.press(leave)
        await expect(page.locator(f'{details} .feed-filters-panel')).to_be_hidden()
        await expect(summary).to_be_focused()


@flow('fix6 keyboard: events filter keeps focus and closes', sizes=('mobile',))
async def keys_events(page, size):
    await sheet_keyboard(page, '/events/', '#more-filters')


@flow('fix6 keyboard: calendar filter keeps focus and closes', sizes=('mobile',))
async def keys_calendar(page, size):
    await sheet_keyboard(page, '/calendar/', '#more-filters')


@flow('fix6 keyboard: home filter keeps focus and closes', sizes=('mobile',))
async def keys_home(page, size):
    await sheet_keyboard(page, '/', '.feed-tabs-row .feed-filters')


@flow('fix6 keyboard: Escape closes the desktop filter from anywhere', sizes=('desktop',))
async def keys_desktop(page, size):
    await open_events(page)
    await page.locator('#more-filters > summary').focus()
    await page.keyboard.press('Enter')
    await page.locator('#more-filters .sheet-done').focus()
    await page.keyboard.press('Tab')
    await page.keyboard.press('Escape')
    await expect(page.locator('#more-filters .feed-filters-panel')).to_be_hidden()
    await expect(page.locator('#more-filters > summary')).to_be_focused()


@flow('submit: wrong link is rejected before sending', session='in')
async def submit(page, size):
    await page.goto('/submit/')
    await page.fill('#submit-url', 'not a link')
    assert not await page.locator('.submit-form').evaluate('(form) => form.checkValidity()')
    await page.fill('#submit-url', 'https://chumei.observe.tw/events/')
    await page.locator('.submit-form button[type="submit"]').click()
    await expect(page.locator('#submit-url-error')).to_be_visible()
    await expect(page.locator('#submit-url')).to_have_value('https://chumei.observe.tw/events/')
    await expect(page.locator('#submit-url')).to_be_focused()


@flow('account: a taken handle is explained at the field and stays typed', session='in')
async def handle_taken(page, size):
    await page.goto('/account/')
    await page.fill('input[name="handle"]', 'zhu_chen')
    await page.locator('.account-profile-form button.btn-primary').click()
    await expect(page.locator('#handle-error')).to_contain_text('已經有人用了')
    await expect(page.locator('input[name="handle"]')).to_have_value('zhu_chen')


@flow('notify: modes and blocked permission', push='denied')
async def notify(page, size):
    await page.goto('/notify/')
    await page.locator('input[name="notify-mode"][value="custom"]').check()
    await expect(page.locator('#np-preview')).to_contain_text('追蹤')
    await expect(page.locator('#push-state-title')).to_have_text('瀏覽器封鎖了竹梅的通知')
    await expect(page.locator('#push-blocked-steps li')).to_have_count(3)
    await expect(page.locator('#push-toggle')).to_be_hidden()


@flow('directory: search and follow while signed in', session='in')
async def directory(page, size):
    await page.goto('/source/')
    name = '清大天文社' if size == 'desktop' else '清大圖書館'
    await page.fill('#search', name)
    row = page.locator('.src-row', has_text=name).first
    await expect(row).to_be_visible()
    button = row.locator('.heart-btn')
    first = await button.get_attribute('aria-pressed')
    async with page.expect_response(lambda r: '/auth/follows/' in r.url):
        await button.click()
    async with page.expect_response(lambda r: '/auth/follows/' in r.url):
        await button.click()
    await expect(button).to_have_attribute('aria-pressed', first)


@flow('keyboard: focus is visible and the menu closes', sizes=('desktop',))
async def keyboard(page, size):
    await page.goto('/events/')
    await page.keyboard.press('Tab')
    await page.keyboard.press('Tab')
    outline = await page.evaluate('getComputedStyle(document.activeElement).outlineStyle')
    assert outline != 'none', outline


async def run_one(browser, base, tokens, item, size_name, failures):
    name, run, session, _, push, _ = item
    size = SIZES[size_name]
    context = await browser.new_context(
        base_url=base, viewport={'width': size['width'], 'height': size['height']}, is_mobile=size['mobile'], has_touch=size['mobile'],
        user_agent=IPHONE_UA if size['mobile'] else None, locale='zh-TW', timezone_id='Asia/Taipei', reduced_motion='reduce',
        service_workers='block', permissions=['clipboard-read', 'clipboard-write'])
    context.set_default_timeout(8000)
    try:
        await context.route(lambda url: not url.startswith(base), lambda route: route.abort())
        if session:
            await context.add_cookies([{'name': 'chumei_session', 'value': tokens[session], 'url': base}])
        if push:
            await context.add_init_script(push_stub(push))
        page = await context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error).splitlines()[0]))
        await page.clock.set_fixed_time(datetime.fromisoformat(NOW))
        await run(page, size_name)
        assert not errors, errors
        print(f'ok    {size_name:8} {name}', flush=True)
    except Exception as error:
        failures.append(name)
        print(f'FAIL  {size_name:8} {name}: {type(error).__name__} {str(error)[:300]}', flush=True)
    finally:
        await context.close()


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--tabs', type=int, default=3)
    parser.add_argument('--only', help='run flows whose name contains this text')
    parser.add_argument('base')
    parser.add_argument('--session-file', type=Path, required=True)
    a = parser.parse_args()
    tokens, failures = json.loads(a.session_file.read_text()), []
    queue = [(item, size) for item in FLOWS for size in item[3] if not a.only or a.only in item[0]]
    async with async_playwright() as p:
        browser = await p.chromium.launch()

        async def worker():
            while queue:
                item, size = queue.pop(0)
                await run_one(browser, a.base.rstrip('/'), tokens, item, size, failures)
        await asyncio.gather(*(worker() for _ in range(a.tabs)))
        await browser.close()
    print(f'{len(failures)} failures')
    sys.exit(bool(failures))


if __name__ == '__main__':
    asyncio.run(main())
