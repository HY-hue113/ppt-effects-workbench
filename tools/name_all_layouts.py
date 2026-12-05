# -*- coding: utf-8 -*-
"""全量命名：103 页版式对象统一命名（带页前缀），并输出 name-map-all.json。

命名：
  L012-D-CARD-01        底卡（文框修饰）
  L012-T-CARD-01-02     底卡内第 2 个文本框
  L012-T-BODY-03        无底卡的独立文本框
  L012-I-MEDIA-01       图片位
  L012-D-DECO-02        装饰（只换色）
只写工作区，不动库文件。
"""
import json
import sys
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_page as bp  # noqa: E402

LIB = bp.LIBRARY
SRC = LIB / 'layout-tools' / 'reference' / '版式库-参考件-103页.pptx'
OUT = HERE.parent / 'free' / 'pilot'
PX = 9525
CONTAIN_RATIO = 0.70


def walk(shapes):
    for shape in shapes:
        if shape._element.tag == qn('p:grpSp'):
            yield from walk(shape.shapes)
            continue
        yield shape


def box_of(shape):
    return (float(shape.left or 0) / PX, float(shape.top or 0) / PX,
            float(shape.width or 0) / PX, float(shape.height or 0) / PX)


def contains(outer, inner, ratio=CONTAIN_RATIO):
    ox, oy, ow, oh = outer
    ix, iy, iw, ih = inner
    left = max(ox, ix)
    top = max(oy, iy)
    right = min(ox + ow, ix + iw)
    bottom = min(oy + oh, iy + ih)
    inter = max(0.0, right - left) * max(0.0, bottom - top)
    return inter >= ratio * max(1.0, iw * ih)


def capacity(box):
    return max(4, int(box[2] * box[3] / (14 * 14 * 1.6)))


def set_name(shape, name):
    element = shape._element
    for holder in ('nvSpPr', 'nvPicPr', 'nvGraphicFramePr'):
        node = getattr(element, holder, None)
        if node is not None and node.cNvPr is not None:
            node.cNvPr.set('name', name)
            return True
    return False


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    prs = Presentation(str(SRC))
    name_map = {}
    stats = {'pages': 0, 'text': 0, 'card': 0, 'media': 0, 'deco': 0, 'pages_without_card': 0}

    for page_index, slide in enumerate(prs.slides, start=1):
        prefix = 'L%03d-' % page_index
        shapes = list(walk(slide.shapes))
        texts, others = [], []
        for z, shape in enumerate(shapes):
            box = box_of(shape)
            tag = shape._element.tag.split('}')[-1]
            has_text = bool(getattr(shape, 'has_text_frame', False))
            filled = has_text and bool(shape.text_frame.text.strip())
            is_textbox = False
            if has_text:
                try:
                    is_textbox = bool(shape._element.spPr.find(qn('a:noFill')) is not None) or \
                        bool(shape._element.nvSpPr.cNvSpPr.get('txBox')) or \
                        shape._element.spPr.find(qn('a:solidFill')) is None
                except Exception:
                    is_textbox = True
            if tag == 'pic':
                others.append((z, shape, box, 'pic'))
            elif has_text and not filled and is_textbox:
                texts.append((z, shape, box))
            elif has_text and filled:
                others.append((z, shape, box, 'art'))
            else:
                others.append((z, shape, box, 'deco'))

        pairs = []
        for z, shape, box in texts:
            best = None
            for oz, oshape, obox, kind in others:
                if kind == 'pic':
                    continue
                if contains(obox, box) and (best is None or obox[2] * obox[3] < best[0]):
                    best = (obox[2] * obox[3], oz, oshape, obox)
            pairs.append((z, shape, box, best))

        records = []
        used_cards, card_text_seq = {}, {}
        card_seq = body_seq = deco_seq = media_seq = 0

        for z, shape, box, best in pairs:
            if best is not None:
                _, oz, oshape, obox = best
                if oz not in used_cards:
                    card_seq += 1
                    card_name = 'D-CARD-%02d' % card_seq
                    used_cards[oz] = card_name
                    set_name(oshape, prefix + card_name)
                    records.append({'name': prefix + card_name, 'text': False, 'card': None,
                                    'kind': 'card', 'x': round(obox[0]), 'y': round(obox[1]),
                                    'w': round(obox[2]), 'h': round(obox[3])})
                card_name = used_cards[oz]
                card_text_seq[oz] = card_text_seq.get(oz, 0) + 1
                name = 'T-%s-%02d' % (card_name[2:], card_text_seq[oz])
                set_name(shape, prefix + name)
                records.append({'name': prefix + name, 'text': True, 'card': prefix + card_name,
                                'kind': 'text', 'capacity': capacity(box),
                                'x': round(box[0]), 'y': round(box[1]),
                                'w': round(box[2]), 'h': round(box[3])})
            else:
                body_seq += 1
                name = 'T-BODY-%02d' % body_seq
                set_name(shape, prefix + name)
                records.append({'name': prefix + name, 'text': True, 'card': None,
                                'kind': 'text', 'capacity': capacity(box),
                                'x': round(box[0]), 'y': round(box[1]),
                                'w': round(box[2]), 'h': round(box[3])})

        for oz, oshape, obox, kind in others:
            if oz in used_cards or kind == 'art':
                continue
            if kind == 'pic':
                media_seq += 1
                name = 'I-MEDIA-%02d' % media_seq
                set_name(oshape, prefix + name)
                records.append({'name': prefix + name, 'text': False, 'card': None, 'kind': 'media',
                                'x': round(obox[0]), 'y': round(obox[1]),
                                'w': round(obox[2]), 'h': round(obox[3])})
            else:
                deco_seq += 1
                name = 'D-DECO-%02d' % deco_seq
                set_name(oshape, prefix + name)
                records.append({'name': prefix + name, 'text': False, 'card': None, 'kind': 'deco',
                                'x': round(obox[0]), 'y': round(obox[1]),
                                'w': round(obox[2]), 'h': round(obox[3])})

        name_map[str(page_index)] = records
        stats['pages'] += 1
        stats['text'] += len([r for r in records if r['kind'] == 'text'])
        stats['card'] += len([r for r in records if r['kind'] == 'card'])
        stats['media'] += len([r for r in records if r['kind'] == 'media'])
        stats['deco'] += len([r for r in records if r['kind'] == 'deco'])
        if not any(r['kind'] == 'card' for r in records):
            stats['pages_without_card'] += 1

    prs.save(str(OUT / 'named-all.pptx'))
    (OUT / 'name-map-all.json').write_text(json.dumps(name_map, ensure_ascii=False, indent=1), encoding='utf-8')
    print('完成：', OUT / 'named-all.pptx')
    print('统计：', stats)


if __name__ == '__main__':
    main()
