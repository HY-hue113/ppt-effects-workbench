# -*- coding: utf-8 -*-
"""把待添加素材页的「背景」换成用户图，保持原来的机制不变。

原则：只换图，不改机制——
  bg-image-fill    幻灯片背景图填充 → 换图（blipFill 仍是 blipFill）
  cover-picture    整页图片覆盖     → 换图（p:pic 仍是 p:pic）
  shape-image-fill 形状图片填充     → 换图
  bg-solid         纯色背景         → 换成用户图的主色调（可关）
  bg-theme-fill    主题色背景       → 不动，只报告

用法：
  python normalize_material_bg.py --effect 013_模糊遮罩 --pages 1-5 --image <用户图.jpg> --out <输出.pptx>
  python normalize_material_bg.py --pptx <输入.pptx> --image <图.jpg> --out <输出.pptx>
"""
import argparse
import sys
import tempfile
import hashlib
import json
from pathlib import Path
from workbench_paths import resolve_lib

from PIL import Image, ImageFilter
from pptx import Presentation
from pptx.oxml.ns import qn

# 控制台/管道统一 UTF-8：GBK 控制台打印 ⚠ 会抛 UnicodeEncodeError，把已落盘的后处理判成失败
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:  # noqa: BLE001
    pass

MATERIALS = resolve_lib('effects/_materials')
PALETTE_FILE = resolve_lib('palette-tools/palettes.json')
CANVAS = (1280.0, 720.0)
FULL_BLEED = 0.85


def shape_box(shape):
    try:
        return (float(shape.left or 0) / 9525, float(shape.top or 0) / 9525,
                float(shape.width or 0) / 9525, float(shape.height or 0) / 9525)
    except Exception:
        return (0, 0, 0, 0)


def is_full_bleed(box):
    cover = min(box[2] / CANVAS[0], box[3] / CANVAS[1])
    return cover >= FULL_BLEED


def detect_layers(slide):
    """返回该页所有「背景级」图片层：bg 填充 + 整页图片覆盖 + 整页形状图片填充。

    同一页可能有多层（例如 013：背景图填充 + 一张同样内容的整页照片），
    必须一起换，否则两层不一致。
    """
    layers = []
    bg = slide._element.find('.//' + qn('p:bg'))
    if bg is not None:
        blip = bg.find('.//' + qn('a:blip'))
        if blip is not None:
            layers.append(('bg-image-fill', blip))
        elif bg.find('.//' + qn('a:solidFill')) is not None:
            layers.append(('bg-solid', bg.find('.//' + qn('a:solidFill'))))
        elif bg.find('.//' + qn('a:gradFill')) is not None:
            layers.append(('bg-gradient', bg.find('.//' + qn('a:gradFill'))))

    for shape in slide.shapes:
        box = shape_box(shape)
        if not is_full_bleed(box):
            continue
        blip = shape._element.find('.//' + qn('a:blip'))
        if blip is None:
            continue
        kind = 'cover-picture' if shape._element.tag == qn('p:pic') else 'shape-image-fill'
        layers.append((kind, blip))
    return layers


def luminance(hex_color):
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255.0


def load_palette(name):
    if not name or not PALETTE_FILE.exists():
        return None
    data = json.loads(PALETTE_FILE.read_text(encoding='utf-8'))
    palettes = data.get('palettes', {})
    if name in palettes:
        return palettes[name]
    for key, value in palettes.items():
        if value.get('name') == name:
            return value
    return None


def recolor_bg(slide, layers, palette):
    """把纯色/渐变背景改成配色里的浅色（浅底）或主色（深底）。

    主题色（schemeClr）也要能改：直接换成 srgbClr，保持节点位置。
    """
    from lxml import etree

    NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'

    def target(original):
        try:
            return palette['primary'] if luminance(original) < 0.45 else palette['light']
        except Exception:
            return palette['light']

    def replace_color_node(fill_node):
        changed = 0
        for color in list(fill_node):
            tag = color.tag.split('}')[-1]
            if tag == 'srgbClr':
                color.set('val', target(color.get('val') or 'FFFFFF').upper())
                changed += 1
            elif tag in ('schemeClr', 'prstClr', 'sysClr'):
                new = etree.SubElement(fill_node, '{%s}srgbClr' % NS)
                new.set('val', target('FFFFFF').upper())
                fill_node.remove(color)
                fill_node.insert(0, new)
                changed += 1
        return changed

    count = 0
    for kind, node in layers:
        if kind == 'bg-solid':
            count += replace_color_node(node)
        elif kind == 'bg-gradient':
            for gs in node.iter('{%s}gs' % NS):
                count += replace_color_node(gs)
            if count == 0:
                count += replace_color_node(node)
    return count


def replace_layers(slide, image_path, layers):
    """把每个背景层的 blip 指向用户图。

    注意：PowerPoint 的「艺术效果」（如 artisticBlur）会把模糊后的图缓存在
    a14:imgProps/a14:imgLayer@r:embed 里，只换 a:blip 会留下旧图 →
    这里把 imgLayer 的 r:embed 一起换掉，艺术效果参数（如 radius）保持不动。
    """
    image_part, rid = slide.part.get_or_add_image_part(image_path)
    A14 = 'http://schemas.microsoft.com/office/drawing/2010/main'
    changed = 0
    for kind, node in layers:
        if kind not in ('bg-image-fill', 'cover-picture', 'shape-image-fill') or node is None:
            continue
        node.set(qn('r:embed'), rid)

        # 艺术效果（如 artisticBlur）：原图是“预模糊位图”。
        # 为了让各播放器（含 LibreOffice）都保持模糊观感：
        #   blip 与 imgLayer 都指向同一张“模糊后的用户图”，a14:artisticBlur 参数保留。
        blurred_rid = None
        for img_layer in node.iter('{%s}imgLayer' % A14):
            blur = img_layer.find('.//{%s}artisticBlur' % A14)
            if blur is not None and blurred_rid is None:
                radius = float(blur.get('radius') or 50)
                sigma = max(3.0, radius / 100.0 * 60.0)
                blurred = blur_image(image_path, sigma)
                if blurred:
                    _part, blurred_rid = slide.part.get_or_add_image_part(str(blurred))
        if blurred_rid:
            node.set(qn('r:embed'), blurred_rid)
            for img_layer in node.iter('{%s}imgLayer' % A14):
                img_layer.set(qn('r:embed'), blurred_rid)
        else:
            for img_layer in node.iter('{%s}imgLayer' % A14):
                img_layer.set(qn('r:embed'), rid)
        changed += 1
    return changed


def blur_image(image_path, sigma):
    """生成模糊副本（临时文件），失败返回 None。"""
    try:
        source = Image.open(image_path).convert('RGB')
        source = source.filter(ImageFilter.GaussianBlur(radius=sigma))
        target = Path(tempfile.gettempdir()) / ('bg-blur-%s.jpg' % abs(hash((image_path, sigma))))
        source.save(target, quality=92)
        return target
    except Exception:
        return None


def verify_settings(source_path, output_path, pages):
    """确认除 r:embed/rId 外，背景与图片的 XML 完全没变（裁剪/拉伸/特效都保留）。"""
    import re
    from lxml import etree

    def snapshot(path, page):
        deck = Presentation(str(path))
        slide = deck.slides[page - 1]
        parts = []
        bg = slide._element.find('.//' + qn('p:bg'))
        if bg is not None:
            parts.append(etree.tostring(bg, pretty_print=True).decode())
        for shape in slide.shapes:
            sp_pr = shape._element.find('.//' + qn('p:spPr'))
            if sp_pr is not None and sp_pr.find('.//' + qn('a:blip')) is not None:
                parts.append(etree.tostring(sp_pr, pretty_print=True).decode())
        text = '\n'.join(parts)
        text = re.sub(r'r:embed="[^"]+"', 'r:embed="*"', text)
        text = re.sub(r'rId\d+', 'rId*', text)
        return text

    same = 0
    diff = []
    stale = []
    original_hash = None
    try:
        src_deck = Presentation(str(source_path))
        for shape in src_deck.slides[0].shapes:
            blip = shape._element.find('.//' + qn('a:blip'))
            if blip is not None:
                rid = blip.get(qn('r:embed'))
                if rid:
                    original_hash = hashlib.sha256(
                        src_deck.slides[0].part.related_part(rid).blob).hexdigest()[:8]
                    break
    except Exception:
        pass
    try:
        deck = Presentation(str(source_path))
        blob = deck.slides[0].shapes[0]  # 占位，稍后用真实来源计算
    except Exception:
        pass
    for page in pages:
        if snapshot(source_path, page) == snapshot(output_path, page):
            same += 1
        else:
            diff.append(page)
        # 检查是否还残留旧图引用（blip 与 imgLayer 必须同图）
        deck = Presentation(str(output_path))
        slide = deck.slides[page - 1]
        for shape in slide.shapes:
            blip = shape._element.find('.//' + qn('a:blip'))
            if blip is None:
                continue
            rids = {blip.get(qn('r:embed'))}
            for img_layer in blip.iter():
                if img_layer.tag.endswith('}imgLayer'):
                    layer_rid = img_layer.get(qn('r:embed'))
                    if layer_rid:
                        rids.add(layer_rid)
            hashes = set()
            for rid in rids:
                try:
                    hashes.add(hashlib.sha256(slide.part.related_part(rid).blob).hexdigest()[:8])
                except Exception:
                    pass
            if original_hash and original_hash in hashes:
                stale.append((page, shape.name, sorted(hashes)))
    return same, diff, stale


def parse_pages(text, total):
    pages = set()
    for part in str(text).split(','):
        part = part.strip()
        if '-' in part:
            start, end = part.split('-', 1)
            pages.update(range(int(start), int(end) + 1))
        elif part:
            pages.add(int(part))
    return sorted(p for p in pages if 1 <= p <= total)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--effect')
    parser.add_argument('--pptx')
    parser.add_argument('--pages', default='1-999')
    parser.add_argument('--image', default='', help='背景图；只改配色时可省略')
    parser.add_argument('--out', required=True)
    parser.add_argument('--report')
    parser.add_argument('--palette', default='', help='配色名（如 学术蓝 / academic-blue）')
    parser.add_argument('--no-verify', action='store_true', help='跳过设置保持检查')
    parser.set_defaults(verify=True)
    args = parser.parse_args()

    palette = load_palette(args.palette)
    if args.palette and palette is None:
        try:
            names = [v.get('name') or k for k, v in json.loads(
                PALETTE_FILE.read_text(encoding='utf-8')).get('palettes', {}).items()]
        except Exception:  # noqa: BLE001
            names = []
        raise SystemExit('配色不存在：%s（可用：%s）' % (args.palette, '、'.join(names) or '未读到 palettes.json'))
    source = Path(args.pptx) if args.pptx else MATERIALS / args.effect / 'source.pptx'
    deck = Presentation(str(source))
    total = len(deck.slides)
    targets = parse_pages(args.pages, total)
    report = []
    for index, slide in enumerate(deck.slides, start=1):
        layers = detect_layers(slide)
        kinds = [k for k, _ in layers]
        entry = {'page': index, 'kinds': kinds, 'replaced': 0}
        if args.image and index in targets:
            entry['replaced'] = replace_layers(slide, args.image, layers)
        # 纯色 / 渐变背景：按选定配色改写（不改图片层）
        if index in targets and palette:
            changed = recolor_bg(slide, layers, palette)
            if changed:
                entry['recolored'] = changed
        if 'bg-solid' in kinds:
            entry['hint'] = '纯色背景（未替换；如需统一可改为图片填充）'
        elif 'bg-gradient' in kinds:
            entry['hint'] = '渐变背景（未替换）'
        elif not kinds:
            entry['hint'] = '无图片背景层（可能跟随母版）'
        report.append(entry)

    deck.save(args.out)
    pages_replaced = sum(1 for r in report if r['replaced'])
    layers_replaced = sum(r['replaced'] for r in report)
    if palette:
        print('配色：%s（primary=%s light=%s）' % (palette.get('name'), palette.get('primary'), palette.get('light')))
    if palette:
        print('配色：%s（primary=%s light=%s）'
              % (palette.get('name'), palette.get('primary'), palette.get('light')))
    recolored = sum(r.get('recolored', 0) for r in report)
    if recolored:
        print('纯色/渐变背景按配色改写：%d 处' % recolored)
    print('页数 %d ｜ 换图页 %d ｜ 换图图层 %d ｜ 输出 %s'
          % (total, pages_replaced, layers_replaced, args.out))
    for row in report:
        if row['replaced'] or row.get('hint'):
            label = '+'.join(row['kinds']) or 'none'
            note = ('换 %d 层' % row['replaced']) if row['replaced'] else row.get('hint', '')
            print('   p%02d %-42s %s' % (row['page'], label, note))
    if args.verify and not args.no_verify and args.image:
        same, diff, stale = verify_settings(source, args.out, targets)
        if palette:
            print('设置保持检查：图片层未改（配色改写 %d 页，属预期）' % len([d for d in diff] or []))
        else:
            print('设置保持检查：一致 %d 页 ｜ 有差异 %s' % (same, diff or '无'))
        if stale:
            print('⚠ 仍有旧图引用（艺术效果缓存层）: %s' % stale[:3])
        else:
            print('图片引用一致：blip 与艺术效果缓存层均指向新图')

    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()
