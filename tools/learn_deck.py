# -*- coding: utf-8 -*-
"""版式学习（第一步：体检 + 净化）。

- 统计每页的形状构成：图片 / 组合（内部是形状还是图片）/ 文本 / 装饰
- 识别重复图片（logo）并列出候选
- 把文字改成「标题 / 小标题 / 正文」占位
- 输出净化后的 deck + 体检 JSON

用法：python learn_deck.py <deck.pptx> --out free/learn/<name>
"""
import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn
from pptx.util import Pt

HELD = {
    'h1': '标题',
    'h2': '小标题',
    'body': '正文',
}


def shape_kind(shape):
    tag = shape._element.tag
    if tag == qn('p:pic'):
        return 'picture'
    if tag == qn('p:grpSp'):
        kinds = [shape_kind(child) for child in shape.shapes]
        pictures = kinds.count('picture')
        if pictures and pictures == len(kinds):
            return 'picture-group'
        if pictures:
            return 'mixed-group'
        return 'shape-group'
    if shape.has_text_frame and shape.text_frame.text.strip():
        return 'text'
    return 'shape'


def walk(shapes):
    for shape in shapes:
        yield shape
        if shape._element.tag == qn('p:grpSp'):
            yield from walk(shape.shapes)


def text_sizes(shape):
    sizes = []
    for frame in walk([shape]):
        if not frame.has_text_frame:
            continue
        for para in frame.text_frame.paragraphs:
            for run in para.runs:
                if run.font.size:
                    sizes.append(run.font.size.pt)
    return sizes


def blob_hash(shape):
    try:
        return hashlib.sha1(shape.image.blob).hexdigest()[:12]
    except Exception:
        return ''


def analyse(prs):
    slides = []
    blobs = defaultdict(list)
    for index, slide in enumerate(prs.slides, start=1):
        entry = {'slide': index, 'shapes': 0, 'pictures': 0, 'shapeGroups': 0,
                 'pictureGroups': 0, 'mixedGroups': 0, 'texts': 0, 'decor': 0,
                 'picturesDetail': [], 'textInfo': []}
        for shape in slide.shapes:
            entry['shapes'] += 1
            kind = shape_kind(shape)
            if kind == 'picture':
                entry['pictures'] += 1
                digest = blob_hash(shape)
                if digest:
                    blobs[digest].append(index)
                entry['picturesDetail'].append({
                    'name': shape.name, 'hash': digest,
                    'x': round(shape.left / 9525), 'y': round(shape.top / 9525),
                    'w': round(shape.width / 9525), 'h': round(shape.height / 9525),
                })
            elif kind == 'picture-group':
                entry['pictureGroups'] += 1
            elif kind == 'mixed-group':
                entry['mixedGroups'] += 1
            elif kind == 'shape-group':
                entry['shapeGroups'] += 1
            elif kind == 'text':
                entry['texts'] += 1
                sizes = text_sizes(shape)
                entry['textInfo'].append({
                    'name': shape.name,
                    'size': max(sizes) if sizes else None,
                    'chars': len(shape.text_frame.text.strip()),
                    'x': round(shape.left / 9525), 'y': round(shape.top / 9525),
                })
            else:
                entry['decor'] += 1
        slides.append(entry)
    return slides, blobs


def placeholder_text(slide):
    """把文字改成 标题/小标题/正文 占位：最大字号=标题，其余按长度分级别。"""
    entries = []
    for shape in walk(slide.shapes):
        if not shape.has_text_frame:
            continue
        text = shape.text_frame.text.strip()
        if not text:
            continue
        sizes = text_sizes(shape)
        entries.append((max(sizes) if sizes else 0, len(text), shape))
    if not entries:
        return
    entries.sort(key=lambda item: (-item[0], -item[1]))
    biggest = entries[0][0]
    for order, (size, length, shape) in enumerate(entries):
        if order == 0:
            label = HELD['h1']
        elif size >= biggest * 0.6 and length <= 30:
            label = HELD['h2']
        else:
            label = HELD['body']
        frame = shape.text_frame
        first = True
        for para in frame.paragraphs:
            if first:
                if para.runs:
                    para.runs[0].text = label
                    for run in para.runs[1:]:
                        run.text = ''
                else:
                    para.text = label
                first = False
            else:
                if para.runs:
                    for run in para.runs:
                        run.text = ''
                else:
                    para.text = ''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('deck')
    parser.add_argument('--out', default='')
    args = parser.parse_args()

    src = Path(args.deck)
    prs = Presentation(str(src))
    slides, blobs = analyse(prs)

    logo_candidates = []
    for digest, pages in blobs.items():
        if len(pages) >= max(3, len(prs.slides) * 0.15):
            sample = next(item for slide in slides for item in slide['picturesDetail'] if item['hash'] == digest)
            logo_candidates.append({'hash': digest, 'count': len(pages),
                                    'w': sample['w'], 'h': sample['h'], 'firstPages': pages[:5]})

    for slide in prs.slides:
        placeholder_text(slide)

    out_dir = Path(args.out) if args.out else Path(__file__).resolve().parent.parent / 'free' / 'learn' / src.stem
    out_dir.mkdir(parents=True, exist_ok=True)
    clean = out_dir / (src.stem + '.sanitized.pptx')
    prs.save(str(clean))

    report = {
        'source': str(src),
        'slides': len(prs.slides),
        'totalPictures': sum(s['pictures'] for s in slides),
        'totalShapeGroups': sum(s['shapeGroups'] for s in slides),
        'totalPictureGroups': sum(s['pictureGroups'] for s in slides),
        'totalMixedGroups': sum(s['mixedGroups'] for s in slides),
        'logoCandidates': sorted(logo_candidates, key=lambda item: -item['count']),
        'slides': slides,
    }
    (out_dir / 'intake.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print('净化 deck：', clean)
    print('体检：', out_dir / 'intake.json')
    print('页数', report['slides'],
          '｜图片', report['totalPictures'],
          '｜形状组', report['totalShapeGroups'],
          '｜图片组', report['totalPictureGroups'],
          '｜混合组', report['totalMixedGroups'])
    print('logo 候选', len(report['logoCandidates']))
    for item in report['logoCandidates'][:5]:
        print('   hash', item['hash'], '出现在', item['count'], '页', '尺寸', item['w'], 'x', item['h'])


if __name__ == '__main__':
    main()
