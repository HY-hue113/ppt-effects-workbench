# -*- coding: utf-8 -*-
"""把 deck 里的图片与图片填充统一替换成给定图片（循环复用）。

用法：
  python replace_images.py <deck.pptx> --images a.jpg,b.jpg,... --out <deck-filled.pptx>
"""
import argparse
import json
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn


def walk(shapes):
    for shape in shapes:
        yield shape
        if shape._element.tag == qn('p:grpSp'):
            yield from walk(shape.shapes)


def blip_targets(shape):
    """返回该形状里所有 a:blip 元素（图片本体或图片填充）。"""
    element = shape._element
    if element.tag == qn('p:pic'):
        blip = element.find('.//' + qn('a:blip'))
        return [blip] if blip is not None else []
    fills = element.findall('.//' + qn('a:blipFill'))
    out = []
    for fill in fills:
        blip = fill.find(qn('a:blip'))
        if blip is not None:
            out.append(blip)
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('deck')
    parser.add_argument('--images', required=True)
    parser.add_argument('--out', default='')
    args = parser.parse_args()

    images = [Path(p) for p in args.images.split(',') if p.strip()]
    for image in images:
        if not image.exists():
            raise SystemExit('图片不存在：%s' % image)

    prs = Presentation(args.deck)
    counter = {'pictures': 0, 'fills': 0, 'shapes': 0, 'skipped': 0}
    cursor = 0

    for slide in prs.slides:
        for shape in walk(slide.shapes):
            blips = blip_targets(shape)
            if not blips:
                continue
            counter['shapes'] += 1
            image = images[cursor % len(images)]
            cursor += 1
            try:
                image_part, r_id = slide.part.get_or_add_image_part(str(image))
            except Exception:
                counter['skipped'] += 1
                continue
            for blip in blips:
                blip.set(qn('r:embed'), r_id)
                for attr in ('r:link', 'r:pict'):
                    if blip.get(qn(attr)):
                        del blip.attrib[qn(attr)]
                if blips.index(blip) == 0:
                    counter['pictures'] += 1 if shape._element.tag == qn('p:pic') else 0
                    counter['fills'] += 0 if shape._element.tag == qn('p:pic') else 1

    out = Path(args.out) if args.out else Path(args.deck).with_name(Path(args.deck).stem + '-filled.pptx')
    prs.save(str(out))
    report = {'out': str(out), 'images': [str(p) for p in images], **counter}
    out.with_name('replace-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print('替换完成：', out)
    print('图片形状 %d ｜ 图片填充 %d ｜ 跳过 %d' % (counter['pictures'], counter['fills'], counter['skipped']))


if __name__ == '__main__':
    main()
