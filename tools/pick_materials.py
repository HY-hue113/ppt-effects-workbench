# -*- coding: utf-8 -*-
"""搭建第二步的素材选择：按页型/槽位比例自动挑 标题 / 文框 / 导航 素材。

用法：
  python pick_materials.py --plan plan.json [--out materials.json] [--nav yes|no]
  python pick_materials.py --demo
"""
import argparse
import json
from pathlib import Path
from workbench_paths import resolve_lib

LIB = resolve_lib('text-tools')
HERE = Path(__file__).resolve().parent
TAGS = HERE.parent / 'docs' / 'layout-tags.json'
SLOTS = resolve_lib('layout-tools/slots-22.json')


def load_styles(kind):
    rows = json.loads((LIB / kind / 'styles.json').read_text(encoding='utf-8'))
    for row in rows:
        row['aspect'] = (row.get('width') or 1) / max(1, (row.get('height') or 1))
    return rows


def best_by_aspect(styles, target_aspect, max_penalty=1.2):
    best = None
    best_score = None
    for row in styles:
        ratio = row['aspect'] / max(0.01, target_aspect)
        penalty = abs(ratio - 1.0)
        if best_score is None or penalty < best_score:
            best_score = penalty
            best = row
    if best is None:
        return None
    return best


def page_slots(layout_id):
    data = json.loads(SLOTS.read_text(encoding='utf-8'))
    for page in data.get('pages') or []:
        if 'p%02d' % int(page.get('page')) == layout_id:
            return page.get('slots') or []
    return []


def pick_nav(styles, thickness_px=80):
    """横向导航：宽高比接近 1280/thickness 的样式。"""
    target = 1280.0 / max(24, thickness_px)
    horizontal = [row for row in styles if row['aspect'] >= target * 0.6]
    pool = horizontal or styles
    return best_by_aspect(pool, target)


def pick_for_plan(plan, nav_style=None, uniform=True):
    titles = load_styles('title')
    textboxes = load_styles('textbox')
    navs = load_styles('nav')
    tags = {row['page']: row for row in json.loads(TAGS.read_text(encoding='utf-8'))['pages']}

    # 全册统一：用内容页最常见的槽位比例选一套文框/标题（uniform=True）
    content_pages = [p for p in plan['pages'] if p['kind'] == 'content']
    sample_layout = tags.get('p01')
    title_aspect = 1160 / 56
    text_aspect = 1.4
    if content_pages:
        slots = page_slots('p01')
        title_slots = [s for s in slots if s.get('role') == '标题']
        text_slots = [s for s in slots if s.get('role') == '文框']
        if title_slots:
            title_aspect = float(title_slots[0]['w']) / max(1.0, float(title_slots[0]['h']))
        if text_slots:
            text_aspect = sum(float(s['w']) / max(1.0, float(s['h'])) for s in text_slots) / len(text_slots)

    title_style = best_by_aspect(titles, title_aspect)
    textbox_style = best_by_aspect(textboxes, text_aspect)
    if nav_style is None:
        nav_style = next((row for row in navs if row["id"] == "导航002"), None) or pick_nav(navs, thickness_px=80)

    pages = []
    for page in plan['pages']:
        pages.append({
            'index': page['index'],
            'kind': page['kind'],
            'title': page['title'],
            'titleStyle': title_style['id'] if page['kind'] in ('cover', 'section', 'content') else None,
            'textboxStyle': textbox_style['id'] if page['texts'] else None,
            'navStyle': nav_style['id'] if page.get('nav') else None,
            'texts': page['texts'],
            'images': page['images'],
        })
    return {
        'titleStyle': title_style['id'],
        'textboxStyle': textbox_style['id'],
        'navStyle': nav_style['id'],
        'pages': pages,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--plan', default='')
    parser.add_argument('--out', default='')
    parser.add_argument('--demo', action='store_true')
    args = parser.parse_args()

    if args.demo:
        sys_path = str(HERE)
        import sys
        if sys_path not in sys.path:
            sys.path.insert(0, sys_path)
        import plan_deck
        blocks = plan_deck.read_blocks(HERE.parent / 'docs' / '_plan_demo.md') if (HERE.parent / 'docs' / '_plan_demo.md').exists() else None
        if blocks is None:
            demo_path = HERE.parent / 'docs' / '_plan_demo.md'
            demo_path.write_text(plan_deck.DEMO, encoding='utf-8')
            blocks = plan_deck.read_blocks(demo_path)
        plan = plan_deck.plan(blocks, images=4, want_nav=True)
    else:
        plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))

    result = pick_for_plan(plan)
    text = json.dumps(result, ensure_ascii=False, indent=1)
    if args.out:
        Path(args.out).write_text(text, encoding='utf-8')
        print('写入：', args.out)
    else:
        print(text)


if __name__ == '__main__':
    main()
