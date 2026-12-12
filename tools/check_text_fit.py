# -*- coding: utf-8 -*-
"""成品文本溢出估算：按框宽高 + 字号估算文字需要的行数，超出的报出来。

用法：
  python tools/check_text_fit.py <成品.pptx>
  python tools/check_text_fit.py <成品.pptx> --json
  python tools/check_text_fit.py <成品.pptx> --warn-only

退出码：0 = 无 FAIL；1 = 有 FAIL（估算溢出 >50%）；2 = 文件/参数错误。
阈值故意放宽：只抓“明显装不下”的框，避免字体度量误差造成误报。
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Emu

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

EMU_PER_PT = 12700.0
DEFAULT_SIZE = 18.0
LINE_FACTOR = 1.22


def char_em(ch: str) -> float:
    if ch in '\n\r':
        return 0.0
    if ch == '\t':
        return 2.0
    code = ord(ch)
    if code < 128:
        if ch == ' ':
            return 0.30
        if ch.isdigit():
            return 0.56
        if ch.isalpha():
            return 0.55
        return 0.38
    # 中文/全角标点/日韩
    return 1.0


def text_width_em(text: str) -> float:
    return sum(char_em(ch) for ch in text)


def run_size(paragraph, frame):
    sizes = [run.font.size.pt for run in paragraph.runs if run.font.size is not None]
    if sizes:
        return max(sizes)
    if paragraph.font.size is not None:
        return paragraph.font.size.pt
    # 继承自 placeholder / 默认
    return DEFAULT_SIZE


def line_spacing(paragraph):
    spacing = paragraph.line_spacing
    if spacing is None:
        return LINE_FACTOR
    if isinstance(spacing, float):
        return spacing
    # Length -> 固定行距
    return spacing.pt


def estimate(shape):
    frame = shape.text_frame
    if not frame.text.strip():
        return None
    # 自动缩放/自动撑高的框，PowerPoint 会自己适配，不参与估算
    if frame.auto_size not in (None, MSO_AUTO_SIZE.NONE):
        return None
    width_pt = (shape.width - frame.margin_left - frame.margin_right) / EMU_PER_PT
    height_pt = (shape.height - frame.margin_top - frame.margin_bottom) / EMU_PER_PT
    if width_pt <= 0 or height_pt <= 0:
        return None
    needed = 0.0
    max_size = 0.0
    for paragraph in frame.paragraphs:
        text = paragraph.text
        if not text:
            needed += 6.0
            continue
        size = run_size(paragraph, frame)
        max_size = max(max_size, size)
        spacing = line_spacing(paragraph)
        line_h = size * (spacing if spacing > 0 else LINE_FACTOR)
        width = text_width_em(text) * size
        lines = max(1, math.ceil(width / max(width_pt, 1)))
        # 明确换行
        lines += text.count('\n')
        needed += lines * line_h
        if paragraph.space_before:
            needed += paragraph.space_before.pt
        if paragraph.space_after:
            needed += paragraph.space_after.pt
    if max_size <= 0:
        return None
    ratio = needed / max(height_pt, 1) - 1.0
    return {
        'ratio': ratio,
        'needed_pt': round(needed, 1),
        'height_pt': round(height_pt, 1),
        'font_pt': round(max_size, 1),
        'chars': len(frame.text.strip()),
    }


def walk(shapes, page):
    for shape in shapes:
        if shape.shape_type == 6 and hasattr(shape, 'shapes'):
            yield from walk(shape.shapes, page)
            continue
        if getattr(shape, 'has_text_frame', False):
            info = estimate(shape)
            if info:
                yield page, shape.name, frame_text(shape), info


def frame_text(shape):
    return shape.text_frame.text.strip().replace('\n', ' / ')[:70]


def main() -> int:
    parser = argparse.ArgumentParser(description='成品文本溢出估算')
    parser.add_argument('pptx')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--warn-only', action='store_true', help='只提示，不因 FAIL 退出 1')
    args = parser.parse_args()

    path = Path(args.pptx)
    if not path.exists():
        print('文件不存在：%s' % path, file=sys.stderr)
        return 2
    try:
        prs = Presentation(str(path))
    except Exception as error:  # noqa: BLE001
        print('打不开 PPTX：%s' % error, file=sys.stderr)
        return 2

    rows = []
    for index, slide in enumerate(prs.slides, 1):
        for page, name, text, info in walk(slide.shapes, index):
            info.update({'page': page, 'shape': name, 'text': text})
            rows.append(info)

    fail = [row for row in rows if row['ratio'] > 0.5]
    warn = [row for row in rows if 0.25 < row['ratio'] <= 0.5]
    if args.json:
        print(json.dumps({'file': str(path), 'fail': fail, 'warn': warn}, ensure_ascii=False, indent=2))
    else:
        print('文件：%s' % path)
        print('页数：%d  文本框：%d  估算溢出：FAIL %d / WARN %d'
              % (len(prs.slides), len(rows), len(fail), len(warn)))
        for row in sorted(fail + warn, key=lambda item: -item['ratio']):
            mark = 'FAIL' if row['ratio'] > 0.5 else 'WARN'
            print('[%s] 第 %d 页 %s：需要 %.0fpt / 可用 %.0fpt（+%d%%，%d 字 %.0fpt）  %s'
                  % (mark, row['page'], row['shape'], row['needed_pt'], row['height_pt'],
                     round(row['ratio'] * 100), row['chars'], row['font_pt'], row['text']))
    if fail and not args.warn_only:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
