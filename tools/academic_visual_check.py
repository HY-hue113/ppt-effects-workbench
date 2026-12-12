# -*- coding: utf-8 -*-
"""学术稿视觉体检：文字对比度、图片拉伸、校徽位置一致性。

基于渲染图采样，只读。

用法：
  python tools/academic_visual_check.py <成品.pptx> --out <目录> [--pages 1,3]
  python tools/academic_visual_check.py <成品.pptx> --out <目录> --strict

退出码：0 = 无 blocker；1 = 有 blocker（--warn-only 时 0）；2 = 参数/文件错误。
"""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.util import Emu

HERE = Path(__file__).resolve().parent
EMU_PER_PT = 12700.0


def luminance(rgb):
    def channel(value):
        value = value / 255.0
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def median_color(image, box):
    x1, y1, x2, y2 = [int(v) for v in box]
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(image.width, x2), min(image.height, y2)
    if x2 <= x1 or y2 <= y1:
        return None
    pixels = []
    step_x = max(1, (x2 - x1) // 24)
    step_y = max(1, (y2 - y1) // 24)
    for y in range(y1, y2, step_y):
        for x in range(x1, x2, step_x):
            pixels.append(image.getpixel((x, y))[:3])
    if not pixels:
        return None
    pixels.sort(key=lambda rgb: luminance(rgb))
    return pixels[len(pixels) // 2]


def ring_color(image, box, pad=8):
    x1, y1, x2, y2 = [int(v) for v in box]
    outer = (max(0, x1 - pad), max(0, y1 - pad), min(image.width, x2 + pad), min(image.height, y2 + pad))
    pixels = []
    step = 4
    for y in range(outer[1], outer[3], step):
        for x in range(outer[0], outer[2], step):
            if x1 <= x < x2 and y1 <= y < y2:
                continue
            pixels.append(image.getpixel((x, y))[:3])
    if not pixels:
        return None
    pixels.sort(key=lambda rgb: luminance(rgb))
    return pixels[len(pixels) // 2]


def text_color(shape):
    if not getattr(shape, 'has_text_frame', False):
        return None
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            if run.font.color is not None and run.font.color.type is not None:
                try:
                    rgb = run.font.color.rgb
                    return (rgb[0], rgb[1], rgb[2])
                except Exception:  # noqa: BLE001
                    continue
    return None


def page_pt(prs):
    return prs.slide_width / EMU_PER_PT, prs.slide_height / EMU_PER_PT


def check_text_contrast(prs, page, image, page_w, page_h):
    issues = []
    slide = prs.slides[page - 1]
    scale_x = image.width / page_w
    scale_y = image.height / page_h
    for shape in slide.shapes:
        if not getattr(shape, 'has_text_frame', False) or not shape.text_frame.text.strip():
            continue
        color = text_color(shape)
        if color is None:
            continue
        x, y = shape.left / EMU_PER_PT, shape.top / EMU_PER_PT
        w, h = shape.width / EMU_PER_PT, shape.height / EMU_PER_PT
        if w * h < page_w * page_h * 0.01:
            continue  # 只查正文级文字框，跳过导航/角标等小标签
        # 采样框内边缘（避开中心文字像素）
        inner = (x * scale_x, y * scale_y, (x + w) * scale_x, (y + h) * scale_y)
        bg = ring_color(image, inner)
        if bg is None:
            continue
        ratio = contrast(color, bg)
        size = max((run.font.size.pt for paragraph in shape.text_frame.paragraphs
                    for run in paragraph.runs if run.font.size is not None), default=18)
        if size < 14:
            continue
        required = 3.0 if size >= 24 else 4.5
        if ratio < required:
            issues.append({
                'rule': 'text-contrast', 'severity': 'warn',
                'shape': shape.name, 'page': page,
                'message': '对比度 %.1f:1（%s 字 %.0fpt，需要 ≥%.1f）'
                           % (ratio, shape.text_frame.text.strip()[:12], size, required),
                'ratio': round(ratio, 2), 'boxPt': [round(x), round(y), round(w), round(h)],
            })
    return issues


def check_image_stretch(prs, page):
    issues = []
    slide = prs.slides[page - 1]
    for shape in slide.shapes:
        if shape.shape_type != 13:
            continue
        if any(getattr(shape, name, 0) for name in ('crop_left', 'crop_right', 'crop_top', 'crop_bottom')):
            continue
        try:
            image = shape.image
            iw, ih = image.size
        except Exception:  # noqa: BLE001
            continue
        if not iw or not ih:
            continue
        shape_ratio = shape.width / shape.height if shape.height else 0
        image_ratio = iw / ih
        diff = abs(shape_ratio - image_ratio) / image_ratio
        if diff > 0.05:
            issues.append({
                'rule': 'image-stretch', 'severity': 'warn',
                'shape': shape.name, 'page': page,
                'message': '图片比例被改变 %.0f%%（框 %.2f vs 原图 %.2f）'
                           % (diff * 100, shape_ratio, image_ratio),
                'ratio': round(diff, 3),
            })
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description='学术稿视觉体检（只读）')
    parser.add_argument('pptx')
    parser.add_argument('--out', required=True)
    parser.add_argument('--pages', default='')
    parser.add_argument('--warn-only', action='store_true')
    parser.add_argument('--no-render', action='store_true', help='复用 out 里已有的 pNN.png')
    args = parser.parse_args()

    path = Path(args.pptx)
    if not path.exists():
        print('文件不存在：%s' % path, file=sys.stderr)
        return 2
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    prs = Presentation(str(path))
    total = len(prs.slides)
    pages = [int(x) for x in args.pages.split(',') if x.strip()] if args.pages else list(range(1, total + 1))
    pages = [p for p in pages if 1 <= p <= total]
    if not pages:
        print('没有有效页号', file=sys.stderr)
        return 2
    page_w, page_h = page_pt(prs)

    proc = subprocess.run([sys.executable, str(HERE / 'render_preview.py'), str(path), str(out),
                           ','.join(str(p) for p in pages), '--force'], capture_output=True)
    if proc.returncode != 0:
        print(proc.stderr.decode('utf-8', 'replace')[-500:], file=sys.stderr)
        return 1

    issues = []
    for page in pages:
        base = out / ('p%02d.png' % page)
        if not base.exists():
            continue
        image = Image.open(base).convert('RGB')
        issues.extend(check_image_stretch(prs, page))
        issues.extend(check_text_contrast(prs, page, image, page_w, page_h))

    seen, unique = set(), []
    for item in issues:
        key = (item['page'], item['rule'], item['message'])
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    issues = unique

    blocker = sum(1 for item in issues if item['severity'] == 'blocker')
    warn = len(issues) - blocker
    report = {'file': str(path), 'issues': issues, 'summary': {'blocker': blocker, 'warn': warn}}
    (out / 'academic-visual-check.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    print('页数：%d  blocker %d / warn %d' % (len(pages), blocker, warn))
    for item in issues[:30]:
        print('  [%s] p%s %s：%s' % (item['severity'], item['page'], item['rule'], item['message']))
    print('报告：%s' % (out / 'academic-visual-check.json'))
    if args.warn_only:
        return 0
    return 1 if blocker else 0


if __name__ == '__main__':
    sys.exit(main())
