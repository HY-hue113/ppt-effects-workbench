# -*- coding: utf-8 -*-
"""安全导出：防止重新生成覆盖人工改过的成品。

规则：
  - 目标不存在 → 直接写；
  - 目标存在，且与上次回执里的 outputHash 一致（没人手改）→ 允许覆盖；
  - 目标存在但没有回执，或 hash 不一致（被手改）→ 默认另存 <name>-v2.pptx；
  - 显式 overwrite=True 才覆盖，并先备份到 _backups/<日期>/。

用法：
  python safe_export.py --self-test
  from safe_export import save_pptx
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return 'sha256:' + digest.hexdigest()


def receipt_path(output: Path) -> Path:
    return output.with_name(output.name + '.receipt.json')


def read_receipt(output: Path) -> dict:
    path = receipt_path(output)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except Exception:
        return {}
    # 合法 JSON 但不是对象（[] / null / "x"）也要当成"没有回执"，否则 .get 会炸
    return data if isinstance(data, dict) else {}


def next_version(output: Path) -> Path:
    stem, suffix = output.stem, output.suffix
    index = 2
    while True:
        candidate = output.with_name('%s-v%d%s' % (stem, index, suffix))
        if not candidate.exists():
            return candidate
        index += 1


def plan_output(output: Path, overwrite: bool = False) -> Path:
    output = Path(output)
    if not output.exists():
        return output
    if overwrite:
        return output
    receipt = read_receipt(output)
    if receipt.get('outputHash') and receipt['outputHash'] == sha256_file(output):
        return output
    return next_version(output)


def prune_backups(root: Path, days: int = 7) -> None:
    if not root.is_dir():
        return
    cutoff = datetime.now().timestamp() - days * 86400
    for folder in root.iterdir():
        if not folder.is_dir() or not folder.name.isdigit() or len(folder.name) != 8:
            continue
        try:
            if folder.stat().st_mtime < cutoff:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            pass


def backup_file(output: Path) -> str:
    if not output.exists():
        return ''
    day = datetime.now().strftime('%Y%m%d')
    stamp = datetime.now().strftime('%H%M%S')
    folder = output.parent / '_backups' / day
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / ('%s-%s%s' % (output.stem, stamp, output.suffix))
    index = 2
    while target.exists():  # 同一秒内多次覆盖：备份不能互相踩
        target = folder / ('%s-%s-%d%s' % (output.stem, stamp, index, output.suffix))
        index += 1
    shutil.copy2(output, target)
    prune_backups(output.parent / '_backups')
    return str(target)


def write_receipt(output: Path, source: str = '', pages: int = 0,
                  passthrough=None, rebuilt=None, backup: str = '', notes: str = '',
                  verified: bool = False) -> dict:
    output = Path(output).expanduser().absolute()
    source = str(Path(source).expanduser().absolute()) if source else ''
    data = {
        'version': 1,
        'exportedAt': datetime.now().astimezone().isoformat(timespec='seconds'),
        'tool': 'safe_export.py',
        'source': source,
        'sourceHash': sha256_file(Path(source)) if source and Path(source).is_file() else '',
        'output': str(output),
        'outputHash': sha256_file(output),
        'pages': int(pages or 0),
        'passthroughPages': list(passthrough or []),
        'rebuiltPages': list(rebuilt or []),
        'backup': backup,
        'verified': bool(verified),
        'operator': 'ai',
        'notes': notes,
    }
    receipt_path(output).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    return data


def verify_pptx(path: Path) -> tuple:
    """用 PowerPoint COM 静默打开一次；返回 (ok, detail)。需要本机 PowerPoint。"""
    path = Path(path).expanduser().absolute()
    escaped = str(path).replace("'", "''")
    script = (
        "$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';"
        "$app=New-Object -ComObject PowerPoint.Application;"
        "try{$p=$app.Presentations.Open('" + escaped + "',$true,$false,$false);"
        "Write-Output ('OK ' + $p.Slides.Count);$p.Close()}"
        "catch{Write-Output ('ERR ' + $_.Exception.Message)}"
        "finally{$app.Quit()}"
    )
    encoded = subprocess.list2cmdline(['-NoProfile', '-EncodedCommand',
                                       __import__('base64').b64encode(script.encode('utf-16le')).decode('ascii')])
    try:
        result = subprocess.run('powershell.exe ' + encoded, capture_output=True, text=True, timeout=180)
    except Exception as error:
        return False, str(error)
    text = (result.stdout or '') + (result.stderr or '')
    return text.strip().startswith('OK'), text.strip()[-300:]


def slide_count(deck, fallback: int = 0) -> int:
    """尽量从 deck 读出页数，读不到就用调用方给的数。"""
    try:
        return int(len(deck.slides))
    except Exception:
        return int(fallback or 0)


def pages_of(path) -> int:
    """读一个已落盘 pptx 的页数；读不到返回 0（回执用）。"""
    try:
        from pptx import Presentation
        return int(len(Presentation(str(path)).slides))
    except Exception:
        return 0


def save_pptx(deck, output, source='', overwrite=False, verify=False, pages=0,
              passthrough=None, rebuilt=None, notes='') -> Path:
    """deck.save() 的安全版本；返回最终写入路径。"""
    output = Path(output).expanduser().absolute()
    final = plan_output(output, overwrite=overwrite)
    final.parent.mkdir(parents=True, exist_ok=True)
    tmp = final.with_name(final.stem + '.tmp-%d%s' % (os.getpid(), final.suffix))
    backup = ''
    try:
        deck.save(str(tmp))
        if verify:
            ok, detail = verify_pptx(tmp)
            if not ok:
                raise RuntimeError('导出后 PowerPoint 打不开：' + detail)
        backup = backup_file(final)
        os.replace(tmp, final)
    finally:
        # 校验失败 / 保存失败时不把半成品 .tmp-* 留在输出目录
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    write_receipt(final, source=source, pages=pages or slide_count(deck),
                  passthrough=passthrough, rebuilt=rebuilt,
                  backup=backup, notes=notes, verified=verify)
    return final


def save_pptx_inplace(deck, path, notes: str = '') -> Path:
    """原地保存（如 free_kit 自动缩字）：先备份，再 tmp + 原子替换，并写回执。"""
    path = Path(path).expanduser().absolute()
    backup = backup_file(path)
    tmp = path.with_name(path.stem + '.tmp-%d%s' % (os.getpid(), path.suffix))
    try:
        deck.save(str(tmp))
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    write_receipt(path, pages=slide_count(deck), backup=backup, notes=notes)
    return path


def self_test() -> int:
    from pptx import Presentation
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        out = root / 'demo.pptx'
        deck = Presentation()
        deck.slides.add_slide(deck.slide_layouts[6])
        first = save_pptx(deck, out)
        assert first.resolve() == out.resolve() and out.exists(), 'first save'
        assert receipt_path(out).is_file(), 'receipt missing'
        second = save_pptx(deck, out)
        assert second.resolve() == out.resolve(), 'unchanged output should be overwritten'
        # 模拟人工修改输出
        out.write_bytes(out.read_bytes() + b'\0')
        third = save_pptx(deck, out)
        assert third.resolve() != out.resolve() and third.name == 'demo-v2.pptx', 'edited output must version'
        assert out.read_bytes().endswith(b'\0'), 'original must stay untouched'
        forced = save_pptx(deck, out, overwrite=True)
        assert forced.resolve() == out.resolve(), 'overwrite should target original'
        assert list((root / '_backups').rglob('*.pptx')), 'backup missing'
        # 回执：绝对路径、页数、校验标记
        data = read_receipt(out)
        assert Path(data['output']).is_absolute(), 'receipt output must be absolute'
        assert data['pages'] == 1, 'receipt pages must match deck: %r' % data.get('pages')
        assert data['outputHash'] == sha256_file(out), 'receipt outputHash must match file'
        assert data['verified'] is False, 'verified flag should be false without verify'
        save_pptx(deck, out, pages=1, passthrough=[1], rebuilt=[])
        data = read_receipt(out)
        assert data['passthroughPages'] == [1], 'passthrough pages must be recorded'
        assert data['rebuiltPages'] == [], 'rebuilt pages must be recorded'
        # 校验失败：不留 .tmp-*、不动原文件
        original = out.read_bytes()
        real_verify = globals()['verify_pptx']
        globals()['verify_pptx'] = lambda _path: (False, 'mock failure')
        try:
            try:
                save_pptx(deck, out, verify=True)
                raise AssertionError('verify failure must raise')
            except RuntimeError as error:
                assert 'PowerPoint' in str(error), 'error should mention PowerPoint'
        finally:
            globals()['verify_pptx'] = real_verify
        assert out.read_bytes() == original, 'failed verify must not touch original'
        assert not list(root.rglob('*.tmp-*')), 'failed verify must clean tmp files'
    print('safe_export self-test: PASS')
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    parser.print_help()
    return 0


if __name__ == '__main__':
    sys.exit(main())
