# -*- coding: utf-8 -*-
"""通用切片工具：从某个效果的参考件里取若干页，做成一个素材参考件。

用法：
  python slice_material.py --effect 002_玻璃碎片 --name 开场-玻璃碎片 --pages 1-3 --kind OPEN
  python slice_material.py --effect 002_玻璃碎片 --name 内容-玻璃碎片 --pages 4-11 --kind PAGE
"""
import argparse
import json
import shutil
from pathlib import Path
from workbench_paths import resolve_lib

from pptx import Presentation

MATERIALS = resolve_lib('effects/_materials')
EFFECTS = resolve_lib('effects')


def parse_pages(text):
    pages = []
    for part in text.split(','):
        part = part.strip()
        if not part:
            continue
        if '-' in part:
            start, end = part.split('-', 1)
            pages.extend(range(int(start), int(end) + 1))
        else:
            pages.append(int(part))
    return pages


def slice_deck(source, target, pages):
    deck = Presentation(str(source))
    xml = deck.slides._sldIdLst
    ids = list(xml)
    keep = [ids[p - 1] for p in pages if 1 <= p <= len(ids)]
    for element in list(xml):
        if element in keep:
            continue
        rid = element.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        deck.part.drop_rel(rid)
        xml.remove(element)
    for element in keep:
        xml.remove(element)
    for element in keep:
        xml.append(element)
    deck.save(str(target))
    return len(keep)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--effect', required=True)
    parser.add_argument('--name', required=True)
    parser.add_argument('--pages', required=True)
    parser.add_argument('--kind', required=True)
    parser.add_argument('--note', default='')
    args = parser.parse_args()

    source_effect = args.effect
    src_dir = MATERIALS / source_effect
    if not src_dir.exists():
        src_dir = MATERIALS / args.effect
    source = src_dir / 'source.pptx'
    if not source.exists():
        source = EFFECTS / source_effect / 'reference'
        candidates = sorted(source.glob('*.pptx'))
        if not candidates:
            raise SystemExit('找不到参考件：%s' % source_effect)
        source = candidates[0]

    pages = parse_pages(args.pages)
    target_dir = MATERIALS / args.name
    target_dir.mkdir(parents=True, exist_ok=True)
    kept = slice_deck(source, target_dir / 'source.pptx', pages)

    manifest = {
        'effect': args.name,
        'name': args.name,
        'sourceEffect': source_effect,
        'slice': args.pages,
        'kind': args.kind,
        'pages': kept,
        'source': str(source),
        'copy': str(target_dir / 'source.pptx'),
        'note': args.note,
    }
    (target_dir / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=1),
                                              encoding='utf-8')
    print('%s ← %s 的 p%s（%d 页）' % (args.name, source_effect, args.pages, kept))


if __name__ == '__main__':
    main()
