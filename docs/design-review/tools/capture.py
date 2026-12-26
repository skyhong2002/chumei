#!/usr/bin/env python3
"""Photograph every state in states.py at both sizes: one browser, CM_TABS tabs (default 4).

  python3 capture.py http://127.0.0.1:8411 OUT_DIR --session-file BUILD/session.txt [--only ID,PREFIX*]

Waits for room on the host (hostload.py) before each state. Fonts come from
the host: every set compared in one round must be shot on the same host.
OUT_DIR-metrics-<sizes>.json records overflow, small targets, tiny text and page errors.
"""
import argparse
import asyncio
import json
import os
from datetime import datetime
from pathlib import Path

from playwright.async_api import async_playwright

from hostload import wait_for_load

from states import NOW, SIZES, STATES

DATA_PATTERN = '**/data/*.json'
STATUS_PATTERN = '**/api/status.json'
IPHONE_UA = ('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 '
             '(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1')


def emptied(body):
    data = json.loads(body)
    if isinstance(data, dict):
        return {k: ([] if isinstance(v, list) else v) for k, v in data.items()}
    return [] if isinstance(data, list) else data


async def route_data(page, mode):
    async def handle(route):
        if mode == 'loading':
            return  # never answers
        if mode == 'error':
            return await route.fulfill(status=500, content_type='application/json', body='{"error":"Server error."}')
        response = await route.fetch()
        return await route.fulfill(response=response, body=json.dumps(emptied(await response.text()), ensure_ascii=False))
    await page.route(DATA_PATTERN, handle)
    await page.route(STATUS_PATTERN, handle)


async def settle(page, max_height):
    height = min(await page.evaluate('document.documentElement.scrollHeight'), max_height * 2)
    for y in range(0, height, 900):
        await page.evaluate(f'window.scrollTo(0, {y})')
        await page.wait_for_timeout(60)
    await page.evaluate('window.scrollTo(0, 0)')
    try:
        await page.wait_for_load_state('networkidle', timeout=8000)
    except Exception:
        pass
    await page.evaluate('''() => Promise.all([...document.images].filter((img) => !img.complete).map((img) =>
        new Promise((done) => { img.onload = img.onerror = done; setTimeout(done, 4000); })))''')
    await page.wait_for_timeout(300)


async def shoot(page, file, size, state):
    if state.get('viewport_only'):
        await page.evaluate('window.scrollTo(0, 0)')
        await page.wait_for_timeout(200)
        return await page.screenshot(path=file, timeout=120000)
    full = await page.evaluate('document.documentElement.scrollHeight')
    height = max(size['height'], min(full, size['max_height']))
    await page.set_viewport_size({'width': size['width'], 'height': int(height)})
    await page.wait_for_timeout(500)
    await page.evaluate('window.scrollTo(0, 0)')
    await page.wait_for_timeout(200)
    return await page.screenshot(path=file, timeout=120000)


def push_stub(mode):
    """The browser push APIs headless Chromium lacks: subscribed, available or blocked."""
    return '''(() => {
      const mode = %r, sub = mode === 'on' ? {endpoint: 'https://push.example.com/x', toJSON() { return {endpoint: this.endpoint}; }, unsubscribe: async () => true} : null;
      const reg = {pushManager: {getSubscription: async () => sub, subscribe: async () => sub}, showNotification: async () => {}};
      Object.defineProperty(navigator, 'serviceWorker', {configurable: true, value: {register: async () => reg, getRegistration: async () => reg, ready: Promise.resolve(reg), addEventListener() {}}});
      window.PushManager = window.PushManager || function () {};
      window.Notification = function () {};
      window.Notification.permission = {on: 'granted', off: 'default', denied: 'denied'}[mode];
      window.Notification.requestPermission = async () => window.Notification.permission;
    })()''' % mode


async def capture_state(browser, base, out, tokens, size_name, state, metrics):
    size = SIZES[size_name]
    file = out / f"{state['id']}_{size_name}.png"
    if os.environ.get('RESUME') and file.exists():
        return
    context = await browser.new_context(
        viewport={'width': size['width'], 'height': size['height']}, device_scale_factor=size['scale'],
        is_mobile=size['mobile'], has_touch=size['mobile'], user_agent=IPHONE_UA if size['mobile'] else None,
        color_scheme='light', locale='zh-TW', timezone_id='Asia/Taipei', reduced_motion='reduce', service_workers='block')
    try:
        if state.get('session'):
            await context.add_cookies([{'name': 'chumei_session', 'value': tokens[state['session']], 'url': base}])
        if state.get('theme') == 'light':
            await context.add_init_script("try{localStorage.setItem('theme','light')}catch(e){}")
        if state.get('push'):
            await context.add_init_script(push_stub(state['push']))
            if state['push'] == 'on':
                await context.route('**/push/*', lambda route: route.fulfill(json={'ok': True, 'subscribed': True, 'linked': True, 'prefs': {'mode': 'following'}, 'publicKey': 'x', 'devices': 128}))
        page = await context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error).splitlines()[0]))
        await page.clock.set_fixed_time(datetime.fromisoformat(NOW))
        if state.get('data'):
            await route_data(page, state['data'])
        loading = state.get('data') == 'loading'
        try:
            await page.goto(base + state['path'], wait_until='domcontentloaded' if loading else 'networkidle', timeout=60000)
        except Exception as error:
            print(state['id'], 'goto', str(error).splitlines()[0])
        await page.wait_for_timeout(1500 if loading else 400)
        if not loading:
            for selector in state.get('click', []):
                try:
                    await page.locator(selector).first.click(timeout=5000)
                except Exception as error:
                    print(state['id'], size_name, 'click failed', selector, str(error).splitlines()[0])
                await page.wait_for_timeout(300)
            if state.get('type'):
                await page.keyboard.type(state['type'])
                await page.wait_for_timeout(700)
            if not state.get('viewport_only'):
                await settle(page, size['max_height'])
        metrics[f"{state['id']}_{size_name}"] = {**await page.evaluate(MEASURE), 'pageErrors': errors}
        await shoot(page, str(file), size, state)
    finally:
        await context.close()


# Facts the reviewers cannot see in a picture; written to metrics.json, used for our own checks.
MEASURE = '''() => {
  const seen = (el) => { const r = el.getBoundingClientRect(), s = getComputedStyle(el); return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.opacity !== '0'; };
  const small = [], tiny = {};
  for (const el of document.querySelectorAll('a[href],button,input:not([type=hidden]),select,summary')) {
    if (!seen(el) || (el.tagName === 'A' && getComputedStyle(el).display === 'inline')) continue;
    const box = el.closest('label') || el, r = box.getBoundingClientRect();
    if (r.height < 32 || r.width < 24) small.push(`${el.tagName.toLowerCase()}.${String(el.className).slice(0, 30)} ${Math.round(r.width)}x${Math.round(r.height)}`);
  }
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) { const el = walk.currentNode.parentElement; if (!walk.currentNode.data.trim() || !el || !seen(el) || ['SCRIPT', 'STYLE'].includes(el.tagName)) continue;
    const px = parseFloat(getComputedStyle(el).fontSize); if (px < 12) tiny[`${el.tagName.toLowerCase()}.${String(el.className).slice(0, 30)} ${px.toFixed(1)}`] = 1; }
  return {overflowX: document.documentElement.scrollWidth - innerWidth, small: [...new Set(small)].slice(0, 12), tiny: Object.keys(tiny).slice(0, 12), h1: document.querySelectorAll('h1').length};
}'''


async def capture_site(base, out, tokens, only, sizes):
    out.mkdir(parents=True, exist_ok=True)
    wanted = [st for st in STATES if not only or any(part == st['id'] or (part.endswith('*') and st['id'].startswith(part[:-1])) for part in only.split(','))]
    queue = [(size_name, state) for size_name in sizes for state in wanted]
    metrics = {}
    async with async_playwright() as p:
        browser = await p.chromium.launch()  # one browser; a few tabs share it

        async def worker():
            while queue:
                size_name, state = queue.pop(0)
                await asyncio.to_thread(wait_for_load, 15)
                await capture_state(browser, base, out, tokens, size_name, state, metrics)
        await asyncio.gather(*(worker() for _ in range(int(os.environ.get('CM_TABS', '4')))))
        await browser.close()
    log = out.with_name(out.name + f"-metrics-{'-'.join(sizes)}.json")
    known = json.loads(log.read_text()) if log.exists() else {}
    log.write_text(json.dumps({**known, **metrics}, ensure_ascii=False, indent=1, sort_keys=True))
    print(f'{len(metrics)} screenshots in {out}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('base')
    parser.add_argument('out', type=Path)
    parser.add_argument('--session-file', type=Path, required=True)
    parser.add_argument('--only', help='comma-separated state IDs; a trailing * matches a prefix')
    parser.add_argument('--size', choices=list(SIZES), help='one size only, to split a full set over two processes')
    a = parser.parse_args()
    asyncio.run(capture_site(a.base.rstrip('/'), a.out, json.loads(a.session_file.read_text()), a.only, [a.size] if a.size else list(SIZES)))


if __name__ == '__main__':
    main()
