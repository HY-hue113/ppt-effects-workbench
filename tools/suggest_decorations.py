# -*- coding: utf-8 -*-
"""给 22 个版式自动建议「装饰 / 占位」：灰块被内容槽位盖住的多半是占位，露在外面的才是装饰。

只读：默认只输出建议 JSON，不改效果库里的 slots-22.json。
确认后用 --write 才把建议的“装饰”写进库（会先备份）。

用法：
  python tools/suggest_decorations.py [--json OUT] [--write]
"""
import os
import argparse
import json
import shutil
from pathlib import Path

PX = 9525.0
LIB = Path(os.environ.get('PPT_EFFECTS_LIB') or r'D:/DSH效果库/ppt-effects')
LAYOUT_DECK = LIB / 'layout-tools' / 'reference' / '版式库-参考件-22页.pptx'
SLOTS_FILE = LIB / 'layout-tools' / 'slots-22.json'
WORKSPACE = Path(__file__).resolve().parent.parent.parent

CONTENT_ROLES = ('图形框', '文框', '标题', '导航')


def rect_of(slot):
    return (float(slot.get('x') or 0), float(slot.get('y') or 0),
            float(slot.get('w') or 0), float(slot.get('h') or 0))


def shape_rect(shape):
    return (float(shape.left) / PX, float(shape.top) / PX,
            float(shape.width) / PX, float(shape.height) / PX)


def inter_area(a, b):
    left = max(a[0], b[0])
    top = max(a[1], b[1])
    right = min(a[0] + a[2], b[0] + b[2])
    bottom = min(a[1] + a[3], b[1] + b[3])
    if right <= left or bottom <= top:
        return 0.0
    return (right - left) * (bottom - top)


def is_gray(shape):
    """灰/浅灰实色形状；渐变视为背景装饰（返回 'gradient' 便于单独标记）。"""
    try:
        if getattr(shape, 'has_text_frame', False) and shape.text_frame.text.strip():
            return False
        if getattr(shape, 'shape_type', None) == 13:
            return False
        # 组合形状（GROUP=6）：整块当灰块处理（内部子形状无法单独换色，但可整体删/留）
        if getattr(shape, 'shape_type', None) == 6:
            return True
        fill = shape.fill
        if fill.type is not None and 'GRADIENT' in str(fill.type):
            return 'gradient'
        if fill.type is None or 'SOLID' not in str(fill.type):
            return False
        hex_value = str(fill.fore_color.rgb)
        r, g, b = int(hex_value[0:2], 16), int(hex_value[2:4], 16), int(hex_value[4:6], 16)
        if max(r, g, b) - min(r, g, b) > 12:
            return False
        lum = (r + g + b) / 3.0
        if not (0x88 <= lum <= 0xfd):
            return False
        return (float(shape.width) / PX) * (float(shape.height) / PX) >= 0.0008 * 1280 * 720
    except Exception:
        return False


def iou(a, b):
    inter = inter_area(a, b)
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0


def shape_outline(shape, max_points=80):
    """取形状的真实轮廓（自由曲线按 path 点转换到页面坐标；普通形状退化为四角）。"""
    from pptx.oxml.ns import qn
    try:
        left = float(shape.left) / PX
        top = float(shape.top) / PX
        width = float(shape.width) / PX
        height = float(shape.height) / PX
    except Exception:
        return []
    try:
        paths = shape._element.findall('.//' + qn('a:path'))
    except Exception:
        paths = []
    for path in paths:
        try:
            path_w = float(path.get('w') or 0)
            path_h = float(path.get('h') or 0)
        except Exception:
            continue
        if path_w <= 0 or path_h <= 0:
            continue
        pts = path.findall('.//' + qn('a:pt'))
        if len(pts) < 3:
            continue
        step = max(1, len(pts) // max_points)
        outline = []
        for index in range(0, len(pts), step):
            node = pts[index]
            try:
                x = float(node.get('x') or 0) / path_w * width + left
                y = float(node.get('y') or 0) / path_h * height + top
            except Exception:
                continue
            outline.append([round(x, 1), round(y, 1)])
        if len(outline) >= 3:
            return outline
    return [[round(left, 1), round(top, 1)], [round(left + width, 1), round(top, 1)],
            [round(left + width, 1), round(top + height, 1)], [round(left, 1), round(top + height, 1)]]


def suggest_for_page(prs, page_index, slots):
    slide = prs.slides[page_index - 1]
    content = [rect_of(slot) for slot in slots if slot.get('role') in CONTENT_ROLES]
    items = []
    for shape_index, shape in enumerate(slide.shapes):
        kind = is_gray(shape)
        if not kind:
            continue
        rect = shape_rect(shape)
        outline = shape_outline(shape)
        best_iou = 0.0
        best_slot_area = 0.0
        for slot_rect in content:
            value = iou(rect, slot_rect)
            if value > best_iou:
                best_iou = value
                best_slot_area = max(1.0, slot_rect[2] * slot_rect[3])
        # 规则：和某个内容槽位几乎重合（IoU≥0.55）才是占位；对不上就是装饰底板。
        if kind == 'gradient':
            verdict = '装饰'
        elif best_iou >= 0.55:
            verdict = '占位'
        elif best_iou >= 0.30:
            verdict = '待定'
        else:
            verdict = '装饰'
        hex_value = ''
        if kind != 'gradient':
            try:
                hex_value = str(shape.fill.fore_color.rgb)
            except Exception:
                hex_value = ''
        items.append({
            'index': shape_index,
            'hex': hex_value,
            'name': str(getattr(shape, 'name', '') or ''),
            'x': round(rect[0], 1), 'y': round(rect[1], 1),
            'w': round(rect[2], 1), 'h': round(rect[3], 1),
            'outline': outline,
            'iou': round(best_iou, 3),
            'fill': kind if kind == 'gradient' else 'solid',
            'suggestion': verdict,
        })
    return items


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--json', default=str(WORKSPACE / 'free' / 'deco-suggestions.json'))
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()

    from pptx import Presentation
    prs = Presentation(str(LAYOUT_DECK))
    data = json.loads(SLOTS_FILE.read_text(encoding='utf-8'))
    report = {'deck': str(LAYOUT_DECK), 'pages': []}
    totals = {'装饰': 0, '占位': 0, '待定': 0}

    for page in data.get('pages') or []:
        index = int(page.get('page') or 0)
        if not (1 <= index <= len(prs.slides)):
            continue
        slots = page.get('slots') or []
        items = suggest_for_page(prs, index, slots)
        for item in items:
            totals[item['suggestion']] = totals.get(item['suggestion'], 0) + 1
        report['pages'].append({'page': index, 'items': items})
        deco = sum(1 for item in items if item['suggestion'] == '装饰')
        holder = sum(1 for item in items if item['suggestion'] == '占位')
        maybe = sum(1 for item in items if item['suggestion'] == '待定')
        print('p%02d  灰块 %2d → 装饰 %2d / 占位 %2d / 待定 %2d' % (index, len(items), deco, holder, maybe))

    print('合计：装饰 %d，占位 %d，待定 %d' % (totals['装饰'], totals['占位'], totals['待定']))
    # 顺带导出一份“每页灰块清单”，给面板的批量选择器用（只读数据，不进效果库）
    blocks = {}
    for row in report['pages']:
        blocks['p%02d' % row['page']] = [
            {'index': item.get('index'), 'hex': item.get('hex') or '', 'name': item.get('name') or '',
             'x': item['x'], 'y': item['y'], 'w': item['w'], 'h': item['h'],
             'outline': item.get('outline') or [],
             'fill': item.get('fill') or 'solid', 'iou': item.get('iou', 0)}
            for item in row['items']
        ]
    gray_path = Path(__file__).resolve().parent.parent / 'data' / 'gray-blocks.json'
    gray_path.parent.mkdir(parents=True, exist_ok=True)
    gray_path.write_text(json.dumps({'pages': blocks}, ensure_ascii=False), encoding='utf-8')
    print('灰块清单：', gray_path)

    out = Path(args.json)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print('建议已写入：', out)

    if args.write:
        backup = SLOTS_FILE.with_suffix('.json.bak')
        shutil.copy2(SLOTS_FILE, backup)
        for page in data.get('pages') or []:
            index = int(page.get('page') or 0)
            suggestion = next((row for row in report['pages'] if row['page'] == index), None)
            if not suggestion:
                continue
            slots = page.setdefault('slots', [])
            existing = {(round(float(s.get('x') or 0)), round(float(s.get('y') or 0))) for s in slots}
            for item in suggestion['items']:
                if item['suggestion'] != '装饰':
                    continue
                key = (round(item['x']), round(item['y']))
                if key in existing:
                    continue
                slots.append({
                    'role': '装饰', 'x': item['x'], 'y': item['y'], 'w': item['w'], 'h': item['h'],
                    'from': 'auto-suggest',
                })
        SLOTS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
        print('已写回 slots-22.json（备份：%s）' % backup)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
