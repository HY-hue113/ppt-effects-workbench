# -*- coding: utf-8 -*-
"""把 PPTX 预览渲染并保存为发布所需的 preview/pNN.jpg。

只包装现有 render_preview.py，不自己写 PowerPoint 渲染逻辑：
  python render_preview_jpg.py render <pptx> <outdir> [pages]
  python render_preview_jpg.py convert <png目录> <outdir>

pages 形如 1 / 1,3 / 1-19；缺省只渲染第 1 页。默认要求输出的页码从 p01 开始连续，
因为 publish_user_effect 只接受连续 JPG 帧。确有需要时用 --partial 放宽。
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
RENDER = HERE / 'render_preview.py'
PNG_RE = re.compile(r'^p(\d+)\.png$', re.IGNORECASE)

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')


def die(message):
    print('FAIL ' + message, file=sys.stderr)
    return 1


def png_pages(directory):
    pages = []
    for path in Path(directory).iterdir():
        match = PNG_RE.match(path.name)
        if match and path.is_file():
            pages.append(int(match.group(1)))
    pages.sort()
    return pages


def check_continuous(pages, partial):
    if not pages:
        return '没有找到 pNN.png'
    expected = list(range(1, pages[-1] + 1))
    if pages != expected:
        if not partial:
            return '页码必须从 p01 开始连续，当前是：' + ','.join('p%02d' % page for page in pages)
        print('WARN 页码不连续（--partial）：' + ','.join('p%02d' % page for page in pages))
    return ''


def to_rgb(image):
    from PIL import Image
    if image.mode in ('RGBA', 'LA') or (image.mode == 'P' and 'transparency' in image.info):
        rgba = image.convert('RGBA')
        background = Image.new('RGB', rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel('A'))
        return background
    return image.convert('RGB')


def convert_pngs(source_dir, out_dir, quality, partial):
    try:
        from PIL import Image
    except Exception as error:
        return die('缺少 Pillow，无法转换预览帧：' + str(error))
    source = Path(source_dir)
    if not source.is_dir():
        return die('输入目录不存在：' + source)
    pages = png_pages(source)
    problem = check_continuous(pages, partial)
    if problem:
        return die(problem)
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    converted = 0
    for page in pages:
        png = source / ('p%02d.png' % page)
        jpg = target / ('p%02d.jpg' % page)
        with Image.open(png) as raw:
            image = to_rgb(raw)
            image.save(jpg, 'JPEG', quality=quality, optimize=True)
        converted += 1
        print('OK %s' % jpg)
    print('DONE %d 帧 -> %s' % (converted, target))
    return 0


def render(pptx, out_dir, pages, args):
    if not RENDER.is_file():
        return die('找不到 render_preview.py：' + str(RENDER))
    if not Path(pptx).is_file():
        return die('PPTX 不存在：' + pptx)
    with tempfile.TemporaryDirectory(prefix='ppt-preview-jpg-') as temporary:
        render_dir = Path(temporary) / 'render'
        render_dir.mkdir(parents=True, exist_ok=True)
        command = [
            sys.executable, str(RENDER), str(pptx), str(render_dir), str(pages),
            '--w', str(args.w), '--h', str(args.h), '--timeout', str(args.timeout),
            '--no-compare',
        ]
        if args.force:
            command.append('--force')
        env = os.environ.copy()
        env['PYTHONIOENCODING'] = 'utf-8'
        result = subprocess.run(command, env=env)
        if result.returncode != 0:
            return result.returncode
        return convert_pngs(render_dir, out_dir, args.quality, args.partial)


def main():
    parser = argparse.ArgumentParser(description='PPTX 预览渲染并转为 preview/pNN.jpg')
    sub = parser.add_subparsers(dest='command', required=True)

    render_parser = sub.add_parser('render')
    render_parser.add_argument('pptx')
    render_parser.add_argument('outdir')
    render_parser.add_argument('pages', nargs='?', default='1')
    render_parser.add_argument('--quality', type=int, default=84)
    render_parser.add_argument('--w', type=int, default=1280)
    render_parser.add_argument('--h', type=int, default=720)
    render_parser.add_argument('--timeout', type=int, default=180)
    render_parser.add_argument('--force', action='store_true')
    render_parser.add_argument('--partial', action='store_true')

    convert_parser = sub.add_parser('convert')
    convert_parser.add_argument('indir')
    convert_parser.add_argument('outdir')
    convert_parser.add_argument('--quality', type=int, default=84)
    convert_parser.add_argument('--partial', action='store_true')

    args = parser.parse_args()
    if not (1 <= args.quality <= 100):
        return die('--quality 必须在 1..100')
    if args.command == 'render':
        return render(args.pptx, args.outdir, args.pages, args)
    return convert_pngs(args.indir, args.outdir, args.quality, args.partial)


if __name__ == '__main__':
    sys.exit(main())
