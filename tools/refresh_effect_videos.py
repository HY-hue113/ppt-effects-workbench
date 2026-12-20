# -*- coding: utf-8 -*-
"""动效视频批量刷新：参考件比 mp4 新（或缺失）就重导，然后更新 index.json。

用法：
  python refresh_effect_videos.py --check   # 只列出过期项
  python refresh_effect_videos.py [--only 022,007]
"""
import os
import argparse
import json
import subprocess
import sys
from pathlib import Path

LIB = Path(os.environ.get('PPT_EFFECTS_LIB') or r'D:/DSH效果库/ppt-effects') / 'effects'
WS = Path(os.environ.get('DSH_WORKSPACE') or str(Path.home() / 'Documents/deepseek-harness/default-workspace'))
VIDEO = WS / 'free' / 'previews' / 'effect-videos'
HERE = Path(__file__).resolve().parent


def newest_reference(folder: Path):
    refs = sorted((folder / 'reference').glob('*.pptx'))
    if not refs:
        return None
    return max(refs, key=lambda path: path.stat().st_mtime)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--only', default='')
    args = parser.parse_args()
    only = {item.strip() for item in args.only.split(',') if item.strip()}

    stale = []
    for folder in sorted(LIB.iterdir()):
        if not folder.is_dir() or folder.name in ('_materials', 'academic'):
            continue
        number = folder.name.split('_')[0]
        if only and number not in only:
            continue
        reference = newest_reference(folder)
        if reference is None:
            continue
        video = VIDEO / (folder.name + '.mp4')
        if not video.exists() or video.stat().st_mtime < reference.stat().st_mtime:
            stale.append((number, folder.name, reference.stat().st_mtime, video.stat().st_mtime if video.exists() else 0))

    for number, name, ref_time, video_time in stale:
        print('STALE %-4s %-24s ref=%d video=%d' % (number, name, int(ref_time), int(video_time)))
    print('过期', len(stale), '个')
    if args.check or not stale:
        return 0 if not stale else 1

    for number, name, _ref, _video in stale:
        print('导出', number, name, flush=True)
        subprocess.run([sys.executable, str(HERE / 'export_effect_videos.py'), '--only', number, '--force'], check=False)
    subprocess.run([sys.executable, str(HERE / 'register_effect_videos.py')], check=False)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
