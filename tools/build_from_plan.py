# -*- coding: utf-8 -*-
"""按「页序计划」拼出成品：原稿页 + 素材页，按顺序排好。

plan.json：
{
  "sequence": [
    {"type": "orig", "page": 1},
    {"type": "material", "name": "内容-动态时间轴", "pages": [1]},
    {"type": "orig", "page": 3}
  ],
  "palette": "学术蓝",
  "bgImage": "D:/img.jpg"
}

用法：
  python build_from_plan.py --plan plan.json --base 原稿.pptx --out 成品.pptx
"""
import argparse
import json
import os
import sys
from pathlib import Path

from pptx import Presentation

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import splice_deck  # noqa: E402
import safe_export  # noqa: E402
import perf as perfkit  # noqa: E402

MATERIALS = Path(os.environ.get('PPT_EFFECTS_LIB') or r'D:/DSH效果库/ppt-effects') / 'effects' / '_materials'


def group_plan(plan, base_path):
    """把 sequence 合并成 [(source_pptx, [页码...]), ...]，相邻同源合并。"""
    groups = []
    for item in plan['sequence']:
        if item['type'] == 'orig':
            source = Path(base_path)
            pages = [int(item['page'])]
        else:
            source = MATERIALS / item['name'] / 'source.pptx'
            pages = [int(p) for p in item.get('pages', [1])]
        if groups and groups[-1][0] == source:
            groups[-1][1].extend(pages)
        else:
            groups.append((source, pages))
    return groups


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--plan', required=True)
    parser.add_argument('--base', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--overwrite', action='store_true', help='覆盖已存在且被改过的成品（默认另存 -v2）')
    parser.add_argument('--verify', action='store_true', help='导出后用 PowerPoint 打开校验')
    args = parser.parse_args()

    perf = perfkit.Perf()
    with perf.stage('parse'):
        plan = json.loads(Path(args.plan).read_text(encoding='utf-8-sig'))
        groups = group_plan(plan, args.base)
    if not groups:
        raise SystemExit('计划为空')

    first_source, first_pages = groups[0]
    target = Presentation(str(first_source))
    keep = first_pages
    xml = target.slides._sldIdLst
    ids = list(xml)
    kept = [ids[p - 1] for p in keep if 1 <= p <= len(ids)]
    for element in list(xml):
        if element in kept:
            continue
        rid = element.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        target.part.drop_rel(rid)
        xml.remove(element)
    for element in kept:
        xml.remove(element)
    for element in kept:
        xml.append(element)

    layout = target.slide_layouts[0]
    for source, pages in groups[1:]:
        deck = Presentation(str(source))
        slides = list(deck.slides)
        for page in pages:
            if 1 <= page <= len(slides):
                splice_deck.append_slide(target, slides[page - 1], layout)

    with perf.stage('save'):
        final_path = safe_export.save_pptx(
            target, Path(args.out), source=first_source, overwrite=args.overwrite, verify=args.verify)
    args.out = str(final_path)
    total = len(Presentation(args.out).slides)
    perf.count('pages', total)
    perf.count('groups', len(groups))
    perf.save(final_path)
    print('计划 %d 段 → %d 页 ｜ 输出 %s' % (len(groups), total, args.out))
    # IR 结构核对：页数必须等于计划页数
    try:
        sys.path.insert(0, str(HERE))
        import deck_ir
        expected = sum(len(pages) for _source, pages in groups)
        ir = deck_ir.build_ir(args.out)
        ok = len(ir['pages']) == expected
        print('IR_CHECK %s 期望 %d 页 / 实际 %d 页 / 图片槽 %d' % (
            'ok' if ok else 'FAIL', expected, len(ir['pages']), sum(len(page['images']) for page in ir['pages'])))
    except Exception as error:
        print('IR_CHECK 跳过（%s）' % error)

    image = plan.get('bgImage') or ''
    palette = plan.get('palette') or ''
    if image or palette:
        import subprocess
        cmd = [sys.executable, str(HERE / 'normalize_material_bg.py'),
               '--pptx', args.out, '--out', args.out]
        if image:
            cmd += ['--image', image]
        if palette:
            cmd += ['--palette', palette]
        subprocess.run(cmd, check=False)


if __name__ == '__main__':
    main()
