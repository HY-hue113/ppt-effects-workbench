# -*- coding: utf-8 -*-
"""扫描动效效果，登记「可做开场 / 内容页 / 成套模板」的素材（只读，不改效果）。

输出：
  docs/effect-materials.json   每页的判定依据与建议角色
  docs/EFFECT-MATERIALS.md     汇总表（按候选类型分组）

判定只看参考件本身 + animations.json，不猜测设计意图；
「建议角色」是待人工确认的初判。
"""
import json
import re
from pathlib import Path
from workbench_paths import resolve_lib

from pptx import Presentation
from pptx.oxml.ns import qn

HERE = Path(__file__).resolve().parent
import sys
sys.path.insert(0, str(HERE))
import layout_geometry as geo  # noqa: E402

EFFECTS = resolve_lib('effects/_materials')
OUT_JSON = HERE.parent / 'docs' / 'effect-materials.json'
OUT_MD = HERE.parent / 'docs' / 'EFFECT-MATERIALS.md'


def shapes_of(slide):
    return list(geo.walk(slide.shapes))


def page_facts(slide, index):
    shapes = shapes_of(slide)
    texts = [sh for sh in shapes if getattr(sh, 'has_text_frame', False) and sh.text_frame.text.strip()]
    pics = [sh for sh in shapes if sh._element.tag == qn('p:pic')]
    boxes = []
    for sh in shapes:
        box = geo.abs_box(sh, getattr(sh, '_parent_group', None))
        boxes.append(box)
    # 全宽条（导航/装饰带）：宽度 >= 1100 且高度 <= 140
    bands = [b for b in boxes if b[2] >= 1100 and b[3] <= 140]
    texts_detail = []
    for sh in texts:
        box = geo.abs_box(sh, getattr(sh, '_parent_group', None))
        texts_detail.append({
            'name': sh.name,
            'text': sh.text_frame.text.strip()[:40],
            'x': round(box[0]), 'y': round(box[1]),
            'w': round(box[2]), 'h': round(box[3]),
            'capacity': max(4, int(box[2] * box[3] / (14 * 14 * 1.6))),
        })
    return {
        'page': index,
        'shapes': len(shapes),
        'texts': len(texts),
        'pictures': len(pics),
        'bands': len(bands),
        'hasNavBand': len(bands) > 0,
        'textSlots': texts_detail,
    }


def transitions(effect_dir):
    anim = effect_dir / 'animations.json'
    if not anim.exists():
        return {}
    try:
        data = json.loads(anim.read_text(encoding='utf-8'))
    except Exception:
        return {}
    out = {}
    for key, value in (data.get('slides') or {}).items():
        match = re.search(r'(\d+)', key)
        if not match:
            continue
        trans = (value or {}).get('transition') or {}
        if trans.get('effect'):
            out[int(match.group(1))] = trans['effect']
    return out


def suggest(pages, trans):
    """初判：开场 / 内容 / 章节 / 结尾。"""
    suggestions = []
    total = len(pages)
    for page in pages:
        idx = page['page']
        role = 'content'
        if idx == 1:
            role = 'opener'
        elif idx == total and total > 3:
            role = 'end'
        page['transition'] = trans.get(idx)
        page['role'] = role
        suggestions.append(role)
    if total <= 3 and pages:
        pages[0]['role'] = 'opener'
    return pages


def kind_of(pages):
    total = len(pages)
    if total <= 3:
        return 'OPEN'          # 单纯开场
    if total >= 15:
        return 'SET'           # 成套模板
    return 'PAGE'              # 内容页为主


def main():
    catalog = {}
    for effect in sorted(EFFECTS.iterdir()):
        if not effect.is_dir() or effect.name == 'academic':
            continue
        source = effect / 'source.pptx'
        if not source.exists():
            continue
        deck = Presentation(str(source))
        pages = [page_facts(slide, i) for i, slide in enumerate(deck.slides, start=1)]
        trans = transitions(effect)
        pages = suggest(pages, trans)
        kind = kind_of(pages)
        catalog[effect.name] = {
            'effect': effect.name,
            'reference': str(source),
            'pages': len(pages),
            'kind': kind,
            'hasNav': any(p['hasNavBand'] for p in pages),
            'transitions': sorted({p['transition'] for p in pages if p['transition']}),
            'textSlots': sum(p['texts'] for p in pages),
            'detail': pages,
        }

    OUT_JSON.write_text(json.dumps(catalog, ensure_ascii=False, indent=1), encoding='utf-8')

    groups = {'SET': [], 'OPEN': [], 'PAGE': []}
    for name, info in catalog.items():
        groups[info['kind']].append(info)

    lines = ['# 动效素材清单（页级）', '',
             '> 由 `tools/scan_effect_materials.py` 扫描参考件生成；`kind` 为初判，待人工确认。', '',
             '| 效果 | 页数 | 类型 | 导航带 | 转场 | 文本位 |', '|---|---|---|---|---|---|']
    for kind in ('SET', 'PAGE', 'OPEN'):
        for info in sorted(groups[kind], key=lambda x: x['effect']):
            lines.append('| %s | %d | %s | %s | %s | %d |'
                         % (info['effect'], info['pages'], info['kind'],
                            '有' if info['hasNav'] else '—',
                            '/'.join(info['transitions']) or '—', info['textSlots']))
    lines += ['', '## 建议的素材取用', '',
              '| 类型 | 取什么 | 例子 |', '|---|---|---|',
              '| SET | 整套 + 可拆 opener/page | %s |' % '、'.join(i['effect'] for i in groups['SET']) or '—',
              '| OPEN | 首屏当开场素材 | %s |' % '、'.join(i['effect'] for i in groups['OPEN']),
              '| PAGE | 单页/同构页当内容素材 | %s |' % '、'.join(i['effect'] for i in groups['PAGE'])]
    OUT_MD.write_text('\n'.join(lines), encoding='utf-8')
    print('效果 %d 个 ｜ SET %d ｜ PAGE %d ｜ OPEN %d'
          % (len(catalog), len(groups['SET']), len(groups['PAGE']), len(groups['OPEN'])))
    print('清单：', OUT_JSON)
    print('汇总：', OUT_MD)


if __name__ == '__main__':
    main()
