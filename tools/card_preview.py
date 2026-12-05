# -*- coding: utf-8 -*-
"""用预览图识别“白色卡片区”：阈值取亮区 → 连通域 → 面积筛选 → 标注。

用法： python card_preview.py 20 27
"""
import os
import sys
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

LIB = Path(os.environ.get('PPT_EFFECTS_LIB') or r'D:/DSH效果库/ppt-effects')
OUT = Path(os.environ.get('DSH_WORKSPACE') or str(Path.home() / 'Documents/deepseek-harness/default-workspace')) / 'ppt-effects-workbench' / 'docs'
SCALE = 4
MIN_W, MIN_H = 220, 160


def components(mask):
    h, w = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    boxes = []
    for y in range(h):
        for x in range(w):
            if not mask[y, x] or seen[y, x]:
                continue
            queue = deque([(y, x)])
            seen[y, x] = True
            x0 = x1 = x
            y0 = y1 = y
            count = 0
            while queue:
                cy, cx = queue.popleft()
                count += 1
                x0, x1 = min(x0, cx), max(x1, cx)
                y0, y1 = min(y0, cy), max(y1, cy)
                for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    ny, nx = cy + dy, cx + dx
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        queue.append((ny, nx))
            boxes.append((x0, y0, x1, y1, count))
    return boxes


def detect_cards(page, min_w=260, min_h=180):
    """从预览图识别白色卡片矩形（px）。"""
    preview = LIB / 'layout-tools' / 'preview' / ('p%03d.png' % page)
    if not preview.exists():
        return []
    image = Image.open(preview).convert('RGB')
    small = image.resize((image.width // SCALE, image.height // SCALE), Image.BILINEAR)
    arr = np.asarray(small).astype(int)
    bright = arr.min(axis=2) > 235
    boxes = [b for b in components(bright)
             if (b[2] - b[0]) * SCALE >= min_w and (b[3] - b[1]) * SCALE >= min_h]
    out = []
    for (x0, y0, x1, y1, _count) in boxes:
        w = (x1 - x0 + 1) * SCALE
        h = (y1 - y0 + 1) * SCALE
        if w * h > 0.85 * 1280 * 720:
            continue          # 整页白底，不算卡
        out.append([x0 * SCALE, y0 * SCALE, w, h])
    out.sort(key=lambda b: (round(b[0] / 40), b[1]))
    return out


def main():
    pages = [int(x) for x in sys.argv[1:]] or [20, 27]
    font = None
    try:
        font = ImageFont.truetype('C:/Windows/Fonts/msyh.ttc', 18)
    except Exception:
        pass
    for page in pages:
        preview = LIB / 'layout-tools' / 'preview' / ('p%03d.png' % page)
        image = Image.open(preview).convert('RGB')
        small = image.resize((image.width // SCALE, image.height // SCALE), Image.BILINEAR)
        arr = np.asarray(small).astype(int)
        bright = arr.min(axis=2) > 235          # 接近纯白
        boxes = [b for b in components(bright)
                 if (b[2] - b[0]) * SCALE >= MIN_W and (b[3] - b[1]) * SCALE >= MIN_H]
        boxes.sort(key=lambda b: (b[1], b[0]))
        draw = ImageDraw.Draw(image)
        for index, (x0, y0, x1, y1, _count) in enumerate(boxes):
            box = [x0 * SCALE, y0 * SCALE, (x1 + 1) * SCALE, (y1 + 1) * SCALE]
            draw.rectangle(box, outline=(220, 40, 40), width=4)
            draw.text((box[0] + 8, box[1] + 6), '卡片 %d' % (index + 1), fill=(220, 40, 40), font=font)
        target = OUT / ('cards_p%03d.png' % page)
        image.save(target)
        print('p%d 识别到 %d 个卡片：%s' % (page, len(boxes), [[b[0]*SCALE, b[1]*SCALE, (b[2]-b[0])*SCALE, (b[3]-b[1])*SCALE] for b in boxes]))


if __name__ == '__main__':
    main()
