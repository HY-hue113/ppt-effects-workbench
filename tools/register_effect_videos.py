# -*- coding: utf-8 -*-
"""登记/刷新动效视频索引：只做文件检查与索引，不碰 PowerPoint；自动导出后也会调用。

用法：
  1. 在 PowerPoint 里把效果参考件「导出 → 创建视频」，按 `<效果目录>.mp4` 命名；
  2. 放到 <workspace>/free/previews/effect-videos/；
  3. 运行 python tools/register_effect_videos.py。
"""
import os
import json
from pathlib import Path

LIB = Path(os.environ.get('PPT_EFFECTS_LIB') or r'D:/DSH效果库/ppt-effects') / 'effects'
WS = Path(os.environ.get('DSH_WORKSPACE') or str(Path.home() / 'Documents/deepseek-harness/default-workspace'))
VIDEO_DIR = WS / 'free' / 'previews' / 'effect-videos'


def main() -> int:
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    effects = {}
    for folder in sorted(LIB.iterdir()):
        if not folder.is_dir() or folder.name in ('_materials', 'academic'):
            continue
        effects[folder.name] = '效果%d' % int(folder.name.split('_')[0])

    index = {}
    unknown = []
    for path in sorted(VIDEO_DIR.glob('*')):
        if path.suffix.lower() not in ('.mp4', '.webm'):
            continue
        stem = path.stem
        if stem not in effects:
            unknown.append(path.name)
            continue
        index[effects[stem]] = {
            'file': path.name,
            'mb': round(path.stat().st_size / 1048576, 2),
        }

    (VIDEO_DIR / 'index.json').write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding='utf-8')
    print('已登记 %d 个动效视频：' % len(index))
    for effect_id, info in index.items():
        print('  %-6s %-28s %.1f MB' % (effect_id, info['file'], info['mb']))
    if unknown:
        print('未匹配（命名不对，应为 <效果目录>.mp4）：')
        for name in unknown:
            print('  ', name)
    missing = [name for name in effects if effects[name] not in index]
    if missing:
        print('还没有视频的效果：', ', '.join(effects[name] for name in missing))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
