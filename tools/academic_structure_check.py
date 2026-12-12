# -*- coding: utf-8 -*-
"""学术稿结构一致性检查：页数、空白页、重复标题、导航一致性、标题基线漂移。

只读，不做视觉渲染。

用法：
  python tools/academic_structure_check.py <成品.pptx> [--out <目录>]
  python tools/academic_structure_check.py <成品.pptx> --expected-pages 13
  python tools/academic_structure_check.py <成品.pptx> --toc-page 2 --require-chapters

退出码：0 = 无 blocker；1 = 有 blocker（--warn-only 时 0）；2 = 参数/文件错误。
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

from pptx import Presentation
from pptx.util import Emu

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

EMU_PER_PT = 12700.0


def shape_text(shape):
    return shape.text_frame.text.strip() if getattr(shape, 'has_text_frame', False) else ''


def max_font_pt(shape):
    sizes = []
    if not getattr(shape, 'has_text_frame', False):
        return 0
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            if run.font.size is not None:
                sizes.append(run.font.size.pt)
    return max(sizes) if sizes else 0


def walk(shapes):
    for shape in shapes:
        if shape.shape_type == 6 and hasattr(shape, 'shapes'):
            yield from walk(shape.shapes)
        else:
            yield shape


def page_info(slide, page, page_w, page_h):
    shapes = list(walk(slide.shapes))
    texts = [(shape, shape_text(shape)) for shape in shapes if shape_text(shape)]
    pictures = [shape for shape in shapes if shape.shape_type == 13]
    nav = None
    for shape in shapes:
        x, y = shape.left / EMU_PER_PT, shape.top / EMU_PER_PT
        w, h = shape.width / EMU_PER_PT, shape.height / EMU_PER_PT
        if (w >= page_w * 0.9 and h <= 130 and y <= 12) or (h >= page_h * 0.9 and w <= 130 and x <= 12):
            nav = {'name': shape.name, 'box': [round(x), round(y), round(w), round(h)],
                   'orientation': 'h' if w >= page_w * 0.9 else 'v'}
            break
    title = None
    candidates = []
    for shape, text in texts:
        size = max_font_pt(shape)
        y = shape.top / EMU_PER_PT
        if 18 <= size <= 60 and y <= page_h * 0.25 and len(text) >= 2 and not re.fullmatch(r'[\d\s.、-]+', text):
            candidates.append((size, y, text, shape.name))
    if candidates:
        candidates.sort(key=lambda item: (-item[0], item[1]))
        size, y, text, name = candidates[0]
        title = {'text': text[:60], 'fontPt': size, 'y': round(y, 1), 'name': name}
    return {
        'page': page,
        'nav': nav,
        'title': title,
        'textCount': len(texts),
        'pictureCount': len(pictures),
        'blank': len(texts) == 0 and len(pictures) == 0,
    }


def looks_like_toc(slide):
    for shape in walk(slide.shapes):
        text = shape_text(shape)
        if text and ('目录' in text[:20] or text.strip().upper() == 'CONTENTS'):
            return True
    return False


def parse_toc(slide):
    entries = []
    for shape in walk(slide.shapes):
        text = shape_text(shape)
        if not text:
            continue
        for line in text.split('\n'):
            line = line.strip()
            if not line or line in ('目录', 'CONTENTS', 'Contents'):
                continue
            matched = re.match(r'^(\d{1,2})[\s.、:：-]+(.{1,24})$', line)
            if matched:
                entries.append({'no': matched.group(1), 'title': matched.group(2).strip()})
    # 去重保序
    seen, unique = set(), []
    for entry in entries:
        if entry['title'] in seen:
            continue
        seen.add(entry['title'])
        unique.append(entry)
    return unique


def main() -> int:
    parser = argparse.ArgumentParser(description='学术稿结构一致性检查（只读）')
    parser.add_argument('pptx')
    parser.add_argument('--out', default='')
    parser.add_argument('--expected-pages', type=int, default=0)
    parser.add_argument('--toc-page', type=int, default=0)
    parser.add_argument('--require-chapters', action='store_true')
    parser.add_argument('--warn-only', action='store_true')
    args = parser.parse_args()

    path = Path(args.pptx)
    if not path.exists():
        print('文件不存在：%s' % path, file=sys.stderr)
        return 2
    prs = Presentation(str(path))
    page_w, page_h = prs.slide_width / EMU_PER_PT, prs.slide_height / EMU_PER_PT
    pages = [page_info(slide, index, page_w, page_h) for index, slide in enumerate(prs.slides, 1)]
    special = {1, len(pages)}
    special.update(index for index, slide in enumerate(prs.slides, 1) if looks_like_toc(slide))
    if args.toc_page:
        special.add(args.toc_page)

    issues = []

    def add(rule, severity, page, message, detail=None):
        issues.append({'rule': rule, 'severity': severity, 'page': page, 'message': message,
                       'detail': detail})

    if args.expected_pages and len(pages) != args.expected_pages:
        add('page-count', 'blocker', 0, '页数 %d，期望 %d' % (len(pages), args.expected_pages))

    for info in pages:
        if info['blank']:
            add('blank-page', 'warn', info['page'], '空白页：没有文字也没有图片')

    titles = {}
    for info in pages:
        if not info['title']:
            continue
        key = info['title']['text'].strip()
        titles.setdefault(key, []).append(info['page'])
    for text, page_list in titles.items():
        if len(page_list) > 1:
            add('duplicate-title', 'warn', page_list[0], '标题重复：%s' % text[:30], page_list)

    navs = [info for info in pages if info['nav']]
    if len(navs) >= max(2, len(pages) // 2):
        missing = [info['page'] for info in pages if not info['nav'] and not info['blank'] and info['page'] not in special]
        if missing:
            add('nav-missing', 'warn', missing[0], '这些内容页没有检测到导航：' + ', '.join(map(str, missing)))
        thickness = [info['nav']['box'][3] if info['nav']['orientation'] == 'h' else info['nav']['box'][2]
                     for info in navs]
        if thickness and statistics.pstdev(thickness) > 8:
            add('nav-thickness', 'warn', navs[0]['page'],
                '导航厚度不一致：%d–%dpt' % (min(thickness), max(thickness)))

    ys = [info['title']['y'] for info in pages if info['title'] and info['page'] not in special]
    if len(ys) >= 3:
        median = statistics.median(ys)
        for info in pages:
            if info['title'] and info['page'] not in special and abs(info['title']['y'] - median) > 8:
                add('title-drift', 'warn', info['page'],
                    '标题基线 %0.1fpt，偏离中位数 %0.1fpt' % (info['title']['y'], median))

    if args.toc_page:
        if not 1 <= args.toc_page <= len(pages):
            print('toc-page 越界', file=sys.stderr)
            return 2
        toc = parse_toc(prs.slides[args.toc_page - 1])
        for entry in toc[:12]:
            title = entry['title']
            found = False
            for info in pages:
                if info['page'] == args.toc_page or not info['title']:
                    continue
                if title in info['title']['text'] or info['title']['text'] in title:
                    found = True
                    break
            if not found:
                severity = 'blocker' if args.require_chapters else 'warn'
                add('toc-chapter-missing', severity, args.toc_page,
                    '目录条目「%s」在正文没有对应章节页' % title)
        if not toc:
            add('toc-empty', 'warn', args.toc_page, '目录页没解析出条目')

    report = {'file': str(path), 'pages': len(pages), 'toc': [], 'issues': issues}
    if args.toc_page and 1 <= args.toc_page <= len(pages):
        report['toc'] = parse_toc(prs.slides[args.toc_page - 1])
    blocker = sum(1 for item in issues if item['severity'] == 'blocker')
    warn = len(issues) - blocker
    report['summary'] = {'blocker': blocker, 'warn': warn}

    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / 'academic-structure-check.json').write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print('报告：%s' % (out / 'academic-structure-check.json'))

    print('页数：%d  导航页：%d  blocker %d / warn %d' % (len(pages), len(navs), blocker, warn))
    for item in issues:
        print('  [%s] p%s %s：%s' % (item['severity'], item['page'] or '-', item['rule'], item['message']))
    if args.warn_only:
        return 0
    return 1 if blocker else 0


if __name__ == '__main__':
    sys.exit(main())
