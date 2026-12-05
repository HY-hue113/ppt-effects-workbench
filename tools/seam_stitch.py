# -*- coding: utf-8 -*-
"""接缝补对象：在段 A 末页补上段 B 首页的"起始状态在画布外/透明"的对象，保证 morph 连续。

用法：
  python seam_stitch.py --pptx in.pptx --seams 6,12 [--mode auto|fade|none] [--out out.pptx]

规则：
  - 目标对象在 B 首页完全在画布外或 alpha=0 → 复制到 A 末页（同名、同位置），不可见；
  - 目标对象在 B 首页可见 → 不复制，记入 blocked；mode=auto 时接缝页降级为 0.5s 淡入。
"""
import argparse
import copy
import json
import shutil
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn

P_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'
P = '{%s}' % P_NS
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
A16 = '{http://schemas.microsoft.com/office/drawingml/2008/main}'


def _bbox(element):
    xfrm = element.find('.//' + A + 'xfrm')
    if xfrm is None:
        return None
    off = xfrm.find(A + 'off')
    ext = xfrm.find(A + 'ext')
    if off is None or ext is None:
        return None
    try:
        x, y = int(off.get('x')), int(off.get('y'))
        cx, cy = int(ext.get('cx')), int(ext.get('cy'))
    except (TypeError, ValueError):
        return None
    return x, y, cx, cy


def _name(element):
    c_nv = element.find('.//' + P + 'cNvPr')
    return c_nv.get('name') if c_nv is not None else ''


def _is_invisible(box, width, height):
    x, y, cx, cy = box
    if cx <= 0 or cy <= 0:
        return True
    if x + cx <= 0 or x >= width or y + cy <= 0 or y >= height:
        return True
    return False


def _max_id(slide):
    ids = [int(item.get('id')) for item in slide._element.iter(P + 'cNvPr') if item.get('id', '').isdigit()]
    return max(ids) if ids else 1


def _renumber(element, start):
    counter = start
    for node in element.iter(P + 'cNvPr'):
        counter += 1
        node.set('id', str(counter))
    return counter



def _set_morph_from(target, source):
    """把 source 页的切换（含 mc:AlternateContent 里的 morph）复制到 target 页。

    source 没有切换时不做任何事；复制的是原样 XML，避免手写 p:transition 造成损坏。
    """
    root = source._element
    carrier = None
    for element in root.iter(P + 'transition'):
        node = element
        while node.getparent() is not None and node.getparent().tag != P + 'sld':
            node = node.getparent()
        carrier = node
        break
    if carrier is None:
        return False
    clone = copy.deepcopy(carrier)
    for old in list(target._element.iter(P + 'transition')):
        node = old
        while node.getparent() is not None and node.getparent().tag != P + 'sld':
            node = node.getparent()
        parent = node.getparent()
        if parent is not None:
            parent.remove(node)
    anchor = target._element.find(P + 'clrMapOvr')
    if anchor is None:
        anchor = target._element.find(P + 'cSld')
    if anchor is None:
        return False
    anchor.addnext(clone)
    return True

def _set_fade(slide, seconds=0.5):
    root = slide._element
    # 清理已有的 transition（可能包在 mc:AlternateContent 里，直接 find 找不到）
    for item in list(root.iter(P + 'transition')):
        carrier = item
        while carrier.getparent() is not None and carrier.getparent().tag != P + 'sld':
            carrier = carrier.getparent()
        parent = carrier.getparent()
        if parent is not None:
            parent.remove(carrier)
    transition = root.makeelement(P + 'transition', {})
    transition.set('spd', 'med')
    fade = root.makeelement(P + 'fade', {})
    transition.append(fade)
    anchor = root.find(P + 'clrMapOvr')
    if anchor is None:
        anchor = root.find(P + 'cSld')
    if anchor is not None:
        anchor.addnext(transition)
    else:
        root.insert(0, transition)


def stitch(path: Path, seams, mode='auto', out_path=None) -> dict:
    deck = Presentation(str(path))
    slides = list(deck.slides)
    width, height = deck.slide_width, deck.slide_height
    report = []
    for seam in seams:
        seam = int(seam)
        if seam < 1 or seam >= len(slides):
            continue
        target = slides[seam - 1]
        source = slides[seam]
        copied = []
        blocked = []
        counter = _max_id(target)
        for element in list(source.shapes._spTree):
            tag = element.tag
            if tag not in (P + 'sp', P + 'pic', P + 'grpSp', P + 'cxnSp'):
                continue
            box = _bbox(element)
            name = _name(element)
            if box is None:
                continue
            if _is_invisible(box, width, height):
                clone = copy.deepcopy(element)
                counter = _renumber(clone, counter)
                sp_tree = target.shapes._spTree
                anchor = sp_tree.find(P + 'grpSpPr')
                if anchor is not None:
                    anchor.addnext(clone)
                else:
                    sp_tree.insert(2, clone)
                copied.append(name)
            else:
                blocked.append(name)
        if blocked and mode == 'auto':
            _set_fade(target)
        if blocked and mode == 'morph':
            _set_morph_from(target, source)
        report.append({'seam': seam, 'copied': copied, 'blocked': blocked,
                       'fallback': 'fade' if (blocked and mode == 'auto') else ('morph' if (blocked and mode == 'morph') else ('none' if not blocked else 'warn'))})
    target = Path(out_path) if out_path else path
    if target != path and str(target) != str(path):
        deck.save(str(target))
    else:
        deck.save(str(path))
    return {'ok': True, 'seams': report}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--pptx', required=True)
    parser.add_argument('--seams', required=True)
    parser.add_argument('--mode', default='auto', choices=['auto', 'fade', 'morph', 'none'])
    parser.add_argument('--out', default='')
    args = parser.parse_args()
    seams = [part.strip() for part in args.seams.split(',') if part.strip()]
    result = stitch(Path(args.pptx), seams, args.mode, args.out or None)
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
