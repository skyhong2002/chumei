#!/usr/bin/env python3
"""Turn the public-snapshot fixture into one with no real posts, people or posters.

  $PY deidentify_fixture.py SOURCE_FIXTURE BUILT_SITE OUT_FIXTURE

SOURCE_FIXTURE  output of prepare_fixture.py
BUILT_SITE      any site built from it (its data/events.json carries reg/fee/org)
OUT_FIXTURE     the fixture build_preview.py should use (CM_FIXTURE)

Kept, because the layouts depend on it: ids, dates, campus, venue, school,
category, registration/fee signals, line structure and text length, image
sizes, and the public directory of units. Replaced: every title, summary,
description, post text, speaker, link path and image. Seeded by id, so two runs
give the same bytes. Baseline and candidate must be built from the same output.
"""
import hashlib
import json
import random
import re
import shutil
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

TOPICS = ('永續校園', '城市散步', '資料視覺化', '桌上遊戲', '夜間觀星', '古典吉他', '紀錄片', '手沖咖啡', '量子計算', '社區共學',
          '自行車維修', '合唱排練', '植物觀察', '獨立出版', '街舞基礎', '機器人控制', '心理健康', '半導體製程', '日文會話', '攝影構圖',
          '創業提案', '生物資訊', '即興劇場', '海洋保育', '木工入門', '數位典藏', '羽球雙打', '交換學生', '開源軟體', '聲音地景',
          '新創財務', '野外急救', '版畫印刷', '賽局理論', '都市農園', '文學翻譯', '太陽能車', '爵士鋼琴', '公共衛生', '遊戲設計',
          '登山嚮導', '衛星遙測', '書法臨帖', '長照科技', '影像剪輯', '無障礙設計', '能源轉型', '民俗節慶', '醫學影像', '校園導覽')
ANGLES = ('從零開始', '實作與討論', '跨領域對談', '新手也能上手', '期中成果', '學期特別場', '進階練習', '現場示範', '秋季場', '經驗分享',
          '一次看懂', '小組共作', '開放體驗', '年度回顧', '現況與展望')
FORMS = {'演講': ('專題演講', '系列講座', '學術座談', '午間講堂'), '工作坊': ('工作坊', '實作營', '手作課'), '展覽': ('特展', '成果展', '聯展'),
         '表演': ('音樂會', '期末公演', '戶外演出'), '社課': ('社課', '例行練習', '新手社課'), '徵才': ('徵才說明會', '企業參訪', '實習分享會'),
         '比賽': ('競賽', '校內賽', '友誼賽'), '市集': ('校園市集', '二手市集'), '體育': ('體驗賽', '團體課', '校園路跑')}
DEFAULT_FORMS = ('交流會', '說明會', '小聚', '主題活動')
SENTENCES = ('這次活動以小組方式進行，每組會有一位工作人員協助，第一次參加也不用擔心。', '現場提供簡單茶點，建議提早十分鐘到場完成報到。',
             '內容分成兩個段落，前半段介紹背景，後半段留給大家動手試試看。', '名額有限，額滿後會開放候補，並以電子郵件通知結果。',
             '活動全程以中文進行，簡報會在結束後提供給參加者。', '請自備水杯與筆記工具，教室內可以使用無線網路。',
             '如果臨時無法出席，請在活動前一天取消，把名額留給候補的同學。', '我們會從日常的例子談起，再看看它和校園生活的關係。',
             '結束後保留半小時自由交流，歡迎留下來聊聊。', '遇雨改到室內場地，異動會公布在主辦單位的公告。',
             '場地設有無障礙通道，需要協助請在報名時註明。', '參加者可以帶走自己的作品，材料由主辦單位準備。',
             '歡迎兩校學生與教職員參加，校外朋友也可以報名。', '本場次會拍攝空景紀錄，不拍攝個人特寫。')
SHORT = ('歡迎一起來！', '現場見。', '名額有限，請先報名。', '新手友善。', '一起動手做。', '開放自由入場。', '詳見活動資訊。', '記得準時報到。')
TAGS = ('#校園活動', '#示意資料', '#一起參加', '#本週活動', '#新手友善')
PALETTES = (((24, 44, 120), (238, 242, 255)), ((118, 38, 140), (252, 240, 255)), ((14, 98, 92), (232, 250, 244)), ((176, 72, 22), (255, 244, 230)),
            ((36, 36, 44), (250, 214, 92)), ((244, 238, 224), (52, 48, 40)), ((196, 36, 66), (255, 240, 240)), ((206, 226, 250), (24, 48, 96)))
FONT = next(p for p in ('/System/Library/Fonts/Hiragino Sans GB.ttc', '/System/Library/Fonts/STHeiti Medium.ttc',
                        '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc') if Path(p).exists())
EMOJI = re.compile('[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50]')


def rng(key):
    return random.Random(int(hashlib.sha256(key.encode()).hexdigest()[:12], 16))


def title_for(event, used):
    r = rng('title' + event['id'])
    forms = next((v for k, v in FORMS.items() if k in (event.get('category') or '')), DEFAULT_FORMS)
    want = len(event['title'])
    while True:
        topic, angle, form = r.choice(TOPICS), r.choice(ANGLES), r.choice(forms)
        title = f'{topic}{form}'
        if want > 12:
            title = f'{topic}{form}：{angle}'
        if want > 24:
            title = f'2026 {topic}與{r.choice(TOPICS)}{form}：{angle}'
        if want > 40:
            title += f'——{r.choice(ANGLES)}，{r.choice(SHORT)[:-1]}'
        day = event['start_at'][:10]
        if (day, topic) not in used and len(used) < 10 ** 6:
            used.add((day, topic))
            return title
        if sum(1 for d, _ in used if d == day) >= len(TOPICS):
            used.add((day, title))
            return title


def line_like(line, r):
    """One replacement line: same role (heading, link, tag, body) and similar length."""
    text = line.strip()
    if not text:
        return ''
    emoji = ''.join(EMOJI.findall(text)[:1])
    if text.startswith('#'):
        return ' '.join(r.sample(TAGS, min(len(TAGS), max(1, text.count('#')))))
    if 'http' in text:
        link = f'報名與詳情：https://example.com/event/{r.randrange(100, 999)}'
        rest = re.sub(r'https?://\S+', '', text)
        return emoji + (line_like(rest, r) + link if len(rest) > 30 else link)
    if len(text) <= 14:
        return emoji + r.choice(SHORT)
    out = ''
    pool = r.sample(SENTENCES, len(SENTENCES))
    while pool and (not out or len(out) + 12 < len(text)):
        out += pool.pop()
    return emoji + out


def rewrite(text, key):
    r = rng('text' + key)
    return '\n'.join(line_like(line, r) for line in (text or '').split('\n'))


def poster(path, size, title, sub, key):
    r = rng('image' + key)
    back, ink = r.choice(PALETTES)
    w, h = size
    image = Image.new('RGB', (w, h), back)
    d = ImageDraw.Draw(image)
    tone = tuple((a * 3 + b) // 4 for a, b in zip(back, ink))
    unit = min(w, h)
    kind = r.randrange(4)
    if kind == 0:
        d.ellipse([w - unit * .75, -unit * .25, w + unit * .25, unit * .75], fill=tone)
    elif kind == 1:
        for i in range(0, w + h, max(24, unit // 9)):
            d.line([(i, h), (i + unit // 2, h - unit // 2)], fill=tone, width=max(4, unit // 40))
    elif kind == 2:
        d.rectangle([0, h * .62, w, h], fill=tone)
    else:
        step = max(30, unit // 8)
        for x in range(step // 2, w, step):
            for y in range(int(h * .55), h, step):
                d.ellipse([x - 5, y - 5, x + 5, y + 5], fill=tone)
    font = ImageFont.truetype(FONT, max(14, int(min(unit, w) * .095)))
    small = ImageFont.truetype(FONT, max(10, unit // 24))
    # Cards crop posters to a centred square, so the title starts inside that square.
    x, y, limit, line = w * .08, max(h * .08, (h - w) / 2 + unit * .2), w * .84, ''
    for ch in title[:34] + '\0':
        if ch == '\0' or d.textlength(line + ch, font=font) > limit:
            d.text((x, y), line, font=font, fill=ink)
            y += int(font.size * 1.35)
            line = ''
        line += ch.replace('\0', '')
    d.text((x, h - unit // 9), sub, font=small, fill=ink)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, quality=82)


def main():
    source, built, out = map(Path, sys.argv[1:4])
    if out.exists():
        shutil.rmtree(out)
    facts = {e['id']: e for e in json.loads((built / 'data/events.json').read_text())['events']}
    events = json.loads((source / 'state/nycu_life_activities.json').read_text())
    used, titles, by_post = set(), {}, {}
    for e in events:
        fact = facts.get(e['id'], e)
        e['title'] = titles[e['id']] = title_for(e, used)
        r = rng('meta' + e['id'])
        signals = {'required': '需事先報名。', 'free': '自由入場，不需報名。'}.get(fact.get('reg'), '')
        signals += {'free': '免費參加。', 'paid': '需付費。'}.get(fact.get('fee'), '')
        e['summary'] = r.choice(SENTENCES)
        e['description'] = (rewrite(e.get('description'), e['id']) + ('\n' + signals if signals else '')).strip()
        e['organizer'] = fact.get('org_name') or {'nthu': '清大校內單位', 'nycu': '陽明交大校內單位', 'both': '兩校聯合主辦'}.get(e.get('school'), '校外主辦單位')
        e.pop('speakers', None)
        if e.get('target'):
            e['target'] = '全校師生'
        if e.get('price'):
            number = re.search(r'\d{2,5}', str(e['price']))
            e['price'] = '免費' if fact.get('fee') == 'free' else f'NT$ {number.group()}' if number else '需付費'
        if e.get('registration_url'):
            e['registration_url'] = f"https://example.com/register/{e['id'][-6:]}"
        src = e.get('source') or {}
        if src.get('url'):
            src['url'] = re.sub(r'^(https?://[^/]+).*$', r'\1/', src['url'])
        by_post[(src.get('source_id'), src.get('post_id'))] = e['title']
    (out / 'state').mkdir(parents=True)
    (out / 'state/nycu_life_activities.json').write_text(json.dumps(events, ensure_ascii=False))

    posts = [json.loads(line) for line in (source / 'data/feeds/inbox/snapshot.jsonl').read_text().split('\n') if line]
    (out / 'data/feeds/inbox').mkdir(parents=True)
    heads = {}
    with (out / 'data/feeds/inbox/snapshot.jsonl').open('w') as handle:
        for p in posts:
            key = f"{p['source_id']}__{p['post_id']}"
            r = rng('post' + key)
            lead = by_post.get((p['source_id'], p['post_id'])) or f'{r.choice(TOPICS)}{r.choice(DEFAULT_FORMS)}：{r.choice(ANGLES)}'
            heads[key] = lead
            p['text'] = lead + '\n' + '\n'.join(rewrite(p.get('text'), key).split('\n')[1:])
            p['url'] = re.sub(r'^(https?://[^/]+).*$', r'\1/', p.get('url') or '')
            handle.write(json.dumps(p, ensure_ascii=False) + '\n')

    count = 0
    for image in sorted((source / 'site').rglob('*')):
        if not image.is_file():
            continue
        target = out / 'site' / image.relative_to(source / 'site')
        if image.parent.name in ('stories', 'fallback'):  # already drawn by us
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(image, target)
            continue
        with Image.open(image) as original:
            size = original.size
        scale = min(1, 1080 / max(size))
        stem = image.stem
        poster(target, (max(1, int(size[0] * scale)), max(1, int(size[1] * scale))),
               titles.get(stem) or heads.get(stem) or '示意圖片', '示意海報・非真實活動', stem)
        count += 1
    shutil.copy2(source / 'stories.json', out / 'stories.json')
    print(f'{len(events)} events, {len(posts)} posts, {count} images redrawn')


if __name__ == '__main__':
    main()
