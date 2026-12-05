# -*- coding: utf-8 -*-
"""重建文字位图：以「真正的文本框（txBox=1）」为准，而不是靠原版文字判断。

之前的错误：无填充的文本框被当成装饰，导致“该写字的地方空着、文字跑去别处”。
"""
import json
import sys
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import layout_geometry as geo  # noqa: E402
import build_page as bp  # noqa: E402

PILOT = HERE.parent / 'free' / 'pilot'
NAME_MAP = PILOT / 'name-map-v4.json'
DECK = PILOT / 'named-v3-final.pptx'
ORIGINAL = HERE.parent.parent / 'free' / 'learn' / 'deck1' / 'deck1-inlined.pptx'
OUT = HERE.parent / 'docs' / 'text-map.json'


def build_original_index():
    """原始 deck 里“曾经有字”的形状几何 → 用于识别被矩形占住的文本框位置。"""
    if not ORIGINAL.exists():
        return {}
    from pptx import Presentation as _P
    deck = _P(str(ORIGINAL))
    index = {}
    for slide in deck.slides:
        for shape in geo.walk(slide.shapes):
            if not getattr(shape, 'has_text_frame', False):
                continue
            text = shape.text_frame.text.strip()
            if not text:
                continue
            box = geo.abs_box(shape, getattr(shape, '_parent_group', None))
            key = (round(box[0] / 6), round(box[1] / 6), round(box[2] / 6), round(box[3] / 6))
            index.setdefault(key, text)
    return index


def is_textbox(shape):
    try:
        return shape._element.nvSpPr.cNvSpPr.get('txBox') == '1'
    except Exception:
        return False


def capacity(box):
    return max(4, int(box[2] * box[3] / (14 * 14 * 1.6)))


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--deck', default=str(DECK), help='要分析的版式 pptx')
    parser.add_argument('--out', default=str(OUT), help='输出 text-map.json')
    parser.add_argument('--name-map', default=str(NAME_MAP), help='（可选）name-map json')
    args = parser.parse_args()

    name_map = {}
    if Path(args.name_map).exists():
        name_map = json.loads(Path(args.name_map).read_text(encoding='utf-8'))
    original = build_original_index()
    print('原始 deck 有字形状：%d 个几何指纹' % len(original))
    deck_path = Path(args.deck)
    deck = Presentation(str(deck_path))
    out = {}
    for page_no in range(1, len(deck.slides) + 1):
        slide = deck.slides[page_no - 1]
        page_area = 1280.0 * 720.0
        medias = [m for m in geo.media_boxes(slide.shapes) if m[2] * m[3] < 0.5 * page_area]
        known = {row['name']: row for row in name_map.get(str(page_no), [])}

        shapes = list(geo.walk(slide.shapes))
        order = {id(sh): i for i, sh in enumerate(shapes)}
        rows = []
        for shape in shapes:
            if not is_textbox(shape):
                # 矩形里曾经有字的，也算文本位（“矩形占住文本框位置”的情况）
                if getattr(shape, 'has_text_frame', False):
                    box0 = geo.abs_box(shape, getattr(shape, '_parent_group', None))
                    key0 = (round(box0[0] / 6), round(box0[1] / 6), round(box0[2] / 6), round(box0[3] / 6))
                    if key0 not in original:
                        continue
                else:
                    continue
            box = geo.abs_box(shape, getattr(shape, '_parent_group', None))
            if box[2] < 40 or box[3] < 20:
                continue
            name = shape.name
            info = known.get(name) or {}
            covered = sum(geo.overlap_area(box, m) for m in medias) / max(1.0, box[2] * box[3])
            hidden = False
            for later in shapes[order[id(shape)] + 1:]:
                try:
                    if later.fill.type is None:
                        continue
                except Exception:
                    continue
                lbox = geo.abs_box(later, getattr(later, '_parent_group', None))
                if lbox[2] * lbox[3] > 5 * max(1.0, box[2] * box[3]):
                    continue          # 大背景卡不算遮挡
                if geo.overlap_area(box, lbox) > 0.6 * max(1.0, box[2] * box[3]):
                    hidden = True
                    break
            rows.append({
                'name': name,
                'role': info.get('role') or ('BODY' if capacity(box) >= 20 else 'LABEL'),
                'capacity': capacity(box),
                'originalText': (info.get('originalText') or '')[:30],
                'x': round(box[0]), 'y': round(box[1]), 'w': round(box[2]), 'h': round(box[3]),
                'imageCovered': round(min(1.0, covered), 2),
                'hidden': hidden,
            })
        rows.sort(key=lambda r: (round(r['x'] / 60), r['y']))
        out[str(page_no)] = rows

    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    total = sum(len(v) for v in out.values())
    usable = sum(1 for v in out.values() for r in v if not r['hidden'] and r['imageCovered'] < 0.2)
    print('文本框：%d 个（可用 %d）｜写入 %s' % (total, usable, args.out))


if __name__ == '__main__':
    main()
