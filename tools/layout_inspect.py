# -*- coding: utf-8 -*-
"""排版/图层透视：把 PPT 每页的形状包围盒、图层顺序、遮挡关系画到渲染图上。

用法：
  python tools/layout_inspect.py <成品.pptx> --out <目录> [--pages 1,3,5]
  python tools/layout_inspect.py <成品.pptx> --out <目录> --page 3

输出：
  <out>/pNN.inspect.png   叠加了框/序号/类型的图
  <out>/layout-report.json 形状列表、重叠对、被文字遮挡告警

只读，不修改 PPTX。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

HERE = Path(__file__).resolve().parent
EMU_PER_PT = 12700.0
TYPE_LABEL = {
    'text': 'TXT', 'image': 'IMG', 'group': 'GRP', 'chart': 'CHT',
    'table': 'TBL', 'shape': 'SHP', 'other': 'OTH',
}
COLORS = {
    'text': (29, 95, 167), 'image': (176, 58, 46), 'group': (120, 120, 120),
    'chart': (140, 90, 170), 'table': (30, 140, 90), 'shape': (200, 140, 40),
    'other': (110, 110, 110),
}


def classify(shape):
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        return 'group'
    if getattr(shape, 'has_chart', False) and shape.has_chart:
        return 'chart'
    if getattr(shape, 'has_table', False) and shape.has_table:
        return 'table'
    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
        return 'image'
    if getattr(shape, 'has_text_frame', False) and shape.text_frame.text.strip():
        return 'text'
    return 'shape'


def collect(slide):
    rows = []

    def walk(shapes, depth, parent):
        for order, shape in enumerate(shapes):
            kind = classify(shape)
            row = {
                'z': len(rows) + 1,
                'name': shape.name,
                'kind': kind,
                'depth': depth,
                'parent': parent,
                'text': shape.text_frame.text.strip()[:80] if getattr(shape, 'has_text_frame', False) else '',
                'boxPt': [
                    round(shape.left / EMU_PER_PT, 1), round(shape.top / EMU_PER_PT, 1),
                    round(shape.width / EMU_PER_PT, 1), round(shape.height / EMU_PER_PT, 1),
                ],
            }
            rows.append(row)
            if kind == 'group' and hasattr(shape, 'shapes'):
                walk(shape.shapes, depth + 1, parent or shape.name)

    walk(slide.shapes, 0, '')
    return rows


def overlap(a, b):
    ax, ay, aw, ah = a['boxPt']
    bx, by, bw, bh = b['boxPt']
    x1, y1 = max(ax, bx), max(ay, by)
    x2, y2 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    if x2 <= x1 or y2 <= y1:
        return 0.0
    inter = (x2 - x1) * (y2 - y1)
    area = max(1.0, min(aw * ah, bw * bh))
    return inter / area


def analyze(rows):
    pairs = []
    covered = []
    for i, lower in enumerate(rows):
        for upper in rows[i + 1:]:
            ratio = overlap(lower, upper)
            if ratio <= 0:
                continue
            pairs.append({
                'lower': lower['name'], 'lowerZ': lower['z'], 'lowerKind': lower['kind'],
                'upper': upper['name'], 'upperZ': upper['z'], 'upperKind': upper['kind'],
                'ratio': round(ratio, 3),
            })
            if lower['kind'] == 'text' and ratio >= 0.5:
                covered.append({
                    'text': lower['name'], 'z': lower['z'], 'by': upper['name'],
                    'byZ': upper['z'], 'ratio': round(ratio, 3),
                    'sample': lower['text'][:40],
                })
    pairs.sort(key=lambda item: -item['ratio'])
    return pairs, covered


def font(size):
    for name in ('msyh.ttc', 'simhei.ttf', 'arial.ttf'):
        path = Path(r'C:\Windows\Fonts') / name
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size)
            except Exception:  # noqa: BLE001
                continue
    return ImageFont.load_default()


def draw_overlay(base, rows, page, out_path):
    image = Image.open(base).convert('RGBA')
    overlay = Image.new('RGBA', image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    width, height = image.size
    page_w = max((row['boxPt'][0] + row['boxPt'][2] for row in rows), default=960) or 960
    page_h = max((row['boxPt'][1] + row['boxPt'][3] for row in rows), default=540) or 540
    sx, sy = width / page_w, height / page_h
    label_font = font(12)
    page_area = page_w * page_h
    drawn = [row for row in rows
             if row['kind'] != 'shape' or row['text']
             or row['boxPt'][2] * row['boxPt'][3] / page_area >= 0.01]
    for row in drawn:
        x, y, w, h = row['boxPt']
        x1, y1, x2, y2 = x * sx, y * sy, (x + w) * sx, (y + h) * sy
        color = COLORS.get(row['kind'], COLORS['other'])
        draw.rectangle([x1, y1, x2, y2], outline=color + (230,), width=2)
        draw.rectangle([x1, y1, x1 + 26, y1 + 16], fill=color + (225,))
        draw.text((x1 + 3, y1 - 1), '%02d' % row['z'], fill=(255, 255, 255, 255), font=label_font)
    # 图例
    legend = [('TXT', COLORS['text']), ('IMG', COLORS['image']), ('SHP', COLORS['shape'])]
    lx, ly = width - 138, 10
    draw.rectangle([lx - 6, ly - 4, width - 8, ly + 22], fill=(255, 255, 255, 225), outline=(200, 210, 225, 255))
    for index, (label, color) in enumerate(legend):
        ox = lx + index * 44
        draw.rectangle([ox, ly + 2, ox + 10, ly + 12], fill=color + (255,))
        draw.text((ox + 13, ly), label, fill=(40, 50, 65, 255), font=label_font)
    result = Image.alpha_composite(image, overlay).convert('RGB')
    result.save(out_path, quality=92)
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description='排版/图层透视（只读）')
    parser.add_argument('pptx')
    parser.add_argument('--out', required=True)
    parser.add_argument('--pages', default='')
    parser.add_argument('--page', type=int, default=0)
    args = parser.parse_args()

    path = Path(args.pptx)
    if not path.exists():
        print('文件不存在：%s' % path, file=sys.stderr)
        return 2
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    prs = Presentation(str(path))
    total = len(prs.slides)
    pages = [args.page] if args.page else (
        [int(x) for x in args.pages.split(',') if x.strip()] if args.pages else list(range(1, total + 1))
    )
    pages = [p for p in pages if 1 <= p <= total]
    if not pages:
        print('没有有效页号', file=sys.stderr)
        return 2

    # 先渲染底图（一次渲染所选页）
    proc = subprocess.run([sys.executable, str(HERE / 'render_preview.py'), str(path), str(out),
                           ','.join(str(p) for p in pages), '--force'], capture_output=True)
    if proc.returncode != 0:
        print(proc.stderr.decode('utf-8', 'replace')[-500:], file=sys.stderr)
        return 1

    report = {'file': str(path), 'pages': []}
    for page in pages:
        rows = collect(prs.slides[page - 1])
        pairs, covered = analyze(rows)
        base = out / ('p%02d.png' % page)
        if not base.exists():
            print('缺少渲染图：%s' % base, file=sys.stderr)
            continue
        shot = out / ('p%02d.inspect.png' % page)
        draw_overlay(base, rows, page, shot)
        report['pages'].append({
            'page': page, 'shapes': rows, 'overlaps': pairs[:40], 'coveredText': covered,
            'overlay': str(shot),
        })
        print('第 %d 页：形状 %d / 重叠对 %d / 文字被盖 %d  → %s'
              % (page, len(rows), len(pairs), len(covered), shot.name))

    (out / 'layout-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print('报告：%s' % (out / 'layout-report.json'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
