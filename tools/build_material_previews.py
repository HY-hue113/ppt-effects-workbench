# -*- coding: utf-8 -*-
"""把每个素材的 source.pptx 逐页渲染成预览图，供「选素材」弹窗显示参考件样子。

输出：<workspace>/free/previews/<素材名>/pNN.png
实现：不自己写渲染，统一走 tools/render_preview.py（PowerPoint COM），已存在且页数够就跳过。
用法：python tools/build_material_previews.py [--force] [--only 关键词]
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MATERIALS = (Path(os.environ.get('PPT_EFFECTS_LIB') or r'D:/DSH效果库/ppt-effects')
             / 'effects' / '_materials')
# 预览缓存放在**工作区**里（不塞进插件仓库，避免几十 MB PNG 进 git）
OUT = (Path(os.environ.get('DSH_WORKSPACE')
            or str(Path.home() / 'Documents' / 'deepseek-harness' / 'default-workspace'))
       / 'free' / 'previews')
RENDER = ROOT / 'tools' / 'render_preview.py'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--force', action='store_true')
    parser.add_argument('--only', default='')
    args = parser.parse_args()

    catalog = json.loads((MATERIALS / '_catalog.json').read_text(encoding='utf-8'))
    OUT.mkdir(parents=True, exist_ok=True)
    done = skipped = failed = 0
    started = time.time()
    for item in catalog:
        name = item['effect']
        if args.only and args.only not in name:
            continue
        source = MATERIALS / name / 'source.pptx'
        if not source.exists():
            print('SKIP 缺源文件:', name, flush=True)
            skipped += 1
            continue
        target = OUT / name
        pages = int(item.get('pages') or 0)
        have = len(list(target.glob('p*.jpg'))) + len(list(target.glob('p*.png'))) if target.exists() else 0
        if pages and have >= pages and not args.force:
            print('OK   已有 %d 页:' % have, name, flush=True)
            skipped += 1
            continue
        target.mkdir(parents=True, exist_ok=True)
        page_arg = '1-%d' % pages if pages > 0 else ''
        cmd = [sys.executable, str(RENDER), str(source), str(target), page_arg, '--no-compare']
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=420)
        except subprocess.TimeoutExpired:
            print('FAIL 超时:', name, flush=True)
            failed += 1
            continue
        got = len(list(target.glob('p*.png')))
        if result.returncode != 0 or got == 0:
            print('FAIL', name, 'rc=%s got=%d' % (result.returncode, got), flush=True)
            tail = (result.stdout or '')[-300:] + (result.stderr or '')[-300:]
            print(tail.strip()[-300:], flush=True)
            failed += 1
            continue
        # PNG 太大（190 页约 178MB），转 JPEG q82 后约 19MB，预览看不出差别
        try:
            from PIL import Image
            for png in sorted(target.glob('p*.png')):
                with Image.open(png) as image:
                    image.convert('RGB').save(png.with_suffix('.jpg'), 'JPEG', quality=82, optimize=True)
                png.unlink()
        except Exception as error:
            print('WARN 转 JPEG 失败（保留 PNG）:', error, flush=True)
        print('DONE %d 页:' % got, name, flush=True)
        done += 1
    print('')
    print('完成 %d 个，跳过 %d 个，失败 %d 个，用时 %.1fs' % (done, skipped, failed, time.time() - started))
    return 0 if failed == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
