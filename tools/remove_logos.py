# -*- coding: utf-8 -*-
"""logo 剔除：识别“小尺寸 + 靠上 + 多页重复”的图片，从参考件里删除。"""
import argparse
import hashlib
import json
import shutil
from collections import Counter, defaultdict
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
    seen = defaultdict(list)
    for index, slide in enumerate(prs.slides, start=1):
        for shape in walk(slide.shapes):
            if shape._element.tag != qn('p:pic'):
                continue
            try:
                blob = shape.image.blob
            except Exception:
                continue
            digest = hashlib.sha1(blob).hexdigest()[:12]
            w = float(shape.width or 0) / PX
            h = float(shape.height or 0) / PX
            top = float(shape.top or 0) / PX
            left = float(shape.left or 0) / PX
            seen[digest].append({'page': index, 'w': round(w), 'h': round(h),
                                 'x': round(left), 'y': round(top)})

    candidates = []
    for digest, rows in seen.items():
        pages = sorted({row['page'] for row in rows})
        small = all(row['w'] <= 320 and row['h'] <= 160 for row in rows)
        near_top = all(row['y'] <= 180 for row in rows)
        if small and near_top and len(pages) >= 5:
            candidates.append({'hash': digest, 'pages': pages, 'count': len(pages),
                               'size': (rows[0]['w'], rows[0]['h']), 'pos': (rows[0]['x'], rows[0]['y'])})

    candidates.sort(key=lambda row: -row['count'])
    print('候选 logo：%d 组' % len(candidates))
    for row in candidates[:12]:
        print('  %s  %d 页  %dx%d @ (%d,%d)' % (row['hash'], row['count'], row['size'][0],
                                                 row['size'][1], row['pos'][0], row['pos'][1]))
    (LIB / 'logo-candidates.json').write_text(json.dumps(candidates, ensure_ascii=False, indent=1), encoding='utf-8')

    if not args.apply:
        print('（未加 --apply，只报告不删除）')
        return

    hashes = {row['hash'] for row in candidates}
    if not hashes:
        print('没有命中，未修改')
        return
    shutil.copy2(DECK, DECK.with_suffix('.pptx.before-logo'))
    removed = 0
    for slide in prs.slides:
        for shape in list(walk(slide.shapes)):
            if shape._element.tag != qn('p:pic'):
                continue
            try:
                digest = hashlib.sha1(shape.image.blob).hexdigest()[:12]
            except Exception:
                continue
            if digest in hashes:
                shape._element.getparent().remove(shape._element)
                removed += 1
    prs.save(str(DECK))
    print('已删除 logo 图片 %d 个' % removed)


if __name__ == '__main__':
    main()
