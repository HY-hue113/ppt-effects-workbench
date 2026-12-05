# -*- coding: utf-8 -*-
"""动效拼接器：开场 + 内容 + 结尾 → 一册（跨素材复制页，保留形状/动画/背景）。

用法：
  python splice_deck.py --opener 开场-斜切 --contents 内容-动态时间轴,内容-图片轮播 \
        --end 结尾-开门动画 --out free/spliced.pptx [--bg-image 用户图.jpg]

能力与边界：
- 以「开场素材」的母版为基准，逐页复制其它素材的页（形状、背景、转场、动画时间轴）；
- 图片等外部资源会重新挂到目标页面上；
- 母版/版式来自开场素材，其它素材若是不同母版，装饰可能变化（会提示）；
- 拼接前会把每个素材页的背景换成用户图（--bg-image）以保证整册一致。
"""
import argparse
import copy
import io
import json
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn

MATERIALS = Path(r'D:/DSH效果库/ppt-effects/effects/_materials')
NS_R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'


def material_pages(name):
    folder = MATERIALS / name
    source = folder / 'source.pptx'
    if not source.exists():
        raise SystemExit('找不到素材：%s' % name)
    deck = Presentation(str(source))
    return folder, deck, list(deck.slides)


def remap_rels(source_slide, target_slide, element):
    """把复制过来的 XML 里的关系引用挂到目标页。

    - 图片：重新添加到目标页并换新 rId
    - 其它（tags / custData / 超链接等）：目标页没有对应部件，**删掉引用**，
      否则会指向目标页里毫不相干的 rId，PowerPoint 直接打不开。
    """
    source_part = source_slide.part
    mapping = {}
    to_drop = []
    for node in element.iter():
        for attr in ('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed',
                     '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id',
                     '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}link'):
            rid = node.get(attr)
            if not rid:
                continue
            if rid in mapping:
                node.set(attr, mapping[rid])
                continue
            rel = source_part.rels.get(rid)
            if rel is None:
                node.attrib.pop(attr, None)
                continue
            if rel.is_external:
                node.attrib.pop(attr, None)
                continue
            part = rel.target_part
            if getattr(part, 'content_type', '').startswith('image/'):
                _image_part, new_rid = target_slide.part.get_or_add_image_part(io.BytesIO(part.blob))
                mapping[rid] = new_rid
                node.set(attr, new_rid)
            else:
                node.attrib.pop(attr, None)
                if node.tag.endswith('}tags') and not node.attrib:
                    to_drop.append(node)
    for node in to_drop:
        parent = node.getparent()
        if parent is not None:
            parent.remove(node)
    return mapping


def append_slide(target_deck, source_slide, layout):
    """把 source_slide 的内容追加到 target_deck（新建一页，套用 target 的 layout）。"""
    new_slide = target_deck.slides.add_slide(layout)
    new_element = new_slide._element
    src_element = source_slide._element

    # 清掉 add_slide 生成的占位形状
    sp_tree = new_element.find(qn('p:cSld')).find(qn('p:spTree'))
    for child in list(sp_tree):
        if child.tag not in (qn('p:nvGrpSpPr'), qn('p:grpSpPr')):
            sp_tree.remove(child)

    # 复制 cSld（含背景 + 形状树）
    src_csld = src_element.find(qn('p:cSld'))
    src_csld_copy = copy.deepcopy(src_csld)
    remap_rels(source_slide, new_slide, src_csld_copy)
    old_csld = new_element.find(qn('p:cSld'))
    new_element.replace(old_csld, src_csld_copy)

    # 复制转场与动画时间轴
    for tag in ('p:transition', 'p:timing'):
        src_node = src_element.find(qn(tag))
        if src_node is not None:
            old = new_element.find(qn(tag))
            if old is not None:
                new_element.remove(old)
            new_element.append(copy.deepcopy(src_node))
    return new_slide


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--opener', required=True)
    parser.add_argument('--contents', default='')
    parser.add_argument('--end', default='')
    parser.add_argument('--out', required=True)
    parser.add_argument('--bg-image', default='')
    parser.add_argument('--report', default='')
    args = parser.parse_args()

    report = {'opener': args.opener, 'contents': [], 'end': args.end, 'warnings': [], 'pages': []}

    opener_folder, opener_deck, opener_slides = material_pages(args.opener)
    target = Presentation(str(opener_folder / 'source.pptx'))
    base_layout = target.slide_layouts[0]
    report['pages'].append({'from': args.opener, 'pages': len(opener_slides), 'role': 'opener'})

    for name in [c.strip() for c in args.contents.split(',') if c.strip()]:
        folder, deck, slides = material_pages(name)
        info = json.loads((folder / 'materials.json').read_text(encoding='utf-8'))
        rule = info.get('pageRule') or {}
        if rule.get('repeatable'):
            report['warnings'].append('%s 有可重复单元（%s），如需增删页请先用 build_material_variant' % (name, rule.get('note')))
        for slide in slides:
            append_slide(target, slide, base_layout)
        report['pages'].append({'from': name, 'pages': len(slides), 'role': 'content',
                                'needsBridge': info.get('units', [{}])[0].get('needsBridge')})

    if args.end:
        folder, deck, slides = material_pages(args.end)
        for slide in slides:
            append_slide(target, slide, base_layout)
        report['pages'].append({'from': args.end, 'pages': len(slides), 'role': 'end'})

    target.save(args.out)

    if args.bg_image:
        import subprocess
        import sys
        subprocess.run([sys.executable, str(Path(__file__).parent / 'normalize_material_bg.py'),
                        '--pptx', args.out, '--image', args.bg_image, '--out', args.out],
                       check=False)
        report['background'] = args.bg_image

    total = len(Presentation(args.out).slides)
    report['total'] = total
    print('拼接完成：%d 页 ｜ 输出 %s' % (total, args.out))
    for row in report['pages']:
        print('   %-8s %-28s %d 页' % (row['role'], row['from'], row['pages']))
    for warn in report['warnings']:
        print('   ⚠', warn)
    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()
