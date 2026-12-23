"""Chat-frame preview of the build's own Telegram, LINE and Web Push messages.

Mounted by preview_server.py at /bots/?platform=telegram|line|channel|push&case=...
The words, links, buttons and quick replies come from the build under review
(bot_core.answer, bot_telegram.render, bot_line.render, publish_telegram,
publish_push). Only the frame around them is drawn here, the same for every
build. Nothing is sent and no token is read.
"""
import html
import json
import re

CASES = {'results': '這週末 清大', 'keyword': '下週 演講', 'help': '說明', 'org': None, 'empty': '下週 潛水 zzqxv'}
CSS = '''
*{box-sizing:border-box}body{margin:0;font:16px/1.5 system-ui,-apple-system,"PingFang TC",sans-serif;background:var(--bg);color:var(--ink)}
body.telegram,body.channel{--bg:#0e1621;--in:#182533;--out:#2b5278;--ink:#f5f5f5;--link:#6ab3f3;--dim:#8fa3b5;--key:#22384d}
body.line{--bg:#8cabd9;--in:#fff;--out:#8de055;--ink:#111;--link:#06c;--dim:#33415c;--key:#fff}
body.push header{color:#fff}body.push{--bg:#20263a;--in:#f4f5f9;--out:#fff;--ink:#14161f;--link:#14161f;--dim:#c9d0e4;--key:#fff}
header{padding:12px 16px;font-weight:600;background:rgba(0,0,0,.18)}header small{display:block;font-weight:400;font-size:13px;color:var(--dim)}
body.line header{color:#111}main{max-width:640px;margin:0 auto;padding:16px;display:flex;flex-direction:column;gap:10px}
.msg{max-width:88%;padding:9px 12px;border-radius:14px;background:var(--in);align-self:flex-start;overflow-wrap:anywhere;white-space:pre-wrap}
.msg.out{background:var(--out);align-self:flex-end}.msg a{color:var(--link)}.msg img{display:block;width:calc(100% + 24px);margin:-9px -12px 9px;border-radius:14px 14px 0 0}
blockquote{margin:0;padding:4px 10px;border-left:3px solid var(--link);background:rgba(106,179,243,.12);border-radius:4px;max-height:5.2em;overflow:hidden}
.keys{display:grid;gap:6px;width:88%}.keys div{display:flex;gap:6px}.keys span{flex:1;text-align:center;padding:9px 8px;border-radius:9px;background:var(--key);font-size:14px}
.quick{display:flex;gap:8px;overflow-x:auto}.quick span{flex:0 0 auto;padding:7px 14px;border-radius:99px;background:rgba(0,0,0,.45);color:#fff;font-size:14px}
.menu{width:100%;border-radius:8px}.note{display:flex;gap:12px;align-items:flex-start;padding:14px;border-radius:18px;background:var(--in)}
.note>img{width:42px;height:42px;border-radius:10px}.note strong{display:block}.note .big{width:100%;height:auto;border-radius:10px;margin-top:8px}.note p{margin:2px 0 0;white-space:pre-line}
'''


def _events(site):
    return json.loads((site / 'data/events.json').read_text())['events']


def _local(url):
    return re.sub(r'^https://chumei\.observe\.tw', '', url or '')


def _frame(kind, title, sub, body):
    return (f'<!doctype html><html lang="zh-Hant-TW"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{title}</title><style>{CSS}</style><body class="{kind}"><header>{title}<small>{sub}</small></header><main>{body}</main></body></html>')


def _keys(markup):
    rows = (markup or {}).get('inline_keyboard') or (markup or {}).get('keyboard') or []
    return '<div class="keys">' + ''.join('<div>' + ''.join(f'<span>{html.escape(b["text"])}</span>' for b in row) + '</div>' for row in rows) + '</div>' if rows else ''


def _query(site, case):
    if case == 'org':
        import bot_core
        names = [o['name'] for o in bot_core.load_sources() if o.get('events') and len(o['name']) < 12]
        for name in names:
            if bot_core.answer(name)['kind'] == 'org':
                return name
    return CASES[case]


SIZE = {'xs': 13, 'sm': 14, 'md': 16, 'lg': 19}


def _flex(node):
    """Enough of LINE's Flex layout to judge wording and structure; not a pixel copy of the app."""
    kind = node.get('type')
    if kind == 'text':
        grow = 'flex:0 0 auto' if node.get('flex') == 0 else ''
        return (f'<div style="font-size:{SIZE[node.get("size", "md")]}px;font-weight:{700 if node.get("weight") == "bold" else 400};'
                f'color:{node.get("color", "#111")};margin-top:{14 if node.get("margin") == "lg" else 0}px;line-height:1.45;{grow}">{html.escape(node["text"])}</div>')
    if kind == 'separator':
        return '<div style="border-top:1px solid #dfe3ea;margin-top:14px"></div>'
    if kind == 'button':
        return f'<div style="background:{node.get("color")};color:#fff;border-radius:8px;text-align:center;padding:11px;font-weight:600">{html.escape(node["action"]["label"])}</div>'
    if kind == 'box':
        row = node['layout'] == 'horizontal'
        return (f'<div style="display:flex;flex-direction:{"row" if row else "column"};gap:{12 if row else 0}px;min-width:0;flex:{node.get("flex", 0) and "1 1 0" or "none"};'
                f'margin-top:{10 if node.get("margin") == "md" else 0}px">' + ''.join(map(_flex, node['contents'])) + '</div>')
    bubble = node['contents']
    return f'<div class="msg" style="width:88%;padding:16px;white-space:normal">{_flex(bubble["body"])}<div style="margin-top:14px">{_flex(bubble["footer"])}</div></div>'


def page(site, platform, case):
    import bot_core
    if platform == 'telegram':
        import bot_telegram
        query = _query(site, case)
        reply = bot_core.answer(query)
        keys = getattr(bot_telegram, 'keyboard', lambda reply: None)(reply)
        return _frame('telegram', '竹梅查詢 Bot', 'Telegram 私訊（示意外框）',
                      f'<div class="msg out">{query}</div><div class="msg">{bot_telegram.render(reply)}</div>{_keys(keys)}')
    if platform == 'line':
        import bot_line
        query = _query(site, case)
        reply = bot_core.answer(query)
        rich = getattr(bot_line, 'flex', lambda reply: None)(reply) if case != 'help' else None
        text = html.escape(bot_line.WELCOME if case == 'help' else bot_line.render(reply))
        text = re.sub(r'(https://[^\s）]+)', r'<a>\1</a>', text)
        quick = ''.join(f'<span>{html.escape(i["action"]["label"])}</span>' for i in bot_line.QUICK_REPLY['items'])
        return _frame('line', '竹梅活動觀測站', 'LINE 官方帳號（示意外框）',
                      f'<div class="msg out">{query}</div>{_flex(rich) if rich else f'<div class="msg">{text}</div>'}<div class="quick">{quick}</div>')
    events = _events(site)
    upcoming = [e for e in events if e['start_at'] >= '2026-11-13']
    if platform == 'channel':
        import publish_telegram
        with_image = [e for e in upcoming if e.get('poster_image')]
        picks = [with_image[3], next(e for e in upcoming if (e.get('extraction') or {}).get('needs_review'))]
        body = ''
        for event in picks:
            event = {**event, 'original_text': event.get('description') or '', 'source_name': event.get('org_name') or event.get('organizer')}
            photo = f'<img src="{_local(publish_telegram.event_photo_url(event))}" alt="">'
            keys = getattr(publish_telegram, 'keyboard', lambda group: None)([event])
            body += f'<div class="msg">{photo}{publish_telegram.format_event_messages(event, first_limit=1024)[0]}</div>{_keys(keys)}'
        return _frame('channel', '竹梅活動頻道', 'Telegram 頻道（示意外框）', body)
    import publish_push
    payloads = [publish_push.event_payload(upcoming[3]), publish_push.digest_payload(upcoming[:5]), publish_push.reminder_payload(upcoming[0], '明天')]
    body = ''.join(
        f'<div class="note"><img src="{_local(p.get("icon")) or "/assets/brand/logo-square-256.png"}" alt=""><div><strong>{html.escape(p["title"])}</strong>'
        f'<p>{html.escape(p.get("body") or "")}</p>' + (f'<img class="big" src="{_local(p["image"])}" alt="">' if p.get('image') else '') + '</div></div>'
        for p in payloads)
    return _frame('push', '通知中心', 'Web Push（示意外框）', body)
