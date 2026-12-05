# -*- coding: utf-8 -*-
"""端到端冒烟：清单 → 生成 → 渲染 → 自检，全程不调用模型。

它验证的是“工具链”本身：
  1) 按清单能生成一页（图片填满、复制文框013 原生组合、导航拉满贴顶、标题）；
  2) check_against_plan.py 对合规成品给全 PASS；
  3) 对“自绘近似 + 20pt + 短导航”的坏成品能逐条报 FAIL；
  4) render_preview.py 能出图。

用法：python tools/e2e_smoke.py [--keep]
退出码：0 全过；1 有失败
"""
import argparse
import copy
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

PX = 9525
STYLE_DECK = Path(r'D:\DSH效果库\ppt-effects\text-tools\textbox\reference\文框-分页-52.pptx')
TITLE_DECK = Path(r'D:\DSH效果库\ppt-effects\text-tools\title\reference\标题-分页-100.pptx')
NAV_DECK = Path(r'D:\DSH效果库\ppt-effects\text-tools\nav\reference\导航-分页-40.pptx')
STYLE_PAGE = 13
STYLE_NAME = '形状 10'
FONT = '华文宋体'
SIZE = 12
HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent.parent

SLOTS = [
    {'role': '标题', 'x': 60, 'y': 84, 'w': 1160, 'h': 48},
    {'role': '导航', 'x': 0, 'y': 0, 'w': 1280, 'h': 72},
    {'role': '图形框', 'x': 85, 'y': 150, 'w': 257, 'h': 248},
    {'role': '图形框', 'x': 489, 'y': 150, 'w': 301, 'h': 291},
    {'role': '图形框', 'x': 937, 'y': 150, 'w': 257, 'h': 248},
    {'role': '文框', 'x': 60, 'y': 470, 'w': 373, 'h': 136},
    {'role': '文框', 'x': 453, 'y': 470, 'w': 373, 'h': 136},
    {'role': '文框', 'x': 846, 'y': 470, 'w': 373, 'h': 136},
]

results = []


def check(label, ok, detail=''):
    results.append((label, bool(ok), detail))
    print('%-4s %s %s' % ('PASS' if ok else 'FAIL', label, detail))


def emu(px):
    return int(round(px * PX))


def build_manifest(path, shape_name):
    manifest = {
        'mode': 'free',
        'freePath': '搭建',
        'buildPages': [{
            'index': 1,
            'slotPlan': SLOTS,
            'parts': [
                {'kind': 'textbox', 'count': 3, 'id': '文框013', 'name': '文框 013',
                 'defaults': {'font': FONT, 'sizePt': SIZE, 'lineSpacing': 1},
                 'style': {'sourcePptx': str(STYLE_DECK), 'page': STYLE_PAGE, 'shapeName': shape_name}},
                {'kind': 'title', 'count': 1, 'id': '标题001', 'name': '标题 001',
                 'defaults': {'font': FONT, 'sizePt': 32, 'lineSpacing': 1},
                 'style': {'sourcePptx': str(TITLE_DECK), 'page': 1}},
                {'kind': 'nav', 'count': 1, 'id': '导航002', 'name': '导航 002',
                 'defaults': {'font': FONT, 'sizePt': 12, 'lineSpacing': 1},
                 'style': {'sourcePptx': str(NAV_DECK), 'page': 2}},
            ],
        }],
    }
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding='utf-8')
    return manifest


def make_images(folder, size=(600, 400), colors=((200, 90, 80), (90, 150, 110), (80, 110, 190))):
    from PIL import Image, ImageDraw
    paths = []
    for index, color in enumerate(colors):
        image = Image.new('RGB', size, color)
        draw = ImageDraw.Draw(image)
        draw.rectangle([20, 20, size[0] - 20, size[1] - 20], outline=(255, 255, 255), width=6)
        draw.text((40, 40), 'IMG %d' % (index + 1), fill=(255, 255, 255))
        path = folder / ('img%d.png' % (index + 1))
        image.save(path)
        paths.append(path)
    return paths


def new_deck():
    from pptx import Presentation
    prs = Presentation()
    prs.slide_width = emu(1280)
    prs.slide_height = emu(720)
    return prs, prs.slides.add_slide(prs.slide_layouts[6])


def style_group():
    """取分页样式集该页唯一的组合（不硬编码形状名，避免空格/编码差异）。"""
    from pptx import Presentation
    deck = Presentation(str(STYLE_DECK))
    slide = deck.slides[STYLE_PAGE - 1]
    groups = [shape for shape in slide.shapes if shape.shape_type == 6]
    if len(groups) != 1:
        raise SystemExit('style group not found (groups=%d)' % len(groups))
    return groups[0]


def place_group(slide, src_group, slot, size_pt):
    element = copy.deepcopy(src_group._element)
    slide.shapes._spTree.append(element)
    shape = slide.shapes[-1]
    shape.left, shape.top = emu(slot['x']), emu(slot['y'])
    shape.width, shape.height = emu(slot['w']), emu(slot['h'])
    for text_shape in _walk_text(shape):
        for para in text_shape.text_frame.paragraphs:
            for run in para.runs:
                run.font.size = __import__('pptx.util', fromlist=['Pt']).Pt(size_pt)
                run.font.name = FONT
    return shape


def _walk_text(shape, depth=0):
    out = []
    if depth > 6:
        return out
    if getattr(shape, 'has_text_frame', False):
        out.append(shape)
    if getattr(shape, 'shape_type', None) == 6:
        for child in shape.shapes:
            out.extend(_walk_text(child, depth + 1))
    return out


def build_good(pptx_path, image_paths, src_group):
    from pptx.util import Pt
    from pptx.dml.color import RGBColor
    prs, slide = new_deck()
    slots = {slot['role']: slot for slot in SLOTS}

    nav = slots['导航']
    bar = slide.shapes.add_shape(1, emu(nav['x']), emu(nav['y']), emu(nav['w']), emu(nav['h']))
    bar.fill.solid()
    bar.fill.fore_color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
    bar.line.fill.background()
    bar.text_frame.text = '导航'
    bar.text_frame.paragraphs[0].runs[0].font.size = Pt(14)

    title = slots['标题']
    box = slide.shapes.add_textbox(emu(title['x']), emu(title['y']), emu(title['w']), emu(title['h']))
    box.text_frame.text = '端到端冒烟标题'
    box.text_frame.paragraphs[0].runs[0].font.size = Pt(32)
    box.text_frame.paragraphs[0].runs[0].font.name = FONT

    images = [slot for slot in SLOTS if slot['role'] == '图形框']
    for image_path, slot in zip(image_paths, images):
        slide.shapes.add_picture(str(image_path), emu(slot['x']), emu(slot['y']), emu(slot['w']), emu(slot['h']))

    src = src_group
    for slot in [s for s in SLOTS if s['role'] == '文框']:
        place_group(slide, src, slot, SIZE)

    prs.save(str(pptx_path))
    return pptx_path


def build_bad(pptx_path, image_paths):
    """故意做错：自绘卡片（2 个子形状）、20pt、导航只有 380 宽且不贴顶。"""
    from pptx.util import Pt
    from pptx.dml.color import RGBColor
    prs, slide = new_deck()
    slots = {slot['role']: slot for slot in SLOTS}

    nav = slots['导航']
    bar = slide.shapes.add_shape(1, emu(355), emu(50), emu(380), emu(56))
    bar.fill.solid()
    bar.fill.fore_color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
    bar.line.fill.background()

    images = [slot for slot in SLOTS if slot['role'] == '图形框']
    for image_path, slot in zip(image_paths, images):
        slide.shapes.add_picture(str(image_path), emu(slot['x']), emu(slot['y']), emu(slot['w']), emu(slot['h']))

    for slot in [s for s in SLOTS if s['role'] == '文框']:
        rounded = slide.shapes.add_shape(5, emu(slot['x']), emu(slot['y']), emu(slot['w']), emu(slot['h']))
        rounded.fill.solid()
        rounded.fill.fore_color.rgb = RGBColor(0xF2, 0xF4, 0xF8)
        text = slide.shapes.add_textbox(emu(slot['x'] + 10), emu(slot['y'] + 10), emu(slot['w'] - 20), emu(slot['h'] - 20))
        text.text_frame.text = '自绘卡片'
        text.text_frame.paragraphs[0].runs[0].font.size = Pt(20)
        group = slide.shapes.add_group_shape()
        group.shapes.add_shape(5, emu(slot['x']), emu(slot['y']), emu(slot['w']), emu(slot['h']))
        group.shapes.add_textbox(emu(slot['x'] + 10), emu(slot['y'] + 10), emu(slot['w'] - 20), emu(slot['h'] - 20))

    prs.save(str(pptx_path))
    return pptx_path


def run_python(args):
    env = dict(os.environ)
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    proc = subprocess.run([sys.executable] + args, capture_output=True, env=env)
    return proc.returncode, (proc.stdout or b'').decode('utf-8', 'replace') + (proc.stderr or b'').decode('utf-8', 'replace')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--keep', action='store_true')
    args = ap.parse_args()

    stamp = time.strftime('%Y%m%d-%H%M%S')
    work = WORKSPACE / 'free' / '_e2e' / stamp
    out = work / 'out'
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = work / 'manifest.json'
    src_group = style_group()
    build_manifest(manifest_path, src_group.name)
    images = make_images(work)

    good = out / 'good.pptx'
    bad = out / 'bad.pptx'
    build_good(good, images, src_group)
    build_bad(bad, images)
    check('build: 两份成品已生成', good.exists() and bad.exists(), str(out))

    code, log = run_python([str(HERE / 'check_against_plan.py'), str(good), '--manifest', str(manifest_path)])
    check('check: 合规成品全 PASS', code == 0, log.strip().splitlines()[-1] if log.strip() else '')

    code, log = run_python([str(HERE / 'check_against_plan.py'), str(bad), '--manifest', str(manifest_path)])
    fails = [line.split()[1] for line in log.splitlines() if line.startswith('FAIL')]
    check('check: 坏成品被抓出来', code == 1 and {'textbox_structure', 'text_size', 'nav_full_bleed'} <= set(fails),
          ','.join(fails))

    code, log = run_python([str(HERE / 'render_preview.py'), str(good), str(out / 'preview'), '1'])
    png = out / 'preview' / 'p01.png'
    size = png.stat().st_size if png.exists() else 0
    check('render: 出图', code == 0 and size > 10000, '%d bytes' % size)

    # 脚手架：用 page_spec 生成同一页，核对必须全过
    spec = {
        'runId': 'e2e',
        'out': str(out / 'scaffold.pptx'),
        'pages': [{
            'index': 1,
            'nav': {'styleId': '导航002', 'orientation': 'horizontal', 'thicknessPx': 80,
                    'items': ['首页', '目录', '正文'], 'active': '目录'},
            'title': {'styleId': '标题001', 'text': '脚手架标题'},
            'textboxes': [{'styleId': '文框013', 'slot': pos, 'text': '第 %d 段' % (pos + 1)} for pos in range(3)],
            'images': [str(path) for path in images],
        }],
    }
    spec_path = work / 'page_spec.json'
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding='utf-8')
    # 槽位/形状自检：故意让两个槽位重叠 60%，必须被检出
    sys.path.insert(0, str(HERE))
    from check_slots import audit_slots
    overlapped = audit_slots([
        {'role': '图形框', 'x': 0, 'y': 0, 'w': 300, 'h': 300},
        {'role': '文框', 'x': 120, 'y': 120, 'w': 300, 'h': 300},
    ])
    check('slots: 重叠能被检出', bool(overlapped['errors']) and overlapped['pairs'][0]['ratio'] > 0.3,
          '%.0f%%' % (overlapped['pairs'][0]['ratio'] * 100 if overlapped['pairs'] else 0))

    code, log = run_python([str(HERE / 'build_page.py'), '--spec', str(spec_path), '--manifest', str(manifest_path)])
    check('scaffold: build_page 生成并自检通过', code == 0, log.strip().splitlines()[-1] if log.strip() else '')

    # 视觉回归：渲染脚手架页 1，和基线比像素
    scaffold_pptx = out / 'scaffold.pptx'
    shot_dir = out / 'preview_scaffold'
    code, log = run_python([str(HERE / 'render_preview.py'), str(scaffold_pptx), str(shot_dir), '1'])
    rendered = shot_dir / 'p01.png'
    if rendered.exists():
        code, log = run_python([str(HERE / 'visual_regress.py'), '--renders', str(shot_dir)])
        check('visual: 与基线一致', code == 0, log.strip().splitlines()[-1] if log.strip() else '')
    else:
        check('visual: 与基线一致', False, '渲染失败，没有 p01.png')

    failed = [row for row in results if not row[1]]
    print('')
    print('workdir:', work)
    print('failed:', len(failed))
    if not args.keep and not failed:
        shutil.rmtree(work, ignore_errors=True)
        print('cleaned:', work)
    return 0 if not failed else 1


if __name__ == '__main__':
    raise SystemExit(main())
