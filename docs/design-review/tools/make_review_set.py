#!/usr/bin/env python3
"""Turn one captured set into the folder a single-version blind reviewer reads.

  $PY make_review_set.py SET_DIR OUT_DIR

full/    main pages, both sizes, untouched files
boards/  every other state, cropped to its first part and labelled
index.md which file shows what; brief.md is copied from brief-h16.md
Nothing in OUT_DIR says which version this is or how earlier ones scored.
"""
import shutil
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from states import STATES

MAIN = ('home', 'home-light', 'events', 'events-light', 'events-filtered', 'calendar', 'event-rich', 'event-sparse', 'org-rich', 'source',
        'subscribe', 'notify-off', 'status', 'account', 'account-signed-in', 'submit-signed-in', 'contribute-signed-in', 'profile-public')
FONT = next(p for p in ('/System/Library/Fonts/Hiragino Sans GB.ttc', '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc') if Path(p).exists())
BOARD = {'mobile': (5, 390, 1000), 'desktop': (3, 760, 900)}  # cells per board, cell width, cell height


def board(cells, path):
    font = ImageFont.truetype(FONT, 18)
    width = sum(image.width + 16 for _, image in cells) + 16
    height = max(image.height for _, image in cells) + 56
    sheet = Image.new('RGB', (width, height), (120, 124, 132))
    draw, x = ImageDraw.Draw(sheet), 16
    for name, image in cells:
        draw.text((x, 12), name, font=font, fill=(255, 255, 255))
        sheet.paste(image, (x, 44))
        x += image.width + 16
    sheet.save(path)


def main():
    source, out = Path(sys.argv[1]), Path(sys.argv[2])
    if out.exists():
        shutil.rmtree(out)
    (out / 'full').mkdir(parents=True)
    (out / 'boards').mkdir()
    rows = ['# 截圖索引', '', '| 檔案 | 狀態與路徑 |', '|---|---|']
    paths = {s['id']: s for s in STATES}
    for name in MAIN:
        for size in ('desktop', 'mobile'):
            shutil.copy2(source / f'{name}_{size}.png', out / 'full')
        rows.append(f"| full/{name}_*.png | `{paths[name]['path']}` |")
    rest = [s['id'] for s in STATES if s['id'] not in MAIN]
    for size, (per, width, limit) in BOARD.items():
        for start in range(0, len(rest), per):
            cells = []
            for name in rest[start:start + per]:
                with Image.open(source / f'{name}_{size}.png') as image:
                    image = image.convert('RGB')
                    image = image.crop((0, 0, image.width, min(image.height, int(limit * image.width / width))))
                    cells.append((name, image.resize((width, int(image.height * width / image.width)), Image.LANCZOS)))
            file = f'{size}-{start // per + 1:02d}.png'
            board(cells, out / 'boards' / file)
            rows.append(f"| boards/{file} | {'、'.join(name for name, _ in cells)} |")
    rows += ['', '| 狀態 | 路徑 | 條件 |', '|---|---|---|']
    for s in STATES:
        extra = '、'.join(f'{k}={v}' for k, v in s.items() if k in ('data', 'session', 'theme', 'push', 'type'))
        rows.append(f"| {s['id']} | `{s['path']}` | {extra} |")
    (out / 'index.md').write_text('\n'.join(rows) + '\n')
    shutil.copy2(Path(__file__).resolve().parents[1] / 'brief-h16.md', out / 'brief.md')
    print(out, len(list(out.rglob('*.png'))), 'images')


if __name__ == '__main__':
    main()
