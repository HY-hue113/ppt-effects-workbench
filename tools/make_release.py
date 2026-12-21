# -*- coding: utf-8 -*-
"""打 GitHub Release 资产：
  release/ppt-effects-workbench-<ver>.zip   插件源码包（从 dist/dsh-ppt-workbench 打，包名 dsh-ppt-workbench）
  release/ppt-effects-library-core-<ver>.zip 效果库 core 包（不含 references/备份）
  release/ppt-effects-library-full-<ver>.zip 效果库完整包（--with-full）
  release/ppt-effects-previews-<ver>.zip 预览图+视频（--with-previews）
  release/ppt-master-<skillver>.zip       ppt-master 技能（--with-skill，MIT）
  release/dsh-ppt-suite-<ver>.zip         套件总包（--suite，内含上面四类资产和安装脚本）

前置：先跑 `node tools/prepare_release.mjs` 生成 dist/dsh-ppt-workbench（正式包名 + 脱敏）。
用法：python tools/make_release.py [--out release] [--version 1.0.0] [--with-full] [--with-previews] [--with-skill] [--suite]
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
DEFAULT_LIB = (os.environ.get('PPT_EFFECTS_BASE_LIB') or CFG.get('baseLibraryRoot') or CFG.get('libraryRoot')
               or os.environ.get('PPT_EFFECTS_LIB')
               or str(Path.home() / 'DSH效果库' / 'ppt-effects'))
DEFAULT_WS = (os.environ.get('DSH_WORKSPACE') or CFG.get('workspaceRoot')
              or str(Path.home() / 'Documents' / 'deepseek-harness' / 'default-workspace'))
DEFAULT_SKILL = (os.environ.get('DSH_PPT_MASTER_SKILL') or CFG.get('skillDir')
                 or str(Path.home() / '.dsh' / 'skills' / 'ppt-master'))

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


def want_skill(rel: str) -> bool:
    parts = rel.split('/')
    if any(part in ('.git', '__pycache__', 'node_modules', '.venv', 'venv', 'dist',
                    '.pytest_cache', '.mypy_cache', '__MACOSX', '.ipynb_checkpoints') for part in parts):
        return False
    if rel.endswith(('.pyc', '.pyo', '.bak', '.tmp')) or '.bak-' in rel:
        return False
    name = parts[-1].lower()
    if name == '.env' or (name.startswith('.env.') and name != '.env.example'):
        return False
    if name == '.ds_store':
        return False
    return True


def skill_version(skill_dir: Path) -> str:
    try:
        text = (skill_dir / 'SKILL.md').read_text(encoding='utf-8')
    except Exception:
        return ''
    match = re.search(r'^\s*version:\s*["\']?([^"\'\s]+)', text, re.M)
    return match.group(1) if match else ''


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
    parser.add_argument('--with-skill', action='store_true')
    parser.add_argument('--suite', action='store_true')
    parser.add_argument('--skill-dir', default=str(DEFAULT_SKILL))
    args = parser.parse_args()
    if args.suite:
        args.with_full = True
        args.with_previews = True
        args.with_skill = True
    out = PLUGIN / args.out
    out.mkdir(exist_ok=True)

    if not (DIST / 'package.json').is_file():
        raise SystemExit('先跑 node tools/prepare_release.mjs 生成 dist/dsh-ppt-workbench（正式包名 + 脱敏）')
    dist_pkg = json.loads((DIST / 'package.json').read_text(encoding='utf-8'))
    if dist_pkg.get('name') != 'dsh-ppt-workbench':
        raise SystemExit('dist 包名不对：' + str(dist_pkg.get('name')))
    version = args.version or dist_pkg.get('version') or '0.0.0'
    full_zip = None
    previews_zip = None
    skill_zip = None
    skill_version_text = ''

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

    if args.with_skill:
        skill_root = Path(args.skill_dir).expanduser()
        if not (skill_root / 'SKILL.md').is_file():
            raise SystemExit('找不到 ppt-master 技能：' + str(skill_root) + '（可用 --skill-dir 指定）')
        skill_version_text = skill_version(skill_root) or version
        skill_zip = out / ('ppt-master-%s.zip' % skill_version_text)
        with zipfile.ZipFile(skill_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
            count = add_tree(zf, skill_root, 'ppt-master', want_skill)
        print('skill', skill_zip.name, count, 'files', round(skill_zip.stat().st_size / 1e6, 1), 'MB')

    assets = [{'name': plugin_zip.name, 'sha256': sha256(plugin_zip)}]
    if not args.no_core and library_zip.is_file():
        assets.append({'name': library_zip.name, 'sha256': sha256(library_zip)})
    if args.with_full and full_zip.is_file():
        assets.append({'name': full_zip.name, 'sha256': sha256(full_zip)})
    if args.with_previews and previews_zip.is_file():
        assets.append({'name': previews_zip.name, 'sha256': sha256(previews_zip)})
    if args.with_skill and skill_zip and skill_zip.is_file():
        assets.append({'name': skill_zip.name, 'sha256': sha256(skill_zip), 'kind': 'ppt-master-skill'})

    if args.suite:
        if not (full_zip and full_zip.is_file() and previews_zip and previews_zip.is_file()
                and skill_zip and skill_zip.is_file()):
            raise SystemExit('suite 需要 library-full、previews、ppt-master skill 三类资产')
        suite_zip = out / ('dsh-ppt-suite-%s.zip' % version)
        suite_root = 'dsh-ppt-suite-%s' % version
        with zipfile.ZipFile(suite_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
            for asset in (plugin_zip, full_zip, previews_zip, skill_zip):
                zf.write(asset, suite_root + '/' + asset.name, compress_type=zipfile.ZIP_STORED)
            for name in ('安装工作台.cmd', '验收工作台.cmd', 'install.ps1', 'verify.ps1', 'AI_INSTALL.md', 'LICENSE', 'README.md'):
                source = PLUGIN / name
                if source.is_file():
                    zf.write(source, suite_root + '/' + name, compress_type=zipfile.ZIP_DEFLATED)
            skill_license = Path(args.skill_dir).expanduser() / 'LICENSE'
            if skill_license.is_file():
                zf.write(skill_license, suite_root + '/LICENSE-ppt-master', compress_type=zipfile.ZIP_DEFLATED)
            suite_manifest = {
                'suiteVersion': version,
                'platform': 'Windows 10/11 + DSH Desktop + Microsoft PowerPoint',
                'installer': 'install.ps1',
                'components': [
                    {'kind': 'workbench', 'name': plugin_zip.name, 'version': version, 'sha256': sha256(plugin_zip)},
                    {'kind': 'library', 'name': full_zip.name, 'version': version, 'sha256': sha256(full_zip)},
                    {'kind': 'previews', 'name': previews_zip.name, 'version': version, 'sha256': sha256(previews_zip)},
                    {'kind': 'ppt-master-skill', 'name': skill_zip.name, 'version': skill_version_text, 'sha256': sha256(skill_zip)},
                ],
            }
            zf.writestr(suite_root + '/suite.json', json.dumps(suite_manifest, ensure_ascii=False, indent=2))
        assets.append({'name': suite_zip.name, 'sha256': sha256(suite_zip), 'kind': 'suite'})
        print('suite', suite_zip.name, round(suite_zip.stat().st_size / 1e6, 1), 'MB')
    if args.suite:
        # 组件 zip 只作为 suite 内的构建中间产物；公开 Release 只上架总包和独立插件包。
        public_names = {plugin_zip.name, suite_zip.name}
        assets = [asset for asset in assets if asset.get('name') in public_names]
    manifest = {'version': version, 'assets': assets}
    (out / 'release.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print('sha256 写入', out / 'release.json')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
