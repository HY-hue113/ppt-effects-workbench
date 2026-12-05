# -*- coding: utf-8 -*-
"""生成「我的版式」缩略图 PNG：底图 + 占位盖白 + 保留灰块（调深可见） + 槽位虚线框。

用法：python render_layout_thumb.py <layoutId> <outPng>
"""
import json
import os
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw

LIBRARY = Path(os.environ.get('PPT_EFFECTS_LIB') or r'D:/DSH效果库/ppt-effects')
STORE = Path(os.path.expanduser('~')) / '.dsh' / 'ppt-effects-workbench' / 'layouts' / 'layouts.json'
GRAY = Path(__file__).resolve().parent.parent / 'data' / 'gray-blocks.json'

ROLE_COLORS = {
    '标题': (195, 174, 83),
    '文框': (47, 118, 184),
    '图形框': (1, 111, 53),
    '导航': (128, 48, 139),
    '页脚': (119, 119, 119),
}
DEFAULT_THICK = '#bfbfbf'   # 近白块在预览里统一调到这个深度


def load_layout(layout_id):
    data = json.loads(STORE.read_text(encoding='utf-8'))
    for item in data.get('layouts') or []:
        if str(item.get('id')) == layout_id:
            return item
    return None


def mark_for(block, marks):
    # 优先按形状序号匹配（编辑器导出的新数据带 index）
    for m in marks:
        if m.get('index') is not None and block.get('index') is not None and int(m['index']) == int(block['index']):
            return m.get('mark', '')
    area = max(1.0, block['w'] * block['h'])
    best = ''
    best_key = (0.0, 0.0)
    for m in marks:
        ix = max(0.0, min(block['x'] + block['w'], m['x'] + m['w']) - max(block['x'], m['x']))
        iy = max(0.0, min(block['y'] + block['h'], m['y'] + m['h']) - max(block['y'], m['y']))
        inter = ix * iy
        if inter <= 0:
            continue
        ratio = inter / area
        key = (round(ratio, 4), -max(1.0, m['w'] * m['h']))
        if key > best_key:
            best_key = key
            best = m.get('mark', '')
    return best if best_key[0] >= 0.5 else ''


def dash_polyline(draw, pts, color, width=2, dash=6, gap=4):
    """沿任意折线画虚线（6/4 节奏）。"""
    rgba = color + (255,) if len(color) == 3 else color
    step = dash + gap
    carry = 0.0          # 当前位置在 dash/gap 周期里的偏移
    for index in range(len(pts)):
        a = pts[index]
        b = pts[(index + 1) % len(pts)]
        seg = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5
        if seg <= 0:
            continue
        pos = 0.0
        while pos < seg:
            phase = (carry + pos) % step
            on = phase < dash
            remain = (dash - phase) if on else (step - phase)
            end = min(pos + remain, seg)
            if on:
                t0, t1 = pos / seg, end / seg
                draw.line([(a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0),
                           (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)],
                          fill=rgba, width=width)
            pos = end
        carry = (carry + seg) % step


def slot_polygon(slot, samples=14):
    """按 points + curves 采样出闭合多边形（二次贝塞尔），没有就用矩形。"""
    pts = slot.get('points') or []
    if len(pts) < 3:
        x, y, w, h = slot['x'], slot['y'], slot['w'], slot['h']
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    curves = slot.get('curves') or []
    out = []
    for index in range(len(pts)):
        a = (float(pts[index]['x']), float(pts[index]['y']))
        b = (float(pts[(index + 1) % len(pts)]['x']), float(pts[(index + 1) % len(pts)]['y']))
        out.append(a)
        control = curves[index] if index < len(curves) else None
        if control and 'x' in control and 'y' in control:
            cx, cy = float(control['x']), float(control['y'])
            for step in range(1, samples):
                t = step / samples
                x = (1 - t) ** 2 * a[0] + 2 * (1 - t) * t * cx + t * t * b[0]
                y = (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * cy + t * t * b[1]
                out.append((x, y))
    return out


def layout_pictures(base):
    """取原版式页里的图片：[(index, x, y, w, h, blob), ...]，按图层顺序。"""
    from pptx import Presentation
    from pptx.oxml.ns import qn
    deck = LIBRARY / 'layout-tools' / 'reference' / '版式库-参考件-22页.pptx'
    if not deck.exists():
        return []
    index = int(str(base).lower().replace('p', '')) - 1
    prs = Presentation(str(deck))
    if index < 0 or index >= len(prs.slides):
        return []
    out = []
    for order, shape in enumerate(prs.slides[index].shapes):
        try:
            if shape._element.tag != qn('p:pic'):
                continue
            out.append((order,
                        float(shape.left) / 9525.0, float(shape.top) / 9525.0,
                        float(shape.width) / 9525.0, float(shape.height) / 9525.0,
                        shape.image.blob))
        except Exception:
            continue
    return out


def outline_of(block):
    pts = block.get('outline') or []
    if len(pts) >= 3:
        return [(float(p[0]), float(p[1])) for p in pts]
    x, y, w, h = block['x'], block['y'], block['w'], block['h']
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def fill_of(block):
    hex_value = str(block.get('hex') or '')
    if not re.match(r'^[0-9a-fA-F]{6}$', hex_value):
        return '#d9d9d9'
    r = int(hex_value[0:2], 16)
    g = int(hex_value[2:4], 16)
    b = int(hex_value[4:6], 16)
    if (r + g + b) / 3 > 0xE0:
        return DEFAULT_THICK
    return '#' + hex_value


def render(layout_id, out_path):
    item = load_layout(layout_id)
    if item is None:
        raise SystemExit('layout not found: ' + layout_id)
    base = str(item.get('base') or '')
    canvas = Image.new('RGB', (1280, 720), 'white')
    base_png = LIBRARY / 'layout-tools' / 'preview' / (base.lower() + '.png')
    if re.match(r'^p\d{1,2}$', base, re.I) and base_png.exists():
        canvas.paste(Image.open(base_png).convert('RGB').resize((1280, 720)), (0, 0))

    gray_data = json.loads(GRAY.read_text(encoding='utf-8'))
    blocks = (gray_data.get('pages') or {}).get(base.lower()) or []
    marks = item.get('gray') or []
    draw = ImageDraw.Draw(canvas, 'RGBA')

    for block in blocks:
        if mark_for(block, marks) == '占位':
            draw.polygon(outline_of(block), fill=(255, 255, 255, 255))
    for block in blocks:
        if mark_for(block, marks) == '占位':
            continue
        pts = outline_of(block)
        draw.polygon(pts, fill=fill_of(block), outline=(150, 150, 150, 255))
        draw.line(pts + [pts[0]], fill=(150, 150, 150, 255), width=1)

    # 原版式里的图片：按原位置贴回（盖住被涂白的区域，保证图片不丢）
    import io as _io
    for _order, px, py, pw, ph, blob in layout_pictures(base):
        try:
            pic = Image.open(_io.BytesIO(blob)).convert('RGBA')
            pic = pic.resize((max(1, int(round(pw))), max(1, int(round(ph)))))
            canvas.paste(pic, (int(round(px)), int(round(py))), pic)
        except Exception:
            continue

    # 槽位框：半透明填充（13%）+ 角色色虚线 + 左上角标签，形状按 points/curves 走
    font = None
    for candidate in ('C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/simhei.ttf'):
        try:
            from PIL import ImageFont
            font = ImageFont.truetype(candidate, 15)
            break
        except Exception:
            continue
    # 标记自身的轮廓（编辑器导出的 points / 矩形），保证拖动、改边、拉曲度都能反映出来
    def mark_polygon(m, samples=14):
        pts = m.get('points') or []
        if len(pts) >= 3:
            base = [(float(p[0]), float(p[1])) for p in pts]
            curves = m.get('curves') or []
            if not curves:
                return base
            out = []
            for i, a in enumerate(base):
                out.append(a)
                b = base[(i + 1) % len(base)]
                c = curves[i] if i < len(curves) else None
                if c:
                    cx, cy = float(c[0]), float(c[1])
                    for step in range(1, samples):
                        t2 = step / samples
                        x = (1 - t2) ** 2 * a[0] + 2 * (1 - t2) * t2 * cx + t2 * t2 * b[0]
                        y = (1 - t2) ** 2 * a[1] + 2 * (1 - t2) * t2 * cy + t2 * t2 * b[1]
                        out.append((x, y))
            return out
        w = float(m.get('w') or 0)
        h = float(m.get('h') or 0)
        return [(m['x'], m['y']), (m['x'] + w, m['y']),
                (m['x'] + w, m['y'] + h), (m['x'], m['y'] + h)]

    # 装饰标记：按自身轮廓填中灰（保证拖动/放大后的装饰框可见）
    for m in marks:
        if m.get('mark') != '装饰':
            continue
        poly = mark_polygon(m)
        if len(poly) < 3:
            continue
        draw.polygon(poly, fill=(191, 191, 191, 255))
        draw.line(poly + [poly[0]], fill=(150, 150, 150, 255), width=1)

    for m in marks:
        if m.get('mark') != '占位':
            continue
        draw.polygon(mark_polygon(m), fill=(255, 255, 255, 255))

    # 未标的手动选区：只画虚线轮廓，提示“这块没设状态”
    for m in marks:
        if m.get('mark') not in (None, '', '未标'):
            continue
        poly = mark_polygon(m)
        if len(poly) < 3:
            continue
        draw.line(poly + [poly[0]], fill=(102, 112, 133, 255), width=2)

    # 标记矩形里“没有匹配到灰块”的部分：按矩形直接呈现（这样改过尺寸/位置的框也能看到）
    matched = set()
    for index, block in enumerate(blocks):
        mark = mark_for(block, marks)
        if mark:
            matched.add(index)
    for m in marks:
        w = float(m.get('w') or 0)
        h = float(m.get('h') or 0)
        if w <= 0 or h <= 0:
            continue
        hit = any(mark_for(block, [m]) for block in blocks
                  if abs(block['x'] - m['x']) < 6 and abs(block['y'] - m['y']) < 6)
        if hit:
            continue
        box = [(m['x'], m['y']), (m['x'] + w, m['y']),
               (m['x'] + w, m['y'] + h), (m['x'], m['y'] + h)]
        if m.get('mark') == '占位':
            draw.polygon(box, fill=(255, 255, 255, 255))
        else:
            draw.polygon(box, fill=(191, 191, 191, 255), outline=(150, 150, 150, 255))

    for slot in item.get('slots') or []:
        color = ROLE_COLORS.get(slot.get('role'), (119, 119, 119))
        polygon = slot_polygon(slot)
        draw.polygon(polygon, fill=color + (34,))
        dash_polyline(draw, polygon, color, width=2, dash=6, gap=4)
        if font is not None:
            draw.text((max(2, float(slot['x']) + 4), max(2, float(slot['y']) + 2)),
                      str(slot.get('role') or ''), fill=color, font=font)

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    return out


if __name__ == '__main__':
    if len(sys.argv) < 3:
        raise SystemExit('usage: render_layout_thumb.py <layoutId> <outPng>')
    print(render(sys.argv[1], sys.argv[2]))
