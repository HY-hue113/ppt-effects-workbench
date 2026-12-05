# -*- coding: utf-8 -*-
"""把用户手调结果回写进版式：只复制指定形状的 xfrm（位置/尺寸/旋转/翻转）。

用法： python patch_layout_from_edit.py <源版式> <手调文件> <页号> <形状名>
"""
import sys
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn

HERE = Path(__file__).resolve().parent
PILOT = HERE.parent / 'free' / 'pilot'


def find(slide, name):
    for shape in slide.shapes:
        if shape.name == name:
            return shape
        if shape._element.tag == qn('p:grpSp'):
            for child in shape.shapes:
                if child.name == name:
                    return child
    return None


def main():
    source_path, edit_path, page_no, name = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
    src = Presentation(source_path)
    edit = Presentation(edit_path)
    src_shape = find(src.slides[page_no - 1], name)
    edit_shape = find(edit.slides[0], name)
    if src_shape is None or edit_shape is None:
        raise SystemExit('找不到形状：%s（源=%s 手调=%s）' % (name, src_shape is not None, edit_shape is not None))

    src_xfrm = src_shape._element.find('.//' + qn('a:xfrm'))
    edit_xfrm = edit_shape._element.find('.//' + qn('a:xfrm'))
    before = (src_xfrm.find(qn('a:off')).get('x'), src_xfrm.get('rot'), src_xfrm.get('flipH'))
    for attr in ('rot', 'flipH', 'flipV'):
        if edit_xfrm.get(attr) is None:
            src_xfrm.attrib.pop(attr, None)
        else:
            src_xfrm.set(attr, edit_xfrm.get(attr))
    for tag in ('a:off', 'a:ext'):
        src_node = src_xfrm.find(qn(tag))
        edit_node = edit_xfrm.find(qn(tag))
        if src_node is not None and edit_node is not None:
            src_node.attrib.clear()
            src_node.attrib.update(edit_node.attrib)

    # 同步层级：按手调文件的顶层顺序重排（同名对齐，缺失的追加到末尾）
    src_slide = src.slides[page_no - 1]
    edit_order = [shape.name for shape in edit.slides[0].shapes]
    ranked = []
    for shape in src_slide.shapes:
        rank = edit_order.index(shape.name) if shape.name in edit_order else len(edit_order) + 1
        ranked.append((rank, shape))
    ranked.sort(key=lambda pair: pair[0])
    tree = src_slide.shapes._spTree
    for _rank, shape in ranked:
        tree.remove(shape._element)
    for _rank, shape in ranked:
        tree.append(shape._element)

    after = (src_xfrm.find(qn('a:off')).get('x'), src_xfrm.get('rot'), src_xfrm.get('flipH'))
    src.save(source_path)
    print('已回写 %s：off.x %s → %s ｜ rot %s → %s ｜ flipH %s → %s'
          % (name, before[0], after[0], before[1], after[1], before[2], after[2]))


if __name__ == '__main__':
    main()
