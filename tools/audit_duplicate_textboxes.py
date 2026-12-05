# -*- coding: utf-8 -*-
"""体检：找出“多个文本框坐标几乎相同”的页（早期组坐标换算缺陷导致叠在一起）。"""
import sys
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import layout_geometry as geo  # noqa: E402

PILOT = HERE.parent / 'free' / 'pilot'
DECK = PILOT / 'named-v3-final.pptx'
OUT = HERE.parent / 'docs' / 'duplicate-textboxes.md'
TOL = 4.0


def is_txbox(shape):
    try:
        return shape._element.nvSpPr.cNvSpPr.get('txBox') == '1'
    except Exception:
        return False


def main():
    deck = Presentation(str(DECK))
    report = []
    total_pages = 0
    total_boxes = 0
    for page_no, slide in enumerate(deck.slides, start=1):
        boxes = []
        for shape in geo.walk(slide.shapes):
            if not is_txbox(shape):
                continue
            box = geo.abs_box(shape, getattr(shape, '_parent_group', None))
            boxes.append((shape.name, round(box[0]), round(box[1]), round(box[2]), round(box[3])))
        clusters = {}
        for name, x, y, w, h in boxes:
            key = (round(x / TOL), round(y / TOL))
            clusters.setdefault(key, []).append((name, x, y, w, h))
        dup = {k: v for k, v in clusters.items() if len(v) > 1}
        if dup:
            total_pages += 1
            total_boxes += sum(len(v) for v in dup.values())
            report.append((page_no, dup))

    lines = ['# 文本框坐标重合体检', '',
             '判定：同页内多个文本框的左上角相差 ≤%dpx 视为重合。' % TOL, '',
             '| 页 | 重合组数 | 涉及文本框 | 示例坐标 |', '|---|---|---|---|']
    for page_no, dup in report:
        sample = next(iter(dup.values()))[0]
        lines.append('| p%03d | %d | %d | (%s,%s) |' % (page_no, len(dup), sum(len(v) for v in dup.values()),
                                                      sample[1], sample[2]))
    lines += ['', '合计：%d 页存在重合，涉及文本框 %d 个' % (total_pages, total_boxes)]
    OUT.write_text('\n'.join(lines), encoding='utf-8')
    print('存在重合的页：%d ｜ 涉及文本框：%d ｜ 报告：%s' % (total_pages, total_boxes, OUT))


if __name__ == '__main__':
    main()
