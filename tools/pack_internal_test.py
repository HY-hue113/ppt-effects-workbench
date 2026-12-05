# -*- coding: utf-8 -*-
"""打内测包：插件 + 素材库 + 预览图 + 配置模板。

产物：default-workspace/dist-internal-test/
  plugin.zip                插件目录（不含 .bak/.git/node_modules）
  previews.zip              预览图（workspace/free/previews，UI 缩略图与逐页预览）
  effects-library.zip       效果库（D:/DSH效果库/ppt-effects，脚本与素材源）
  内测部署.md               部署说明（与 docs/内测部署.md 相同）
  配置模板/cordis.patch.example.yml
"""
import os
import argparse
import shutil
import sys
import zipfile
from pathlib import Path

WS = Path(os.environ.get('DSH_WORKSPACE') or str(Path.home() / 'Documents/deepseek-harness/default-workspace'))
PLUGIN = WS / 'ppt-effects-workbench'
LIB = Path(os.environ.get('PPT_EFFECTS_LIB') or r'D:/DSH效果库/ppt-effects')
PREVIEWS = WS / 'free' / 'previews'
OUT = WS / 'dist-internal-test'

SKIP_PLUGIN_PARTS = {'.git', 'node_modules', 'free', 'dist-internal-test'}
SKIP_PLUGIN_NAMES = {'.DS_Store'}

SLIM = False
KEEP_REFERENCE = {'003', '011', '014'}  # 只有这三个效果的构建脚本会读 reference/

def slim_skip(path: Path) -> bool:
    parts = path.relative_to(LIB).parts
    if len(parts) > 2 and parts[0] == "effects" and parts[1] != "academic" and "reference" in parts:
        number = parts[1].split('_')[0]
        if number not in KEEP_REFERENCE:
            return True
    if len(parts) > 1 and parts[0] == "text-tools" and parts[1].startswith(("_archive", "_font-backup")):
        return True
    return False


def skip_plugin(path: Path) -> bool:
    name = path.name
    if name in SKIP_PLUGIN_NAMES:
        return True
    if name.endswith('.bak') or '.bak-' in name:
        return True
    return False


def zip_dir(src: Path, target: Path, skip=None):
    target.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    total = 0
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(src.rglob('*')):
            if path.is_dir():
                continue
            rel = path.relative_to(src)
            parts = rel.parts[:-1]
            if any(part in SKIP_PLUGIN_PARTS for part in parts):
                continue
            if '__pycache__' in parts:
                continue
            if any(part.startswith('_archive') or part.startswith('_font-backup') for part in parts):
                continue
            if parts[:2] == ('tools', 'baseline-matrix') or parts[:2] == ('tools', 'baseline'):
                continue
            if skip and skip(path):
                continue
            archive.write(path, rel.as_posix())
            count += 1
            total += path.stat().st_size
    print('%s: %d 个文件 / %.1f MB 原始' % (target.name, count, total / 1048576), flush=True)


def main() -> int:
    global SLIM
    parser = argparse.ArgumentParser()
    parser.add_argument('--slim', action='store_true')
    args = parser.parse_args()
    SLIM = args.slim
    OUT.mkdir(parents=True, exist_ok=True)
    print('打包插件…', flush=True)
    zip_dir(PLUGIN, OUT / 'plugin.zip', skip=lambda path: (
        path.name.endswith('.bak') or '.bak-' in path.name or path.name in SKIP_PLUGIN_NAMES
        or path.relative_to(PLUGIN).parts[0] in {'free', '.git', 'node_modules', '.github', 'packages', 'preview-src'}
    ))
    assets = PLUGIN / 'free' / 'assets.json'
    if assets.exists():
        with zipfile.ZipFile(OUT / 'plugin.zip', 'a', zipfile.ZIP_DEFLATED) as archive:
            archive.write(assets, 'free/assets.json')
        print('追加 free/assets.json（索引源，--check 用）')
    print('打包预览图…', flush=True)
    zip_dir(PREVIEWS, OUT / 'previews.zip', skip=lambda path: '_route-test' in path.parts or path.name.startswith('_route-test'))
    print('打包效果库（较大，耐心）…', flush=True)
    zip_dir(LIB, OUT / ('effects-library-slim.zip' if SLIM else 'effects-library.zip'), skip=slim_skip if SLIM else None)

    config_dir = OUT / '配置模板'
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / 'cordis.patch.example.yml').write_text(
        '- insert:\n'
        "    - id: ppt-effects-workbench\n"
        "      name: '@local/ppt-effects-workbench'\n"
        '      config:\n'
        "        skillDir: 'C:\\Users\\<你的用户名>\\.dsh\\skills\\ppt-master'\n"
        "        libraryRoot: 'D:\\DSH效果库\\ppt-effects'\n"
        "        pythonPath: 'C:\\Users\\<你的用户名>\\.dsh\\dsh-runtimes\\dsh-primary-runtime\\dependencies\\python\\python.exe'\n"
        '        timeoutMs: 600000\n',
        encoding='utf-8')
    guide = WS / 'ppt-effects-workbench' / 'docs' / '内测部署.md'
    if guide.exists():
        shutil.copy2(guide, OUT / '内测部署.md')
    print('完成，输出目录：', OUT, flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
