# -*- coding: utf-8 -*-
"""导出 PPTX 指定页为 PNG（工作台统一预览入口），带缓存与改前/改后对比。

为什么要这个脚本：
- `powershell -ExecutionPolicy Bypass -File render.ps1` 是安全软件的告警特征
  （绕过执行策略 + 脚本化 Office 自动化），实测同一页 230 秒；内联 `-Command` 只要 4 秒。
- 每次改一个字都整版重渲染是主要等待来源。这里按 (pptx mtime+size, 页, 分辨率) 做缓存，
  命中时完全不启动 PowerPoint。

用法：
  python render_preview.py <pptx> [outDir] [pages] [--w 1280 --h 720] [--timeout 180]
                           [--force] [--no-compare]

  pages 形如 1 / 1,3 / 1-3；缺省只导第 1 页。
  --force        忽略缓存，强制重新渲染（仍会保留上一版做对比）
  --no-compare   不生成改前/改后对比图

输出：
  <outDir>/pNN.png        本次渲染
  <outDir>/pNN.prev.png   上一版（如果存在）
  <outDir>/compare.png    改前/改后并排图
缓存：
  %LOCALAPPDATA%/pm-workbench/render-cache/<hash>.png
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import perf as perfkit  # noqa: E402  PPT_PERF=1 时才写 perf.json


def cache_root():
    base = os.environ.get('LOCALAPPDATA') or tempfile.gettempdir()
    root = Path(base) / 'pm-workbench' / 'render-cache'
    root.mkdir(parents=True, exist_ok=True)
    return root


def file_digest(path):
    """文件内容哈希：只要内容变了，缓存必然失效（原来用 路径+mtime，容易被同名文件骗过）。"""
    digest = hashlib.sha1()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()[:16]


def cache_key(src, digest, page, w, h):
    raw = '%s|%s|%d|%d|%d' % (str(src).lower(), digest, page, w, h)
    return hashlib.sha1(raw.encode('utf-8')).hexdigest()[:20]


def parse_pages(text, total):
    if not text:
        return [1]
    want = []
    for chunk in str(text).replace('，', ',').split(','):
        chunk = chunk.strip()
        if not chunk:
            continue
        if '-' in chunk:
            a, b = chunk.split('-', 1)
            want.extend(range(int(a), int(b) + 1))
        else:
            want.append(int(chunk))
    want = [i for i in want if 1 <= i <= total]
    return want or [1]


def compose_compare(before, after, target):
    """改前 / 改后 并排，带标题条。"""
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None
    try:
        left = Image.open(before).convert('RGB')
        right = Image.open(after).convert('RGB')
    except Exception:
        return None
    gap, bar = 12, 26
    width = left.width + right.width + gap
    height = max(left.height, right.height) + bar
    canvas = Image.new('RGB', (width, height), 'white')
    draw = ImageDraw.Draw(canvas)
    canvas.paste(left, (0, bar))
    canvas.paste(right, (left.width + gap, bar))
    draw.text((8, 6), 'BEFORE', fill=(150, 30, 30))
    draw.text((left.width + gap + 8, 6), 'AFTER', fill=(20, 110, 60))
    draw.line([(left.width + gap // 2, 0), (left.width + gap // 2, height)], fill=(220, 220, 220), width=1)
    canvas.save(target)
    return target


def ps_path(value):
    """PowerPoint 的 Export 只认反斜杠路径；单引号内反斜杠无需转义，只需把 ' 写成 ''。"""
    return str(value).replace("'", "''")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('pptx')
    ap.add_argument('outdir', nargs='?')
    ap.add_argument('pages', nargs='?')
    ap.add_argument('--w', type=int, default=1280)
    ap.add_argument('--h', type=int, default=720)
    ap.add_argument('--timeout', type=int, default=180)
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--no-compare', action='store_true')
    args = ap.parse_args()

    src = Path(args.pptx).resolve()
    if not src.exists():
        print('文件不存在: %s' % src)
        return 2
    stat = src.stat()
    out = Path(args.outdir).resolve() if args.outdir else src.parent / (src.stem + '-preview')
    out.mkdir(parents=True, exist_ok=True)

    try:
        from pptx import Presentation
        total = len(Presentation(str(src)).slides)
    except Exception as exc:  # noqa: BLE001
        print('读取 pptx 失败: %s' % exc)
        return 2
    want = parse_pages(args.pages, total)

    cache = cache_root()
    digest = file_digest(src)
    jobs = []
    for page in want:
        target = out / ('p%02d.png' % page)
        key = cache_key(src, digest, page, args.w, args.h)
        cached = cache / (key + '.png')
        hit = (not args.force) and cached.exists() and cached.stat().st_size > 0
        jobs.append({'page': page, 'target': target, 'cached': cached, 'hit': hit})

    started = time.time()
    miss = [job for job in jobs if not job['hit']]
    perf = perfkit.Perf()

    # 重新渲染前先把旧图留成 .prev.png，供改前/改后对比（覆盖前快照）
    for job in miss:
        if job['target'].exists() and job['target'].stat().st_size > 0:
            try:
                shutil.copyfile(job['target'], out / (job['target'].stem + '.prev.png'))
            except Exception:
                pass

    if miss:
        script = ("$ErrorActionPreference='Stop';"
                  "$a=New-Object -ComObject PowerPoint.Application;"
                  "try{$p=$a.Presentations.Open('%s',-1,0,0);" % ps_path(src)
                  + "Write-Output ('OPENED=' + $p.FullName + '|COUNT=' + $a.Presentations.Count);"
                  + ''.join("$p.Slides.Item(%d).Export('%s','PNG',%d,%d);"
                            % (job['page'], ps_path(job['target']), args.w, args.h) for job in miss)
                  + "$p.Close()}finally{$a.Quit()};Write-Output 'ok'")
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from com_lock import com_lock
            with com_lock(timeout=args.timeout + 60):
                with perf.stage('render'):
                    run = subprocess.run(
                        ['powershell', '-NoProfile', '-NonInteractive', '-Command', script],
                        capture_output=True, timeout=args.timeout,
                    )
        except subprocess.TimeoutExpired:
            print('渲染超时（%ds）：PowerPoint COM 没在时限内完成。' % args.timeout)
            print('处理：1) 关掉残留的 POWERPNT 进程后重试；2) 或先只看形状表自检，别再重复渲染。')
            return 3
        err = (run.stderr or b'').decode('utf-8', 'replace').strip()
        if run.returncode != 0:
            out_text = (run.stdout or b'').decode('utf-8', 'replace').strip()
            print('渲染失败（exit %d）：%s' % (run.returncode, err[:600] or out_text[-600:]))
            return 1
        for job in miss:
            if job['target'].exists() and job['target'].stat().st_size > 0:
                try:
                    shutil.copyfile(job['target'], job['cached'])
                except Exception:
                    pass

    # 命中缓存：直接把缓存拷到输出目录，不启动 PowerPoint
    for job in jobs:
        if job['hit']:
            try:
                shutil.copyfile(job['cached'], job['target'])
            except Exception as exc:  # noqa: BLE001
                print('缓存复制失败（%s）：%s' % (job['target'].name, exc))
                job['hit'] = False

    elapsed = time.time() - started
    made = [job for job in jobs if job['target'].exists()]

    # 改前/改后：重新渲染时用刚才的快照拼一张对比图（单页才拼，多页各自看）
    compare = None
    if not args.no_compare and miss and len(made) == 1:
        target = made[0]['target']
        prev = out / (target.stem + '.prev.png')
        if prev.exists():
            compare = compose_compare(prev, target, out / 'compare.png')

    hit_n = len([job for job in jobs if job['hit']])
    print('导出 %d 页（命中缓存 %d / 实际渲染 %d），用时 %.1fs'
          % (len(made), hit_n, len(miss), elapsed))
    for job in made:
        print(job['target'])
    perf.count('pages', len(made))
    perf.count('cacheHits', hit_n)
    perf.count('rendered', len(miss))
    perf.peak('page.max_ms', elapsed * 1000 / max(len(miss), 1))
    perf.save(out / 'render')
    if compare:
        print('对比图: %s' % compare)
    if not made:
        print('没有生成 PNG；PowerPoint 可能弹了对话框。')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
