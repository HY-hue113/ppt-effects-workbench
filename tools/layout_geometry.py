# -*- coding: utf-8 -*-
"""版式几何工具：组内绝对坐标、图片识别（含填充图）、卡片减图后的文字区。

这三个能力是按名引擎此前失败的两个根因（组内坐标未换算、背景/填充图未识别）的修正。
"""
from pathlib import Path

from pptx.oxml.ns import qn

PX = 9525


def walk(shapes, parent=None):
    for shape in shapes:
        tag = shape._element.tag
        if tag == qn('p:grpSp'):
            shape._parent_group = parent        # 关键：嵌套组也要记住自己的父组
            for child in walk(shape.shapes, shape):
                yield child
            continue
        shape._parent_group = parent
        yield shape


def abs_box(shape, parent=None):
    """返回形状的页面坐标 (x, y, w, h)，组内子对象按组变换换算。"""
    left = float(shape.left or 0)
    top = float(shape.top or 0)
    width = float(shape.width or 0)
    height = float(shape.height or 0)
    node = parent
    guard = 0
    while node is not None and guard < 8:      # 支持多层嵌套组
        xfrm = node._element.grpSpPr.xfrm
        ch_off_x, ch_off_y = float(xfrm.chOff.x), float(xfrm.chOff.y)
        ch_ext_x, ch_ext_y = float(xfrm.chExt.cx), float(xfrm.chExt.cy)
        sx = float(node.width) / ch_ext_x if ch_ext_x else 1.0
        sy = float(node.height) / ch_ext_y if ch_ext_y else 1.0
        left = float(node.left) + (left - ch_off_x) * sx
        top = float(node.top) + (top - ch_off_y) * sy
        width *= sx
        height *= sy
        node = getattr(node, '_parent_group', None)
        guard += 1
    return (left / PX, top / PX, width / PX, height / PX)


def is_picture_shape(shape):
    """是否为图片：p:pic，或是带 blipFill 的形状（图片填充）。"""
    if shape._element.tag == qn('p:pic'):
        return True
    return shape._element.find('.//' + qn('a:blipFill')) is not None


def media_boxes(shapes):
    out = []
    for shape in walk(shapes):
        if not is_picture_shape(shape):
            continue
        parent = getattr(shape, '_parent_group', None)
        box = abs_box(shape, parent)
        if box[2] >= 80 and box[3] >= 80:
            out.append(box)
    return out


def overlap_area(a, b):
    left, top = max(a[0], b[0]), max(a[1], b[1])
    right = min(a[0] + a[2], b[0] + b[2])
    bottom = min(a[1] + a[3], b[1] + b[3])
    return max(0.0, right - left) * max(0.0, bottom - top)


def text_rects(card, medias):
    """把卡片切成上/下/左/右四块，避让图片，返回可用文字区列表（按面积降序）。"""
    cx, cy, cw, ch = card
    rects = []
    for box in medias:
        if overlap_area(card, box) <= 0:
            continue
        mx, my, mw, mh = box
        if my - cy >= 100:
            rects.append([cx, cy, cw, my - cy - 8])
        if cy + ch - (my + mh) >= 100:
            rects.append([cx, my + mh + 8, cw, cy + ch - (my + mh) - 8])
        if mx - cx >= 180:
            rects.append([cx, cy, mx - cx - 10, ch])
        if cx + cw - (mx + mw) >= 180:
            rects.append([mx + mw + 10, cy, cx + cw - (mx + mw) - 10, ch])
    if not rects:
        return [[cx, cy, cw, ch]]
    unique = []
    for rect in rects:
        if rect[2] >= 180 and rect[3] >= 100 and rect not in unique:
            unique.append(rect)
    unique.sort(key=lambda r: r[2] * r[3], reverse=True)
    return unique or [[cx, cy, cw, ch]]
