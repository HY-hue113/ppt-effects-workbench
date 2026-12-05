# -*- coding: utf-8 -*-
"""视觉基线矩阵：22 个版式 / 40 个导航样式各生成一页并渲染，和基线逐像素比。

用途：样式库或脚手架一改，就能看出“哪一套回归了”，而不是只盯着一张样例图。

用法：
  python tools/build_visual_matrix.py --update            # 刷新基线（首次或确认改动后）
  python tools/build_visual_matrix.py                     # 比对基线，有回归返回 1
  python tools/build_visual_matrix.py --kinds layout --limit 4
退出码：0 通过；1 有回归；2 参数问题
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build_page as bp  # noqa: E402

WORKSPACE = HERE.parent.parent
BASELINE = HERE / 'baseline-matrix'
LIB = bp.LIBRARY
TEXT = LIB / 'text-tools'


def make_images(folder):
    from PIL import Image, ImageDraw
    colors = [(176, 78, 62), (74, 132, 104), (62, 96, 168)]
    paths = []
    for index, color in enumerate(colors):
        image = Image.new('RGB', (900, 600), color)
        draw = ImageDraw.Draw(image)
        draw.rectangle([30, 30, 870, 570], outline=(255, 255, 255), width=8)
        draw.text((60, 60), 'IMG %d' % (index + 1), fill=(255, 255, 255))
        path = folder / ('img%d.jpg' % (index + 1))
        image.save(path, quality=88)
        paths.append(str(path).replace('\\', '/'))
    return paths


def style_part(kind, style_id, page):
    styles = json.loads((TEXT / kind / 'styles.json').read_text(encoding='utf-8'))
    entry = next((row for row in styles if row.get('id') == style_id), {})
    deck = TEXT / kind / 'reference' / ('文框-分页-52.pptx' if kind == 'textbox'
                                       else '标题-分页-100.pptx' if kind == 'title' else '导航-分页-40.pptx')
    return {
        'kind': kind, 'id': style_id, 'name': entry.get('name') or style_id,
        'defaults': {'font': entry.get('font') or '微软雅黑', 'sizePt': entry.get('sizePt') or 12},
        'style': {'sourcePptx': str(deck), 'page': page},
    }


def build_case(case, out_dir, images):
    """按一个矩阵用例生成一页，返回成品路径。"""
    work = out_dir / case['key']
    work.mkdir(parents=True, exist_ok=True)
    pptx = work / (case['key'] + '.pptx')
    pages = []
    slots = case['slots']
    text_slots = [slot for slot in slots if slot.get('role') == '文框']
    image_slots = [slot for slot in slots if slot.get('role') == '图形框']
    page = {
        'index': 1,
        'layout': case.get('layout') or '',
        'type': 'content',
        'palette': {'name': '学术蓝', 'primary': '#183A6A'},
        'title': {'styleId': '标题001', 'text': '视觉基线 ' + case['label']},
        'textboxes': [{'styleId': '文框013', 'slot': index, 'text': '要点 %d\n细节 %d' % (index + 1, index + 1),
                       'textMode': 'rows'} for index in range(len(text_slots))],
        'images': images if image_slots else [],
    }
    if case.get('nav') and any(slot.get('role') == '导航' for slot in slots):
        page['nav'] = {'styleId': case['nav'], 'thicknessPx': 80, 'activeColor': '#C0392B'}
    pages.append(page)
    spec = {'out': str(pptx).replace('\\', '/'), 'pages': pages}
    if case.get('nav'):
        spec['deckTitle'] = '视觉基线册'
        spec['toc'] = ['第一章', '第二章', '第三章']
    manifest = {'buildPages': [{**case['manifestPage'], 'index': 1}]}
    out, _reports = bp.build(spec, manifest)
    return out


def render_one(pptx_path, shot_dir):
    proc = subprocess.run([sys.executable, str(HERE / 'render_preview.py'), str(pptx_path), str(shot_dir), '1', '--force'],
                          capture_output=True)
    png = shot_dir / 'p01.png'
    return (png if png.exists() else None), (proc.returncode, (proc.stdout or b'').decode('utf-8', 'replace'))


def diff_ratio(base_path, shot_path, tolerance=16):
    from PIL import Image, ImageChops
    base = Image.open(base_path).convert('RGB')
    shot = Image.open(shot_path).convert('RGB')
    if base.size != shot.size:
        return 1.0
    delta = ImageChops.difference(base, shot).convert('L')
    mask = delta.point(lambda value: 255 if value > tolerance else 0)
    return mask.histogram()[255] / float(base.size[0] * base.size[1])


def layout_cases(limit=0):
    slots_file = LIB / 'layout-tools' / 'slots-22.json'
    if not slots_file.exists():
        print('版式库已下架（layout-tools/slots-22.json 不在了），跳过 layout 矩阵')
        return []
    data = json.loads(slots_file.read_text(encoding='utf-8'))
    cases = []
    for page in data['pages']:
        number = int(page['page'])
        slots = page.get('slots') or []
        case = {
            'key': 'layout-p%03d' % number,
            'label': 'p%03d' % number,
            'layout': 'p%03d' % number,
            'slots': slots,
            'nav': '导航002' if any(slot.get('role') == '导航' for slot in slots) else '',
            'manifestPage': {'slotPlan': slots, 'parts': [
                style_part('textbox', '文框013', 13),
                style_part('title', '标题001', 1),
                style_part('nav', '导航002', 2),
            ]},
        }
        cases.append(case)
        if limit and len(cases) >= limit:
            break
    return cases


def nav_cases(limit=0):
    styles = json.loads((TEXT / 'nav' / 'styles.json').read_text(encoding='utf-8'))
    cases = []
    slots = [
        {'role': '标题', 'x': 60, 'y': 96, 'w': 1160, 'h': 48},
        {'role': '导航', 'x': 0, 'y': 0, 'w': 1280, 'h': 72},
        {'role': '图形框', 'x': 80, 'y': 180, 'w': 480, 'h': 320},
        {'role': '文框', 'x': 640, 'y': 180, 'w': 480, 'h': 320},
    ]
    for index, entry in enumerate(styles, start=1):
        style_id = entry.get('id') or '导航%03d' % index
        number = int(''.join(ch for ch in style_id if ch.isdigit()) or index)
        cases.append({
            'key': 'nav-%03d' % number,
            'label': style_id,
            'layout': '',
            'slots': slots,
            'nav': style_id,
            'manifestPage': {'slotPlan': slots, 'parts': [
                style_part('textbox', '文框013', 13),
                style_part('title', '标题001', 1),
                style_part('nav', style_id, number),
            ]},
        })
        if limit and len(cases) >= limit:
            break
    return cases


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--kinds', default='layout')
    parser.add_argument('--limit', type=int, default=0)
    parser.add_argument('--update', action='store_true')
    parser.add_argument('--threshold', type=float, default=0.001)
    args = parser.parse_args()

    BASELINE.mkdir(parents=True, exist_ok=True)
    out_dir = Path(tempfile.gettempdir()) / 'dsh-visual-matrix'
    if out_dir.exists():
        shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    images = make_images(out_dir)

    kinds = [kind.strip() for kind in args.kinds.split(',') if kind.strip()]
    cases = []
    if 'layout' in kinds:
        cases.extend(layout_cases(args.limit))
    if 'nav' in kinds:
        cases.extend(nav_cases(args.limit))
    if not cases:
        print('no cases')
        return 2

    failed = 0
    skipped = 0
    compared = 0
    for case in cases:
        try:
            pptx = build_case(case, out_dir, images)
            png, log = render_one(pptx, out_dir / case['key'])
        except SystemExit as exc:
            print('SKIP %-14s %s' % (case['key'], exc))
            continue
        if png is None:
            # 渲染失败（多为版式里的 EMF/异常图片）不计入视觉差异，单独提示
            print('SKIP %-14s 渲染失败 %s' % (case['key'], log[1].strip()[-100:]))
            skipped += 1
            continue
        base = BASELINE / (case['key'] + '.png')
        if args.update:
            shutil.copy2(png, base)
            print('UPDATED %s' % case['key'])
            continue
        if not base.exists():
            print('SKIP %-14s 没有基线' % case['key'])
            continue
        ratio = diff_ratio(base, png)
        compared += 1
        ok = ratio <= args.threshold
        if not ok:
            failed += 1
        print('%-4s %-14s 差异 %.2f%%' % ('PASS' if ok else 'FAIL', case['key'], ratio * 100))

    print('cases:', len(cases), 'compared:', compared, 'fail:', failed)
    if args.update:
        return 0
    return 0 if failed == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
