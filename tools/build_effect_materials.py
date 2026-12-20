# -*- coding: utf-8 -*-
"""在「复制件」上建立素材登记：不拆文件，只给每个可复用单元编号、标类型、记页范围。

产物（全部位于 effects/_materials/<effect>/）：
  materials.json     本效果的素材清单
  _catalog.json      全部素材总索引（effects/_materials/_catalog.json）

素材单元（unit）：
  opener  开场素材   页范围 + 入场转场
  page    内容页素材 单页或同构页组
  set     成套模板   整册（页范围 = 1..N）
"""
import json
from pathlib import Path
from workbench_paths import resolve_lib

from pptx import Presentation
from pptx.oxml.ns import qn

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import layout_geometry as geo  # noqa: E402
import add_page_rules  # noqa: E402

MATERIALS = resolve_lib('effects/_materials')
OVERRIDES = Path(__file__).resolve().parent.parent / 'docs' / 'effect-kind-overrides.json'


def load_overrides():
    if not OVERRIDES.exists():
        return {}
    data = json.loads(OVERRIDES.read_text(encoding='utf-8'))
    return {k: v for k, v in data.items() if not k.startswith('_')}


def has_bg(slide):
    return slide._element.find('.//' + qn('p:bg')) is not None


def page_facts(slide):
    shapes = list(geo.walk(slide.shapes))
    texts = [sh for sh in shapes if getattr(sh, 'has_text_frame', False) and sh.text_frame.text.strip()]
    pics = [sh for sh in shapes if sh._element.tag == qn('p:pic')]
    return {'shapes': len(shapes), 'texts': len(texts), 'pictures': len(pics)}


def signature(slide):
    """同构页指纹：形状数 + 文本框数 + 图片数 + 画布内最大形状尺寸。"""
    facts = page_facts(slide)
    return (facts['shapes'], facts['texts'], facts['pictures'])


def main():
    overrides = load_overrides()
    catalog = []
    for folder in sorted(MATERIALS.iterdir()):
        if not folder.is_dir() or folder.name.startswith('_'):
            continue
        source = folder / 'source.pptx'
        if not source.exists():
            continue
        deck = Presentation(str(source))
        slides = list(deck.slides)
        total = len(slides)
        facts = [page_facts(s) for s in slides]
        sigs = [signature(s) for s in slides]

        roles = {}
        roles_file = folder / 'pages.json'
        if roles_file.exists():
            for row in json.loads(roles_file.read_text(encoding='utf-8')).get('pages', []):
                roles[row['page']] = row['role']

        manifest = {}
        manifest_file = folder / 'manifest.json'
        if manifest_file.exists():
            manifest = json.loads(manifest_file.read_text(encoding='utf-8'))
        display = manifest.get('name') or folder.name          # 素材展示名（可中文）
        source_effect = manifest.get('sourceEffect') or folder.name

        override = overrides.get(folder.name) or overrides.get(source_effect) or {}
        kind = override.get('kind') or ('SET' if total >= 15 else ('OPEN' if total <= 3 else 'PAGE'))
        has_opener = override.get('hasOpener', kind in ('SET', 'SMALL_SET', 'OPEN'))

        units = []

        # 0) 结尾素材：整段作为一个 end 单元
        if kind in ('END', 'TOC'):
            units.append({
                'id': '%s:%s' % (display, 'end' if kind == 'END' else 'toc'),
                'type': 'end' if kind == 'END' else 'toc',
                'pages': [1, total], 'pagesText': '1-%d' % total,
                'texts': sum(f['texts'] for f in facts),
                'shapes': facts[0]['shapes'],
                'note': '收尾素材，整段使用',
            })

        # 1) 整套 / 小整套
        elif kind in ('SET', 'SMALL_SET'):
            units.append({
                'id': '%s:set' % folder.name, 'type': 'set',
                'pages': [1, total], 'pagesText': '1-%d' % total,
                'note': '整册可直接用；也可拆 opener / page',
            })
        # 2) 开场：第一页（页数<=3 视为开场效果）
        if has_opener:
            units.append({
                'id': '%s:opener' % folder.name, 'type': 'opener',
                'pages': [1, 1], 'pagesText': '1',
                'texts': facts[0]['texts'], 'shapes': facts[0]['shapes'],
            })
        # 3) 内容页：连续同画像页合并为「连续动画组 sequence」，其余按同构页分组
        if kind in ('END', 'TOC'):
            units = units[:1]
        run_start = 2 if has_opener else 1
        current = None
        for index in range(run_start - 1, total):
            if roles.get(index + 1, 'content') != 'content':
                continue
            sig = sigs[index]
            if current is None or sig != current['sig'] or has_bg(slides[index]) != current['bg']:
                current = {'sig': sig, 'bg': has_bg(slides[index]), 'pages': [index + 1]}
                units.append({
                    'id': '%s:page-%02d' % (folder.name, len(units)),
                    'type': 'page', 'pages': current['pages'],
                    'pagesText': '%d' % (index + 1),
                    'texts': facts[index]['texts'], 'shapes': facts[index]['shapes'],
                    'sig': list(sig),
                })
                units[-1]['_ref'] = current
            else:
                current['pages'].append(index + 1)
                units[-1]['pages'] = list(current['pages'])
                units[-1]['pagesText'] = '%d-%d' % (current['pages'][0], current['pages'][-1])

        # PAGE 类：多页同背景 → 视为一整段连续动画（如 005 三段上滚、013 模糊遮罩）
        content_pages = [p for p in range(run_start, total + 1)
                         if roles.get(p, 'content') == 'content']
        if kind == 'PAGE' and len(content_pages) >= 2:
            seq_start, seq_end = content_pages[0], content_pages[-1]
            units = [u for u in units if u['type'] in ('set', 'opener')]
            units.append({
                'id': '%s:seq' % folder.name, 'type': 'sequence',
                'pages': list(range(seq_start, seq_end + 1)),
                'pagesText': '%d-%d' % (seq_start, seq_end),
                'texts': sum(f['texts'] for f in facts[seq_start - 1:seq_end]),
                'shapes': facts[seq_start - 1]['shapes'],
                'note': '多页连续动画，必须整组插入',
            })

        # 连续同画像、同背景的页组 → 连续动画组（不可拆）
        for unit in units:
            if unit['type'] != 'page':
                continue
            span = unit['pages']
            if len(span) >= 2:
                unit['type'] = 'sequence'
                unit['note'] = '多页连续动画，必须整组插入'

        for page_no, role in sorted(roles.items()):
            if kind in ('END', 'TOC'):
                continue          # 结尾/目录素材已整体登记
            if role in ('transition', 'end') and page_no >= run_start:
                units.append({
                    'id': '%s:%s-p%02d' % (folder.name, role[:5], page_no),
                    'type': role,
                    'pages': [page_no], 'pagesText': str(page_no),
                    'texts': facts[page_no - 1]['texts'],
                    'shapes': facts[page_no - 1]['shapes'],
                    'note': '过渡页，可当拼接处使用' if role == 'transition' else '收尾页',
                })

        # 拼接提示：有过渡页的效果，内容单元直接带过渡页，无需桥接对象
        transition_pages = sorted(p for p, r in roles.items() if r == 'transition')
        for unit in units:
            if unit['type'] in ('page', 'sequence') and transition_pages:
                unit['needsBridge'] = False
                unit['spliceHint'] = 'use-transition'
                unit['prependTransition'] = transition_pages[0]
            elif unit['type'] in ('page', 'sequence'):
                unit['needsBridge'] = True
                unit['spliceHint'] = 'bridge-or-fade'
            elif unit['type'] == 'transition':
                unit['needsBridge'] = False
                unit['spliceHint'] = 'transition-page'

        if kind in ('END', 'TOC'):
            keep_type = 'end' if kind == 'END' else 'toc'
            units = [u for u in units if u['type'] == keep_type][:1]

        for unit in units:
            unit.pop('_ref', None)
            unit['effect'] = display
            unit['source'] = str(source)
        data = {
            'effect': display,
            'sourceEffect': source_effect,
            'pages': total,
            'kind': kind,
            'hasOpener': has_opener,
            'note': override.get('note', ''),
            'units': units,
            'pageRule': add_page_rules.analyse(slides),
        }
        (folder / 'materials.json').write_text(json.dumps(data, ensure_ascii=False, indent=1),
                                              encoding='utf-8')
        catalog.append({'effect': display, 'sourceEffect': source_effect,
                        'pages': total, 'kind': data['kind'],
                        'hasOpener': has_opener,
                        'units': [{k: u[k] for k in ('id', 'type', 'pagesText')} for u in units]})

    (MATERIALS / '_catalog.json').write_text(json.dumps(catalog, ensure_ascii=False, indent=1),
                                             encoding='utf-8')
    total_units = sum(len(c['units']) for c in catalog)
    by_type = {}
    for item in catalog:
        for unit in item['units']:
            by_type[unit['type']] = by_type.get(unit['type'], 0) + 1
    # 生成汇总 md（分类以此为准）
    md = Path(__file__).resolve().parent.parent / 'docs' / 'EFFECT-MATERIALS.md'
    lines = ['# 动效素材清单（人工确认版）', '',
             '> 分类以 docs/effect-kind-overrides.json 为准；SMALL_SET = 小整套（小开场 + 内容页）。', '',
             '| 效果 | 页数 | 类型 | 带开场 | 素材单元 | 说明 |', '|---|---|---|---|---|---|']
    order = {'SET': 0, 'SMALL_SET': 1, 'OPEN': 2, 'PAGE': 3}
    cata = json.loads((MATERIALS / '_catalog.json').read_text(encoding='utf-8'))
    extra = {item['effect']: item for item in cata}
    for item in sorted(catalog, key=lambda x: (order.get(x['kind'], 9), x['effect'])):
        lines.append('| %s | %d | %s | %s | %d | %s |'
                     % (item['effect'], item['pages'], item['kind'],
                        '有' if item.get('hasOpener') else '—',
                        len(item['units']), extra[item['effect']].get('note', '') or ''))
    md.write_text('\n'.join(lines), encoding='utf-8')
    print('汇总：', md)
    print('素材登记完成：%d 个效果 ｜ %d 个素材单元 %s' % (len(catalog), total_units, by_type))
    print('总索引：', MATERIALS / '_catalog.json')


if __name__ == '__main__':
    main()
