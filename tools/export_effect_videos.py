# -*- coding: utf-8 -*-
"""批量导出动效预览视频（windows 内联 COM，与 render_preview.py 同一做法）。

不写 .ps1、不用 -ExecutionPolicy Bypass；只调 powershell -NoProfile -Command "<内联>"。
输出：<workspace>/free/previews/effect-videos/<效果目录>.mp4（480p / 24fps，前 N 页，每页 1.5s）

用法：
  python tools/export_effect_videos.py [--only 022] [--pages 6] [--force]
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from pptx import Presentation

LIB = Path(os.environ.get('PPT_EFFECTS_LIB') or r'D:/DSH效果库/ppt-effects') / 'effects'
WS = Path(os.environ.get('DSH_WORKSPACE') or str(Path(__file__).resolve().parent.parent.parent))
OUT = WS / 'free' / 'previews' / 'effect-videos'
TMP = WS / 'tmp' / 'effect-video-src'

PS = r'''
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject PowerPoint.Application
$pres = $app.Presentations.Open('{src}', 0, 0, -1)
$count = $pres.Slides.Count
for ($i = 1; $i -le $count; $i++) {{
  $t = $pres.Slides.Item($i).SlideShowTransition
  $t.AdvanceOnTime = $true
  $t.AdvanceTime = 1.5
}}
$started = $pres.CreateVideo('{out}', $false, 1.5, 480, 24, 70)
$deadline = (Get-Date).AddSeconds(240)
while ($true) {{
  $status = $pres.CreateVideoStatus
  if ($status -eq 2 -or $status -eq 3 -or $status -eq 4 -or (Get-Date) -gt $deadline) {{ break }}
  Start-Sleep -Milliseconds 400
}}
$final = $pres.CreateVideoStatus
$pres.Close()
$app.Quit()
Write-Output ('STATUS=' + $final)
'''


def slice_pages(src: Path, target: Path, keep: int) -> int:
    deck = Presentation(str(src))
    xml = deck.slides._sldIdLst
    ids = list(xml)
    for element in ids[keep:]:
        rid = element.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        deck.part.drop_rel(rid)
        xml.remove(element)
    deck.save(str(target))
    return min(len(ids), keep)


def export(src: Path, out: Path) -> bool:
    script = PS.format(src=str(src.resolve()).replace("'", "''"), out=str(out.resolve()).replace("'", "''"))
    result = subprocess.run(['powershell', '-NoProfile', '-Command', script],
                            capture_output=True, text=True, encoding='utf-8', timeout=300)
    if result.returncode != 0:
        print('   stderr:', (result.stderr or '')[-300:], flush=True)
    return out.exists() and out.stat().st_size > 20000


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--only', default='')
    parser.add_argument('--pages', type=int, default=6)
    parser.add_argument('--force', action='store_true')
    args = parser.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    started = time.time()
    done = 0
    for folder in sorted(LIB.iterdir()):
        if not folder.is_dir() or folder.name in ('_materials', 'academic'):
            continue
        if args.only and args.only not in folder.name:
            continue
        refs = sorted((folder / 'reference').glob('*.pptx'))
        if not refs:
            continue
        target = OUT / (folder.name + '.mp4')
        if target.exists() and not args.force:
            print('OK 已有:', folder.name, flush=True)
            continue
        temp = TMP / (folder.name + '.pptx')
        try:
            kept = slice_pages(refs[0], temp, args.pages)
            ok = export(temp, target)
        finally:
            if temp.exists():
                temp.unlink()
        if ok:
            done += 1
            print('DONE %s (%d 页, %.1f MB)' % (folder.name, kept, target.stat().st_size / 1048576), flush=True)
        else:
            print('FAIL', folder.name, flush=True)
    print('完成 %d 个，用时 %.0f 秒；记得跑 tools/register_effect_videos.py 更新索引' % (done, time.time() - started), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
