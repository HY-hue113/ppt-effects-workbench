# -*- coding: utf-8 -*-
"""比较两份 pptx 的差异（逐页）：新增/删除/移动/改尺寸/改文字/改层级。

用法： python compare_pptx.py A.pptx B.pptx
"""
import sys
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn

sys.path.insert(0, str(Path(__file__).resolve().parent))
import layout_geometry as geo  # noqa: E402

TOL = 2.0     # 像素容差


def snapshot(path):
    prs = Presentation(str(path))
    pages = []
    for slide in prs.slides:
        items = []
        for z, shape in enumerate(geo.walk(slide.shapes)):
            box = geo.abs_box(shape, getattr(shape, '_parent_group', None))
            text = shape.text_frame.text.strip() if getattr(shape, 'has_text_frame', False) else ''
            items.append({
                'z': z,
                'name': shape.name,
                'box': tuple(round(v, 1) for v in box),
                'text': text,
                'pic': shape._element.tag == qn('p:pic'),
            })
        pages.append(items)
    return pages


def key(item):
    return (round(item['box'][0] / 3), round(item['box'][1] / 3),
            round(item['box'][2] / 3), round(item['box'][3] / 3))


def compare(a, b):
    print('页数：%d → %d' % (len(a), len(b)))
    for index in range(min(len(a), len(b))):
        left, right = a[index], b[index]
        left_keys = {}
        for item in left:
            left_keys.setdefault(key(item), []).append(item)
        matched = set()
        moved, resized, retyped, added = [], [], [], []
        for item in right:
            bucket = left_keys.get(key(item))
            if bucket:
                old = bucket.pop()
                matched.add(id(old))
                if old['text'] != item['text']:
                    retyped.append((old['name'], old['text'][:16], item['text'][:16]))
            else:
                # 找同名或最近邻，判断是移动还是新增
                near = None
                for old in left:
                    if id(old) in matched:
                        continue
                    if old['name'] == item['name']:
                        near = old
                        break
                if near is None:
                    added.append(item)
                else:
                    matched.add(id(near))
                    dx = item['box'][0] - near['box'][0]
                    dy = item['box'][1] - near['box'][1]
                    dw = item['box'][2] - near['box'][2]
                    dh = item['box'][3] - near['box'][3]
                    if abs(dw) > TOL or abs(dh) > TOL:
                        resized.append((near['name'], near['box'], item['box']))
                    elif abs(dx) > TOL or abs(dy) > TOL:
                        moved.append((near['name'], (round(dx, 1), round(dy, 1))))
                    if near['text'] != item['text']:
                        retyped.append((near['name'], near['text'][:16], item['text'][:16]))
        removed = [item for item in left if id(item) not in matched]
        if added or removed or moved or resized or retyped:
            print('\n--- 第 %d 页 ---' % (index + 1))
            for name, old, new in retyped:
                print('  改文字 %-22s %r → %r' % (name[:22], old, new))
            for name, delta in moved:
                print('  移动   %-22s Δ=%s' % (name[:22], delta))
            for name, old, new in resized:
                print('  改尺寸 %-22s %s → %s' % (name[:22], old, new))
            for item in added:
                print('  新增   %-22s box=%s' % (item['name'][:22], item['box']))
            for item in removed:
                print('  删除   %-22s box=%s' % (item['name'][:22], item['box']))


if __name__ == '__main__':
    a_path, b_path = sys.argv[1], sys.argv[2]
    compare(snapshot(a_path), snapshot(b_path))
