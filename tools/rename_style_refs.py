# -*- coding: utf-8 -*-
"""给「文框 / 导航 / 标题」参考件重命名（一页一版式的分页参考件）。

命名规则（ASCII 前缀 + 三位序号，方便脚本引用）：
  文框  WF-001 … WF-052
  导航  NAV-001 … NAV-040
  标题  TITLE-001 … TITLE-100

一页里有多个顶层形状时：首个主形状拿 `WF-001`，其余加后缀 `WF-001-02`…

用法：
  python rename_style_refs.py --kind textbox            # 干跑
  python rename_style_refs.py --kind textbox --apply     # 写 *-named.pptx + 更新 styles.json
"""
import argparse
import json
import sys
from pathlib import Path
from workbench_paths import resolve_lib

from pptx import Presentation
from pptx.oxml.ns import qn

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import layout_geometry as geo  # noqa: E402

BASE = resolve_lib('text-tools')
KINDS = {
    'textbox': {'dir': 'textbox', 'prefix': 'WF', 'deck': '文框-分页-52.pptx'},
    'nav': {'dir': 'nav', 'prefix': 'NAV', 'deck': '导航-分页-40.pptx'},
    'title': {'dir': 'title', 'prefix': 'TITLE', 'deck': '标题-分页-100.pptx'},
}
PX = 9525


def set_name(shape, name):
    for holder in ('nvSpPr', 'nvPicPr', 'nvCxnSpPr', 'nvGraphicFramePr', 'nvGrpSpPr'):
        node = getattr(shape._element, holder, None)
        if node is not None and node.cNvPr is not None:
            node.cNvPr.set('name', name)
            return True
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--kind', required=True, choices=list(KINDS))
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()

    cfg = KINDS[args.kind]
    folder = BASE / cfg['dir']
    deck_path = folder / 'reference' / cfg['deck']
    styles_path = folder / 'styles.json'
    deck = Presentation(str(deck_path))
    styles = json.loads(styles_path.read_text(encoding='utf-8'))

    mapping = []
    for page_index, slide in enumerate(deck.slides, start=1):
        shapes = [sh for sh in slide.shapes
                  if sh._element.tag in (qn('p:sp'), qn('p:pic'), qn('p:grpSp'), qn('p:cxnSp'))]
        if not shapes:
            continue
        shapes.sort(key=lambda sh: (round(geo.abs_box(sh, getattr(sh, '_parent_group', None))[1] / 8),
                                    round(geo.abs_box(sh, getattr(sh, '_parent_group', None))[0] / 8)))
        base_name = '%s-%03d' % (cfg['prefix'], page_index)
        if args.kind == 'nav':
            # 导航：最宽的条 → NAV-xxx；竖排小格 → NAV-xxx-C01…；文字/箭头不动
            widest = max(shapes, key=lambda sh: geo.abs_box(sh, getattr(sh, '_parent_group', None))[2])
            cells = [sh for sh in shapes if sh is not widest
                     and 60 <= geo.abs_box(sh, getattr(sh, '_parent_group', None))[2] <= 90
                     and geo.abs_box(sh, getattr(sh, '_parent_group', None))[3] >= 150]
            cells.sort(key=lambda sh: geo.abs_box(sh, getattr(sh, '_parent_group', None))[0])
            targets = [(widest, base_name)] + [(cell, '%s-C%02d' % (base_name, i))
                                               for i, cell in enumerate(cells, start=1)]
            for shape, new_name in targets:
                box = geo.abs_box(shape, getattr(shape, '_parent_group', None))
                mapping.append({'page': page_index, 'order': 1, 'old': shape.name,
                                'new': new_name, 'w': round(box[2]), 'h': round(box[3])})
                if args.apply:
                    set_name(shape, new_name)
            continue
        for order, shape in enumerate(shapes, start=1):
            new_name = base_name if order == 1 else '%s-%02d' % (base_name, order)
            box = geo.abs_box(shape, getattr(shape, '_parent_group', None))
            mapping.append({'page': page_index, 'order': order, 'old': shape.name,
                            'new': new_name, 'w': round(box[2]), 'h': round(box[3])})
            if args.apply:
                set_name(shape, new_name)

    print('%s：%d 页，改名 %d 个形状' % (args.kind, len(deck.slides), len(mapping)))
    for row in mapping[:6]:
        print('   p%03d #%d  %-14s → %-12s (%dx%d)'
              % (row['page'], row['order'], row['old'][:14], row['new'], row['w'], row['h']))
    if len(mapping) > 6:
        print('   …')

    map_path = HERE.parent / 'docs' / ('style-name-map-%s.json' % args.kind)
    map_path.write_text(json.dumps(mapping, ensure_ascii=False, indent=1), encoding='utf-8')
    print('   映射表:', map_path)

    if args.apply:
        named = deck_path.with_name(deck_path.stem + '-named.pptx')
        deck.save(str(named))
        # styles.json：name 字段指向该页主形状
        prefix_len = len(cfg['prefix']) + 4          # 例：NAV-001
        primary = {}
        for row in mapping:
            tail = row['new'][prefix_len:]
            if tail and not tail.startswith('-'):
                primary[str(row['page'])] = row['new']
        for entry in styles:
            page = int(entry.get('page', 1))
            if str(page) in primary:
                entry['name'] = primary[str(page)]
        styles_path.write_text(json.dumps(styles, ensure_ascii=False, indent=1), encoding='utf-8')
        print('   已写入:', named.name, '＋ styles.json（原 pptx 未覆盖）')
    else:
        print('   （干跑，未写文件）')


if __name__ == '__main__':
    main()
