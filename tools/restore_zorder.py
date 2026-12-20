# -*- coding: utf-8 -*-
"""恢复图层顺序（v3）：用 python-pptx 的形状树（带组信息）算绝对坐标，递归重排。"""
import sys
from pathlib import Path
from workbench_paths import resolve_lib

from pptx import Presentation
from pptx.oxml.ns import qn

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import layout_geometry as geo  # noqa: E402

PILOT = HERE.parent / 'free' / 'pilot'
REF = resolve_lib('layout-tools/reference/版式库-参考件-103页.pptx')
SRC = PILOT / 'named-v3-clean.pptx'
OUT = PILOT / 'named-v3-ordered.pptx'


def fp(box):
    return (round(box[0] / 6), round(box[1] / 6), round(box[2] / 6), round(box[3] / 6))


def build_ref_order(slide):
    order = {}
    for index, shape in enumerate(geo.walk(slide.shapes)):
        box = geo.abs_box(shape, getattr(shape, '_parent_group', None))
        order.setdefault(fp(box), index)
    return order


def key_for(shape, ref_order, parent=None):
    best = 10 ** 6
    for leaf in geo.walk([shape]):
        box = geo.abs_box(leaf, getattr(leaf, '_parent_group', None) or parent)
        idx = ref_order.get(fp(box))
        if idx is not None and idx < best:
            best = idx
    return best


def reorder(shapes, ref_order, parent=None):
    """对一组形状（页面或某个组）按参考顺序排序，返回新顺序的元素列表。"""
    pairs = [(key_for(shape, ref_order, parent), shape) for shape in shapes]
    pairs.sort(key=lambda pair: pair[0])
    return [shape for _key, shape in pairs]


def apply(container, shapes):
    """只移动形状元素，保留组必需的两个头部节点（nvGrpSpPr / grpSpPr）。"""
    parent = container._element if hasattr(container, '_element') else container
    for shape in shapes:
        parent.remove(shape._element)
    for shape in shapes:
        parent.append(shape._element)


def main():
    ref = Presentation(str(REF))
    prs = Presentation(str(SRC))
    for page_index, slide in enumerate(prs.slides, start=1):
        ref_order = build_ref_order(ref.slides[page_index - 1])
        ordered = reorder(list(slide.shapes), ref_order)
        apply(slide.shapes, ordered)
        # 递归处理组内
        for shape in ordered:
            if shape._element.tag == qn('p:grpSp'):
                inner = reorder(list(shape.shapes), ref_order, shape)
                apply(shape.shapes, inner)
    prs.save(str(OUT))
    print('写入：', OUT)


if __name__ == '__main__':
    main()
