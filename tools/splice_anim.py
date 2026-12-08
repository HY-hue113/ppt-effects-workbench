# -*- coding: utf-8 -*-
"""多段动效安全拼接：COM 搬页 + 承载归一化 + 接缝补对象 + 接缝自检。

用法：
  python splice_anim.py --base A.pptx --adds B.pptx[,C.pptx] --out out.pptx [--seam auto|fade|none] [--no-normalize]
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from lxml import etree
from pptx import Presentation

HERE = Path(__file__).resolve().parent
WS = HERE.parent.parent
sys.path.insert(0, str(HERE))

import normalize_carrier  # noqa: E402
import safe_export  # noqa: E402
import seam_stitch  # noqa: E402

FREE_KIT = HERE / 'free_kit.py'


def merge(base: Path, adds, work: Path) -> Path:
    assets = work / 'assets'
    out_dir = work / 'out'
    assets.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(base, assets / 'base.pptx')
    names = []
    for index, item in enumerate(adds, start=1):
        target = assets / ('add%d.pptx' % index)
        shutil.copy2(item, target)
        names.append(target.name)
    cmd = [sys.executable, str(FREE_KIT), 'merge', str(work), 'base.pptx'] + names
    result = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', timeout=300)
    if result.returncode != 0:
        raise SystemExit('merge 失败：' + (result.stderr or result.stdout)[-500:])
    merged = out_dir / 'base-merged.pptx'
    if not merged.exists():
        raise SystemExit('merge 未产出：' + str(merged))
    return merged


def _transition_kind(transition):
    if transition is None:
        return 'none'
    kinds = {etree.QName(node).localname for node in transition.iter()
             if etree.QName(node).localname in ('morph', 'fade', 'push', 'wipe', 'cover')}
    if 'morph' in kinds:
        return 'morph'
    if 'fade' in kinds:
        return 'fade'
    return 'other'


def scan(path: Path, seams) -> list:
    deck = Presentation(str(path))
    slides = list(deck.slides)
    report = []
    for seam in seams:
        if seam < 1 or seam >= len(slides):
            continue
        left = slides[seam - 1]
        right = slides[seam]
        left_names = {item.get('name') for item in left._element.iter('{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr')}
        right_names = {item.get('name') for item in right._element.iter('{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr')}
        common = sorted(name for name in (left_names & right_names) if name)
        transition = next((node for node in left._element.iter('{http://schemas.openxmlformats.org/presentationml/2006/main}transition')), None)
        report.append({
            'seam': seam,
            'matched': len(common),
            'names': common[:8],
            'transition': _transition_kind(transition),
        })
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', required=True)
    parser.add_argument('--adds', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--seam', default='auto', choices=['auto', 'fade', 'morph', 'none'])
    parser.add_argument('--no-normalize', action='store_true')
    args = parser.parse_args()

    base = Path(args.base).resolve()
    adds = [Path(item.strip()).resolve() for item in args.adds.split(',') if item.strip()]
    out = Path(args.out).resolve()
    # 成品落盘同样守安全导出规矩：被手改过就另存 -v2，覆盖前备份，结束写回执
    final = safe_export.plan_output(out)
    if final != out:
        print('目标已存在且被改过，另存为:', final.name)
    backup = safe_export.backup_file(final) if final.exists() else ''
    pre = None
    if final.exists():
        pre = final.with_name(final.name + '.pre-splice')
        shutil.copy2(final, pre)
    work = Path(tempfile.mkdtemp(prefix='splice-', dir=str(WS / 'tmp')))
    try:
        merged = merge(base, adds, work)
        shutil.copy2(merged, final)

        pages = []
        for item in [base] + adds:
            pages.append(len(Presentation(str(item)).slides))
        seams = []
        total = 0
        for count in pages[:-1]:
            total += count
            seams.append(total)

        normalize_report = None
        if not args.no_normalize:
            # 只归一化接缝相邻页（A 末页 / B 首页），其余页保持原样
            target_pages = []
            for seam in seams:
                target_pages.extend([seam, seam + 1])
            normalize_report = normalize_carrier.normalize(
                final, final.with_name(final.stem + '-norm.pptx'),
                pages=target_pages, fills=True, flatten_groups=True)
            shutil.move(str(final.with_name(final.stem + '-norm.pptx')), str(final))

        stitch_report = seam_stitch.stitch(final, seams, args.seam, str(final))
        scan_report = scan(final, seams)

        # IR 结构比对：页数与图片槽总数必须与输入合计一致
        sys.path.insert(0, str(HERE))
        import deck_ir
        expected_pages = sum(len(Presentation(str(item)).slides) for item in [base] + adds)
        expected_images = sum(
            len(page['images'])
            for item in [base] + adds
            for page in deck_ir.build_ir(str(item))['pages']
        )
        out_ir = deck_ir.build_ir(str(final))
        actual_pages = len(out_ir['pages'])
        actual_images = sum(len(page['images']) for page in out_ir['pages'])
        ir_check = {
            'ok': actual_pages == expected_pages and actual_images == expected_images,
            'pages': {'expected': expected_pages, 'actual': actual_pages},
            'images': {'expected': expected_images, 'actual': actual_images},
        }
        safe_export.write_receipt(
            final, source=base, pages=actual_pages, backup=backup,
            notes='splice_anim', verified=False)
        if pre is not None:
            pre.unlink()
        print(json.dumps({
            'ok': True,
            'out': str(final),
            'pages': sum(pages),
            'seams': seams,
            'normalize': normalize_report,
            'stitch': stitch_report,
            'scan': scan_report,
            'irCheck': ir_check,
        }, ensure_ascii=False, indent=1))
        return 0
    except BaseException:
        # 中途失败：把拼接前的成品放回去，不留半成品
        if pre is not None and pre.exists():
            shutil.move(str(pre), str(final))
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    raise SystemExit(main())
