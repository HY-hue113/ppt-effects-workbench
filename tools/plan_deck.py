# -*- coding: utf-8 -*-
"""搭建第一步/第二步的自动化：文档 → 篇章框架 + 页计划（含每页素材需求）。

用法：
  python plan_deck.py <文档> [--images 6] [--nav yes|no] [--out plan.json]
  python plan_deck.py --demo          # 用内置样例跑一份计划

输出结构：
{
  "chapters": [{"no": 1, "title": "..."}],
  "pages": [
    {"index":1,"kind":"cover","title":"...","texts":0,"images":1,"nav":false},
    {"index":2,"kind":"toc","title":"目录","texts":1,"images":0,"nav":false},
    {"index":3,"kind":"section","title":"第一章 ...","texts":1,"images":0,"nav":false},
    {"index":4,"kind":"content","title":"1.1 ...","texts":2,"images":1,"nav":true,"chapter":1},
    {"index":9,"kind":"end","title":"谢谢","texts":1,"images":0,"nav":false}
  ]
}
"""
import argparse
import json
import math
import re
from pathlib import Path

CHARS_PER_PAGE = 260          # 每页正文目标字数
MAX_TEXTS_PER_PAGE = 4        # 一页最多几个文段
MIN_TEXTS_PER_PAGE = 1


def read_blocks(path: Path):
    """读文档 → [{text, level}]，level=0 正文，1/2 标题层级。"""
    suffix = path.suffix.lower()
    if suffix == '.docx':
        from docx import Document
        doc = Document(str(path))
        blocks = []
        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue
            style = (para.style.name or '').lower()
            level = 0
            if 'heading 1' in style or '标题 1' in style:
                level = 1
            elif 'heading 2' in style or '标题 2' in style:
                level = 2
            elif re.match(r'^第[一二三四五六七八九十0-9]+[章节部分]', text):
                level = 1
            blocks.append({'text': text, 'level': level})
        return blocks
    text = path.read_text(encoding='utf-8', errors='replace')
    blocks = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if re.match(r'^#{1,2}\s+', line):
            level = 1 if line.startswith('# ') else 2
            blocks.append({'text': re.sub(r'^#+\s*', '', line), 'level': level})
        elif re.match(r'^第[一二三四五六七八九十0-9]+[章节部分]', line):
            blocks.append({'text': line, 'level': 1})
        else:
            blocks.append({'text': line, 'level': 0})
    return blocks


def build_outline(blocks):
    """按标题切章：level1 若 ≥2 篇则按 level1 切，否则退用 level2（文档只有一个大标题时）。"""
    level1 = sum(1 for b in blocks if b['level'] == 1)
    level2 = sum(1 for b in blocks if b['level'] == 2)
    chapter_level = 1 if level1 >= 2 else (2 if level2 >= 2 else 1)
    chapters = []
    current = None
    for block in blocks:
        if block['level'] == 1 and chapter_level == 2:
            continue                      # 文档大标题不当章节
        if block['level'] == chapter_level:
            current = {'title': block['text'], 'blocks': []}
            chapters.append(current)
        elif block['level'] == 0:
            if current is None:
                current = {'title': '正文', 'blocks': []}
                chapters.append(current)
            current['blocks'].append(block)
    if not chapters:
        chapters = [{'title': '正文', 'blocks': blocks}]
    return chapters


def split_blocks(blocks, per_page=None):
    """把一章的正文切成若干页；表单型每页 per_page=6 个字段。"""
    usable = [b for b in blocks if b['text'].strip() and b['level'] == 0]
    if per_page:
        return [usable[i:i + per_page] for i in range(0, len(usable), per_page)] or [[{'text': '（暂无内容）', 'level': 0}]]
    if not usable:
        return [[{'text': '（本章暂无正文）', 'level': 0}]]
    pages = []
    buffer = []
    count = 0
    for block in usable:
        buffer.append(block)
        count += len(block['text'])
        if count >= CHARS_PER_PAGE or len(buffer) >= MAX_TEXTS_PER_PAGE:
            pages.append(buffer)
            buffer = []
            count = 0
    if buffer:
        pages.append(buffer)
    # 合并过短的页（只有 1 段且很短）到前一页
    merged = []
    for page in pages:
        if merged and len(page) == 1 and len(page[0]['text']) < 40 and len(merged[-1]) < MAX_TEXTS_PER_PAGE:
            merged[-1].extend(page)
        else:
            merged.append(page)
    return merged


def looks_like_form(blocks):
    """表单/表格型文档：大量“字段：值”短行。"""
    import re
    lines = [b['text'].strip() for b in blocks if b['level'] == 0 and b['text'].strip()]
    if len(lines) < 4:
        return False
    fields = [line for line in lines if re.match(r'^.{2,14}[：:]', line) and len(line) <= 40]
    return len(fields) >= max(4, int(len(lines) * 0.4))


def form_title(blocks):
    for block in blocks:
        text = block['text'].strip()
        if text and '：' not in text and ':' not in text and 2 <= len(text) <= 30:
            return text
    return (blocks[0]['text'].strip()[:24] if blocks else '汇报')


def plan(blocks, images=0, want_nav=True):
    form = looks_like_form(blocks)
    chapters = build_outline(blocks)
    if form:
        # 表单型：不按字段分章，整份当一个章节、每页 6 个字段
        chapters = [{'title': form_title(blocks), 'blocks': blocks}]
    pages = []

    def add(kind, title, texts=0, imgs=0, chapter=None):
        pages.append({
            'index': len(pages) + 1,
            'kind': kind,
            'title': title,
            'texts': texts,
            'images': imgs,
            'nav': False,
            'chapter': chapter,
        })

    titles = [b['text'] for b in blocks if b['level'] == 1]
    deck_title = titles[0] if titles else (chapters[0]['title'] if chapters else '汇报')
    add('cover', deck_title, texts=0, imgs=1 if images > 0 else 0)
    if len(chapters) >= 2:
        add('toc', '目录', texts=len(chapters), imgs=0)

    remaining_images = max(0, images)
    per_page = 6 if form else None
    content_slots = sum(len(split_blocks(ch['blocks'], per_page)) for ch in chapters)
    images_per_page = 1 if remaining_images and content_slots else 0

    for number, chapter in enumerate(chapters, start=1):
        if not want_nav:
            # 没有导航时用章节页提示换章；有导航则靠导航条上的章节名，不再插章节页
            add('section', chapter['title'], texts=1, imgs=0, chapter=number)
        for page in split_blocks(chapter['blocks'], per_page):
            use_images = min(images_per_page, remaining_images)
            remaining_images -= use_images
            add('content', page[0]['text'][:24], texts=min(MAX_TEXTS_PER_PAGE, max(MIN_TEXTS_PER_PAGE, len(page))),
                imgs=use_images, chapter=number)

    # 剩余图片平摊到内容页
    content_pages = [p for p in pages if p['kind'] == 'content']
    index = 0
    while remaining_images > 0 and content_pages:
        page = content_pages[index % len(content_pages)]
        page['images'] += 1
        remaining_images -= 1
        index += 1

    add('end', '谢谢', texts=1, imgs=0)

    if want_nav:
        for page in pages:
            page['nav'] = page['kind'] == 'content'

    return {
        'form': form,
        'chapters': [{'no': i + 1, 'title': c['title']} for i, c in enumerate(chapters)],
        'pages': pages,
    }


DEMO = '''# 城市水环境治理进展

## 一、研究背景

城市水环境治理是近年城市更新的重点方向。随着城镇化率提升，合流制溢流、面源污染、内涝风险叠加，传统末端治理难以支撑系统性改善。

国内外经验表明，源头减排、过程控制、系统治理三者结合，才能在有限投资下取得稳定效果。本报告梳理三个方面的进展。

## 二、关键技术与实践

海绵城市改造通过透水铺装、下凹绿地、雨水花园等措施，削减径流峰值。监测数据显示，试点片区径流系数下降约百分之十五。

管网提质增效聚焦雨污分流与破损修复，是提升收集率的关键。部分城市通过非开挖修复，将渗漏率降低到较低水平。

智慧调度利用在线监测与模型耦合，实现泵站与调蓄设施的联动，减少溢流频次。

## 三、下一步建议

建议在规划层面建立流域统筹机制，在实施层面优先补齐管网短板，在运维层面建立长效监测与评估体系。
'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('doc', nargs='?', default='')
    parser.add_argument('--images', type=int, default=3)
    parser.add_argument('--nav', default='yes', choices=['yes', 'no'])
    parser.add_argument('--demo', action='store_true')
    parser.add_argument('--out', default='')
    args = parser.parse_args()

    if args.demo or not args.doc:
        tmp = Path(__file__).resolve().parent.parent / 'docs' / '_plan_demo.md'
        tmp.write_text(DEMO, encoding='utf-8')
        blocks = read_blocks(tmp)
    else:
        blocks = read_blocks(Path(args.doc))

    result = plan(blocks, images=args.images, want_nav=(args.nav == 'yes'))
    result['meta'] = {'images': args.images, 'nav': args.nav == 'yes'}

    text = json.dumps(result, ensure_ascii=False, indent=1)
    if args.out:
        Path(args.out).write_text(text, encoding='utf-8')
        print('写入：', args.out)
    else:
        print(text)


if __name__ == '__main__':
    main()
