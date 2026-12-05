# -*- coding: utf-8 -*-
"""用动效视频的中段帧替换单页效果的静态预览图（p01.jpg）。

只处理 pages=1 的效果：静态渲染常停在动画初始态（发暗/错位），中段帧更能代表效果。
"""
import os
import argparse
import json
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg
from PIL import Image

WS = Path(os.environ.get('DSH_WORKSPACE') or str(Path.home() / 'Documents/deepseek-harness/default-workspace'))
VIDEOS = WS / 'free' / 'previews' / 'effect-videos'
EFFECT_PREVIEWS = WS / 'free' / 'previews' / 'effects'
BIN = imageio_ffmpeg.get_ffmpeg_exe()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--only', default='', help='只处理这些效果号，逗号分隔，如 6,15,21')
    parser.add_argument('--single-only', action='store_true', default=True)
    args = parser.parse_args()
    wanted = {item.strip() for item in args.only.split(',') if item.strip()}

    index = json.loads((VIDEOS / 'index.json').read_text(encoding='utf-8'))
    done = 0
    for effect_id, info in sorted(index.items()):
        number = effect_id.replace('效果', '')
        if wanted and number not in wanted:
            continue
        video = VIDEOS / info['file']
        if not video.exists():
            continue
        folder = None
        for candidate in EFFECT_PREVIEWS.iterdir():
            if candidate.is_dir() and candidate.name.startswith('%03d_' % int(number)):
                folder = candidate
                break
        if folder is None:
            continue
        pages = len(list(folder.glob('p*.jpg')))
        if pages != 1:
            continue
        seconds = float(info.get('seconds') or 6)
        at = max(0.6, seconds * 0.55)
        target = folder / 'p01.jpg'
        backup = VIDEOS / '_old-p01' / (folder.name + '.jpg')
        backup.parent.mkdir(parents=True, exist_ok=True)
        if not backup.exists():
            if target.exists():
                backup.write_bytes(target.read_bytes())
        subprocess.run([BIN, '-y', '-ss', '%.2f' % at, '-i', str(video), '-frames:v', '1',
                        '-vf', 'scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2:black',
                        '-q:v', '3', str(target)], check=True, capture_output=True)
        with Image.open(target) as image:
            image.verify()
        print('FRAME', effect_id, folder.name, 'at %.1fs -> p01.jpg %.0f KB' % (at, target.stat().st_size / 1024))
        done += 1
    print('完成', done, '个')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
