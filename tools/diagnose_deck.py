# -*- coding: utf-8 -*-
"""诊断生成的 deck：每页版式、文字量、字号、图片数、重叠与溢出。"""
import sys
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn

PX = 9525


def walk(shapes):
    for shape in shapes:
        if shape._element.tag == qn('p:grpSp'):
            yield from walk(shape.shapes)
            continue
        yield shape


def main():
    path = Path(sys.argv[1])
    prs = Presentation(str(path))
    print('页数', len(prs.slides), '｜尺寸', round(prs.slide_width / PX), 'x', round(prs.slide_height / PX))
    for index, slide in enumerate(prs.slides, start=1):
        texts, images, empty_frames = [], 0, 0
        for shape in walk(slide.shapes):
            if shape._element.tag == qn('p:pic'):
                images += 1
                continue
            if not getattr(shape, 'has_text_frame', False):
                continue
            value = shape.text_frame.text.strip()
            if not value:
                empty_frames += 1
                continue
            sizes = [run.font.size.pt for para in shape.text_frame.paragraphs
                     for run in para.runs if run.font.size]
            texts.append({
                'text': value[:24].replace('\n', '⏎'),
                'len': len(value),
                'size': max(sizes) if sizes else None,
                'w': round(shape.width / PX), 'h': round(shape.height / PX),
                'x': round(shape.left / PX), 'y': round(shape.top / PX),
            })
        over = []
        for i, a in enumerate(texts):
            for b in texts[i + 1:]:
                ox = max(0, min(a['x'] + a['w'], b['x'] + b['w']) - max(a['x'], b['x']))
                oy = max(0, min(a['y'] + a['h'], b['y'] + b['h']) - max(a['y'], b['y']))
                if ox * oy > 0.3 * min(a['w'] * a['h'], b['w'] * b['h']):
                    over.append((a['text'][:10], b['text'][:10]))
        print('\n--- p%d 文本 %d / 图 %d / 空框 %d / 重叠 %d' % (index, len(texts), images, empty_frames, len(over)))
        for row in texts[:8]:
            need = row['len'] * (row['size'] or 12) ** 2
            capacity = row['w'] * row['h'] * 0.9
            flag = '溢出' if need > capacity * 1.6 else ''
            print('   [%spt] %dx%d @(%d,%d) len=%d %s %s' % (row['size'], row['w'], row['h'],
                                                             row['x'], row['y'], row['len'], row['text'], flag))
        if over:
            print('   重叠:', over[:3])


if __name__ == '__main__':
    main()
