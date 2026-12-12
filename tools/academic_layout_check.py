# -*- coding: utf-8 -*-
"""学术稿版面体检：压字、文字互叠、出界、空图框、占位残留。

基于 layout_inspect 的形状树/重叠/遮挡分析，不改 PPTX。

用法：
  python tools/academic_layout_check.py <成品.pptx> --out <目录> [--strict] [--warn-only]
  python tools/academic_layout_check.py <成品.pptx> --out <目录> --pages 1,3,5

退出码：0 = 无 blocker；1 = 有 blocker（--warn-only 时不退出 1）；2 = 参数/文件错误。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.enum.dml import MSO_FILL

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import layout_inspect as li  # noqa: E402

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

PLACEHOLDER_PATTERNS = [
    '单击此处', '在此输入', '请输入', '标题 1', '标题1', '正文 1', '正文1',
    '示例同学', '示例教授', '示例数据', '示意数据', '待补充', '待填', 'XXX', '×××',
    'TODO', 'TBD',
]
IMAGE_FRAME_NAME = re.compile(r'(图片|图框|照片|Photo|Image|Pic)', re.I)
EMU_PER_PT = 12700.0


def page_size(prs):
    return prs.slide_width / EMU_PER_PT, prs.slide_height / EMU_PER_PT


def is_empty_image_frame(shape):
    if not IMAGE_FRAME_NAME.search(shape.name or ''):
        return False
    try:
        return shape.fill.type != MSO_FILL.PICTURE
    except Exception:  # noqa: BLE001
        return False


def check_page(slide, rows, pairs, covered, page_w, page_h):
    issues = []

    def add(rule, severity, shape, message, box=None, sample=''):
        issues.append({
            'rule': rule, 'severity': severity, 'shape': shape, 'message': message,
            'boxPt': box, 'sample': sample,
        })

    text_pairs = {
        (pair['lower'], pair['upper']) for pair in pairs
        if pair['lowerKind'] == 'text' and pair['upperKind'] == 'text'
    }
    for item in covered:
        if (item['text'], item['by']) in text_pairs:
            continue  # 文字压文字由 text-overlap 报，避免重复
        add('covered-text', 'blocker', item['text'],
            '文字被「%s」覆盖 %.0f%%' % (item['by'], item['ratio'] * 100),
            sample=item.get('sample', ''))

    for pair in pairs:
        if pair['lowerKind'] == 'text' and pair['upperKind'] == 'text' and pair['ratio'] >= 0.2:
            add('text-overlap', 'blocker', pair['lower'],
                '与「%s」文字重叠 %.0f%%' % (pair['upper'], pair['ratio'] * 100))

    for row in rows:
        if row['kind'] not in ('text', 'image'):
            continue
        x, y, w, h = row['boxPt']
        if x < -2 or y < -2 or x + w > page_w + 2 or y + h > page_h + 2:
            add('out-of-bounds', 'blocker', row['name'],
                '超出页面：(%0.f,%0.f)-(%0.f,%0.f)，页面 %0.f×%0.f'
                % (x, y, x + w, y + h, page_w, page_h), row['boxPt'])

    for shape in slide.shapes:
        if is_empty_image_frame(shape):
            row = next((item for item in rows if item['name'] == shape.name), None)
            add('empty-image-frame', 'warn', shape.name, '可能是空图框（没有图片填充）',
                row['boxPt'] if row else None)

    for row in rows:
        if row['kind'] != 'text' or not row['text']:
            continue
        for pattern in PLACEHOLDER_PATTERNS:
            if pattern in row['text']:
                add('placeholder-text', 'blocker', row['name'],
                    '占位/示例文案「%s」未替换' % pattern, row['boxPt'], row['text'][:40])
                break
    return issues


def draw_issues(base, rows, issues, out):
    image = Image.open(base).convert('RGBA')
    overlay = Image.new('RGBA', image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    width, height = image.size
    page_w = max((row['boxPt'][0] + row['boxPt'][2] for row in rows), default=960) or 960
    page_h = max((row['boxPt'][1] + row['boxPt'][3] for row in rows), default=540) or 540
    sx, sy = width / page_w, height / page_h
    label_font = li.font(12)
    for issue in issues:
        box = issue.get('boxPt')
        if not box:
            continue
        x, y, w, h = box
        color = (192, 57, 43, 235) if issue['severity'] == 'blocker' else (214, 137, 16, 225)
        draw.rectangle([x * sx, y * sy, (x + w) * sx, (y + h) * sy], outline=color, width=3)
    result = Image.alpha_composite(image, overlay).convert('RGB')
    result.save(out, quality=92)


def main() -> int:
    parser = argparse.ArgumentParser(description='学术稿版面体检（只读）')
    parser.add_argument('pptx')
    parser.add_argument('--out', required=True)
    parser.add_argument('--pages', default='')
    parser.add_argument('--strict', action='store_true', help='warn 也算失败')
    parser.add_argument('--warn-only', action='store_true', help='有 blocker 也退出 0')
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
    page_w, page_h = page_size(prs)

    proc = subprocess.run([sys.executable, str(HERE / 'render_preview.py'), str(path), str(out),
                           ','.join(str(p) for p in pages), '--force'], capture_output=True)
    if proc.returncode != 0:
        print(proc.stderr.decode('utf-8', 'replace')[-500:], file=sys.stderr)
        return 1

    report = {'file': str(path), 'pages': [], 'summary': {'blocker': 0, 'warn': 0}}
    for page in pages:
        slide = prs.slides[page - 1]
        rows = li.collect(slide)
        pairs, covered = li.analyze(rows)
        issues = check_page(slide, rows, pairs, covered, page_w, page_h)
        base = out / ('p%02d.png' % page)
        shot = out / ('p%02d.issues.png' % page)
        if base.exists():
            draw_issues(base, rows, issues, shot)
        blocker = sum(1 for item in issues if item['severity'] == 'blocker')
        warn = len(issues) - blocker
        report['summary']['blocker'] += blocker
        report['summary']['warn'] += warn
        report['pages'].append({'page': page, 'issues': issues, 'overlay': str(shot) if base.exists() else ''})
        print('第 %d 页：blocker %d / warn %d%s'
              % (page, blocker, warn, ('  → ' + shot.name) if base.exists() else ''))
        for item in issues[:6]:
            print('  [%s] %s：%s' % (item['severity'], item['rule'], item['message']))

    (out / 'academic-layout-check.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print('汇总：blocker %d / warn %d' % (report['summary']['blocker'], report['summary']['warn']))
    print('报告：%s' % (out / 'academic-layout-check.json'))
    if args.warn_only:
        return 0
    if report['summary']['blocker'] > 0:
        return 1
    if args.strict and report['summary']['warn'] > 0:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
