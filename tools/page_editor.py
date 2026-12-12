# -*- coding: utf-8 -*-
"""页级编辑台后端：读取成品 PPTX 的可编辑形状，按页改文字/换图，另存为新文件。

只改内容层（文字、图片），不增删页、不动动画/版式；保存走 safe_export（回执 + 手改 -v2 + 备份）。

用法：
  python tools/page_editor.py scan --pptx <成品.pptx> [--json]
  python tools/page_editor.py apply --pptx <成品.pptx> --ops <ops.json> [--out <输出.pptx>]
  python tools/page_editor.py preview --pptx <成品.pptx> --page 3 --out <目录>
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from pptx import Presentation
from pptx.util import Emu

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

HERE = Path(__file__).resolve().parent
EMU_PER_PT = 12700.0


def shape_font_pt(shape):
    sizes = []
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            if run.font.size is not None:
                sizes.append(run.font.size.pt)
    return round(max(sizes), 1) if sizes else None


def walk(shapes, page):
    for shape in shapes:
        if shape.shape_type == 6 and hasattr(shape, 'shapes'):
            yield from walk(shape.shapes, page)
            continue
        if getattr(shape, 'has_text_frame', False) and shape.text_frame.text.strip():
            yield {
                'page': page,
                'shape': shape.name,
                'kind': 'text',
                'text': shape.text_frame.text,
                'fontPt': shape_font_pt(shape),
                'boxPt': [round(shape.left / EMU_PER_PT), round(shape.top / EMU_PER_PT),
                          round(shape.width / EMU_PER_PT), round(shape.height / EMU_PER_PT)],
            }
        elif shape.shape_type == 13:  # PICTURE
            yield {
                'page': page,
                'shape': shape.name,
                'kind': 'image',
                'text': '',
                'boxPt': [round(shape.left / EMU_PER_PT), round(shape.top / EMU_PER_PT),
                          round(shape.width / EMU_PER_PT), round(shape.height / EMU_PER_PT)],
            }


def scan(path):
    prs = Presentation(str(path))
    pages = []
    for index, slide in enumerate(prs.slides, 1):
        shapes = list(walk(slide.shapes, index))
        pages.append({'page': index, 'shapes': shapes})
    return {'file': str(path), 'pages': pages}


def find_shape(slide, name):
    for shape in slide.shapes:
        if shape.name == name:
            return shape
        if shape.shape_type == 6 and hasattr(shape, 'shapes'):
            for child in shape.shapes:
                if child.name == name:
                    return child
    raise KeyError('第 %d 页找不到形状：%s' % (slide, name))


def set_text_keep_format(shape, text):
    """替换文字但保留第一个 run 的字体/字号/颜色与段落属性。"""
    frame = shape.text_frame
    first = frame.paragraphs[0]
    runs = list(first.runs)
    if runs:
        runs[0].text = text
        for run in runs[1:]:
            run._r.getparent().remove(run._r)
    else:
        first.add_run().text = text
    # 多余段落删掉（多行按段落在外部拆成多次调用）
    for paragraph in list(frame.paragraphs)[1:]:
        paragraph._p.getparent().remove(paragraph._p)


def apply(pptx, ops, out):
    from safe_export import save_pptx  # 同目录

    prs = Presentation(str(pptx))
    changed = 0
    for op in ops.get('text', []):
        page = int(op['page'])
        if not 1 <= page <= len(prs.slides):
            raise SystemExit('页号越界：%s' % page)
        shape = find_shape(prs.slides[page - 1], op['shape'])
        if not shape.has_text_frame:
            raise SystemExit('第 %d 页 %s 不是文本框' % (page, op['shape']))
        set_text_keep_format(shape, str(op['text']))
        changed += 1
    for op in ops.get('images', []):
        page = int(op['page'])
        if not 1 <= page <= len(prs.slides):
            raise SystemExit('页号越界：%s' % page)
        image = Path(op['path'])
        if not image.exists():
            raise SystemExit('图片不存在：%s' % image)
        shape = find_shape(prs.slides[page - 1], op['shape'])
        if shape.shape_type != 13:
            raise SystemExit('第 %d 页 %s 不是图片' % (page, op['shape']))
        # 只换 blip 关系，保留形状 id/几何/动画绑定
        slide = prs.slides[page - 1]
        _, r_id = slide.part.get_or_add_image_part(str(image))
        shape._element.blipFill.blip.embed = r_id
        changed += 1
    if changed == 0:
        raise SystemExit('没有要应用的修改')
    output = Path(out) if out else Path(pptx).with_name(Path(pptx).stem + '.edited.pptx')
    result = save_pptx(prs, str(output), source=str(pptx), pages=len(prs.slides), notes='page_editor')
    return {'file': str(result), 'changed': changed}


def main() -> int:
    parser = argparse.ArgumentParser(description='页级编辑台后端')
    sub = parser.add_subparsers(dest='cmd', required=True)

    p_scan = sub.add_parser('scan')
    p_scan.add_argument('--pptx', required=True)
    p_scan.add_argument('--json', action='store_true')

    p_apply = sub.add_parser('apply')
    p_apply.add_argument('--pptx', required=True)
    p_apply.add_argument('--ops', required=True)
    p_apply.add_argument('--out', default='')

    p_prev = sub.add_parser('preview')
    p_prev.add_argument('--pptx', required=True)
    p_prev.add_argument('--page', type=int, required=True)
    p_prev.add_argument('--out', required=True)

    args = parser.parse_args()

    if args.cmd == 'scan':
        data = scan(args.pptx)
        if args.json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            print('文件：%s' % data['file'])
            for page in data['pages']:
                texts = [s for s in page['shapes'] if s['kind'] == 'text']
                images = [s for s in page['shapes'] if s['kind'] == 'image']
                print('第 %d 页：文字 %d / 图片 %d' % (page['page'], len(texts), len(images)))
                for shape in texts:
                    print('  [文字] %s %spt  %s' % (shape['shape'], shape['fontPt'], shape['text'][:40].replace('\n', ' / ')))
        return 0

    if args.cmd == 'apply':
        ops = json.loads(Path(args.ops).read_text(encoding='utf-8'))
        result = apply(args.pptx, ops, args.out)
        print('已保存：%s（修改 %d 处）' % (result['file'], result['changed']))
        return 0

    if args.cmd == 'preview':
        proc = subprocess.run([sys.executable, str(HERE / 'render_preview.py'), args.pptx, args.out,
                               str(args.page), '--force'], capture_output=True)
        out = Path(args.out) / ('p%02d.png' % args.page)
        if proc.returncode != 0 or not out.exists():
            print(proc.stderr.decode('utf-8', 'replace'), file=sys.stderr)
            return 1
        print(out)
        return 0

    return 2


if __name__ == '__main__':
    sys.exit(main())
