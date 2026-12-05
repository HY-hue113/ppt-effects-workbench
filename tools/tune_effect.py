# -*- coding: utf-8 -*-
"""动效参数化：按参数调整 morph 时长与动画整体速度（只改 timing 属性，不动形状/结构）。

用法：
  python tune_effect.py --pptx in.pptx --out out.pptx [--morph-ms 3000] [--speed 1.3]

--morph-ms  所有 slide 的切换时长（毫秒）；只对已有 transition 的页生效
--speed     动画 dur/delay 按倍率缩放（1.0 = 不变）
"""
import argparse
import shutil
import zipfile
from pathlib import Path

from lxml import etree

P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
P14 = 'http://schemas.microsoft.com/office/powerpoint/2010/main'


def tag(local, ns=P):
    return '{%s}%s' % (ns, local)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--pptx', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--morph-ms', type=int, default=0)
    parser.add_argument('--speed', type=float, default=1.0)
    args = parser.parse_args()

    source = Path(args.pptx)
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.resolve() != target.resolve():
        shutil.copy2(source, target)

    with zipfile.ZipFile(target) as archive:
        items = {name: archive.read(name) for name in archive.namelist()}
        order = archive.namelist()

    slides = [name for name in order if name.startswith('ppt/slides/slide') and name.endswith('.xml')
              and '/_rels/' not in name]
    changed_pages = timing_nodes = transitions = 0
    for name in slides:
        root = etree.fromstring(items[name])
        page_changed = False
        if args.morph_ms > 0:
            for transition in root.iter(tag('transition')):
                transition.set(tag('dur', P14), str(int(args.morph_ms)))
                transition.set('spd', 'slow' if args.morph_ms >= 3000 else 'med')
                transitions += 1
                page_changed = True
        if args.speed != 1.0:
            for node in root.iter(tag('cTn')):
                for attr in ('dur', 'delay'):
                    value = node.get(attr)
                    if value is None or not value.isdigit():
                        continue
                    node.set(attr, str(max(1, int(round(int(value) * args.speed)))))
                    timing_nodes += 1
                    page_changed = True
        if page_changed:
            items[name] = etree.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)
            changed_pages += 1

    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name in order:
            archive.writestr(name, items[name])
    print('页数 %d | 改动页 %d | transition %d | timing 节点 %d -> %s' % (
        len(slides), changed_pages, transitions, timing_nodes, target))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
