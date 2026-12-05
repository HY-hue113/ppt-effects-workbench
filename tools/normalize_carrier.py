# -*- coding: utf-8 -*-
"""图片承载归一化：把「背景图填充」转成整页插入图片，便于跨页/跨段做 morph 配对。

用法：
  python normalize_carrier.py --pptx in.pptx [--out out.pptx] [--pages 6,7] [--name bg-photo]

--pages：只转换这些页（拼接时只给接缝相邻页）；留空=整册。
保留背景的 a:srcRect 裁剪与 a:alphaModFix 透明度，避免构图/透明度变化。
"""
import argparse
import copy
import io
import shutil
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn

P = qn('p:pic')
BG = qn('p:bg')
A_BLIP = qn('a:blip')
A_BLIP_FILL = qn('a:blipFill')
A_SRC_RECT = qn('a:srcRect')
A_ALPHA = qn('a:alphaModFix')
R_EMBED = qn('r:embed')


def _to_back(slide, element):
    sp_tree = slide.shapes._spTree
    anchor = sp_tree.find(qn('p:grpSpPr'))
    if anchor is not None:
        anchor.addnext(element)
    else:
        sp_tree.insert(2, element)


def _apply_carrier_fx(source_blip_fill, picture):
    if source_blip_fill is None:
        return
    target_fill = picture._element.find('.//' + A_BLIP_FILL)
    if target_fill is None:
        return
    target_blip = target_fill.find(A_BLIP)
    source_blip = source_blip_fill.find(A_BLIP)
    if target_blip is not None and source_blip is not None:
        for child in list(source_blip):
            if child.tag == A_ALPHA:
                target_blip.append(copy.deepcopy(child))
    source_rect = source_blip_fill.find(A_SRC_RECT)
    if source_rect is not None and target_blip is not None:
        for old in target_fill.findall(A_SRC_RECT):
            target_fill.remove(old)
        target_fill.insert(list(target_fill).index(target_blip) + 1, copy.deepcopy(source_rect))



def _convert_fill_shapes(slide, name_prefix='img'):
    """把顶层 p:sp（a:blipFill）转成 p:pic：保留位置/大小/旋转/flip、裁剪与透明度。"""
    converted = []
    index = 0
    for shape in list(slide.shapes):
        element = shape._element
        if element.tag != qn('p:sp'):
            continue
        fill = element.find('.//' + A_BLIP_FILL)
        if fill is None:
            continue
        blip = fill.find('.//' + A_BLIP)
        if blip is None:
            continue
        r_id = blip.get(R_EMBED)
        if not r_id:
            continue
        try:
            part = slide.part.related_part(r_id)
            blob = part.blob
        except Exception:
            continue
        xfrm = element.find('.//' + qn('a:xfrm'))
        if xfrm is None:
            continue
        off = xfrm.find(qn('a:off'))
        ext = xfrm.find(qn('a:ext'))
        if off is None or ext is None:
            continue
        try:
            left, top = int(off.get('x')), int(off.get('y'))
            width, height = int(ext.get('cx')), int(ext.get('cy'))
        except (TypeError, ValueError):
            continue
        if width <= 0 or height <= 0:
            continue
        picture = slide.shapes.add_picture(io.BytesIO(blob), left, top, width=width, height=height)
        index += 1
        picture.name = '%s-%d' % (name_prefix, index)
        # 保留旋转/flip：用源 xfrm 替换图片的 xfrm（add_picture 已按 left/top/size 建好）
        target_xfrm = picture._element.find('.//' + qn('a:xfrm'))
        if target_xfrm is not None:
            for attr in ('rot', 'flipH', 'flipV'):
                if xfrm.get(attr) is not None:
                    target_xfrm.set(attr, xfrm.get(attr))
        _apply_carrier_fx(fill, picture)
        parent = element.getparent()
        position = list(parent).index(element)
        parent.remove(element)
        parent.insert(position, picture._element)
        converted.append(picture.name)
    return converted


def _flatten_group_pictures(slide):
    """把组合（一层）里的 p:pic 按组坐标换算成顶层图片，保留名字/旋转/裁剪。

    用于拼接接缝：组合内图片无法参与 morph 的跨页配对，摊平后可按名配对。
    """
    root = slide._element
    converted = []
    for group in list(root.iter(qn('p:grpSp'))):
        gxfrm = group.find('.//' + qn('a:xfrm'))
        if gxfrm is None:
            continue
        goff = gxfrm.find(qn('a:off'))
        gext = gxfrm.find(qn('a:ext'))
        choff = gxfrm.find(qn('a:chOff'))
        chext = gxfrm.find(qn('a:chExt'))
        if None in (goff, gext, choff, chext):
            continue
        gx, gy = int(goff.get('x')), int(goff.get('y'))
        gcx, gcy = int(gext.get('cx')), int(gext.get('cy'))
        cox, coy = int(choff.get('x')), int(choff.get('y'))
        ccx, ccy = int(chext.get('cx')), int(chext.get('cy'))
        if ccx <= 0 or ccy <= 0:
            continue
        scale_x = gcx / ccx
        scale_y = gcy / ccy
        for pic in list(group.iter(qn('p:pic'))):
            xfrm = pic.find('.//' + qn('a:xfrm'))
            if xfrm is None:
                continue
            off = xfrm.find(qn('a:off'))
            ext = xfrm.find(qn('a:ext'))
            if off is None or ext is None:
                continue
            cx, cy = int(off.get('x')), int(off.get('y'))
            cw, ch = int(ext.get('cx')), int(ext.get('cy'))
            world_x = int(gx + (cx - cox) * scale_x)
            world_y = int(gy + (cy - coy) * scale_y)
            world_w = max(1, int(cw * scale_x))
            world_h = max(1, int(ch * scale_y))
            blip = pic.find('.//' + A_BLIP)
            if blip is None:
                continue
            r_id = blip.get(R_EMBED)
            try:
                blob = slide.part.related_part(r_id).blob
            except Exception:
                continue
            name = ''
            c_nv = pic.find('.//' + qn('p:cNvPr'))
            if c_nv is not None:
                name = c_nv.get('name', '')
            picture = slide.shapes.add_picture(io.BytesIO(blob), world_x, world_y, width=world_w, height=world_h)
            if name:
                picture.name = name
            target_xfrm = picture._element.find('.//' + qn('a:xfrm'))
            if target_xfrm is not None:
                for attr in ('rot', 'flipH', 'flipV'):
                    if xfrm.get(attr) is not None:
                        target_xfrm.set(attr, xfrm.get(attr))
            _apply_carrier_fx(pic.find('.//' + A_BLIP_FILL), picture)
            parent = group.getparent()
            index = list(parent).index(group)
            parent.insert(index, picture._element)
            pic.getparent().remove(pic)
            converted.append(picture.name)
    return converted

def normalize(deck_path: Path, out_path: Path, name: str = 'bg-photo', pages=None, fills: bool = False, flatten_groups: bool = False) -> dict:
    deck = Presentation(str(deck_path))
    width, height = deck.slide_width, deck.slide_height
    wanted = None
    if pages:
        wanted = {int(p) for p in pages if int(p) > 0}
    converted = 0
    converted_pages = []
    fill_shapes = []
    for index, slide in enumerate(deck.slides, start=1):
        if wanted is not None and index not in wanted:
            continue
        bg = slide._element.find('.//' + BG)
        blip_fill = bg.find('.//' + A_BLIP_FILL) if bg is not None else None
        blip = bg.find('.//' + A_BLIP) if bg is not None else None
        if bg is not None and blip is not None:
            r_id = blip.get(R_EMBED)
            if r_id:
                try:
                    blob = slide.part.related_part(r_id).blob
                    picture = slide.shapes.add_picture(io.BytesIO(blob), 0, 0, width=width, height=height)
                    picture.name = name
                    _to_back(slide, picture._element)
                    _apply_carrier_fx(blip_fill, picture)
                    parent = bg.getparent()
                    if parent is not None:
                        parent.remove(bg)
                    converted += 1
                    converted_pages.append(index)
                except Exception:
                    pass
        if fills:
            fill_shapes.extend(_convert_fill_shapes(slide))
        if flatten_groups:
            fill_shapes.extend(_flatten_group_pictures(slide))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    deck.save(str(out_path))
    return {'converted': converted, 'slides': converted_pages, 'fills': len(fill_shapes), 'out': str(out_path)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--pptx', required=True)
    parser.add_argument('--out', default='')
    parser.add_argument('--name', default='bg-photo')
    parser.add_argument('--pages', default='', help='只处理这些页，逗号分隔')
    parser.add_argument('--fills', action='store_true', help='同时把顶层图片填充形状转成图片对象')
    parser.add_argument('--flatten-groups', action='store_true', help='把组合内图片摊平成顶层图片（拼接接缝用）')
    args = parser.parse_args()
    source = Path(args.pptx)
    target = Path(args.out) if args.out else source
    if not source.is_file():
        print('文件不存在：' + str(source))
        return 1
    pages = [item.strip() for item in args.pages.split(',') if item.strip()]
    work = source if target == source else source.with_name(source.stem + '-norm.pptx')
    result = normalize(source, work, args.name, pages, fills=args.fills, flatten_groups=args.flatten_groups)
    if work != target:
        shutil.move(str(work), str(target))
        result['out'] = str(target)
    print('背景图→图片对象：%d 页 %s' % (result['converted'], result['slides'][:10]))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
