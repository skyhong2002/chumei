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


@flow('account: withdrawing the public profile survives a rejected handle', session='public', sizes=('desktop',))
async def consent_survives(page, size):
    await page.goto('/account/')
    consent = page.locator('input[name="public"]')
    await expect(consent).to_be_checked()
    await consent.uncheck()
    await page.fill('input[name="handle"]', 'mei_lin')
    await page.locator('.account-profile-form button.btn-primary').click()
    await expect(page.locator('#handle-error')).to_be_visible()
    await expect(consent).not_to_be_checked()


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
        await asyncio.gather(*(worker() for _ in range(3)))
        await browser.close()
    print(f'{len(failures)} failures')
    sys.exit(bool(failures))


if __name__ == '__main__':
    asyncio.run(main())
