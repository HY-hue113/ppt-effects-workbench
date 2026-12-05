# -*- coding: utf-8 -*-
"""按“大纲”填充：大纲里已经是拆解好的要点短句，不再从长文里硬塞。

大纲格式（docs/outline.json）：
{
  "pages": [
    {"layout": 6, "title": "项目定位", "bullets": ["古城门为线索梳理城市记忆", "口述史访谈 10 例", "..."]}
  ]
}

规则：
- 每条 bullet 一条文字位，按容量就近匹配；
- 超出容量的 bullet 先按标点截断（，。；、），再不行提示改稿。
"""
import json
import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.oxml.ns import qn
from pptx.util import Pt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_page as bp  # noqa: E402
import layout_geometry as geo  # noqa: E402
import card_preview  # noqa: E402

PILOT = HERE.parent / 'free' / 'pilot'
DECK = PILOT / 'named-v3-final.pptx'
TEXT_MAP = HERE.parent / 'docs' / 'text-map.json'
CUTS = '，。；、：,.;'


def decide(text, capacity, name):
    """放不下时的处理策略：能缩句就缩句，缩得太多就建议换版式。"""
    need = len(text)
    if need <= capacity:
        return text, 'ok', None
    if capacity >= need * 0.6:
        return shorten(text, capacity), '缩句', None
    return text, '放不下', '建议换版式或拆成两条：%s（需 %d 字，最大 %d 字）' % (name, need, capacity)


def shorten(text, capacity):
    """按标点逐段截断，尽量接近容量且语义完整。"""
    if len(text) <= capacity:
        return text
    best = ''
    for i, char in enumerate(text):
        if char in CUTS and 4 <= i <= capacity:
            best = text[:i]
    return best or text[:max(4, capacity - 1)]


def set_text(shape, text, size_pt=14.0):
    frame = shape.text_frame
    frame.text = text
    frame.word_wrap = True
    try:
        from pptx.enum.text import MSO_AUTO_SIZE, MSO_ANCHOR, PP_ALIGN
        frame.auto_size = MSO_AUTO_SIZE.NONE
        frame.vertical_anchor = MSO_ANCHOR.TOP
        for para in frame.paragraphs:
            para.alignment = PP_ALIGN.LEFT
    except Exception:
        pass
    size = bp.fit_frame_text(shape, text, size_pt, '', min_size=11.0)
    for para in frame.paragraphs:
        for run in para.runs:
            run.font.size = Pt(size)
            run.font.color.rgb = RGBColor(0x22, 0x22, 0x22)
    return size


def render_page(page_no, spec, deck, text_map):
    rows = text_map[str(page_no)]
    usable = [r for r in rows if not r['hidden'] and r['imageCovered'] < 0.2]
    usable.sort(key=lambda r: (round(r['x'] / 60), r['y']))
    bullets = spec['bullets']
    results = []

    pick_pool = usable
    if len(usable) > 12:              # 框很多时，优先选容量和要点长度接近的
        pick_pool = sorted(usable, key=lambda r: -r['capacity'])[:12]

    used = set()
    for bullet in bullets:
        fit = [r for r in pick_pool if r['name'] not in used and r['capacity'] >= len(bullet)]
        if fit:
            pick = min(fit, key=lambda r: r['capacity'])
        else:
            rest = [r for r in pick_pool if r['name'] not in used]
            if not rest:
                break
            pick = max(rest, key=lambda r: r['capacity'])
        used.add(pick['name'])
        text, status, advice = decide(bullet, pick['capacity'], pick['name'])
        results.append((pick, text, status, advice))
    return results


def main():
    outline_path = Path(sys.argv[1])
    outline = json.loads(outline_path.read_text(encoding='utf-8'))
    text_map = json.loads(TEXT_MAP.read_text(encoding='utf-8'))
    total = 0
    outs = []
    for spec in outline['pages']:
        page_no = int(spec['layout'])
        deck = Presentation(str(DECK))
        xml = deck.slides._sldIdLst
        keep = list(xml)[page_no - 1]
        for element in list(xml):
            if element is keep:
                continue
            rid = element.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
            deck.part.drop_rel(rid)
            xml.remove(element)
        slide = deck.slides[0]
        index = {}
        for shape in geo.walk(slide.shapes):
            index[shape.name] = shape
        filled = 0
        warnings = []
        for pick, text, status, advice in render_page(page_no, spec, deck, text_map):
            if advice:
                warnings.append(advice)
                print('  p%03d ⚠ %s' % (page_no, advice))
                continue
            shape = index.get(pick['name'])
            if shape is None:
                continue
            size = set_text(shape, text)
            filled += 1
            flag = '' if status == 'ok' else ' [%s]' % status
            print('  p%03d %-22s ← %s (%d字 @%dpt)%s' % (page_no, pick['name'][:22], text, len(text), size, flag))
        total += 1
        print('p%03d 填了 %d 条要点' % (page_no, filled))
        out = PILOT / ('outline-p%03d.pptx' % page_no)
        deck.save(str(out))
        outs.append(out)
    print('输出：', [str(o) for o in outs])


if __name__ == '__main__':
    main()
