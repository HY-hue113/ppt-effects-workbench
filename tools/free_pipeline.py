# -*- coding: utf-8 -*-
"""自由创作流水线：封面 / 目录 / 章节过渡 / 内容 / 结尾 全类型排版与填字。

流程：
  文案结构 → 页序列（cover, toc, [section, content...], end）→ 选版式（按标签）
  → 按容量定稿文案 → 填字 → 初稿

用法：
  python free_pipeline.py --content docs/_demo-content.md --palette 学术蓝 --nav no
  python free_pipeline.py --content ... --whitelist docs/_test-layouts.json   # 测试用
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Pt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_page as bp  # noqa: E402
import fill_outline as FO  # noqa: E402
import layout_geometry as geo  # noqa: E402

ROOT = HERE.parent
PILOT = ROOT / 'free' / 'pilot'
DECK = PILOT / 'named-v3-final.pptx'
TEXT_MAP = ROOT / 'docs' / 'text-map.json'
WHITELIST = ROOT / 'docs' / 'usable-layouts.json'
PALETTES = {
    '学术蓝': (0x18, 0x3A, 0x6A),
    '商务深蓝': (0x0F, 0x2A, 0x4A),
    '简约灰': (0x44, 0x44, 0x44),
}
PRIMARY = ('cover', 'toc', 'section', 'content', 'end')


# ---------------- 文案结构 ----------------

def parse_content(path):
    text = Path(path).read_text(encoding='utf-8')
    sections, title, bullets = [], None, []
    for raw in text.split('\n'):
        line = raw.strip()
        if not line:
            continue
        if line.startswith('## '):
            if bullets:
                sections.append({'title': title or '内容', 'bullets': bullets})
            title, bullets = line[3:].strip(), []
        elif line.startswith('# '):
            title = line[2:].strip()
        elif line.startswith(('- ', '* ', '• ')):
            bullets.append(line[2:].strip())
        else:
            bullets.append(line)
    if bullets:
        sections.append({'title': title or '内容', 'bullets': bullets})
    return sections


# ---------------- 版式候选 ----------------

def usable_slots(text_map, page):
    rows = text_map.get(str(page), [])
    usable = [r for r in rows if not r['hidden'] and r['imageCovered'] < 0.2]
    usable.sort(key=lambda r: (round(r['x'] / 60), r['y']))
    return usable


def has_primary(info, *names):
    tags = info.get('tags') or []
    return any(name in tags for name in names)


def candidates_for(role, whitelist, text_map, images):
    """按用途筛出候选版式。"""
    out = {}
    for key, info in whitelist.get('pages', {}).items():
        page = int(key)
        if not info.get('verified'):
            continue
        tags = info.get('tags') or []
        if role == 'content':
            if 'content' not in tags:
                continue
        else:
            if not has_primary(info, role):
                continue
        if info.get('images') == 'required' and not images:
            continue
        slots = usable_slots(text_map, page)
        if not slots:
            continue
        out[page] = (info, slots)
    return out


def score_layout(info, slots, items):
    """items：要放的文字列表。返回分数（越小越好）与是否全部装下。"""
    taken, ok, waste = set(), 0, 0
    for text in items:
        fit = [r for r in slots if r['name'] not in taken and r['capacity'] >= len(text)]
        if fit:
            pick = min(fit, key=lambda r: (r['capacity'] - len(text)) + (30 if r['h'] < 45 else 0))
            ok += 1
        else:
            rest = [r for r in slots if r['name'] not in taken]
            if not rest:
                break
            pick = max(rest, key=lambda r: r['capacity'])
        taken.add(pick['name'])
        waste += max(0, pick['capacity'] - len(text))
    fits = len(taken) >= len(items)
    return (0 if fits else 1) * 1000 + -ok * 100 + waste / 10 + len(slots) * 0.5, fits


def choose(role, items, whitelist, text_map, images, used):
    cands = candidates_for(role, whitelist, text_map, images)
    best = None
    for page, (info, slots) in cands.items():
        if page in used:
            continue
        score, fits = score_layout(info, slots, items)
        if best is None or score < best[0]:
            best = (score, page, slots, info, fits)
    if best is None:
        return None
    return {'page': best[1], 'slots': best[2], 'info': best[3], 'fits': best[4]}


# ---------------- 页序列 ----------------

def build_plan(sections, doc_title, whitelist, text_map, images, nav):
    plan = []
    problems = []
    used = set()                      # 全篇共用：同一版式只用一次（不再重复用 p001 当封面又当目录）

    cover = choose('cover', [doc_title, '汇报人 / 日期'], whitelist, text_map, images, used)
    if cover:
        used.add(cover['page'])
        plan.append({'role': 'cover', 'items': [doc_title, '汇报人 / 日期'], **cover})
    else:
        problems.append('缺封面版式（tags 含 cover）')

    toc_items = [s['title'] for s in sections]
    toc = choose('toc', toc_items, whitelist, text_map, images, used)
    if toc:
        used.add(toc['page'])
        plan.append({'role': 'toc', 'items': toc_items, **toc})
    else:
        problems.append('缺目录版式（tags 含 toc）')

    missing_sections = 0
    for index, section in enumerate(sections, start=1):
        sec_items = ['%02d' % index, section['title']]
        sec = choose('section', sec_items, whitelist, text_map, images, used)
        if sec:
            used.add(sec['page'])
            plan.append({'role': 'section', 'items': sec_items, **sec})
        else:
            missing_sections += 1

        rest = list(section['bullets'])
        while rest:
            content = choose('content', rest, whitelist, text_map, images, used)
            if content is None:
                problems.append('「%s」剩余 %d 条要点无可用内容版式' % (section['title'], len(rest)))
                break
            used.add(content['page'])
            take = min(len(rest), len(content['slots']))
            plan.append({'role': 'content', 'items': rest[:take], 'section': section['title'], **content})
            rest = rest[take:]

    end = choose('end', ['谢谢', 'Q & A'], whitelist, text_map, images, used)
    if end:
        plan.append({'role': 'end', 'items': ['谢谢', 'Q & A'], **end})
    else:
        problems.append('缺结尾版式（tags 含 end）')

    if missing_sections:
        problems.append('缺 %d 个章节过渡版式（tags 含 section，每章一页）' % missing_sections)
    if nav == 'yes':
        problems.append('导航页尚未入库（需要带 nav 的版式）')
    return plan, problems


# ---------------- 填充 ----------------

def assign_items(plan_single):
    """给一页的 items 分配具体文字位。"""
    slots = plan_single['slots']
    used, picks = set(), []
    for text in plan_single['items']:
        fit = [r for r in slots if r['name'] not in used and r['capacity'] >= len(text)]
        if fit:
            pick = min(fit, key=lambda r: (r['capacity'] - len(text)) + (30 if r['h'] < 45 else 0))
        else:
            rest = [r for r in slots if r['name'] not in used]
            if not rest:
                break
            pick = max(rest, key=lambda r: r['capacity'])
        used.add(pick['name'])
        final, status, advice = FO.decide(text, pick['capacity'], pick['name'])
        picks.append({'slot': pick, 'text': final, 'status': status, 'advice': advice})
    return picks


def build(plan, palette, out_path):
    pages = []
    for entry in plan:
        pages.append(entry['page'])
    deck = Presentation(str(DECK))
    xml = deck.slides._sldIdLst
    keep = [list(xml)[p - 1] for p in pages]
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

    color = RGBColor(*PALETTES.get(palette, PALETTES['学术蓝']))
    report = []
    for index, entry in enumerate(plan):
        slide = deck.slides[index]
        shapes = {sh.name: sh for sh in geo.walk(slide.shapes)}
        picks = assign_items(entry)
        for item in picks:
            if item['advice']:
                report.append((entry['role'], 'advice', item['advice']))
                continue
            shape = shapes.get(item['slot']['name'])
            if shape is None or not getattr(shape, 'has_text_frame', False):
                continue
            FO.set_text(shape, item['text'])
            for para in shape.text_frame.paragraphs:
                for run in para.runs:
                    run.font.color.rgb = color
            flag = '' if item['status'] == 'ok' else ' [%s]' % item['status']
            report.append((entry['role'], 'ok', '%s ← %s%s' % (item['slot']['name'][:20], item['text'], flag)))
    deck.save(str(out_path))
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--content', required=True)
    parser.add_argument('--images', default='')
    parser.add_argument('--palette', default='学术蓝')
    parser.add_argument('--nav', default='no')
    parser.add_argument('--whitelist', default=str(WHITELIST))
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()

    images = []
    if args.images:
        images = [p for p in Path(args.images).glob('*')
                  if p.suffix.lower() in ('.jpg', '.jpeg', '.png')]

    sections = parse_content(args.content)
    doc_title = '演示文稿'
    first = Path(args.content).read_text(encoding='utf-8').split('\n')
    for line in first:
        if line.strip().startswith('# '):
            doc_title = line.strip()[2:].strip()
            break

    text_map = json.loads(TEXT_MAP.read_text(encoding='utf-8')) if TEXT_MAP.exists() else {}
    whitelist = json.loads(Path(args.whitelist).read_text(encoding='utf-8'))

    print('文案：%d 节 ｜ 图片 %d 张 ｜ 配色 %s ｜ 导航 %s ｜ 版式库 %d 页'
          % (len(sections), len(images), args.palette, args.nav, len(whitelist.get('pages', {}))))

    plan, problems = build_plan(sections, doc_title, whitelist, text_map, images, args.nav)
    print('\n页序计划：')
    for entry in plan:
        print('  [%-7s] p%03d  放 %d 条：%s' % (entry['role'], entry['page'],
                                                  len(entry['items']), ' / '.join(entry['items'])[:52]))
    if problems:
        print('\n缺版式（需要先入库）：')
        for item in dict.fromkeys(problems):
            print('  ⚠ %s' % item)

    if not plan:
        print('\n没有可用版式，未生成初稿。')
        return
    if args.dry_run:
        print('\n（dry-run，不生成文件）')
        return

    stamp = time.strftime('%m%d-%H%M')
    out = PILOT / ('draft-%s.pptx' % stamp)
    report = build(plan, args.palette, out)
    print('\n初稿：%s' % out)
    skipped = [r for r in report if r[1] == 'advice']
    print('填入 %d 条 ｜ 未填（超容量）%d 条' % (len(report) - len(skipped), len(skipped)))
    for role, _flag, msg in report[:0]:
        print('  ', role, msg)


if __name__ == '__main__':
    main()
