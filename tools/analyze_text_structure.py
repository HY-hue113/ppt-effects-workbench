# -*- coding: utf-8 -*-
"""语义级文本结构分析：逐页抽取文字块、层级（标题/正文/页脚）、阅读顺序、富文本属性。

用法：
  python analyze_text_structure.py --pptx 成品.pptx [--out 结构.json] [--brief]

输出（JSON）：
  { pages: [ { page, blocks: [ { role, order, bbox, text, paragraphs:[{text,level,bullet,align,runs:[…]}] } ] } ] }
不修改 pptx；表格内文字、组合内文字都会抽取。
"""
import argparse
import json
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn

EMU = 914400.0


def shape_text_frames(shape):
    """返回本形状内的 text_frame 列表（递归组合、表格单元格）。"""
    frames = []
    if getattr(shape, 'has_text_frame', False):
        frames.append(shape.text_frame)

    if shape.shape_type == 6:  # group
        for child in shape.shapes:
            frames.extend(shape_text_frames(child))
    return frames


def run_info(run):
    font = run.font
    color = None
    try:
        if font.color and font.color.type is not None and font.color.rgb is not None:
            color = str(font.color.rgb)
    except Exception:
        color = None
    return {
        'text': run.text,
        'bold': bool(font.bold),
        'italic': bool(font.italic),
        'size': float(font.size.pt) if font.size is not None else None,
        'font': font.name,
        'color': color,
    }


def paragraph_info(paragraph):
    p = paragraph._p
    ppr = p.find(qn('a:pPr'))
    level = 0
    bullet = None
    align = None
    if ppr is not None:
        try:
            level = int(ppr.get('lvl') or 0)
        except ValueError:
            level = 0
        align = ppr.get('algn')
        for child in ppr:
            local = child.tag.split('}')[-1]
            if local in ('buChar', 'buAutoNum', 'buBlip'):
                bullet = local
                break
    runs = [run_info(run) for run in paragraph.runs if run.text]
    size = max([r['size'] for r in runs if r['size']], default=None)
    return {
        'text': ''.join(run.text for run in paragraph.runs).strip(),
        'level': level,
        'bullet': bullet,
        'align': align,
        'size': size,
        'runs': runs,
    }


def block_of(shape, frames):
    paragraphs = []
    for frame in frames:
        for paragraph in frame.paragraphs:
            info = paragraph_info(paragraph)
            if info['text']:
                paragraphs.append(info)
    if not paragraphs:
        return None
    size = max([p['size'] for p in paragraphs if p['size']], default=None)
    text = '\n'.join(p['text'] for p in paragraphs)
    bbox = {
        'left': round(shape.left / EMU, 2) if shape.left is not None else None,
        'top': round(shape.top / EMU, 2) if shape.top is not None else None,
        'width': round(shape.width / EMU, 2) if shape.width is not None else None,
        'height': round(shape.height / EMU, 2) if shape.height is not None else None,
    }
    c_nv = shape._element.find('.//' + qn('p:cNvPr')) if hasattr(shape, '_element') else None
    return {
        'shape': (c_nv.get('name', '') if c_nv is not None else ''),
        'shapeId': (c_nv.get('id', '') if c_nv is not None else ''),
        'bbox': bbox, 'text': text, 'size': size, 'paragraphs': paragraphs,
    }


def classify(blocks, slide_height):
    if not blocks:
        return blocks
    sizes = sorted([b['size'] for b in blocks if b['size']], reverse=True)
    top_size = sizes[0] if sizes else None
    for block in blocks:
        top = block['bbox']['top'] or 0.0
        size = block['size'] or 0
        length = len(block['text'])
        if top_size and size >= top_size - 0.5 and length <= 60 and top < slide_height * 0.45:
            block['role'] = 'title'
        elif top > slide_height * 0.88 and size <= (top_size or 0) * 0.7:
            block['role'] = 'footer'
        elif length <= 30 and size and top_size and size >= top_size * 0.75:
            block['role'] = 'subtitle'
        else:
            block['role'] = 'body'
    # 阅读顺序：按行带（top 聚簇）再按 left
    ordered = sorted(blocks, key=lambda b: (round((b['bbox']['top'] or 0) / 0.6), b['bbox']['left'] or 0))
    for index, block in enumerate(ordered, start=1):
        block['order'] = index
    return ordered


def analyze(pptx) -> dict:
    deck = Presentation(str(pptx))
    height = deck.slide_height / EMU
    pages = []
    for page, slide in enumerate(deck.slides, start=1):
        blocks = []
        for shape in slide.shapes:
            if getattr(shape, 'has_table', False):
                for row_index, row in enumerate(shape.table.rows):
                    for col_index, cell in enumerate(row.cells):
                        if cell.text_frame is None:
                            continue
                        info = block_of(shape, [cell.text_frame])
                        if info:
                            info['cell'] = [row_index, col_index]
                            blocks.append(info)
                continue
            frames = shape_text_frames(shape)
            info = block_of(shape, frames)
            if info:
                blocks.append(info)
        blocks = classify(blocks, height)
        roles = {}
        for block in blocks:
            roles[block['role']] = roles.get(block['role'], 0) + 1
        pages.append({'page': page, 'roles': roles, 'blocks': blocks})
    return {'pptx': str(pptx), 'pages': pages}


def brief(data: dict) -> str:
    lines = []
    for page in data['pages']:
        title = next((b['text'].splitlines()[0] for b in page['blocks'] if b['role'] == 'title'), '')
        body_count = sum(1 for b in page['blocks'] if b['role'] == 'body')
        lines.append('p%d  标题：%s  | 正文块 %d' % (page['page'], title[:40], body_count))
    return '\n'.join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--pptx', required=True)
    parser.add_argument('--out', default='')
    parser.add_argument('--brief', action='store_true')
    args = parser.parse_args()
    data = analyze(args.pptx)
    if args.out:
        Path(args.out).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
        print('输出:', args.out)
    if args.brief or not args.out:
        print(brief(data))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
