# -*- coding: utf-8 -*-
"""版式学习第二步：角色判定（标题/小标题/正文/序号）+ 槽位抽取。

用法：python learn_slots.py <intake.json> --out <layouts.json> [--deck <pptx>]
"""
import argparse
import json
import re
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn

ROLE_HINTS = [
    ('标题', ('标题', 'title', '篇名', '大标题')),
    ('小标题', ('副标题', 'subtitle', '小标题', 'caption', '标签')),
]
NUMERIC = re.compile(r'^[0-9０-９\s\.\-—、%％]+$|^[①-⑳]$')


def text_of(shape):
    try:
        return shape.text_frame.text.strip()
    except Exception:
        return ''


def font_size(shape):
    sizes = []
    for element in [shape] + (list(shape.shapes) if shape._element.tag == qn('p:grpSp') else []):
        if not getattr(element, 'has_text_frame', False):
            continue
        for para in element.text_frame.paragraphs:
            for run in para.runs:
                if run.font.size:
                    sizes.append(run.font.size.pt)
    return max(sizes) if sizes else None


def is_round(shape):
    try:
        if shape.shape_type is None:
            return False
        auto = str(shape.shape_type)
        if 'OVAL' in auto or '椭圆' in (shape.name or ''):
            return True
        w = float(shape.width) or 1
        h = float(shape.height) or 1
        return 0.85 <= w / h <= 1.18
    except Exception:
        return False


def walk_shapes(shapes):
    for shape in shapes:
        yield shape
        try:
            if shape._element.tag == qn('p:grpSp'):
                yield from walk_shapes(shape.shapes)
        except Exception:
            continue


def cluster_single_chars(entries, gap=70, tol=12):
    """把相邻的单字（逐字排布的艺术字）聚成一组。返回 [(members, union_box)]。"""
    singles = [(size, shape, text_of(shape)) for size, _len, shape, _top in entries
               if len(text_of(shape)) <= 2]
    singles.sort(key=lambda item: (round(float(item[1].top) / tol), float(item[1].left)))
    clusters = []
    used = set()
    for index, (size, shape, text) in enumerate(singles):
        if id(shape) in used:
            continue
        group = [(size, shape, text)]
        used.add(id(shape))
        last = shape
        for other_size, other_shape, other_text in singles[index + 1:]:
            if id(other_shape) in used:
                continue
            if abs(float(other_shape.top) - float(last.top)) > tol:
                continue
            distance = float(other_shape.left) - (float(last.left) + float(last.width))
            if 0 <= distance <= gap:
                group.append((other_size, other_shape, other_text))
                used.add(id(other_shape))
                last = other_shape
        if len(group) >= 2:
            left = min(float(item[1].left) for item in group)
            top = min(float(item[1].top) for item in group)
            right = max(float(item[1].left) + float(item[1].width) for item in group)
            bottom = max(float(item[1].top) + float(item[1].height) for item in group)
            clusters.append((group, (left, top, right - left, bottom - top)))
    return clusters


def assign_roles(entries):
    """entries: [(size, len, shape, is_top)]，返回 [(shape, role)]。"""
    if not entries:
        return []
    ordered = sorted(entries, key=lambda item: (-item[0], -item[1]))
    biggest = ordered[0][0] or 0
    roles = {}
    # 1) 标题：每页只给一个——字号最大的那处
    title_shape = ordered[0][2]
    roles[id(title_shape)] = '标题'
    for size, length, shape, is_top in ordered[1:]:
        text = text_of(shape)
        if is_round(shape) and len(text) <= 3:
            role = '序号'
        elif NUMERIC.match(text) and len(text) <= 3:
            role = '序号'
        else:
            width = float(shape.width or 1)
            height = float(shape.height or 1)
            if height and width / height >= 3 and height <= 110 and len(text) <= 12:
                role = '标签'
            elif biggest and size >= biggest * 0.55 and len(text) <= 30:
                role = '小标题'
            elif len(text) <= 12 and size and biggest and size >= biggest * 0.45:
                role = '小标题'
            elif not size and len(text) <= 10:
                role = '小标题'      # 字号继承（None）的短文本，多为卡片标题
            else:
                role = '正文'
        roles[id(shape)] = role
    # 顶层“副标题/标题”名字优先纠正
    for size, length, shape, is_top in ordered:
        name = (getattr(shape, 'name', '') or '').lower()
        if any(hint.lower() in name for hint in ('副标题', 'subtitle')):
            roles[id(shape)] = '小标题'
    return [(item[2], roles[id(item[2])]) for item in ordered]


def is_art_text(shape):
    """竖排 / 旋转 / 逐字排布：整帧当一个整体，不做逐 run 替换。"""
    try:
        body = shape.text_frame._txBody.find(qn('a:bodyPr'))
        if body is not None and body.get('vert') not in (None, 'horz'):
            return True
    except Exception:
        pass
    try:
        rot = shape._element.find('.//' + qn('a:xfrm'))
        if rot is not None and (rot.get('rot') or '0') not in ('0',):
            return True
    except Exception:
        pass
    try:
        text = shape.text_frame.text.strip()
        runs = [run for para in shape.text_frame.paragraphs for run in para.runs]
        if len(runs) >= 2 and all(len(run.text.strip()) <= 1 for run in runs if run.text.strip()):
            return True
        if len(text) <= 6 and len(runs) >= 2:
            return True
    except Exception:
        pass
    return False


def replace_frame_text(shape, label):
    """整帧替换为占位词，尽量保留首个 run 的字号/字体。"""
    frame = shape.text_frame
    size = None
    name = None
    bold = None
    for para in frame.paragraphs:
        for run in para.runs:
            if run.text.strip():
                if run.font.size:
                    size = run.font.size
                if run.font.name:
                    name = run.font.name
                bold = run.font.bold
                break
        if size or name:
            break
    frame.text = label
    for para in frame.paragraphs:
        for run in para.runs:
            if size:
                run.font.size = size
            if name:
                run.font.name = name
            if bold is not None:
                run.font.bold = bold


def extract_only(slide):
    """只抽槽位，不改文字（用于用户已手调过的 deck）。"""
    entries = []
    top_ids = set(id(shape) for shape in slide.shapes)
    for shape in walk_shapes(slide.shapes):
        if not getattr(shape, 'has_text_frame', False):
            continue
        text = text_of(shape)
        if not text:
            continue
        entries.append((font_size(shape) or 0, len(text), shape, id(shape) in top_ids))
    slots = []
    for shape, role in assign_roles(entries):
        size = font_size(shape) or 0
        slots.append({'role': role, 'x': round(shape.left / 9525), 'y': round(shape.top / 9525),
                      'w': round(shape.width / 9525), 'h': round(shape.height / 9525),
                      'sizePt': round(size, 1) if size else None})
    return slots


def rewrite(slide):
    """按角色把文字替换成占位词，并返回槽位。"""
    entries = []
    top_ids = set(id(shape) for shape in slide.shapes)
    for shape in walk_shapes(slide.shapes):
        if not getattr(shape, 'has_text_frame', False):
            continue
        text = text_of(shape)
        if not text:
            continue
        entries.append((font_size(shape) or 0, len(text), shape, id(shape) in top_ids))
    entries.sort(key=lambda item: (-item[0], -item[1]))
    biggest = entries[0][0] if entries else 0

    slots = []
    clusters = cluster_single_chars(entries)
    merged_shapes = {}
    for group, (left, top, width, height) in clusters:
        head = group[0][1]
        merged_shapes[id(head)] = (left, top, width, height, [item[1] for item in group])

    assigned = assign_roles(entries)
    if assigned and all(role != '标题' for _shape, role in assigned):
        # 整页都是艺术字时，最大的那处仍当标题（文字保持原样）
        head = assigned[0][0]
        assigned = [(shape, ('标题' if shape is head else role)) for shape, role in assigned]
    for shape, role in assigned:
        size = font_size(shape) or 0
        if id(shape) in merged_shapes:
            left, top, width, height, members = merged_shapes[id(shape)]
            for other in members[1:]:
                try:
                    other.text_frame.text = ''
                except Exception:
                    pass
            slots.append({'role': role, 'x': round(left / 9525), 'y': round(top / 9525),
                          'w': round(width / 9525), 'h': round(height / 9525),
                          'sizePt': round(size, 1) if size else None, 'merged': len(members)})
            replace_frame_text(shape, role)
            continue

        box = {'role': role, 'x': round(shape.left / 9525), 'y': round(shape.top / 9525),
               'w': round(shape.width / 9525), 'h': round(shape.height / 9525),
               'sizePt': round(size, 1) if size else None}
        if is_art_text(shape):
            if role != '标题':
                box['role'] = '装饰文字'   # 竖排/旋转/逐字：保留原样（标题位保留）
            slots.append(box)
            continue
        slots.append(box)
        if role != '序号':
            replace_frame_text(shape, role)

    return slots


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('intake')
    parser.add_argument('--out', default='')
    parser.add_argument('--deck', default='')
    parser.add_argument('--no-rewrite', action='store_true')
    args = parser.parse_args()

    intake = json.loads(Path(args.intake).read_text(encoding='utf-8'))
    deck_path = args.deck or intake.get('sanitized') or ''
    if not deck_path:
        guess = Path(args.intake).parent.glob('*.sanitized.pptx')
        deck_path = str(next(guess, ''))
    prs = Presentation(deck_path)

    layouts = []
    for index, slide in enumerate(prs.slides, start=1):
        slots = extract_only(slide) if args.no_rewrite else rewrite(slide)
        decor = 0
        pictures = 0
        for shape in slide.shapes:
            if shape._element.tag == qn('p:pic'):
                pictures += 1
            elif not text_of(shape):
                decor += 1
        layouts.append({
            'slide': index,
            'slots': slots,
            'decorations': decor,
            'pictures': pictures,
            'textShapes': sum(1 for shape in walk_shapes(slide.shapes)
                              if getattr(shape, 'has_text_frame', False) and text_of(shape)),
        })

    # 验收指标：每页槽位覆盖率、标题唯一性、序号数量
    checks = []
    for layout, slide_info in zip(layouts, intake['slides']):
        slide_info['textsRecursive'] = layout['textShapes']
        roles = [slot['role'] for slot in layout['slots']]
        checks.append({
            'slide': layout['slide'],
            'textShapes': layout.get('textShapes') or slide_info['texts'],
            'slots': len(roles),
            'coverage': round(len(roles) / max(1, layout.get('textShapes') or slide_info['texts']), 2),
            'titleCount': roles.count('标题'),
            'numberCount': roles.count('序号'),
            'labelCount': roles.count('标签'),
        })
    summary = {
        'pages': len(checks),
        'avgCoverage': round(sum(item['coverage'] for item in checks) / max(1, len(checks)), 3),
        'slidesWithoutTitle': [item['slide'] for item in checks if item['titleCount'] == 0],
        'slidesMultiTitle': [item['slide'] for item in checks if item['titleCount'] > 1][:20],
        'checks': checks,
    }

    out = Path(args.out) if args.out else Path(args.intake).with_name('layouts.json')
    roles_deck = out.with_name('roles-' + Path(deck_path).stem[:12] + '.pptx')
    prs.save(str(roles_deck))

    out.write_text(json.dumps({'layouts': layouts}, ensure_ascii=False, indent=1), encoding='utf-8')
    out.with_name('validation.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
    print('槽位抽取完成：', out, '页数', len(layouts))
    from collections import Counter
    counter = Counter(slot['role'] for layout in layouts for slot in layout['slots'])
    print('角色统计：', dict(counter))
    print('验收：平均覆盖率 %.2f ｜ 无标题页 %d ｜ 多标题页 %d'
          % (summary['avgCoverage'], len(summary['slidesWithoutTitle']), len(summary['slidesMultiTitle'])))


if __name__ == '__main__':
    main()
