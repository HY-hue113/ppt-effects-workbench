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
import re
import sys
from pathlib import Path
from workbench_paths import resolve_lib

from pptx import Presentation
from pptx.oxml.ns import qn

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import safe_export  # noqa: E402

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:  # noqa: BLE001
    pass

MATERIALS = resolve_lib('effects/_materials')
NS_R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
NS_MC = 'http://schemas.openxmlformats.org/markup-compatibility/2006'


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


def transition_nodes(element):
    """返回页里的转场节点：直接的 p:transition，以及 mc:AlternateContent 包着的。

    PowerPoint 2010+ 的转场（p14/p159 morph 等）写在
    <mc:AlternateContent><mc:Choice><p:transition/></mc:Choice>…</mc:AlternateContent> 里，
    只用 find('p:transition') 会漏掉，拼完的页就没转场了。
    """
    found = []
    for child in element:
        if child.tag == qn('p:transition'):
            found.append(child)
        elif child.tag == '{%s}AlternateContent' % NS_MC and child.find('.//' + qn('p:transition')) is not None:
            found.append(child)
    return found


def advance_ms(slide):
    """页里的自动换片时间（毫秒）；没有就返回 0。接受 Slide 或 XML 元素。"""
    element = getattr(slide, '_element', slide)
    xml = getattr(element, 'xml', '') or ''
    found = re.search(r'advTm="(\d+)"', xml)
    return int(found.group(1)) if found else 0


def strip_advance(node):
    """去掉自动换片计时（advTm）与“禁用单击”（advClick=0），改回纯单击换片。

    003 / 009 / 018 等效果的 recipe 把 advTm 当节奏核心，默认**不**清；
    只有用户明确要“可编辑册子、单击翻页”时才用。
    """
    removed = 0
    for element in node.iter():
        for attr in ('advTm',):
            if element.get(attr) is not None:
                del element.attrib[attr]
                removed += 1
        if element.get('advClick') == '0':
            del element.attrib['advClick']
    return removed


def append_slide(target_deck, source_slide, layout, no_advance=False):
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

    # 复制转场（含 AlternateContent 里的）与动画时间轴，顺序保持 transition → timing
    for tag in ('p:transition', 'p:timing'):
        old = new_element.find(qn(tag))
        if old is not None:
            new_element.remove(old)
    ext = new_element.find(qn('p:extLst'))

    def add_node(node):
        cloned = copy.deepcopy(node)
        if ext is not None:
            ext.addprevious(cloned)
        else:
            new_element.append(cloned)

    for node in transition_nodes(src_element):
        cloned = copy.deepcopy(node)
        if no_advance:
            strip_advance(cloned)
        if ext is not None:
            ext.addprevious(cloned)
        else:
            new_element.append(cloned)
    src_timing = src_element.find(qn('p:timing'))
    if src_timing is not None:
        add_node(src_timing)
    return new_slide


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--opener', required=True)
    parser.add_argument('--contents', default='')
    parser.add_argument('--end', default='')
    parser.add_argument('--out', required=True)
    parser.add_argument('--bg-image', default='')
    parser.add_argument('--report', default='')
    parser.add_argument('--no-advance', action='store_true',
                        help='去掉素材页的自动换片计时，改成单击换片（默认保留，多数效果靠它控节奏）')
    args = parser.parse_args()

    report = {'opener': args.opener, 'contents': [], 'end': args.end, 'warnings': [], 'pages': []}
    auto_advance = []

    opener_folder, opener_deck, opener_slides = material_pages(args.opener)
    target = Presentation(str(opener_folder / 'source.pptx'))
    base_layout = target.slide_layouts[0]
    report['pages'].append({'from': args.opener, 'pages': len(opener_slides), 'role': 'opener'})
    for slide in opener_slides:
        if advance_ms(slide):
            auto_advance.append(advance_ms(slide))
    if args.no_advance:
        for slide in target.slides:
            strip_advance(slide._element)

    for name in [c.strip() for c in args.contents.split(',') if c.strip()]:
        folder, deck, slides = material_pages(name)
        info = json.loads((folder / 'materials.json').read_text(encoding='utf-8'))
        rule = info.get('pageRule') or {}
        if rule.get('repeatable'):
            report['warnings'].append('%s 有可重复单元（%s），如需增删页请先用 build_material_variant' % (name, rule.get('note')))
        for slide in slides:
            append_slide(target, slide, base_layout, no_advance=args.no_advance)
            if advance_ms(slide):
                auto_advance.append(advance_ms(slide))
        report['pages'].append({'from': name, 'pages': len(slides), 'role': 'content',
                                'needsBridge': info.get('units', [{}])[0].get('needsBridge')})

    if args.end:
        folder, deck, slides = material_pages(args.end)
        for slide in slides:
            append_slide(target, slide, base_layout, no_advance=args.no_advance)
            if advance_ms(slide):
                auto_advance.append(advance_ms(slide))
        report['pages'].append({'from': args.end, 'pages': len(slides), 'role': 'end'})

    # 最终落盘走 safe_export：被手改过会另存 -v2，并写回执
    opener_count = len(opener_slides)
    final = safe_export.save_pptx(
        target, Path(args.out), source=opener_folder / 'source.pptx',
        pages=len(target.slides), notes='splice',
        passthrough=list(range(1, opener_count + 1)),
        rebuilt=list(range(opener_count + 1, len(target.slides) + 1)))

    if args.bg_image:
        import shutil
        import subprocess
        before = safe_export.sha256_file(final)
        keep = final.with_name(final.name + '.pre-normalize')
        shutil.copy2(final, keep)
        result = subprocess.run(
            [sys.executable, str(Path(__file__).parent / 'normalize_material_bg.py'),
             '--pptx', str(final), '--image', args.bg_image, '--out', str(final)],
            check=False)
        if result.returncode != 0:
            shutil.move(str(keep), str(final))
            raise SystemExit('背景统一失败（exit %d）：已还原成后处理前的成品' % result.returncode)
        keep.unlink()
        report['background'] = args.bg_image
        if safe_export.sha256_file(final) != before:
            previous = safe_export.read_receipt(final)
            safe_export.write_receipt(
                final, source=opener_folder / 'source.pptx', pages=len(target.slides),
                passthrough=list(range(1, opener_count + 1)),
                rebuilt=list(range(opener_count + 1, len(target.slides) + 1)),
                backup=previous.get('backup', ''), notes='splice+bg', verified=False)

    total = len(Presentation(str(final)).slides)
    report['total'] = total
    report['autoAdvance'] = auto_advance if not args.no_advance else []
    print('拼接完成：%d 页 ｜ 输出 %s' % (total, final))
    for row in report['pages']:
        print('   %-8s %-28s %d 页' % (row['role'], row['from'], row['pages']))
    for warn in report['warnings']:
        print('   ⚠', warn)
    if auto_advance and not args.no_advance:
        print('   自动换片 %d 页（素材自带计时 %d–%d ms）：放映时会自己翻；要单击换片加 --no-advance'
              % (len(auto_advance), min(auto_advance), max(auto_advance)))
    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()
