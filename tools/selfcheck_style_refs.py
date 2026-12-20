# -*- coding: utf-8 -*-
"""自检 + 去重：分页参考件的主名唯一、页内无重名、视觉与原文件一致。"""
import re
import subprocess
import sys
from pathlib import Path
from workbench_paths import resolve_lib

from PIL import Image, ImageChops
import numpy as np
from pptx import Presentation
from pptx.oxml.ns import qn

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import layout_geometry as geo  # noqa: E402

BASE = resolve_lib('text-tools')
PILOT = HERE.parent / 'free' / 'pilot' / '_selfcheck'
PY = sys.executable
DECKS = [
    ('textbox', '文框-分页-52.pptx', '文框-分页-52-named.pptx'),
    ('nav', '导航-分页-40.pptx', '导航-分页-40-named.pptx'),
    ('title', '标题-分页-100.pptx', '标题-分页-100-named.pptx'),
]
MAIN = re.compile(r'^(WF|NAV|TITLE)-\d{3}$')


def all_shapes(slide):
    """顶层形状 + 组内子形状（不重复计入顶层普通形状）。"""
    out = []
    for top in slide.shapes:
        out.append(top)
        if top._element.tag == qn('p:grpSp'):
            out.extend(geo.walk([top]))
    return out


def set_name(shape, name):
    for holder in ('nvSpPr', 'nvPicPr', 'nvCxnSpPr', 'nvGraphicFramePr', 'nvGrpSpPr'):
        node = getattr(shape._element, holder, None)
        if node is not None and node.cNvPr is not None:
            node.cNvPr.set('name', name)
            return True
    return False


def dedupe(deck):
    fixed = 0
    for slide in deck.slides:
        used = {sh.name for sh in all_shapes(slide)}
        seen = set()
        for shape in all_shapes(slide):
            name = shape.name
            if name in seen:
                n = 2
                while '%s-%d' % (name, n) in used:
                    n += 1
                new = '%s-%d' % (name, n)
                used.add(new)
                if set_name(shape, new):
                    fixed += 1
            else:
                seen.add(name)
    return fixed


def main():
    ok = True
    for kind, orig_name, named_name in DECKS:
        folder = BASE / kind / 'reference'
        named = Presentation(str(folder / named_name))
        fixed = dedupe(named)
        if fixed:
            named.save(str(folder / named_name))

        named = Presentation(str(folder / named_name))
        problems = []
        for index, slide in enumerate(named.slides, start=1):
            names = [sh.name for sh in all_shapes(slide)]
            mains = [n for n in names if MAIN.match(n)]
            if len(mains) != 1:
                problems.append('p%03d 主名 %d 个' % (index, len(mains)))
            dup = {n for n in names if names.count(n) > 1}
            if dup:
                problems.append('p%03d 重名 %s' % (index, sorted(dup)[:2]))

        orig = Presentation(str(folder / orig_name))
        picks = [1, max(2, len(named.slides) // 2), len(named.slides)]
        diffs = []
        for page in picks:
            for deck, tag in ((folder / orig_name, 'o'), (folder / named_name, 'n')):
                subprocess.run([PY, str(HERE / 'render_preview.py'), str(deck),
                                str(PILOT / tag), str(page), '--force'],
                               check=False, capture_output=True)
            a = PILOT / 'o' / ('p%02d.png' % page)
            b = PILOT / 'n' / ('p%02d.png' % page)
            if a.exists() and b.exists():
                ia = Image.open(a).convert('RGB')
                ib = Image.open(b).convert('RGB').resize(ia.size)
                arr = np.asarray(ImageChops.difference(ia, ib)).astype(int)
                diffs.append(round(float((arr.sum(axis=2) > 25).mean() * 100), 2))
        if problems or (diffs and max(diffs) > 0.5):
            ok = False
        print('%-8s %s ｜ 页数 %d ｜ 去重 %d ｜ 视觉差异 %s ｜ 问题 %d %s'
              % (kind, 'OK' if not problems else 'FAIL', len(named.slides), fixed,
                 diffs, len(problems), problems[:2]))
    print('\n自检结论：', '通过，可替换' if ok else '有问题，先修')


if __name__ == '__main__':
    main()
