#!/usr/bin/env python3
"""Before/After pictures for the review follow-up (PR #84): same steps, same data, two builds.

  $PY capture_fixes.py BASE_URL OUT_DIR --session-file BUILD/session.txt

These states need several steps, so they are not in states.py. One browser,
one page at a time. Push, storage and script timing are stubbed; nothing is
sent anywhere.
"""
import argparse
import asyncio
import json
from datetime import datetime
from pathlib import Path

from playwright.async_api import async_playwright

from capture import IPHONE_UA, push_stub
from states import NOW, SIZES

ORG = {'id': 47, 'name': '陽明交大藝文中心'}


async def consent(page, tokens, size, base):
    session, handle = ('public', 'zhu_chen') if size == 'desktop' else ('public2', 'li_mei')
    await page.context.add_cookies([{'name': 'chumei_session', 'value': tokens[session], 'url': base}])
    box, save = page.locator('input[name="public"]'), page.locator('.account-profile-form[data-keep] button[type="submit"]')
    for public, name in ((True, handle), (False, 'mei_lin')):
        await page.goto('/account/')
        await page.fill('input[name="handle"]', name)
        await box.set_checked(public)
        await save.click()
        await page.wait_for_load_state('networkidle')
    await page.reload()


async def last_follow(page, tokens, size, base):
    await page.add_init_script(push_stub('off'))
    await page.add_init_script(f"if (!localStorage.getItem('push-prefs')) localStorage.setItem('push-prefs', JSON.stringify({{orgs: [{json.dumps(ORG)}]}}))")
    await page.goto('/notify/')
    await page.locator('#pp-orgs .fchip').click()
    await page.wait_for_timeout(500)


async def refused_save(page, tokens, size, base):
    await page.add_init_script(push_stub('on'))
    await page.route('**/push/subscribe', lambda route: route.fulfill(status=429, json={'ok': False, 'error': '請稍後再試'}))
    await page.route('**/push/status', lambda route: route.fulfill(json={'ok': True, 'subscribed': True, 'linked': False, 'prefs': {'mode': 'following', 'orgs': [ORG], 'rules': []}}))
    await page.goto('/notify/')
    await page.wait_for_timeout(500)
    await page.locator('input[value="all"]').check()
    await page.wait_for_timeout(1000)


async def data_first(page, tokens, size, base):
    async def slow(route):
        await asyncio.sleep(.75)
        await route.continue_()
    await page.add_init_script(push_stub('off'))
    await page.route('**/assets/app.js*', slow)
    await page.goto('/notify/')


async def finished_search(page, tokens, size, base):
    await page.goto('/events/?from=2026-11-16&to=2026-11-22&q=民俗節慶學術座談')
    await page.locator('.empty-state a', has_text='在已結束的活動裡找').click()


async def sheet_focus(page, tokens, size, base):
    await page.goto('/events/')
    await page.wait_for_selector('#more-filters .sheet-done', state='attached')
    await page.locator('#more-filters > summary').focus()
    await page.keyboard.press('Enter')
    await page.locator('#more-filters .sheet-done').focus()
    await page.keyboard.press('Tab')
    await page.keyboard.press('Escape')


STEPS = {'fix1-consent-reload': consent, 'fix2-last-follow': last_follow, 'fix3-finished-search': finished_search,
         'fix4-data-first': data_first, 'fix5-refused-save': refused_save, 'fix6-tab-escape': sheet_focus}


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('base')
    parser.add_argument('out', type=Path)
    parser.add_argument('--session-file', type=Path, required=True)
    a = parser.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    tokens = json.loads(a.session_file.read_text())
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        for name, step in STEPS.items():
            for size_name, size in SIZES.items():
                context = await browser.new_context(
                    base_url=a.base, viewport={'width': size['width'], 'height': size['height']}, device_scale_factor=size['scale'], is_mobile=size['mobile'],
                    has_touch=size['mobile'], user_agent=IPHONE_UA if size['mobile'] else None, color_scheme='light', locale='zh-TW',
                    timezone_id='Asia/Taipei', reduced_motion='reduce', service_workers='block')
                context.set_default_timeout(8000)
                page = await context.new_page()
                await page.clock.set_fixed_time(datetime.fromisoformat(NOW))
                await step(page, tokens, size_name, a.base)
                await page.wait_for_timeout(900)
                # the evidence for these two is the count, which sits below the options
                await page.evaluate("(count) => count ? document.getElementById('np-preview').scrollIntoView({block: 'center'}) : window.scrollTo(0, 0)", name in ('fix2-last-follow', 'fix4-data-first'))
                await page.wait_for_timeout(200)
                await page.screenshot(path=a.out / f'{name}_{size_name}.png')
                await context.close()
        await browser.close()
    print(len(STEPS) * len(SIZES), 'screenshots in', a.out)


if __name__ == '__main__':
    asyncio.run(main())
