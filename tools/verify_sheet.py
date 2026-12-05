# -*- coding: utf-8 -*-
"""生成白名单 19 页的验证对照图（每页用 3 条短要点填充）。"""
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PILOT = ROOT / 'free' / 'pilot'
PY = sys.executable
WHITELIST = ROOT / 'docs' / 'usable-layouts.json'
OUTLINE = ROOT / 'docs' / '_verify19.json'

BULLETS = ['古城门为线索梳理城市记忆', '口述史访谈 10 例', '影像与档案互证', '上半年田野下半年出版']


def main():
    pages = sorted(int(k) for k in json.loads(WHITELIST.read_text(encoding='utf-8'))['pages'])
    OUTLINE.write_text(json.dumps({'pages': [
        {'layout': p, 'title': '内容 %d' % p, 'bullets': BULLETS[:3]} for p in pages
    ]}, ensure_ascii=False, indent=1), encoding='utf-8')
    subprocess.run([PY, str(HERE / 'fill_outline.py'), str(OUTLINE)], check=False)

    shots = []
    for page in pages:
        pptx = PILOT / ('outline-p%03d.pptx' % page)
        if not pptx.exists():
            continue
        out_dir = PILOT / ('v19-p%03d' % page)
        subprocess.run([PY, str(HERE / 'render_preview.py'), str(pptx), str(out_dir), '1', '--force'],
                       check=False)
        png = out_dir / 'p01.png'
        if png.exists():
            shots.append((page, png))

    W, H, PAD, LBL = 400, 225, 6, 20
    cols = 4
    rows = (len(shots) + cols - 1) // cols
    font = ImageFont.truetype('C:/Windows/Fonts/msyh.ttc', 14)
    sheet = Image.new('RGB', (W * cols + PAD * (cols + 1), (H + LBL) * rows + PAD * (rows + 1) + 22),
                      (250, 250, 252))
    draw = ImageDraw.Draw(sheet)
    draw.text((PAD, 4), '白名单 %d 页验证（每页 3 条短要点）' % len(shots), fill=(20, 20, 20), font=font)
    for index, (page, png) in enumerate(shots):
        image = Image.open(png).convert('RGB').resize((W, H))
        x = PAD + (index % cols) * (W + PAD)
        y = 22 + PAD + (index // cols) * (H + LBL + PAD)
        sheet.paste(image, (x, y))
        draw.text((x + 2, y + H + 1), 'p%03d' % page, fill=(40, 40, 40), font=font)
    target = ROOT / 'docs' / 'verify-19.png'
    sheet.save(target)
    print('对照图：', target, sheet.size)


if __name__ == '__main__':
    main()
