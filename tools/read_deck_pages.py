# -*- coding: utf-8 -*-
"""读取 PPT 每页的文字与图片数量，供手动搭建导入。"""
import json
import sys
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn


def walk(shapes):
    for shape in shapes:
        if shape._element.tag == qn('p:grpSp'):
            yield from walk(shape.shapes)
            continue
        yield shape


def main():
    path = Path(sys.argv[1])
    prs = Presentation(str(path))
    pages = []
    for index, slide in enumerate(prs.slides, start=1):
        texts = []
        images = 0
        for shape in walk(slide.shapes):
            if shape._element.tag == qn('p:pic'):
                images += 1
                continue
            if getattr(shape, 'has_text_frame', False):
                value = shape.text_frame.text.strip()
                if value:
                    texts.append(value)
        pages.append({
            'index': index,
            'title': texts[0] if texts else '',
            'texts': texts,
            'images': images,
        })
    print(json.dumps({'pptx': str(path), 'pages': pages}, ensure_ascii=False))


if __name__ == '__main__':
    main()
