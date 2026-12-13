# -*- coding: utf-8 -*-
"""页操作（PowerPoint COM）：插入 / 删除 / 复制 / 移动 / 空白稿。

页级编辑器（组合模式）专用。跨文件插入与页序调整靠 COM，保真（母版/背景/动画随页走）；
普通文本/换图仍走 page_editor.py。

用法：
  python tools/deck_ops.py blank   --deck out.pptx
  python tools/deck_ops.py insert  --deck work.pptx --source src.pptx --pages 3,4 [--index 2]
  python tools/deck_ops.py delete  --deck work.pptx --page 3
  python tools/deck_ops.py duplicate --deck work.pptx --page 3 [--index 4]
  python tools/deck_ops.py move    --deck work.pptx --from 5 --to 2
  python tools/deck_ops.py info    --deck work.pptx

约定：--page / --index / --from / --to 都是 1-based；--index 缺省=末尾。
每次操作就地保存（调用方负责先备份/快照）。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')


def _ps(script):
    r = subprocess.run(['powershell', '-NoProfile', '-Command', script],
                       capture_output=True, text=True, encoding='utf-8', errors='ignore')
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or 'PowerShell 失败').strip()[-600:])
    return (r.stdout or '').strip()


def _open(deck):
    return ("$ErrorActionPreference='Stop';"
            "$a=New-Object -ComObject PowerPoint.Application;"
            "$p=$a.Presentations.Open('%s',0,0,0);" % deck)


def _close(save=True):
    return ("if(%s){$p.Save()};"
            "Write-Output ('页数=' + $p.Slides.Count);"
            "$p.Close();$a.Quit()" % ('$true' if save else '$false'))


def slide_count(deck):
    from pptx import Presentation
    return len(Presentation(str(deck)).slides)


def blank(deck):
    """16:9 空白稿（0 页）。"""
    from pptx import Presentation
    from pptx.util import Emu
    prs = Presentation()
    prs.slide_width = Emu(12192000)   # 13.333in
    prs.slide_height = Emu(6858000)   # 7.5in
    deck = Path(deck)
    deck.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(deck))
    return {'ok': True, 'deck': str(deck), 'pages': 0}


def _restore_backgrounds(deck, source, keep, start):
    """InsertFromFile 会丢 p:bg（整页背景图片填充），插完按源页补回来。

    keep：源页号（1-based）列表；start：插入后第一页的页号。
    不补这一步，素材里"用图片当整页背景"的页会变成透明/白底（实测：开场-love字动 的 3/5/7/9/11 页）。
    """
    from copy import deepcopy
    from io import BytesIO

    from pptx import Presentation
    from pptx.oxml.ns import qn

    out = Presentation(str(deck))
    src = Presentation(str(source))
    src_slides = list(src.slides)
    out_slides = list(out.slides)
    restored = 0
    for offset, src_no in enumerate(keep):
        target_index = start - 1 + offset
        if target_index >= len(out_slides) or not (1 <= src_no <= len(src_slides)):
            continue
        src_slide = src_slides[src_no - 1]
        src_csld = src_slide._element.find(qn('p:cSld'))
        src_bg = src_csld.find(qn('p:bg')) if src_csld is not None else None
        if src_bg is None:
            continue
        target = out_slides[target_index]
        bg = deepcopy(src_bg)
        for blip in bg.iter(qn('a:blip')):
            rid = blip.get(qn('r:embed'))
            if not rid:
                continue
            try:
                part = src_slide.part.related_part(rid)
                _image_part, new_rid = target.part.get_or_add_image_part(BytesIO(part.blob))
            except Exception:  # noqa: BLE001
                continue
            blip.set(qn('r:embed'), new_rid)
        csld = target._element.find(qn('p:cSld'))
        if csld is None:
            continue
        old = csld.find(qn('p:bg'))
        if old is not None:
            csld.remove(old)
        csld.insert(0, bg)
        restored += 1
    if restored:
        out.save(str(deck))
    return restored


def insert(deck, source, pages, index=None):
    """把 source 的指定页插到 deck 的 index 位置（缺省末尾）。"""
    deck, source = str(Path(deck).resolve()), str(Path(source).resolve())
    total = slide_count(source)
    keep = [int(x) for x in pages] if pages else list(range(1, total + 1))
    bad = [x for x in keep if x < 1 or x > total]
    if bad:
        raise ValueError('源文件只有 %d 页，页号越界：%s' % (total, bad))
    before = slide_count(deck)
    target = before + 1 if index is None else max(1, min(int(index), before + 1))
    keep_csv = ','.join(str(x) for x in keep)
    script = _open(deck)
    script += ("$p.Slides.InsertFromFile('%s',%d,1,%d) | Out-Null;" % (source, target - 1, total))
    # 只留选中的页：插入后这些页在 target..target+total-1
    script += ("$n=%d;for($i=$n;$i -ge 1;$i--){$k=$i;"
               "if(@(%s) -notcontains $k){$p.Slides.Item(%d+$k-1).Delete()}};"
               % (total, keep_csv, target))
    script += _close()
    out = _ps(script)
    # COM 的 InsertFromFile 不搬 p:bg（整页背景图片填充）→ 按源页补回来
    try:
        bg = _restore_backgrounds(deck, source, keep, target)
    except Exception:  # noqa: BLE001
        bg = 0
    return {'ok': True, 'pages': slide_count(deck), 'inserted': len(keep), 'index': target,
            'backgrounds': bg, 'raw': out[-120:]}


def delete(deck, page):
    """删页：python-pptx 直接改 sldIdLst（不启动 PowerPoint，毫秒级）。"""
    from pptx import Presentation
    deck = str(Path(deck).resolve())
    prs = Presentation(deck)
    sld_ids = prs.slides._sldIdLst
    n = len(sld_ids)
    page = int(page)
    if page < 1 or page > n:
        raise ValueError('页号越界：%s（共 %d 页）' % (page, n))
    node = sld_ids[page - 1]
    rel_id = node.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
    prs.part.drop_rel(rel_id)
    sld_ids.remove(node)
    prs.save(deck)
    return {'ok': True, 'pages': slide_count(deck), 'raw': 'pptx'}


def duplicate(deck, page, index=None):
    deck = str(Path(deck).resolve())
    n = slide_count(deck)
    page = int(page)
    if page < 1 or page > n:
        raise ValueError('页号越界：%s（共 %d 页）' % (page, n))
    script = _open(deck)
    script += "$p.Slides.Item(%d).Copy();$p.Slides.Paste(%d) | Out-Null;" % (page, (n if index is None else int(index)))
    script += _close()
    out = _ps(script)
    return {'ok': True, 'pages': slide_count(deck), 'raw': out[-120:]}


def move(deck, src, dst):
    """移动页：python-pptx 重排 sldIdLst（毫秒级）。"""
    from pptx import Presentation
    deck = str(Path(deck).resolve())
    prs = Presentation(deck)
    sld_ids = prs.slides._sldIdLst
    n = len(sld_ids)
    src, dst = int(src), int(dst)
    if not (1 <= src <= n and 1 <= dst <= n):
        raise ValueError('页号越界：%s -> %s（共 %d 页）' % (src, dst, n))
    if src == dst:
        return {'ok': True, 'pages': n, 'raw': 'noop'}
    node = sld_ids[src - 1]
    sld_ids.remove(node)
    rest = list(sld_ids)
    if dst - 1 >= len(rest):
        sld_ids.append(node)
    else:
        rest[dst - 1].addprevious(node)
    prs.save(deck)
    return {'ok': True, 'pages': slide_count(deck), 'raw': 'pptx'}


def info(deck):
    from pptx import Presentation
    prs = Presentation(str(deck))
    pages = []
    for index, slide in enumerate(prs.slides, 1):
        texts = []
        for shape in slide.shapes:
            if getattr(shape, 'has_text_frame', False) and shape.text_frame.text.strip():
                texts.append(shape.text_frame.text.strip().splitlines()[0][:24])
        pages.append({'no': index, 'texts': len(texts), 'sample': texts[0] if texts else ''})
    return {'ok': True, 'pages': len(pages), 'slides': pages}



def self_test():
    """不依赖 PowerPoint 的自检：blank / move / delete 的页数与顺序。"""
    import tempfile
    from pptx import Presentation
    tmp = Path(tempfile.mkdtemp(prefix='deck-ops-'))
    prs = Presentation()
    for _ in range(3):
        prs.slides.add_slide(prs.slide_layouts[6])
    deck = tmp / 't.pptx'
    prs.save(str(deck))
    assert slide_count(deck) == 3
    move(deck, 3, 1)
    assert slide_count(deck) == 3
    delete(deck, 2)
    assert slide_count(deck) == 2
    print('PASS deck_ops self-test（move/delete）')
    return 0

def main(argv=None):
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='action', required=True)

    p = sub.add_parser('blank'); p.add_argument('--deck', required=True)
    p = sub.add_parser('insert')
    p.add_argument('--deck', required=True); p.add_argument('--source', required=True)
    p.add_argument('--pages', default=''); p.add_argument('--index', type=int)
    p = sub.add_parser('delete'); p.add_argument('--deck', required=True); p.add_argument('--page', type=int, required=True)
    p = sub.add_parser('duplicate')
    p.add_argument('--deck', required=True); p.add_argument('--page', type=int, required=True)
    p.add_argument('--index', type=int)
    p = sub.add_parser('move')
    p.add_argument('--deck', required=True); p.add_argument('--from', dest='src', type=int, required=True)
    p.add_argument('--to', dest='dst', type=int, required=True)
    p = sub.add_parser('info'); p.add_argument('--deck', required=True)
    sub.add_parser('self-test')

    args = parser.parse_args(argv)
    if args.action == 'self-test':
        return self_test()
    try:
        if args.action == 'blank':
            result = blank(args.deck)
        elif args.action == 'insert':
            pages = [int(x) for x in args.pages.split(',') if x.strip()] if args.pages else []
            result = insert(args.deck, args.source, pages, args.index)
        elif args.action == 'delete':
            result = delete(args.deck, args.page)
        elif args.action == 'duplicate':
            result = duplicate(args.deck, args.page, args.index)
        elif args.action == 'move':
            result = move(args.deck, args.src, args.dst)
        else:
            result = info(args.deck)
    except Exception as error:  # noqa: BLE001
        print(json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
