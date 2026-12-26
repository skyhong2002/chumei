#!/usr/bin/env python3
"""One Before/After image per state for the pull request.

  $PY make_compare.py BEFORE_SET AFTER_SET OUT_DIR

Each image: desktop before, desktop after, phone before, phone after. Every
pair keeps the same width and scale. Pages differ in length between versions,
so each panel shows the same top part (first LIMIT px) and a shorter page is
padded, never stretched.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from states import STATES

FONT = next(p for p in ('/System/Library/Fonts/Hiragino Sans GB.ttc', '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc') if Path(p).exists())
PANELS = {'desktop': (720, 1440, 1700), 'mobile': (320, 780, 2070)}  # shown width, source width, source px kept
PAD, HEAD = 12, 34


def main():
    before, after, out = map(Path, sys.argv[1:4])
    out.mkdir(parents=True, exist_ok=True)
    font = ImageFont.truetype(FONT, 16)
    total = 0
    for state in STATES:
        cells = []
        for size, (width, source, limit) in PANELS.items():
            for label, folder in (('BEFORE', before), ('AFTER', after)):
                with Image.open(folder / f"{state['id']}_{size}.png") as image:
                    assert image.width == source, (state['id'], size, image.size)
                    image = image.convert('RGB').crop((0, 0, source, min(image.height, limit)))
                cells.append((f"{label}  {size} {390 if size == 'mobile' else 1440}px", image.resize((width, round(image.height * width / source)), Image.LANCZOS)))
        height = max(image.height for _, image in cells) + HEAD + PAD
        sheet = Image.new('RGB', (sum(image.width + PAD for _, image in cells) + PAD, height), (98, 104, 116))
        draw, x = ImageDraw.Draw(sheet), PAD
        for label, image in cells:
            draw.text((x, 9), label, font=font, fill=(255, 255, 255))
            sheet.paste(image, (x, HEAD))
            x += image.width + PAD
        file = out / f"{state['id']}.webp"
        sheet.save(file, quality=62, method=6)
        total += file.stat().st_size
    print(len(STATES), 'images', round(total / 1e6, 1), 'MB')


if __name__ == '__main__':
    main()
