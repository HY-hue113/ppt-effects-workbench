# -*- coding: utf-8 -*-
"""把母版/版式里的装饰形状下移到每一页（置于底层，跳过占位符）。

用法：python inline_master.py <deck.pptx> --out <deck-inlined.pptx> [--limit N]
"""
import argparse
import copy
import json
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn


def is_placeholder(shape):
    try:
        return shape._element.find('.//' + qn('p:ph')) is not None
    except Exception:
        return False


def decorations(shapes):
    out = []
    for shape in shapes:
        if is_placeholder(shape):
            continue
        out.append(shape)
    return out


def strip_refs(element):
    """去掉 r:id / hlinkClick 等外部引用，避免复制后损坏。"""
    for node in element.iter():
        for attr in list(node.attrib):
            if attr.endswith('}id') or attr.endswith('}embed') or attr.endswith('}link'):
                if 'r' in attr or 'embed' in attr or 'link' in attr:
                    node.attrib.pop(attr, None)
        for tag in ('a:hlinkClick', 'a:hlinkHover'):
            for child in node.findall(qn(tag)):
                node.remove(child)
    return element


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('deck')
    parser.add_argument('--out', default='')
    parser.add_argument('--limit', type=int, default=0)
    args = parser.parse_args()

    src = Path(args.deck)
    prs = Presentation(str(src))
    report = []

    slides = list(prs.slides)
    if args.limit:
        slides = slides[:args.limit]

    for index, slide in enumerate(slides, start=1):
        layout = slide.slide_layout
        master = layout.slide_master
        added = {'master': 0, 'layout': 0, 'skipped': 0}
        layers = []
        layers.extend([('master', shape) for shape in decorations(master.shapes)])
        layers.extend([('layout', shape) for shape in decorations(layout.shapes)])

        tree = slide.shapes._spTree
        insert_at = 0
        for kind, shape in layers:
            try:
                element = strip_refs(copy.deepcopy(shape._element))
                tree.insert(insert_at, element)
                insert_at += 1
                added[kind] += 1
            except Exception:
                added['skipped'] += 1
        report.append({'slide': index, **added})

    out = Path(args.out) if args.out else src.with_name(src.stem + '-inlined.pptx')
    prs.save(str(out))

    total = {
        'slides': len(slides),
        'masterShapes': sum(item['master'] for item in report),
        'layoutShapes': sum(item['layout'] for item in report),
        'skipped': sum(item['skipped'] for item in report),
    }
    (out.with_name('inline-report.json')).write_text(
        json.dumps({'summary': total, 'pages': report}, ensure_ascii=False, indent=1), encoding='utf-8')
    print('已下移母版/版式装饰：', out)
    print('页数 %d ｜ 母版形状 %d ｜ 版式形状 %d ｜ 跳过 %d'
          % (total['slides'], total['masterShapes'], total['layoutShapes'], total['skipped']))


if __name__ == '__main__':
    main()
