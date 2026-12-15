# -*- coding: utf-8 -*-
"""槽位自检：越界、过小、跨角色重叠。生成前就报，别等看图才发现。

用法：
  python tools/check_slots.py --manifest <清单.json> [--page 1] [--all]
  python tools/check_slots.py --file <slots.json>          # 直接给一个槽位数组

判定：
  越界 / 尺寸过小 → FAIL；跨角色重叠（交集 / 较小面积）≥ 30% → FAIL，10%–30% → WARN。
退出码：0 无 FAIL；1 有 FAIL；2 参数问题
"""
import argparse
import json
import os
from pathlib import Path

PAGE_W, PAGE_H = 1280.0, 720.0
MIN_SIZE = 20.0
FAIL_OVERLAP = 0.30
WARN_OVERLAP = 0.10


def _rect(slot):
    return (float(slot.get('x') or 0), float(slot.get('y') or 0),
            float(slot.get('w') or 0), float(slot.get('h') or 0))


def _inter(a, b):
    left = max(a[0], b[0])
    top = max(a[1], b[1])
    right = min(a[0] + a[2], b[0] + b[2])
    bottom = min(a[1] + a[3], b[1] + b[3])
    if right <= left or bottom <= top:
        return 0.0
    return (right - left) * (bottom - top)


def audit_slots(slots, label=''):
    """返回 {'errors': [...], 'warnings': [...], 'pairs': [...]}。"""
    errors = []
    warnings = []
    pairs = []
    rows = [(index, slot, _rect(slot)) for index, slot in enumerate(slots or [])]
    for index, slot, rect in rows:
        role = slot.get('role') or '?'
        x, y, w, h = rect
        name = '%s#%d(%s)' % (label, index + 1, role) if label else '%s#%d' % (role, index + 1)
        if w <= 0 or h <= 0:
            errors.append({'code': 'zero_size', 'slot': name, 'detail': '宽高为 0（%.0f×%.0f）' % (w, h)})
        elif w < MIN_SIZE or h < MIN_SIZE:
            warnings.append({'code': 'tiny_slot', 'slot': name,
                             'detail': '尺寸过小（%.0f×%.0f）' % (w, h)})
        over = []
        if x < -0.5:
            over.append('左 %.0fpx' % (-x))
        if y < -0.5:
            over.append('上 %.0fpx' % (-y))
        if x + w > PAGE_W + 0.5:
            over.append('右 %.0fpx' % (x + w - PAGE_W))
        if y + h > PAGE_H + 0.5:
            over.append('下 %.0fpx' % (y + h - PAGE_H))
        if over:
            errors.append({'code': 'out_of_page', 'slot': name, 'detail': '超出页面：' + '、'.join(over)})

    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            _, slot_a, rect_a = rows[i]
            _, slot_b, rect_b = rows[j]
            role_a = slot_a.get('role') or '?'
            role_b = slot_b.get('role') or '?'
            if role_a == role_b:
                continue  # 同角色相邻/包含不算问题
            area_a = max(1.0, rect_a[2] * rect_a[3])
            area_b = max(1.0, rect_b[2] * rect_b[3])
            inter = _inter(rect_a, rect_b)
            if inter <= 0:
                continue
            ratio = inter / min(area_a, area_b)
            if ratio < WARN_OVERLAP:
                continue
            item = {
                'code': 'overlap',
                'slots': ['%s#%d(%s)' % (label, i + 1, role_a), '%s#%d(%s)' % (label, j + 1, role_b)],
                'ratio': round(ratio, 3),
                'detail': '覆盖 %.0f%%' % (ratio * 100),
            }
            pairs.append(item)
            if ratio >= FAIL_OVERLAP:
                errors.append(item)
            else:
                warnings.append(item)
    return {'errors': errors, 'warnings': warnings, 'pairs': pairs}


def summary(result):
    errors = result.get('errors') or []
    warnings = result.get('warnings') or []
    if not errors and not warnings:
        return '无越界/重叠'
    parts = []
    if errors:
        parts.append('FAIL %d' % len(errors))
    if warnings:
        parts.append('WARN %d' % len(warnings))
    worst = max([item.get('ratio') or 0 for item in result.get('pairs') or []], default=0)
    if worst:
        parts.append('最大重叠 %.0f%%' % (worst * 100))
    return '，'.join(parts)


def pages_from_manifest(manifest_path):
    manifest = json.loads(Path(manifest_path).read_text(encoding='utf-8'))
    pages = []
    for entry in manifest.get('buildPages') or []:
        pages.append((int(entry.get('index') or len(pages) + 1), entry.get('slotPlan') or []))
    return pages


def classify_shape(shape):
    """把成品形状归成 导航 / 图形框 / 文框；没有文字的版式装饰不算文框（否则会误报重叠）。"""
    try:
        width = float(shape.width) / 9525.0
        height = float(shape.height) / 9525.0
    except Exception:
        return None
    if width >= PAGE_W * 0.9 and height <= 140:
        return '导航'
    if width <= 140 and height >= PAGE_H * 0.9:
        return '导航'
    if getattr(shape, 'shape_type', None) == 13:
        return '图形框'
    xml = ''
    try:
        xml = shape._element.xml
    except Exception:
        pass
    if 'blipFill' in xml or '<a:blip ' in xml:
        return '图形框'
    # useBgFill（幻灯片背景填充）不在这里算图形框：它是装饰性镂空块，
    # 算进去会和压在它上面的标题报「文框被图形框覆盖」的假 FAIL（用户稿实测 4 处）。
    # 这类形状在「图位清点」（slide_carriers.bgFill / image_refs.bgfill）里单独统计。
    if getattr(shape, 'shape_type', None) == 6:
        # 组合：里面有文字才算文框（纯装饰组合跳过）
        try:
            for child in shape.shapes:
                if getattr(child, 'has_text_frame', False) and child.text_frame.text.strip():
                    return '文框'
        except Exception:
            pass
        return None
    if getattr(shape, 'has_text_frame', False):
        try:
            if shape.text_frame.text.strip():
                return '文框'
        except Exception:
            pass
    return None


def _animated_ids(slide):
    """这一页里被动画引用的形状 id（入场/强调动画的 spTgt）。

    动效册的入场动画常把形状先放在画布外再飞进来（016 的「组合 35-39」在 ±735px），
    按静止位置判越界会稳定误报，所以带这类动画的形状跳过越界检查。
    """
    ids = set()
    try:
        xml = slide._element.xml
    except Exception:
        return ids
    if '<p:timing' not in xml:
        return ids
    try:
        import re as _re
        for m in _re.finditer(r'<p:spTgt[^>]*spid="(\d+)"', xml):
            ids.add(int(m.group(1)))
    except Exception:
        pass
    return ids


def audit_deck(pptx_path, slide_numbers=None):
    """成品级检查：形状越界 + 跨角色重叠（比槽位自检更接近肉眼看到的问题）。"""
    from pptx import Presentation
    prs = Presentation(str(pptx_path))
    results = []
    for position, slide in enumerate(prs.slides, start=1):
        if slide_numbers and position not in slide_numbers:
            continue
        items = []
        animated = _animated_ids(slide)
        skipped_anim = 0
        for shape in slide.shapes:
            role = classify_shape(shape)
            if role is None:
                continue
            box = (float(shape.left) / 9525.0, float(shape.top) / 9525.0,
                   float(shape.width) / 9525.0, float(shape.height) / 9525.0)
            items.append((role, box, shape.name, int(shape.shape_id), int(shape.shape_id) in animated))
        errors = []
        warnings = []
        pairs = []
        for role, box, name, shape_id, is_animated in items:
            x, y, w, h = box
            over = []
            if x < -0.5:
                over.append('左 %.0fpx' % (-x))
            if y < -0.5:
                over.append('上 %.0fpx' % (-y))
            if x + w > PAGE_W + 0.5:
                over.append('右 %.0fpx' % (x + w - PAGE_W))
            if y + h > PAGE_H + 0.5:
                over.append('下 %.0fpx' % (y + h - PAGE_H))
            if over:
                if is_animated:
                    skipped_anim += 1
                    warnings.append({'code': 'shape_out_of_page_animated', 'slot': '%s(%s)' % (name, role),
                                     'detail': '带动画，入场位置在画布外（已跳过越界判定）：' + '、'.join(over)})
                else:
                    errors.append({'code': 'shape_out_of_page', 'slot': '%s(%s)' % (name, role),
                                   'detail': '超出页面：' + '、'.join(over)})
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                role_a, box_a, name_a, _id_a, _an_a = items[i]
                role_b, box_b, name_b, _id_b, _an_b = items[j]
                if role_a == role_b or {role_a, role_b} == {'导航'}:
                    continue
                if '导航' in (role_a, role_b):
                    continue
                area_a = max(1.0, box_a[2] * box_a[3])
                area_b = max(1.0, box_b[2] * box_b[3])
                inter = _inter(box_a, box_b)
                if inter <= 0:
                    continue
                ratio = inter / min(area_a, area_b)
                if ratio < WARN_OVERLAP:
                    continue
                pair = {
                    'code': 'shape_overlap',
                    'slots': ['%s(%s)' % (name_a, role_a), '%s(%s)' % (name_b, role_b)],
                    'ratio': round(ratio, 3),
                    'detail': '%s 被 %s 覆盖 %.0f%%' % (role_b, role_a, ratio * 100),
                }
                pairs.append(pair)
                (errors if ratio >= FAIL_OVERLAP else warnings).append(pair)
        results.append({'page': position, 'errors': errors, 'warnings': warnings, 'pairs': pairs})
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--manifest', default='')
    parser.add_argument('--file', default='')
    parser.add_argument('--pptx', default='')
    parser.add_argument('--page', type=int, default=0)
    parser.add_argument('--all', action='store_true')
    args = parser.parse_args()

    if args.pptx:
        if not os.path.exists(args.pptx):
            print('pptx missing:', args.pptx)
            return 2
        numbers = [args.page] if args.page else None
        failed = 0
        for row in audit_deck(args.pptx, numbers):
            pairs = sorted(row['pairs'], key=lambda item: item.get('ratio') or 0, reverse=True)
            out_of_page = [item for item in row['errors'] if item['code'] == 'shape_out_of_page']
            print('第 %d 页：%s' % (row['page'], summary(row)))
            for item in out_of_page[:6]:
                print('    FAIL', item['code'], ' / '.join(item.get('slots') or [item.get('slot')]), item.get('detail'))
            seen = set()
            shown = 0
            for item in pairs:
                key = (item.get('ratio'), tuple(sorted(item.get('slots') or [])))
                if key in seen:
                    continue
                seen.add(key)
                if shown >= 6:
                    break
                level = 'FAIL' if (item.get('ratio') or 0) >= FAIL_OVERLAP else 'WARN'
                print('    %-4s %s %s' % (level, ' / '.join(item.get('slots') or []), item.get('detail')))
                shown += 1
            if row['errors']:
                failed += 1
        return 0 if failed == 0 else 1

    if args.file:
        data = json.loads(Path(args.file).read_text(encoding='utf-8'))
        slots = data.get('slotPlan') if isinstance(data, dict) else data
        result = audit_slots(slots or [], '')
        for item in result['errors']:
            print('FAIL', item['code'], item.get('slot') or item.get('slots'), item.get('detail'))
        for item in result['warnings']:
            print('WARN', item['code'], item.get('slot') or item.get('slots'), item.get('detail'))
        print('结果：', summary(result))
        return 0 if not result['errors'] else 1

    if not args.manifest or not os.path.exists(args.manifest):
        print('需要 --manifest 或 --file')
        return 2

    pages = pages_from_manifest(args.manifest)
    if args.page:
        pages = [row for row in pages if row[0] == args.page]
    failed = 0
    for index, slots in pages:
        result = audit_slots(slots, '第%d页' % index)
        print('第 %d 页：%d 个槽位 → %s' % (index, len(slots), summary(result)))
        for item in result['errors']:
            print('    FAIL', item['code'], item.get('slot') or ' / '.join(item.get('slots') or []), item.get('detail'))
        for item in result['warnings']:
            print('    WARN', item['code'], item.get('slot') or ' / '.join(item.get('slots') or []), item.get('detail'))
        if result['errors']:
            failed += 1
    print('页数:', len(pages), '有问题的页:', failed)
    return 0 if failed == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
