# -*- coding: utf-8 -*-
"""标题样式接触表分格试点：给每个视觉样式画编号框，用于人工确认。"""
from collections import deque
from pathlib import Path
from workbench_paths import resolve_lib

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import os
import sys

BASE = resolve_lib('text-tools/title/preview')
MARGIN = int(sys.argv[1]) if len(sys.argv) > 1 else 10
OUT = Path(os.environ.get('DSH_WORKSPACE') or str(Path.home() / 'Documents/deepseek-harness/default-workspace')) / 'style-split'
SCALE = 640


def components(mask, min_area):
    height, width = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    boxes = []
    for y in range(height):
        for x in range(width):
            if not mask[y, x] or seen[y, x]:
                continue
            queue = deque([(y, x)])
            seen[y, x] = True
            xs, ys = [], []
            while queue:
                cy, cx = queue.popleft()
                xs.append(cx)
                ys.append(cy)
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < height and 0 <= nx < width and mask[ny, nx] and not seen[ny, nx]:
                            seen[ny, nx] = True
                            queue.append((ny, nx))
            if len(xs) >= min_area:
                boxes.append((min(xs), min(ys), max(xs), max(ys), len(xs)))
    return boxes


def merge_boxes(boxes, margin):
    """把同一视觉样式里分开的小构件（圆点、文字等）按邻近度合并。"""
    merged = [list(box[:4]) for box in boxes]
    changed = True
    while changed:
        changed = False
        for i in range(len(merged)):
            for j in range(i + 1, len(merged)):
                a, b = merged[i], merged[j]
                if (a[0] - margin <= b[2] and b[0] - margin <= a[2]
                        and a[1] - margin <= b[3] and b[1] - margin <= a[3]):
                    merged[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    merged.pop(j)
                    changed = True
                    break
            if changed:
                break
    return [tuple(box) + (0,) for box in merged]


def reading_order(boxes):
    boxes = sorted(boxes, key=lambda b: ((b[1] + b[3]) / 2, (b[0] + b[2]) / 2))
    rows = []
    for box in boxes:
        cy = (box[1] + box[3]) / 2
        if rows and abs(cy - rows[-1]["cy"]) < 26:
            rows[-1]["items"].append(box)
        else:
            rows.append({"cy": cy, "items": [box]})
    ordered = []
    for row in rows:
        ordered.extend(sorted(row["items"], key=lambda b: b[0]))
    return ordered


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for page in range(1, 6):
        image = Image.open(BASE / f"p{page:02d}.png").convert("RGB")
        small = image.resize((SCALE, round(image.height * SCALE / image.width)))
        arr = np.asarray(small).astype(int)
        dist = 255 - arr.min(axis=2)
        mask = Image.fromarray(((dist > 25) * 255).astype("uint8")).filter(ImageFilter.MaxFilter(13))
        boxes = reading_order(components(np.asarray(mask) > 0, 60))
        draw = ImageDraw.Draw(small)
        for index, (x0, y0, x1, y1, _area) in enumerate(boxes, start=1):
            draw.rectangle([x0, y0, x1, y1], outline=(0, 160, 255), width=2)
            draw.rectangle([x0, y0 - 14, x0 + 34, y0], fill=(0, 160, 255))
            draw.text((x0 + 3, y0 - 13), f"{index:02d}", fill=(255, 255, 255))
        small.save(OUT / f"title-p{page:02d}-boxes.png")
        print(f"page {page}: {len(boxes)} boxes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
