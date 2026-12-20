# -*- coding: utf-8 -*-
"""为素材补充「页数可调」规则：找出可重复的页单元（unitPages / 位置 / 次数）。

写进 effects/_materials/<素材>/materials.json 的 pageRule 字段：
{
  "repeatable": true,
  "unitPages": 1,
  "pages": [2, 9],
  "count": 8,
  "head": [1], "tail": [10],
  "note": "中间 8 页同构，可按需增减；首尾各 1 页固定"
}
"""
import json
import sys
from pathlib import Path
from workbench_paths import resolve_lib

from pptx import Presentation
from pptx.oxml.ns import qn

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import layout_geometry as geo  # noqa: E402

MATERIALS = resolve_lib('effects/_materials')


def signature(slide):
    shapes = list(geo.walk(slide.shapes))
    texts = sum(1 for sh in shapes if getattr(sh, 'has_text_frame', False) and sh.text_frame.text.strip())
    pics = sum(1 for sh in shapes if sh._element.tag == qn('p:pic'))
    return (len(shapes), texts, pics)


def analyse(slide_list):
    sigs = [signature(s) for s in slide_list]
    total = len(sigs)
    best = None
    start = 0
    while start < total:
        end = start
        while end + 1 < total and sigs[end + 1] == sigs[start]:
            end += 1
        length = end - start + 1
        if length >= 3 and (best is None or length > best[2]):
            best = (start, end, length)
        start = end + 1
    if not best:
        return {'repeatable': False, 'note': '各页结构不同，不可按页复制'}
    first, last, length = best
    head = list(range(1, first + 1))
    tail = list(range(last + 2, total + 1))
    return {
        'repeatable': True,
        'unitPages': 1,
        'pages': [first + 1, last + 1],
        'count': length,
        'head': head,
        'tail': tail,
        'note': '中间 %d 页同构（p%d–p%d），可按需增减；首尾共 %d 页固定'
                % (length, first + 1, last + 1, len(head) + len(tail)),
    }


def main():
    targets = sys.argv[1:]
    for folder in sorted(MATERIALS.iterdir()):
        if not folder.is_dir() or folder.name.startswith('_'):
            continue
        if targets and folder.name not in targets:
            continue
        source = folder / 'source.pptx'
        data_file = folder / 'materials.json'
        if not source.exists() or not data_file.exists():
            continue
        deck = Presentation(str(source))
        rule = analyse(list(deck.slides))
        data = json.loads(data_file.read_text(encoding='utf-8'))
        data['pageRule'] = rule
        data_file.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
        print('%-22s %s' % (folder.name, rule['note']))


if __name__ == '__main__':
    main()
