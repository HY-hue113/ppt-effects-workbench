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

# 控制台/管道统一 UTF-8：GBK 控制台下中文与箭头符号会让 print 抛 UnicodeEncodeError
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:  # noqa: BLE001
    pass

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import splice_deck  # noqa: E402
import safe_export  # noqa: E402
import perf as perfkit  # noqa: E402

MATERIALS = Path(os.environ.get('PPT_EFFECTS_LIB') or r'D:/DSH效果库/ppt-effects') / 'effects' / '_materials'


def plan_pages(item):
    """素材项要的页号；空列表/缺省都按第 1 页处理（计划里 "pages": [] 常是"留空"）。"""
    return [int(p) for p in (item.get('pages') or [1])]


def group_plan(plan, base_path):
    """把 sequence 合并成 [(source_pptx, [页码...]), ...]，相邻同源合并。"""
    groups = []
    for item in plan['sequence']:
        if item['type'] == 'orig':
            source = Path(base_path)
            pages = [int(item['page'])]
        else:
            source = MATERIALS / item['name'] / 'source.pptx'
            if not source.is_file():
                available = sorted(p.name for p in MATERIALS.iterdir() if (p / 'source.pptx').is_file()) \
                    if MATERIALS.is_dir() else []
                raise SystemExit('素材不存在：%s\n可用素材：%s'
                                 % (item['name'], '、'.join(available) or '（素材库为空）'))
            pages = plan_pages(item)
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
    parser.add_argument('--no-advance', action='store_true',
                        help='素材页改成单击换片（默认保留素材自带的自动换片计时）')
    args = parser.parse_args()

    perf = perfkit.Perf()
    with perf.stage('parse'):
        plan = json.loads(Path(args.plan).read_text(encoding='utf-8-sig'))
        groups = group_plan(plan, args.base)
    if not groups:
        raise SystemExit('计划为空')

    # 页号越界要当场报错：静默少拼一页会让成品页数对不上，事后很难发现
    for source, pages in groups:
        deck = Presentation(str(source))
        total = len(deck.slides)
        bad = [page for page in pages if not (1 <= page <= total)]
        if bad:
            raise SystemExit('%s 只有 %d 页，计划里要的第 %s 页不存在'
                             % (source, total, '、'.join(str(page) for page in bad)))

    first_source, first_pages = groups[0]
    target = Presentation(str(first_source))
    keep = first_pages
    duplicates = sorted({page for page in keep if keep.count(page) > 1})
    if duplicates:
        raise SystemExit('原稿第 %s 页在计划里重复出现；一页拼两次暂不支持，请改成不同页号'
                         % '、'.join(str(page) for page in duplicates))
    xml = target.slides._sldIdLst
    ids = list(xml)
    kept = [ids[p - 1] for p in keep if 1 <= p <= len(ids)]
    # 首段保留下来的页：自动换片要统计，--no-advance 也要照顾到（它们不走 append_slide）
    first_advance = {}
    for index, slide in enumerate(target.slides, 1):
        ms = splice_deck.advance_ms(slide)
        if ms:
            first_advance[index] = ms
    if args.no_advance:
        # 注意：ids/kept 里是 p:sldId 引用，转场属性在真正的 slide 元素上
        for page in keep:
            if 1 <= page <= len(ids):
                splice_deck.strip_advance(target.slides[page - 1]._element)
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
    auto_advance = [] if args.no_advance else [first_advance.get(page, 0) for page in keep]
    for source, pages in groups[1:]:
        deck = Presentation(str(source))
        slides = list(deck.slides)
        for page in pages:
            if 1 <= page <= len(slides):
                auto_advance.append(splice_deck.advance_ms(slides[page - 1]))
                splice_deck.append_slide(target, slides[page - 1], layout,
                                         no_advance=args.no_advance)
    auto_advance = [ms for ms in auto_advance if ms]

    expected_pages = sum(len(pages) for _source, pages in groups)
    # 回执里的页序来源：原稿页=直通，素材页=拼装（都用成品里的页号）
    passthrough_pages, rebuilt_pages = [], []
    position = 0
    for item in plan['sequence']:
        count = 1 if item['type'] == 'orig' else len(plan_pages(item))
        bucket = passthrough_pages if item['type'] == 'orig' else rebuilt_pages
        bucket.extend(range(position + 1, position + 1 + count))
        position += count
    with perf.stage('save'):
        final_path = safe_export.save_pptx(
            target, Path(args.out), source=first_source, overwrite=args.overwrite,
            verify=args.verify, pages=expected_pages,
            passthrough=passthrough_pages, rebuilt=rebuilt_pages)
    args.out = str(final_path)
    total = len(Presentation(args.out).slides)
    perf.count('pages', total)
    perf.count('groups', len(groups))
    perf.save(final_path)
    print('计划 %d 段 → %d 页 ｜ 输出 %s' % (len(groups), total, args.out))
    if auto_advance and not args.no_advance:
        print('自动换片 %d 页（素材自带计时 %d–%d ms）：放映到这些页会自己翻；要单击换片加 --no-advance'
              % (len(auto_advance), min(auto_advance), max(auto_advance)))
    # IR 结构核对：页数必须等于计划页数
    try:
        sys.path.insert(0, str(HERE))
        import deck_ir
        expected = expected_pages
        ir = deck_ir.build_ir(args.out)
        ok = len(ir['pages']) == expected
        print('IR_CHECK %s 期望 %d 页 / 实际 %d 页 / 图片槽 %d' % (
            'ok' if ok else 'FAIL', expected, len(ir['pages']), sum(len(page['images']) for page in ir['pages'])))
    except Exception as error:
        print('IR_CHECK 跳过（%s）' % error)

    image = plan.get('bgImage') or ''
    palette = plan.get('palette') or ''
    if image or palette:
        import shutil
        import subprocess
        output = Path(args.out)
        before = safe_export.sha256_file(output)
        # 后处理是原地改写：先留一份好文件，失败就还原，绝不能让半成品落在成品路径上
        keep = output.with_name(output.name + '.pre-normalize')
        shutil.copy2(output, keep)
        cmd = [sys.executable, str(HERE / 'normalize_material_bg.py'),
               '--pptx', args.out, '--out', args.out]
        if image:
            cmd += ['--image', image]
        if palette:
            cmd += ['--palette', palette]
        result = subprocess.run(cmd, check=False)
        if result.returncode != 0:
            shutil.move(str(keep), str(output))
            raise SystemExit('BG_NORMALIZE 失败（exit %d）：背景/配色没应用，已还原成后处理前的成品'
                             % result.returncode)
        keep.unlink()
        # 后处理只要改动了成品，回执 hash 必须跟着更新，否则下次会被误判成“手改”另存 -v2
        if safe_export.sha256_file(output) != before:
            if args.verify:
                # 校验要针对真正要交付的文件：后处理前的 tmp 不算
                ok, detail = safe_export.verify_pptx(output)
                if not ok:
                    raise SystemExit('后处理后 PowerPoint 打不开：' + detail)
            previous = safe_export.read_receipt(output)
            safe_export.write_receipt(
                output, source=first_source, pages=total,
                passthrough=passthrough_pages, rebuilt=rebuilt_pages,
                backup=previous.get('backup', ''), notes='bg-normalized',
                verified=bool(args.verify))


if __name__ == '__main__':
    main()
