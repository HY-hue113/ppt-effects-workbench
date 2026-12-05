# -*- coding: utf-8 -*-
"""deck IR：把一份 pptx 归一成统一中间表示（页 / 文本块 / 图片槽 / 切换），供分析、改版、校验共用。

用法：
  python deck_ir.py --pptx 成品.pptx --out deck.json
  python deck_ir.py --pptx deck.json --validate   （校验 IR 字段）

IR 结构：
  { version, pptx, slideSize:{width,height}, pages:[ { page, transition, blocks:[…], images:[…] } ] }
blocks 直接复用 analyze_text_structure 的结构（role/order/bbox/paragraphs）。
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.oxml.ns import qn

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from analyze_text_structure import analyze  # noqa: E402

P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'


def _blob_hash(slide, blip):
    r_id = blip.get(qn('r:embed'))
    if not r_id:
        return ''
    try:
        return hashlib.sha1(slide.part.related_part(r_id).blob).hexdigest()
    except Exception:
        return ''


def page_images(slide):
    rels = slide.part.rels
    out = []
    root = slide._element
    bg = root.find('.//' + qn('p:bg'))
    if bg is not None:
        blip = bg.find('.//' + qn('a:blip'))
        if blip is not None:
            out.append({'carrier': 'bg', 'shape': '', 'media': _media_of(rels, blip), 'hash': _blob_hash(slide, blip)})
    for pic in root.iter(qn('p:pic')):
        blip = pic.find('.//' + qn('a:blip'))
        if blip is None:
            continue
        c_nv = pic.find('.//' + qn('p:cNvPr'))
        out.append({'carrier': 'pic', 'shape': c_nv.get('name', '') if c_nv is not None else '',
                    'media': _media_of(rels, blip), 'hash': _blob_hash(slide, blip)})
    for shape in root.iter(qn('p:sp')):
        fill = shape.find('.//' + qn('a:blipFill'))
        if fill is None:
            continue
        blip = fill.find('.//' + qn('a:blip'))
        if blip is None:
            continue
        c_nv = shape.find('.//' + qn('p:cNvPr'))
        out.append({'carrier': 'fill', 'shape': c_nv.get('name', '') if c_nv is not None else '',
                    'media': _media_of(rels, blip), 'hash': _blob_hash(slide, blip)})
    for index, item in enumerate(out):
        item['blipOrder'] = index
    return out


def _media_of(rels, blip):
    r_id = blip.get(qn('r:embed'))
    if not r_id:
        return ''
    try:
        return str(rels[r_id].target_part.partname).lstrip('/')
    except Exception:
        return ''


def transition_kind(slide):
    for node in slide._element.iter():
        local = etree.QName(node).localname
        if local in ('morph', 'fade', 'push', 'wipe', 'cover'):
            return local
    return 'none'


def build_ir(pptx) -> dict:
    text = analyze(pptx)
    deck = Presentation(str(pptx))
    pages = []
    for index, slide in enumerate(deck.slides):
        page = text['pages'][index]
        pages.append({
            'page': page['page'],
            'transition': transition_kind(slide),
            'blocks': page['blocks'],
            'images': page_images(slide),
        })
    return {
        'version': 1,
        'pptx': str(pptx),
        'slideSize': {'width': deck.slide_width, 'height': deck.slide_height},
        'pages': pages,
    }


def validate(ir) -> list:
    errors = []
    if ir.get('version') != 1:
        errors.append('version 必须为 1')
    if not isinstance(ir.get('pages'), list) or not ir['pages']:
        errors.append('pages 为空')
    for page in ir.get('pages') or []:
        if not isinstance(page.get('page'), int):
            errors.append('page 页号缺失')
        if 'blocks' not in page or 'images' not in page:
            errors.append('p%s 缺少 blocks/images' % page.get('page'))
        for block in page.get('blocks') or []:
            if block.get('role') not in ('title', 'subtitle', 'body', 'footer'):
                errors.append('p%s 块角色非法：%s' % (page.get('page'), block.get('role')))
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--pptx', required=True)
    parser.add_argument('--out', default='')
    parser.add_argument('--validate', action='store_true')
    args = parser.parse_args()
    if args.validate:
        data = json.loads(Path(args.pptx).read_text(encoding='utf-8'))
        errors = validate(data)
        print('IR 校验:', 'OK' if not errors else 'FAIL')
        for error in errors[:10]:
            print(' -', error)
        return 0 if not errors else 1
    data = build_ir(args.pptx)
    if args.out:
        Path(args.out).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
        print('输出:', args.out)
    print('页数:', len(data['pages']), '| 图片槽:', sum(len(page['images']) for page in data['pages']))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
