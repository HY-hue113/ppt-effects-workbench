# -*- coding: utf-8 -*-
"""logo 识别（补充）：矢量路径画的 logo（custGeom 小图形，多页重复，靠上）。"""
import argparse
import hashlib
import json
import shutil
from collections import defaultdict
from pathlib import Path
from workbench_paths import resolve_lib

from pptx import Presentation
from pptx.oxml.ns import qn

LIB = resolve_lib('layout-tools')
DECK = LIB / 'reference' / '版式库-参考件-103页.pptx'
PX = 9525


def walk(shapes):
    for shape in shapes:
        if shape._element.tag == qn('p:grpSp'):
            yield from walk(shape.shapes)
            continue
        yield shape


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()

    prs = Presentation(str(DECK))
    groups = defaultdict(list)
    for index, slide in enumerate(prs.slides, start=1):
        for shape in walk(slide.shapes):
            element = shape._element
            if element.tag != qn('p:sp'):
                continue
            if getattr(shape, 'has_text_frame', False) and shape.text_frame.text.strip():
                continue
            geometry = element.find('.//' + qn('a:custGeom'))
            if geometry is None:
                continue
            signature = hashlib.sha1(geometry.xml.encode('utf-8')).hexdigest()[:12]
            w = float(shape.width or 0) / PX
            h = float(shape.height or 0) / PX
            top = float(shape.top or 0) / PX
            left = float(shape.left or 0) / PX
            groups[signature].append({'page': index, 'w': round(w), 'h': round(h), 'x': round(left), 'y': round(top)})

    candidates = []
    for signature, rows in groups.items():
        pages = sorted({row['page'] for row in rows})
        small = all(row['w'] <= 420 and row['h'] <= 140 for row in rows)
        near_top = all(row['y'] <= 200 for row in rows)
        if small and near_top and len(pages) >= 5:
            candidates.append({'signature': signature, 'pages': pages, 'count': len(pages),
                               'size': (rows[0]['w'], rows[0]['h']), 'pos': (rows[0]['x'], rows[0]['y'])})
    candidates.sort(key=lambda row: -row['count'])
    print('矢量 logo 候选：%d 组' % len(candidates))
    for row in candidates[:10]:
        print('  %s  %d 页  %dx%d @ (%d,%d)' % (row['signature'], row['count'], row['size'][0],
                                                 row['size'][1], row['pos'][0], row['pos'][1]))
    (LIB / 'logo-vector-candidates.json').write_text(json.dumps(candidates, ensure_ascii=False, indent=1), encoding='utf-8')

    if not args.apply or not candidates:
        print('（未删除）' if not args.apply else '无命中，未修改')
        return

    signatures = {row['signature'] for row in candidates}
    shutil.copy2(DECK, DECK.with_suffix('.pptx.before-logo2'))
    removed = 0
    for slide in prs.slides:
        for shape in list(walk(slide.shapes)):
            element = shape._element
            if element.tag != qn('p:sp'):
                continue
            geometry = element.find('.//' + qn('a:custGeom'))
            if geometry is None:
                continue
            if hashlib.sha1(geometry.xml.encode('utf-8')).hexdigest()[:12] in signatures:
                element.getparent().remove(element)
                removed += 1
    prs.save(str(DECK))
    print('已删除矢量 logo %d 个' % removed)


if __name__ == '__main__':
    main()
