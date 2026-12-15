# -*- coding: utf-8 -*-
"""打 GitHub Release 资产：
  release/ppt-effects-workbench-<ver>.zip   插件源码包（从 dist/dsh-ppt-workbench 打，包名 dsh-ppt-workbench）
  release/ppt-effects-library-core-<ver>.zip 效果库 core 包（不含 references/备份）
  release/ppt-effects-library-full-<ver>.zip 效果库完整包（--with-full）
  release/ppt-effects-previews-<ver>.zip 预览图+视频（--with-previews）

前置：先跑 `node tools/prepare_release.mjs` 生成 dist/dsh-ppt-workbench（正式包名 + 脱敏）。
用法：python tools/make_release.py [--out release] [--version 1.0.0] [--with-full] [--with-previews]
"""
import argparse
import hashlib
import json
import os
import re
import zipfile
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
DIST = PLUGIN / 'dist' / 'dsh-ppt-workbench'


def _read_config():
    try:
        return json.loads((Path.home() / '.dsh' / 'ppt-effects-workbench.json').read_text(encoding='utf-8'))
    except Exception:
        return {}


CFG = _read_config()
DEFAULT_LIB = (os.environ.get('PPT_EFFECTS_LIB') or CFG.get('libraryRoot')
               or str(Path.home() / 'DSH效果库' / 'ppt-effects'))
DEFAULT_WS = (os.environ.get('DSH_WORKSPACE') or CFG.get('workspaceRoot')
              or str(Path.home() / 'Documents' / 'deepseek-harness' / 'default-workspace'))

LIB_EXCLUDE_DIRS = {'_backups', '__pycache__'}
LIB_EXCLUDE_GLOBS = ('*.bak', '*.bak-*', '*.pyc')
LIB_SKIP_ROOTS = {'docs'}
TEXT_SUFFIXES = {'.js', '.mjs', '.py', '.json', '.md', '.yml', '.yaml', '.cmd', '.txt', '.html', '.ps1'}
PERSONAL_RE = re.compile(
    r'(?:C:[\\/]+Users[\\/]+|[A-Za-z]:[\\/]+HuaweiMoveData[\\/]+Users[\\/]+)Administrator',
    re.I,
)


def want_plugin(rel: str) -> bool:
    if any(part in ('.git', 'release', 'node_modules', '__pycache__', 'dist', '.github') for part in rel.split('/')):
        return False
    if rel.startswith(('tools/baseline', 'preview-src/', 'packages/')):
        return False
    if rel.endswith(('.bak', '.pyc')) or '.bak-' in rel:
        return False
    if rel == 'cordis.patch.yml':
        return False
    if rel.startswith('free/') and rel != 'free/assets.json':
        return False
    return True


def want_library(rel: str) -> bool:
    parts = rel.split('/')
    if any(part in ('.git', '__pycache__') for part in parts):
        return False
    if any(part in LIB_EXCLUDE_DIRS for part in parts):
        return False
    if parts[0] in LIB_SKIP_ROOTS:
        return False
    if rel.endswith(('.bak', '.pyc')) or '.bak-' in rel:
        return False
    numbered_reference = '/reference/' in rel and rel.endswith('.pptx') and not rel.startswith('effects/academic/')
    if numbered_reference:
        return False
    if rel.startswith('effects/') and '/preview/' in rel and not rel.startswith('effects/academic/'):
        return False
    return True


def scrub(data: bytes, name: str) -> bytes:
    if Path(name).suffix.lower() not in TEXT_SUFFIXES:
        return data
    text = data.decode('utf-8', 'ignore')
    text = PERSONAL_RE.sub('%USERPROFILE%', text)
    return text.encode('utf-8')


def add_tree(zf: zipfile.ZipFile, root: Path, prefix: str, want) -> int:
    count = 0
    for path in sorted(root.rglob('*')):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        arc = (prefix + '/' + rel) if prefix else rel
        if not want(rel):
            continue
        data = path.read_bytes()
        if Path(rel).suffix.lower() in TEXT_SUFFIXES or prefix in ('ppt-effects', 'free/previews'):
            data = scrub(data, rel)
        zf.writestr(arc, data)
        count += 1
    return count


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default='release')
    parser.add_argument('--version', default='')
    parser.add_argument('--library', default=str(DEFAULT_LIB))
    parser.add_argument('--workspace', default=str(DEFAULT_WS))
    parser.add_argument('--with-full', action='store_true')
    parser.add_argument('--no-core', action='store_true')
    parser.add_argument('--with-previews', action='store_true')
    args = parser.parse_args()
    out = PLUGIN / args.out
    out.mkdir(exist_ok=True)

    if not (DIST / 'package.json').is_file():
        raise SystemExit('先跑 node tools/prepare_release.mjs 生成 dist/dsh-ppt-workbench（正式包名 + 脱敏）')
    dist_pkg = json.loads((DIST / 'package.json').read_text(encoding='utf-8'))
    if dist_pkg.get('name') != 'dsh-ppt-workbench':
        raise SystemExit('dist 包名不对：' + str(dist_pkg.get('name')))
    version = args.version or dist_pkg.get('version') or '0.0.0'

    plugin_zip = out / ('ppt-effects-workbench-%s.zip' % version)
    with zipfile.ZipFile(plugin_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
        count = add_tree(zf, DIST, 'ppt-effects-workbench', want_plugin)
        example = DIST / 'cordis.patch.example.yml'
        if example.is_file():
            zf.writestr('ppt-effects-workbench/cordis.patch.yml',
                        scrub(example.read_bytes(), 'cordis.patch.example.yml'))
            count += 1
    print('plugin', plugin_zip.name, count, 'files', round(plugin_zip.stat().st_size / 1e6, 1), 'MB')

    lib_root = Path(args.library)
    library_zip = out / ('ppt-effects-library-core-%s.zip' % version)
    if not args.no_core:
        if not lib_root.is_dir():
            raise SystemExit('找不到效果库：' + str(lib_root) + '（可用 --library 指定，或 --no-core 跳过）')
        with zipfile.ZipFile(library_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
            count = add_tree(zf, lib_root, 'ppt-effects', want_library)
        print('library', library_zip.name, count, 'files', round(library_zip.stat().st_size / 1e6, 1), 'MB')

    if args.with_full:
        full_zip = out / ('ppt-effects-library-full-%s.zip' % version)

        def want_full(rel: str) -> bool:
            parts = rel.split('/')
            if any(part in ('.git', '__pycache__', '_backups') for part in parts):
                return False
            return not (rel.endswith(('.bak', '.pyc')) or '.bak-' in rel)

        with zipfile.ZipFile(full_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
            count = add_tree(zf, lib_root, 'ppt-effects', want_full)
        print('full', full_zip.name, count, 'files', round(full_zip.stat().st_size / 1e6, 1), 'MB')

    if args.with_previews:
        previews_zip = out / ('ppt-effects-previews-%s.zip' % version)
        preview_root = Path(args.workspace) / 'free' / 'previews'
        if not preview_root.is_dir():
            raise SystemExit('找不到预览目录：' + str(preview_root) + '（可用 --workspace 指定）')
        with zipfile.ZipFile(previews_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
            count = add_tree(zf, preview_root, 'free/previews', lambda rel: True)
        print('previews', previews_zip.name, count, 'files', round(previews_zip.stat().st_size / 1e6, 1), 'MB')

    assets = [{'name': plugin_zip.name, 'sha256': sha256(plugin_zip)}]
    if not args.no_core and library_zip.is_file():
        assets.append({'name': library_zip.name, 'sha256': sha256(library_zip)})
    if args.with_full and full_zip.is_file():
        assets.append({'name': full_zip.name, 'sha256': sha256(full_zip)})
    if args.with_previews and previews_zip.is_file():
        assets.append({'name': previews_zip.name, 'sha256': sha256(previews_zip)})
    manifest = {'version': version, 'assets': assets}
    (out / 'release.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print('sha256 写入', out / 'release.json')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())