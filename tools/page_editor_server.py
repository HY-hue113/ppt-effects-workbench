# -*- coding: utf-8 -*-
"""页级编辑台（MVP）：本机网页里按页改文字/换图，另存为新 PPTX；可调 PowerPoint 放映看真实动效。

用法：
  python tools/page_editor_server.py --pptx <成品.pptx> [--port 8765]

只绑 127.0.0.1；不改原稿，保存走 safe_export（回执 + 备份）。
"""
from __future__ import annotations

import argparse
import atexit
import io
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from page_editor import apply, scan, set_text_keep_format, shape_font_pt

try:  # 组合模式用到的页操作（PowerPoint COM）
    from deck_ops import blank as deck_blank, delete as deck_delete, duplicate as deck_duplicate
    from deck_ops import info as deck_info, insert as deck_insert, move as deck_move
except Exception:  # noqa: BLE001
    deck_blank = deck_delete = deck_duplicate = deck_info = deck_insert = deck_move = None

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

HERE = Path(__file__).resolve().parent
EMU_PER_PT = 12700  # 1pt = 12700 EMU
HTML = (HERE / 'page_editor.html').read_text(encoding='utf-8')
_PLACEHOLDER = None


def write_atomic(path, data):
    """先写 .tmp 再 os.replace：别让 /api/preview 读到写了一半的 png。"""
    target = Path(path)
    tmp = target.with_name(target.name + '.tmp')
    tmp.write_bytes(data)
    os.replace(tmp, target)
    return target


def placeholder_png():
    """缩略图渲染中的占位图（320x180 浅灰），避免浏览器连接被长时间占住。"""
    global _PLACEHOLDER
    if _PLACEHOLDER is None:
        try:
            from PIL import Image
            buffer = io.BytesIO()
            Image.new('RGB', (320, 180), (238, 242, 247)).save(buffer, format='PNG')
            _PLACEHOLDER = buffer.getvalue()
        except Exception:  # noqa: BLE001
            _PLACEHOLDER = bytes.fromhex('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000a49444154789c6360000002000154a24fbf0000000049454e44ae426082')
    return _PLACEHOLDER


class ComRender:
    """常驻 PowerShell + 一个 PowerPoint 实例，专门重渲单页（改字/换图后只重渲脏页）。

    为什么要常驻：`New-Object -ComObject PowerPoint.Application` 每次要 2.5 秒（拉 POWERPNT.EXE），
    实例建好之后 `Presentations.Open` 只要 0.2 秒、`Slides.Item(n).Export` 0.2 秒，
    单页重渲从 ~4 秒降到 ~0.5 秒，改一个字不用等整册 PDF。

    通信：一行一条命令 `EXPORT|pptx|page|out|w|h`（单页 PNG）或 `PDF|pptx|out`（整册 PDF），
    回 `OK|...` / `ERR|...`。父进程退出 → stdin 关闭 → 子进程自己 Quit，不留后台 PowerPoint。
    """

    def __init__(self):
        self.proc = None
        self.lock = threading.Lock()
        self.boot = threading.Lock()      # 启动/停止只做一次（预热线程和首个请求可能同时到）
        self.lines = queue.Queue()
        self.broken = False

    @staticmethod
    def script():
        return (
            "$ErrorActionPreference='Stop';"
            "try{[Console]::InputEncoding=New-Object System.Text.UTF8Encoding($false)}catch{};"
            "$a=New-Object -ComObject PowerPoint.Application;"
            "Write-Output 'READY';[Console]::Out.Flush();"
            "while($true){"
            "  $line=[Console]::In.ReadLine();"
            "  if($null -eq $line -or $line -eq 'QUIT'){break};"
            "  $f=$line.Split('|');$p=$null;"
            "  try{"
            "    if($f[0] -eq 'PDF'){"
            "      $p=$a.Presentations.Open($f[1],-1,0,0);"
            "      $p.SaveAs($f[2],32);"
            "      $p.Close();$p=$null;"
            "      Write-Output 'OK|pdf';"
            "    } else {"
            "      $p=$a.Presentations.Open($f[1],-1,0,0);"
            "      $p.Slides.Item([int]$f[2]).Export($f[3],'PNG',[int]$f[4],[int]$f[5]);"
            "      $p.Close();$p=$null;"
            "      Write-Output ('OK|' + $f[2]);"
            "    }"
            "  }catch{"
            "    try{if($p){$p.Close()}}catch{};"
            "    Write-Output ('ERR|' + $_.Exception.Message);"
            "  };"
            "  [Console]::Out.Flush()"
            "};"
            "try{$a.Quit()}catch{}"
        )

    def _pump(self):
        try:
            for line in self.proc.stdout:
                self.lines.put(line.strip())
        except Exception:  # noqa: BLE001
            pass
        self.lines.put(None)

    def _read(self, timeout):
        try:
            return self.lines.get(timeout=timeout)
        except queue.Empty:
            return None

    def start(self):
        with self.boot:                 # 预热线程 + 第一个请求同时到也只起一份
            if self.proc is not None:
                return True
            if self.broken:
                return False
            try:
                self.proc = subprocess.Popen(
                    ['powershell', '-NoProfile', '-NonInteractive', '-Command', self.script()],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    text=True, encoding='utf-8', errors='replace', bufsize=1,
                )
            except Exception:  # noqa: BLE001
                self.broken = True
                self.proc = None
                return False
            threading.Thread(target=self._pump, daemon=True).start()
            if self._read(timeout=60) != 'READY':
                self.stop()
                self.broken = True
                return False
            return True

    def stop(self):
        proc, self.proc = self.proc, None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.stdin.write('QUIT\n')
                proc.stdin.flush()
                proc.wait(timeout=8)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass

    def export(self, deck, page, out, width=1280, height=720, timeout=45):
        """把 deck 的第 page 页导成 <out>；实例坏了就返回 False（调用方回退一次性渲染）。"""
        with self.lock:
            if not self.start():
                return False
            line = 'EXPORT|%s|%d|%s|%d|%d' % (str(deck).replace('\n', ' '), int(page),
                                               str(out), int(width), int(height))
            try:
                self.proc.stdin.write(line + '\n')
                self.proc.stdin.flush()
            except Exception:  # noqa: BLE001
                self.stop()
                self.broken = True
                return False
            answer = self._read(timeout)
            if answer is None or not answer.startswith('OK'):
                if answer is None:          # 卡死：这个实例不能再用
                    self.stop()
                    self.broken = True
                return False
            target = Path(out)
            return target.exists() and target.stat().st_size > 0

    def export_pdf(self, deck, out, timeout=300):
        """整册导 PDF（还走同一个常驻实例，省掉再起一个 PowerPoint 的 2.5 秒）。"""
        with self.lock:
            if not self.start():
                return False
            line = 'PDF|%s|%s' % (str(deck).replace('\n', ' '), str(out))
            try:
                self.proc.stdin.write(line + '\n')
                self.proc.stdin.flush()
            except Exception:  # noqa: BLE001
                self.stop()
                self.broken = True
                return False
            answer = self._read(timeout)
            if answer is None:
                self.stop()
                self.broken = True
                return False
            if not answer.startswith('OK'):
                return False
            target = Path(out)
            return target.exists() and target.stat().st_size > 0

    def warm(self):
        """后台预热：先把 PowerPoint 拉起来，第一次改字就不用等这 2.5 秒。"""
        try:
            self.start()
        except Exception:  # noqa: BLE001
            pass


RENDER = ComRender()
atexit.register(RENDER.stop)


class Handler(BaseHTTPRequestHandler):
    deck = None
    tmp = None
    lock = threading.Lock()
    render_lock = threading.Lock()   # PowerPoint COM 不能并发：预览渲染串行
    rendering = set()                # 正在后台渲染的页（'p03' 这种 key）
    busy = threading.Event()         # 有页操作在跑：后台预渲染暂停
    prefetch_active = False          # 是否已有一轮后台预渲染在跑
    prefetch_again = False           # 跑的过程中又被 invalidate 了：这一轮结束再补一轮
    force_full = False               # 下一轮预渲染必须全删重渲（换色这类整册变化）
    rendered_stamp = ''              # 上一次整册出图时对应的 deck 戳（mtime+size）
    stale_pages = set()              # 这些页的 PDF 已过期，必须单页重渲
    refresh_active = 0               # 正在后台重渲的脏页批次数（>0 表示还没干净）
    compose = None       # 组合模式状态（dict）或 None
    materials = None     # 素材索引（list）或 None
    workspace = None     # 工作区根（组合模式用）
    # 操作 → 中文标签：快照和「撤销」按钮都显示它
    OP_LABELS = {
        '/api/page/insert': '插入素材页',
        '/api/page/delete': '删除页',
        '/api/page/delete-many': '批量删页',
        '/api/page/move': '移动页',
        '/api/page/duplicate': '复制页',
        '/api/fill': '自动填文本',
        '/api/images': '换图',
        '/api/box': '拖框',
        '/api/palette': '整册换色',
        '/api/apply': '改字 / 换图',
    }

    # ---------- 组合模式小工具 ----------
    def compose_dir(self):
        return Path(self.compose['deck']).parent if self.compose else None

    @staticmethod
    def _text_hash(text):
        """规范化后取短哈希：忽略空白/换行，用来比对「手改内容」与「上传文档」是否同一段。"""
        import hashlib
        flat = re.sub(r'[\s\u3000]+', '', str(text or ''))
        return hashlib.sha1(flat.encode('utf-8')).hexdigest()[:12]

    def mark_manual(self, pages, field, texts=None):
        """记一笔「这几页被手改过」。用于重跑自动功能时保护用户的手工微调。

        texts: {页号: {框名: 文本}} —— 框级记录（hash + 内容摘要 + 时间），
        给会话填充时判断「这段用户手改过」以及「文档里同一段要视为已填」。
        """
        if not self.compose:
            return
        manual = self.compose.setdefault('manual', {})
        texts = texts or {}
        for page in pages or []:
            try:
                page = int(page)
            except Exception:  # noqa: BLE001
                continue
            if page < 1:
                continue
            row = manual.get(str(page)) or {'fields': [], 'at': ''}
            fields = list(row.get('fields') or [])
            if field not in fields:
                fields.append(field)
            box_texts = dict(row.get('texts') or {})
            for shape, text in (texts.get(page) or texts.get(str(page)) or {}).items():
                box_texts[str(shape)] = {
                    'hash': self._text_hash(text),
                    'text': str(text or '')[:120],
                    'at': time.strftime('%Y-%m-%dT%H:%M:%S'),
                }
            manual[str(page)] = {'fields': fields, 'texts': box_texts,
                                 'at': time.strftime('%Y-%m-%dT%H:%M:%S')}

    def work_deck(self):
        """写入目标：组合模式就是组合稿本身；单文件模式第一次写之前先复制出 <原件>.edited.pptx。

        单文件模式绝不能改用户原件（那是最近成品），所以所有写操作都落到编辑副本上。
        """
        if self.compose:
            return str(self.deck)
        origin = Path(getattr(Handler, 'deck_origin', '') or self.deck)
        edited = origin.with_name(origin.stem + '.edited.pptx')
        current = Path(self.deck)
        try:
            same = current.resolve() == edited.resolve()
        except Exception:  # noqa: BLE001
            same = False
        if not same:
            if not edited.exists():
                shutil.copy2(origin, edited)
            Handler.deck = str(edited)
            return str(edited)
        return str(current)

    def save_compose(self):
        if not self.compose:
            return
        info = deck_info(self.deck) if deck_info else {'pages': 0, 'slides': []}
        self.compose['pages'] = info.get('slides', [])
        self.compose['pageCount'] = info.get('pages', 0)
        self.compose['updatedAt'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
        target = self.compose_dir() / 'compose.json'
        target.write_text(json.dumps(self.compose, ensure_ascii=False, indent=2), encoding='utf-8')

    def invalidate_previews(self):
        """页内容/页序变了：已渲染的预览全部作废，但**不自动渲染** —— 等用户点「渲染」统一出图。

        旧版这里会起一整轮整册预渲染（改一下页就整册重画），现在只标脏。
        """
        self.mark_all_dirty()

    def refresh_pages(self, pages, reason=''):
        """只重渲脏页：删掉这几页的图，后台单页重渲（常驻 PowerPoint，约 0.5 秒/页）。

        改字 / 换图 / 自动填文本都走这里 —— 别页的 png 保持不动，所以只等自己这一页；
        整册 PDF 的戳同步作废（下次预渲染会重导），但**不再删所有页**。
        """
        wanted = sorted({int(page) for page in (pages or []) if int(page) > 0})
        if not wanted:
            return []
        tmp = Path(self.tmp)
        for page in wanted:
            for name in ('p%02d.png' % page, 't%02d.png' % page):
                try:
                    (tmp / name).unlink()
                except Exception:  # noqa: BLE001
                    pass
            self.stale_pages.add(page)
        try:
            (tmp / 'deck.pdf.stamp').unlink()
        except Exception:  # noqa: BLE001
            pass
        Handler.refresh_active = int(Handler.refresh_active or 0) + 1
        started = time.time()

        def work():
            try:
                # 渲染用副本：不卡住工作稿，也不怕路径里有中文（PowerPoint 只认 ANSI 那条老路）
                src = tmp / 'deck-render.pptx'
                try:
                    shutil.copy2(self.deck, src)
                except Exception:  # noqa: BLE001
                    src = Path(self.deck)
                with self.render_lock:
                    for page in wanted:
                        target = tmp / ('p%02d.png' % page)
                        scratch = target.with_name(target.name + '.render')
                        ok = RENDER.export(src, page, scratch)
                        if ok:
                            try:                    # 原子替换：读端永远看到完整文件
                                os.replace(scratch, target)
                                ok = True
                            except Exception:       # noqa: BLE001
                                ok = target.exists()
                        if not ok:      # 常驻实例不可用：回退一次性 PowerShell（约 4 秒）
                            try:
                                subprocess.run([sys.executable, str(HERE / 'render_preview.py'), str(src),
                                                str(tmp), str(page), '--force', '--no-compare'],
                                               capture_output=True, timeout=300)
                            except Exception:  # noqa: BLE001
                                pass
                        self.stale_pages.discard(page)
            finally:
                Handler.refresh_active = max(0, int(Handler.refresh_active or 1) - 1)
                # 脏页已按当前 deck 重画：记下戳，免得 /api/preview 的自愈兜底又判成"整册过期"
                try:
                    Handler.rendered_stamp = _pdf_stamp(self.deck)
                except Exception:  # noqa: BLE001
                    pass
                print('[refresh] %s %s %.2fs' % (reason or 'dirty', wanted,
                                                 time.time() - started), flush=True)

        threading.Thread(target=work, daemon=True).start()
        return wanted

    def mark_dirty_pages(self, pages, reason=''):
        """只标脏、不渲染：等用户点「渲染」统一出图（以前每个操作都自动重渲）。"""
        wanted = sorted({int(page) for page in (pages or []) if int(page) > 0})
        if not wanted:
            return []
        tmp = Path(self.tmp)
        for page in wanted:
            for name in ('p%02d.png' % page, 't%02d.png' % page):
                try:
                    (tmp / name).unlink()
                except Exception:  # noqa: BLE001
                    pass
            self.stale_pages.add(page)
        try:
            (tmp / 'deck.pdf.stamp').unlink()
        except Exception:  # noqa: BLE001
            pass
        return wanted

    def mark_all_dirty(self):
        total = int(getattr(self, 'total_pages', 0) or 0)
        return self.mark_dirty_pages(list(range(1, total + 1))) if total else []

    def permute_previews(self, src, dst):
        """页序只是换了位置：把已渲染的 pNN / tNN 按新顺序搬家，一页都不用重渲。

        只有落在 [min(src,dst), max(src,dst)] 这个窗口里的页号会变；窗口外的图原地不动。
        先搬到临时名再落地，避免 a→b、b→a 互相覆盖。
        """
        src, dst = int(src), int(dst)
        if src == dst:
            return 0
        tmp = Path(self.tmp)
        mapping = {}
        if src < dst:
            for page in range(src, dst + 1):
                mapping[page] = dst if page == src else page - 1
        else:
            for page in range(dst, src + 1):
                mapping[page] = dst if page == src else page + 1
        staged = []
        for old, new in mapping.items():
            for prefix in ('p', 't'):
                origin = tmp / ('%s%02d.png' % (prefix, old))
                if not origin.exists():
                    continue
                temp = tmp / ('%s%02d.moving' % (prefix, old))
                try:
                    os.replace(origin, temp)
                    staged.append((temp, tmp / ('%s%02d.png' % (prefix, new))))
                except Exception:  # noqa: BLE001
                    pass
        for temp, target in staged:
            try:
                os.replace(temp, target)
            except Exception:  # noqa: BLE001
                pass
        try:      # 整册 PDF 的页序已经不对了：作废，下次预渲染重导
            (tmp / 'deck.pdf.stamp').unlink()
        except Exception:  # noqa: BLE001
            pass
        return len(staged)

    def kick_render(self, page):
        """缩略图缺失时排一次后台单页渲染；同一页不重复排。

        已经有一轮整册预渲染在跑时直接跳过：那些页马上就出来，再各开一次 PowerPoint
        只会跟预渲染抢实例（实测 19 页稿会白花 30 多秒）。
        """
        page = int(page)
        if self.prefetch_active:
            return False
        if page in self.rendering or page in self.stale_pages:
            return False
        self.rendering.add(page)

        def work():
            try:
                self.refresh_pages([page], reason='thumb')
            finally:
                self.rendering.discard(page)

        threading.Thread(target=work, daemon=True).start()
        return True

    def ensure_render(self, page, width=1280, height=720):
        """同步渲染一页（看点开的大图时用）；失败返回 False。"""
        page = int(page)
        tmp = Path(self.tmp)
        target = tmp / ('p%02d.png' % page)
        if target.exists():
            return True
        src = tmp / 'deck-render.pptx'
        try:
            shutil.copy2(self.deck, src)
        except Exception:  # noqa: BLE001
            src = Path(self.deck)
        ok = False
        with self.render_lock:
            if target.exists():
                return True
            scratch = target.with_name(target.name + '.render')
            ok = RENDER.export(src, page, scratch, width, height)
            if ok:
                try:
                    os.replace(scratch, target)
                except Exception:  # noqa: BLE001
                    ok = target.exists()
            if not ok:
                try:
                    proc = subprocess.run([sys.executable, str(HERE / 'render_preview.py'), str(src),
                                           str(tmp), str(page), '--force', '--no-compare'],
                                          capture_output=True, timeout=300)
                    ok = proc.returncode == 0
                except Exception:  # noqa: BLE001
                    ok = False
        if ok:
            self.stale_pages.discard(page)
        return bool(ok and target.exists())

    def snapshot(self, label=''):
        """快照：内容没变就跳；复制丢后台，绝不让请求等 30MB 的拷贝。

        - 文件名带微秒：同一秒连做两次操作不会互相覆盖（撤销才能一步一退）
        - 先写 .tmp 再 os.replace：文件存在 = 内容完整，撤销可以放心拿
        - 旁边放一份 .json 记「哪一步操作 / 几点」，撤销按钮上要显示
        """
        if not self.compose:
            return None
        snaps = self.compose_dir() / 'snapshots'
        snaps.mkdir(parents=True, exist_ok=True)
        keep = sorted([path for path in snaps.glob('*.pptx') if not path.name.startswith('redo-')])
        while len(keep) >= 20:            # 先删最旧的（快），再考虑复制
            old = keep.pop(0)
            try:
                old.unlink()
                old.with_suffix('.json').unlink()
            except Exception:  # noqa: BLE001
                pass
        deck = Path(self.compose['deck'])
        try:
            st = deck.stat()
        except Exception:  # noqa: BLE001
            return None
        token = '%d-%d' % (int(st.st_mtime), st.st_size)
        stamp_file = snaps / 'last-token.txt'
        try:
            if stamp_file.exists() and stamp_file.read_text(encoding='ascii').strip() == token:
                return None                    # 这份内容已经存过，别重复拷
        except Exception:  # noqa: BLE001
            pass
        try:
            stamp_file.write_text(token, encoding='ascii')
        except Exception:  # noqa: BLE001
            pass
        name = time.strftime('%H%M%S') + '-%06d' % (int(time.time() * 1000000) % 1000000)
        target = snaps / (name + '.pptx')
        sidecar = snaps / (name + '.json')

        def work():
            try:
                temp = target.with_suffix('.tmp')
                shutil.copy2(deck, temp)
                os.replace(temp, target)
                sidecar.write_text(json.dumps({'label': label or '操作', 'at': time.strftime('%H:%M:%S'),
                                                'palette': (self.compose or {}).get('palette') or ''},
                                              ensure_ascii=False), encoding='utf-8')
            except Exception:  # noqa: BLE001
                pass

        threading.Thread(target=work, daemon=True).start()
        return target

    def snapshot_files(self):
        """可撤销的快照，新的在前。

        只认「自动快照」：文件名是一个时间戳，且**有同名 .json 旁注**。
        used/ 里的是已经撤过的；redo-* 是撤销前留的备份。
        （踩过两次：① 用 *.pptx 通配把 redo-* 也算进来 → 撤销原地打转；
         ② 把手工备份 `restart-before-p5-112521.pptx` 当成上一步 → 撤销把整册退回旧状态。）
        """
        if not self.compose:
            return []
        snaps = self.compose_dir() / 'snapshots'
        if not snaps.exists():
            return []
        usable = []
        for path in snaps.glob('*.pptx'):
            name = path.name
            if name.startswith('redo-') or name.startswith('accident-') or name.startswith('restart-'):
                continue
            if not path.with_suffix('.json').exists():     # 没有旁注的不是我们记的快照
                continue
            usable.append(path)
        return sorted(usable, key=lambda path: path.name, reverse=True)

    def undo_once(self):
        """恢复到最近一次操作之前；用掉的快照挪进 used/，再点一次继续往前退。"""
        files = self.snapshot_files()
        # 快照是后台拷的：刚做完操作就点撤销，给它最多 2 秒把文件+旁注写完
        deadline = time.time() + 2.0
        while not files and time.time() < deadline:
            time.sleep(0.2)
            files = self.snapshot_files()
        if not files:
            return None
        newest = files[0]
        meta = {}
        sidecar = newest.with_suffix('.json')
        try:
            if sidecar.exists():
                meta = json.loads(sidecar.read_text(encoding='utf-8'))
        except Exception:  # noqa: BLE001
            meta = {}
        deck = Path(self.compose['deck'])
        snaps = newest.parent
        used = snaps / 'used'
        used.mkdir(exist_ok=True)
        try:                      # 撤销前留一份当前状态（手工回退用，不进可撤销列表）
            keep = snaps / ('redo-' + time.strftime('%H%M%S') + '-%06d.pptx'
                            % (int(time.time() * 1000000) % 1000000))
            temp = keep.with_suffix('.tmp')
            shutil.copy2(deck, temp)
            os.replace(temp, keep)
        except Exception:  # noqa: BLE001
            pass
        temp = deck.with_name(deck.name + '.restoring')
        shutil.copy2(newest, temp)      # 先拷到旁边再替换：渲染线程读不到半个文件
        os.replace(temp, deck)
        try:
            os.replace(newest, used / newest.name)
            if sidecar.exists():
                os.replace(sidecar, used / sidecar.name)
        except Exception:  # noqa: BLE001
            pass
        try:
            # 撤销会把文件 mtime 一起还原成快照那一刻 → 「内容没变就跳过」的 token 会撞上，
            # 导致下一次操作不留快照（撤销第二次就提示"没有可撤销的操作"）。清掉它。
            (snaps / 'last-token.txt').unlink()
        except Exception:  # noqa: BLE001
            pass
        return {'label': meta.get('label') or '上一次操作',
                'palette': meta.get('palette') or '',
                'remaining': max(0, len(files) - 1),
                'file': newest.name}

    def material_item(self, name):
        for item in self.materials or []:
            if item.get('name') == name:
                return item
        return None

    def material_dir(self, name):
        item = self.material_item(name)
        return Path(item['dir']) if item else None

    def log_message(self, *args):  # 静音
        pass

    # ---------- 跨源（工作台第 3 步直接调 /api/fill） ----------
    # 只放行本机来源：工作台跑在 http://127.0.0.1:<端口>，编辑器在另一个端口。
    @staticmethod
    def local_origin(origin):
        try:
            return (urlparse(origin).hostname or '') in ('127.0.0.1', 'localhost')
        except Exception:  # noqa: BLE001
            return False

    def end_headers(self):
        origin = (self.headers.get('origin') if self.headers else '') or ''
        if origin and self.local_origin(origin):
            self.send_header('access-control-allow-origin', origin)
            self.send_header('access-control-allow-methods', 'GET, POST, OPTIONS')
            self.send_header('access-control-allow-headers', 'content-type')
            self.send_header('access-control-allow-private-network', 'true')
            self.send_header('vary', 'origin')
        BaseHTTPRequestHandler.end_headers(self)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header('content-length', '0')
        self.end_headers()

    def send_json(self, payload, code=200):
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('content-type', 'application/json; charset=utf-8')
        self.send_header('content-length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _write(self, body):
        try:
            self.wfile.write(body)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == '/':
            try:      # 每次现读：改了 page_editor.html 刷新浏览器就能看到，不用重启服务
                body = (HERE / 'page_editor.html').read_text(encoding='utf-8').encode('utf-8')
            except Exception:  # noqa: BLE001
                body = HTML.encode('utf-8')
            self.send_response(200)
            self.send_header('content-type', 'text/html; charset=utf-8')
            self.send_header('cache-control', 'no-store, must-revalidate')
            self.send_header('content-length', str(len(body)))
            self.end_headers()
            self._write(body)
            return
        if url.path == '/api/data':
            data = scan(self.deck)
            try:
                sources = bg_sources(self.deck)
                for row in data.get('pages') or []:
                    row['bgSource'] = sources.get(row.get('page'))
                inherited_pages = sorted(page_no for page_no, where in sources.items()
                                         if where in ('layout', 'master'))
            except Exception:  # noqa: BLE001
                inherited_pages = []
            try:
                flags = page_flags(self.deck)
                if flags:
                    data['flags'] = {
                        'morph': sum(1 for f in flags.values() if f['morph']),
                        'nav': sum(1 for f in flags.values() if f['nav']),
                        'anim': sum(1 for f in flags.values() if f.get('anim')),
                        'bgInherited': len(inherited_pages),
                        'bgInheritedPages': inherited_pages,
                        'pages': flags,
                    }
            except Exception:  # noqa: BLE001
                pass
            if self.compose is not None:
                data['compose'] = {
                    'runId': self.compose.get('runId'),
                    'mode': self.compose.get('mode'),
                    'pageCount': self.compose.get('pageCount', len(data.get('pages', []))),
                    'submitted': bool(self.compose.get('submittedAt')),
                    'palette': self.compose.get('palette') or '',
                    'effect': self.compose.get('effect') or '',
                    'parts': self.compose.get('parts') or [],
                    'manual': self.compose.get('manual') or {},
                    'imageFill': self.compose.get('imageFill') or {},
                }
            data['autoRender'] = False
            data['pendingRender'] = sorted(self.stale_pages)
            self.send_json(data)
            return
        if url.path == '/api/compose':
            self.send_json({'ok': True, 'compose': self.compose})
            return
        if url.path == '/api/render-status':
            total = int(getattr(self, 'total_pages', 0) or 0)
            done = sum(1 for page_no in range(1, total + 1)
                       if (Path(self.tmp) / ('p%02d.png' % page_no)).exists())
            self.send_json({'ok': True, 'done': done, 'total': total, 'busy': self.busy.is_set(),
                            'dirty': sorted(self.stale_pages),
                            'refreshing': int(self.refresh_active or 0),
                            'prefetch': bool(self.prefetch_active)})
            return
        if url.path == '/api/palettes':
            self.send_json({'ok': True, 'palettes': palettes_of(self.workspace)})
            return
        if url.path == '/api/page-images':
            query = parse_qs(url.query)
            page = int(query.get('page', ['1'])[0])
            items = []
            try:
                from io import BytesIO
                from PIL import Image
                import base64
                from pptx import Presentation
                prs = Presentation(str(self.deck))
                row = next((item for item in image_refs(self.deck) if item['page'] == page), None)
                slide = prs.slides[page - 1]
                for ref in (row or {}).get('refs', []):
                    raw = slide.part.rels[ref['rid']].target_part.blob
                    image = Image.open(BytesIO(raw))
                    image.thumbnail((160, 160))
                    if image.mode not in ('RGB', 'RGBA'):
                        image = image.convert('RGB')
                    buffer = BytesIO()
                    image.save(buffer, format='PNG')
                    items.append({'label': ref['label'], 'offscreen': ref.get('offscreen', False),
                                  'data': 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode()})
            except Exception as error:  # noqa: BLE001
                self.send_json({'ok': False, 'error': str(error)}, 500)
                return
            self.send_json({'ok': True, 'page': page, 'items': items})
            return
        if url.path == '/api/images':
            pages = image_refs(self.deck)
            parts = (self.compose or {}).get('parts') or []
            declared = material_pages(self.workspace)
            for part in parts:
                want = declared.get(part.get('name'))
                if want:
                    part['declaredPages'] = want
                    part['actualPages'] = (part.get('to') or 0) - (part.get('from') or 0) + 1
            total = sum(len(item['slots']) for item in pages)
            try:
                inherited = sorted(k for k, v in bg_sources(self.deck).items() if v in ('layout', 'master'))
            except Exception:  # noqa: BLE001
                inherited = []
            self.send_json({'ok': True, 'pages': pages, 'parts': parts, 'total': total,
                            'inheritedBgPages': inherited})
            return
        if url.path == '/api/materials':
            # 每个素材带上「声明需要几张图」（image-groups.json）——旧版按素材需要整体算张数就是照这个
            rows = []
            for item in (self.materials or []):
                row = dict(item)
                groups = []
                path = Path(item.get('dir') or '') / 'image-groups.json'
                try:
                    if path.exists():
                        groups = json.loads(path.read_text(encoding='utf-8')).get('groups') or []
                except Exception:  # noqa: BLE001
                    groups = []
                row['imageCount'] = len(groups)
                # 动态素材：页数由图数决定（规则和旧版工作台一致：n+1 / 2n+2 / fixed）
                row['dyn'] = item.get('dynamic') or item.get('dyn') or None
                row['pageRule'] = item.get('pageRule') or None
                units = []
                mp = Path(item.get('dir') or '') / 'materials.json'
                try:
                    if mp.exists():
                        units = json.loads(mp.read_text(encoding='utf-8')).get('units') or []
                except Exception:  # noqa: BLE001
                    units = []
                seq = next((u for u in units if str(u.get('type')) == 'sequence'), None)
                body = []
                rule = item.get('pageRule') or {}
                if rule.get('repeatable') and rule.get('pages'):
                    span = rule.get('pages') or []
                    if isinstance(span, list) and len(span) >= 2:
                        body = list(range(int(span[0]), int(span[1]) + 1))
                elif seq:
                    raw = seq.get('pages')
                    try:
                        if isinstance(raw, list):
                            nums = [int(x) for x in raw if str(x).strip().isdigit()]
                            if len(nums) >= 2:
                                body = list(range(min(nums), max(nums) + 1))
                            elif nums:
                                body = nums
                        elif raw is not None:
                            text = str(raw)
                            if '-' in text:
                                a, b = text.split('-', 1)
                                body = list(range(int(a), int(b) + 1))
                            elif text.strip().isdigit():
                                body = [int(text)]
                    except Exception:  # noqa: BLE001
                        body = []
                row['body'] = body
                row['imageSlots'] = [{'page': slot.get('page'), 'carrier': slot.get('carrier'),
                                      'shape': slot.get('shape')}
                                     for group in groups for slot in (group.get('slots') or [])]
                rows.append(row)
            self.send_json({'ok': True, 'materials': rows})
            return
        if url.path == '/api/material-shot':
            query = parse_qs(url.query)
            name = query.get('name', [''])[0]
            shot = query.get('file', [''])[0]
            item = self.material_item(name)
            if not item or not shot:
                self.send_json({'ok': False, 'error': 'bad material'}, 404)
                return
            shot_root = Path(item.get('shotDir') or '')
            if not str(shot_root) or not shot_root.exists():
                shot_root = Path(item['dir']) / 'preview'
            target = (shot_root / shot).resolve()
            if not str(target).startswith(str(shot_root.resolve())) or not target.exists():
                self.send_json({'ok': False, 'error': 'shot not found'}, 404)
                return
            body = target.read_bytes()
            self.send_response(200)
            self.send_header('content-type', 'image/jpeg' if target.suffix.lower() in ('.jpg', '.jpeg') else 'image/png')
            self.send_header('content-length', str(len(body)))
            self.end_headers()
            self._write(body)
            return
        if url.path == '/api/preview':
            query = parse_qs(url.query)
            page = int(query.get('page', ['1'])[0])
            thumb = query.get('thumb', ['0'])[0] == '1'
            # 手动渲染模式：不再因为"图没有/过期"就自动重渲（改一下整册重画的那个问题）。
            # 只有用户点「渲染」（/api/render）才会出图；正在渲染（手动点的那一轮）时稍微等一下。
            out = Path(self.tmp) / ('p%02d.png' % page)
            if not out.exists():
                got = self.render_lock.acquire(timeout=2.0 if thumb else 20.0)
                if got:
                    self.render_lock.release()
                if not out.exists():
                    body = placeholder_png()
                    self.send_response(200)
                    self.send_header('content-type', 'image/png')
                    self.send_header('x-pending', '1')
                    self.send_header('content-length', str(len(body)))
                    self.end_headers()
                    self._write(body)
                    return
            if thumb:
                small = Path(self.tmp) / ('t%02d.png' % page)
                if not small.exists():
                    try:
                        from PIL import Image
                        image = Image.open(out)
                        ratio = 480 / image.width
                        image = image.resize((480, max(1, int(image.height * ratio))), Image.LANCZOS)
                        scratch = small.with_name(small.name + '.tmp')
                        image.save(scratch, format='PNG', optimize=True)
                        os.replace(scratch, small)
                    except Exception:  # noqa: BLE001
                        small = out
                out = small
            try:
                body = out.read_bytes()
            except OSError:      # 正被别的进程写（重渲中）：先给占位图，别把请求打崩
                body = placeholder_png()
            self.send_response(200)
            self.send_header('content-type', 'image/png')
            self.send_header('content-length', str(len(body)))
            self.end_headers()
            self._write(body)
            return
        if url.path == '/api/show':
            page = int(parse_qs(url.query).get('page', ['1'])[0])
            self.send_json(show_slideshow(self.deck, page))
            return
        self.send_json({'ok': False, 'error': 'not found'}, 404)

    def do_POST(self):
        path = urlparse(self.path).path
        if path not in ('/api/apply', '/api/page/insert', '/api/page/delete', '/api/page/delete-many',
                        '/api/page/move', '/api/page/duplicate', '/api/submit', '/api/palette',
                        '/api/fill-document',
                        '/api/images', '/api/box', '/api/fill', '/api/undo',
                        '/api/page/background-detach', '/api/page/background-master', '/api/render'):
            self.send_json({'ok': False, 'error': 'not found'}, 404)
            return
        length = int(self.headers.get('content-length', '0'))
        payload = json.loads(self.rfile.read(length).decode('utf-8') or '{}')
        if path == '/api/undo':
            # 撤销：恢复到最近一次操作之前（撤销自己不进快照列表，否则会来回跳）
            if self.compose is None:
                self.send_json({'ok': False, 'error': '单文件模式没有撤销'}, 400)
                return
            try:
                with self.lock:
                    result = self.undo_once()
                if not result:
                    self.send_json({'ok': False, 'error': '没有可撤销的操作（快照用完了）'}, 400)
                    return
                # 配色字段也要跟着退回（否则撤销了换色，下拉还显示换后的颜色）
                self.compose['palette'] = result.get('palette') or ''
                self.save_compose()                     # 按 deck_info 重算页数/页表
                Handler.total_pages = int(self.compose.get('pageCount') or Handler.total_pages or 0)
                self.stale_pages.clear()
                self.invalidate_previews()
                print('[undo]', result.get('label'), '剩', result.get('remaining'), flush=True)
                self.send_json({'ok': True, **result, 'pages': Handler.total_pages})
            except Exception as error:  # noqa: BLE001
                self.send_json({'ok': False, 'error': str(error)}, 500)
            return
        if path == '/api/apply':
            # 单文件模式：写到编辑副本上（第一次写之前由 work_deck() 复制出来）
            target = self.work_deck()
            out = Path(target)
            dirty = sorted({int(op.get('page') or 0) for group in ('text', 'images')
                            for op in (payload.get(group) or [])})
            marks = []
            started = time.time()

            def mark(name):
                marks.append('%s=%.0fms' % (name, (time.time() - started) * 1000))

            try:
                with self.lock:
                    if self.compose:
                        self.snapshot('改字 / 换图')
                    mark('snapshot')
                    result = apply(str(self.deck), payload, str(out), in_place=True)
                    if not self.compose:
                        # 单文件模式：改动落在 <原件>.edited.pptx，deck 已由 work_deck() 指过去，
                        # 预览/后续操作都以它为基准（以前没指过去 → 预览永远渲原稿、改动被下一次覆盖）
                        result['deck'] = str(out)
                mark('apply')
                if dirty:
                    # 只重渲动过的页（19 页稿原来要等整册 19 秒，现在一页 ~0.5 秒）
                    result['rendered'] = []
                    result['pendingRender'] = self.mark_dirty_pages(dirty, reason='apply')
                    changed_texts = {}
                    for op in (payload.get('text') or []):
                        try:
                            page_no = int(op.get('page') or 0)
                        except Exception:  # noqa: BLE001
                            continue
                        shape_name = str(op.get('shape') or '')
                        if page_no and shape_name:
                            changed_texts.setdefault(page_no, {})[shape_name] = str(op.get('text') or '')
                    self.mark_manual(dirty, 'text', changed_texts)
                    if self.compose:
                        self.save_compose()      # 手改记录落盘：重启/提交后还在
                else:
                    self.invalidate_previews()
                mark('refresh-kick')
                result['checks'] = self.run_checks(str(out))
                mark('checks')
                print('[apply]', ' '.join(marks), flush=True)
                self.send_json({'ok': True, **result})
            except SystemExit as error:
                self.send_json({'ok': False, 'error': str(error)}, 400)
            except Exception as error:  # noqa: BLE001
                self.send_json({'ok': False, 'error': str(error)}, 500)
            return
        if path == '/api/fill-document':
            try:
                target, safe = save_fill_document(self.tmp, payload.get('name'), payload.get('data'))
                self.send_json({'ok': True, 'path': str(target), 'name': safe})
            except Exception as error:  # noqa: BLE001
                self.send_json({'ok': False, 'error': '文档读取失败：' + str(error)}, 400)
            return
        WRITE_SINGLE = ('/api/fill', '/api/box', '/api/images', '/api/page/move',
                        '/api/page/delete', '/api/page/delete-many', '/api/page/duplicate',
                        '/api/page/background-detach', '/api/page/background-master', '/api/render')
        if self.compose is None and path not in WRITE_SINGLE:
            self.send_json({'ok': False, 'error': '当前是单文件编辑模式，没有组合状态'}, 400)
            return
        if self.compose is None:
            # 单文件模式的写操作一律落到编辑副本，绝不改用户原件
            self.deck = self.work_deck()
        try:
            # 不再设置 busy：页操作和后台渲染互不等待（之前 busy 与渲染线程互等，/api/box 会挂死）
            # 只拿状态锁：COM/渲染锁交给后台，页操作拿不到锁会挂死（实测 /api/box 300s 超时）
            with self.lock:
                self.snapshot(Handler.OP_LABELS.get(path, ''))
                if path == '/api/page/insert':
                    material = str(payload.get('material') or '')
                    folder = self.material_dir(material)
                    if not folder:
                        raise ValueError('找不到素材：%s' % material)
                    source = folder / 'source.pptx'
                    if not source.exists():
                        raise ValueError('素材没有 source.pptx：%s' % material)
                    pages = [int(x) for x in (payload.get('pages') or [])]
                    index = payload.get('index')
                    # 动态素材：前端按「图数→页数」给出目标页数(target)，用主体块循环补足。
                    # 注意 InsertFromFile 每次只搬一份源页，要加长只能"再插一次主体块"，不能靠重复页码
                    target = int(payload.get('repeat') or 0)
                    body = [int(x) for x in (payload.get('body') or [])]
                    repeat_used = 0
                    # 要的页数比素材原件**少**：只插一部分主体块（否则一插就是整个素材的页数）
                    if target > 0 and body and not pages:
                        from pptx import Presentation as _Prs2
                        total_src = len(_Prs2(str(source)).slides)
                        all_src = list(range(1, total_src + 1))
                        lo, hi = min(body), max(body)
                        block = [p for p in all_src if lo <= p <= hi]
                        head = [p for p in all_src if p < lo]
                        tail = [p for p in all_src if p > hi]
                        if block and target < len(all_src):
                            need = max(0, target - len(head) - len(tail))
                            pages = head + block[:need] + tail
                            repeat_used = len(pages)
                    result = deck_insert(self.deck, source, pages,
                                         int(index) if index not in (None, '') else None)
                    inserted = int(result.get('inserted') or 0)
                    first = int(result.get('index') or (int(index or 0) + 1) or 1)
                    backgrounds = int(result.get('backgrounds') or 0)
                    if target > 0 and body and inserted:
                        from pptx import Presentation as _Prs
                        total_src = len(_Prs(str(source)).slides)
                        all_pages = pages or list(range(1, total_src + 1))
                        lo, hi = min(body), max(body)
                        block = [p for p in all_pages if lo <= p <= hi]
                        suffix_len = len([p for p in all_pages if p > hi])
                        extra = max(0, target - len(all_pages))
                        at = first + len(all_pages) - suffix_len      # 补块插在 suffix 之前
                        extra_done = 0
                        while extra > 0 and block:
                            take = block[:extra]
                            more = deck_insert(self.deck, source, take, at)
                            got = int(more.get('inserted') or 0)
                            if not got:
                                break
                            backgrounds += int(more.get('backgrounds') or 0)
                            inserted += got
                            extra -= got
                            extra_done += got
                            at += got
                        repeat_used = len(all_pages) + extra_done
                    if inserted:
                        parts = self.compose.setdefault('parts', [])
                        parts.append({'name': material, 'from': first, 'to': first + inserted - 1,
                                      'repeat': repeat_used or None})
                        self.compose['parts'] = parts
                    result['inserted'] = inserted
                    result['backgrounds'] = backgrounds
                    if inserted:
                        # 插入体检：声明图位还在不在 / 底图是否被全幅块挡住 / 帧是否被拍平
                        check = material_health(self.deck, material, first, pages or [], folder)
                        result['health'] = check
                        if check['missing'] or check['covered'] or check['flattened']:
                            print('[insert-check]', material,
                                  '缺 %d / 被挡 %d / 拍平 %s' % (len(check['missing']),
                                                                 len(check['covered']),
                                                                 check['flattened']), flush=True)
                elif path == '/api/page/delete-many':
                    # 批量删页：从大到小删，避免删完前面的页号全变
                    picked = sorted({int(x) for x in (payload.get('pages') or [])
                                     if str(x).strip().isdigit() and int(x) > 0}, reverse=True)
                    if not picked:
                        raise ValueError('先选要删的页')
                    total_now = int(Handler.total_pages or 0)
                    if total_now and len(picked) >= total_now:
                        raise ValueError('至少留一页（现在共 %d 页，选了 %d 页）' % (total_now, len(picked)))
                    done = []
                    for page in picked:
                        try:
                            deck_delete(self.deck, page)
                            done.append(page)
                        except Exception:  # noqa: BLE001
                            continue
                    Handler.total_pages = max(0, total_now - len(done))
                    self.compose['manual'] = {}          # 页结构变了，手改页不再对应
                    result = {'ok': True, 'deleted': sorted(done), 'count': len(done),
                              'pages': Handler.total_pages}
                elif path == '/api/page/delete':
                    result = deck_delete(self.deck, int(payload.get('page')))
                elif path == '/api/page/move':
                    # 页序换位置：图跟着搬家就行，不重渲、不整册重出
                    src = int(payload.get('from'))
                    dst = int(payload.get('to'))
                    result = deck_move(self.deck, src, dst)
                    permuted = self.permute_previews(src, dst)
                    Handler.total_pages = int(result.get('pages') or Handler.total_pages or 0)
                    try:      # 图是本册搬过来的，戳要跟上，别让自愈兜底误判成"整册过期"
                        Handler.rendered_stamp = _pdf_stamp(self.deck)
                    except Exception:  # noqa: BLE001
                        pass
                    self.save_compose()
                    print('[move] %d->%d 搬了 %d 张图（0 次重渲）' % (src, dst, permuted), flush=True)
                    self.send_json({'ok': True, **result, 'permuted': permuted,
                                    'compose': ({'pageCount': self.compose.get('pageCount'),
                                                 'pages': self.compose.get('pages')}
                                                if self.compose else None)})
                    return
                elif path == '/api/page/duplicate':
                    result = deck_duplicate(self.deck, int(payload.get('page')),
                                            payload.get('index'))
                elif path == '/api/fill':
                    # 自动填文本：三种入参 —— 单页 / 批量 items / 拆文档 split
                    from pptx import Presentation
                    from safe_export import save_pptx_inplace
                    dry = bool(payload.get('dry'))
                    prs = Presentation(str(self.deck))
                    total = len(prs.slides)
                    requests = []
                    split_info = None
                    if payload.get('split'):
                        split = payload.get('split') or {}
                        file = str(split.get('file') or '').strip()
                        start = int(split.get('start') or payload.get('start') or 1)
                        count = payload.get('count') or split.get('count')
                        if not count:
                            count = max(1, total - start + 1)
                        count = max(1, min(int(count), 80))
                        split_info = {'file': file, 'start': start, 'count': int(count)}
                        requests = split_for_pages(file, start, int(count))
                    elif payload.get('items'):
                        for item in payload.get('items') or []:
                            requests.append({
                                'page': int(item.get('page') or 1),
                                'title': str(item.get('title') or '').strip(),
                                'texts': [str(t).strip() for t in (item.get('texts') or []) if str(t).strip()],
                            })
                    else:
                        requests = [{
                            'page': int(payload.get('page') or 1),
                            'title': str(payload.get('title') or '').strip(),
                            'texts': [str(line).strip() for line in (payload.get('texts') or []) if str(line).strip()],
                        }]
                    if not requests:
                        raise ValueError('没有要写的内容')

                    rows = []
                    planned = []
                    for item in requests:
                        page = item['page']
                        if not 1 <= page <= total:
                            raise ValueError('页号越界：%s（共 %d 页）' % (page, total))
                        if not item['title'] and not item['texts']:
                            rows.append({'page': page, 'title': '', 'boxes': 0, 'existing': 0,
                                         'empty': True, 'items': []})
                            continue
                        slide = prs.slides[page - 1]
                        plan, ops = fill_ops(slide, item['title'], item['texts'])
                        # 手改过的框默认不动：用户敲进去的字比自动分配优先
                        manual_texts = ((self.compose or {}).get('manual') or {}).get(str(page), {}).get('texts') or {}
                        overwrite_manual = bool(payload.get('overwriteManual'))
                        kept_ops = []
                        skipped = []
                        for shape, text, kind in ops:
                            if not overwrite_manual and shape.name in manual_texts:
                                skipped.append({'shape': shape.name, 'text': str(shape.text_frame.text).strip()[:60]})
                                continue
                            kept_ops.append((shape, text, kind))
                        ops = kept_ops
                        existing = sum(1 for shape, _t, _k in ops if str(shape.text_frame.text).strip())
                        rows.append({
                            'page': page,
                            'title': item['title'],
                            'boxes': len(plan['rows']),
                            'existing': existing,
                            'empty': False,
                            'skippedManual': skipped,
                            'items': [{'shape': shape.name, 'kind': kind, 'text': text,
                                       'before': str(shape.text_frame.text).strip()[:60]}
                                      for shape, text, kind in ops],
                        })
                        if ops:
                            planned.append((page, ops))

                    pages_used = [page for page, _ops in planned]
                    summary = {
                        'ok': True, 'dry': dry,
                        'rows': rows, 'pages': pages_used,
                        'hasText': any(row['existing'] for row in rows),
                        'boxes': sum(len(row['items']) for row in rows),
                        'split': split_info,
                        'filled': [], 'written': 0, 'rendered': [],
                        'skippedManual': sum(len(row.get('skippedManual') or []) for row in rows),
                    }
                    # 兼容老调用方（工作台第 3 步那块）：单页时仍给 titleShape / bodies / page
                    if len(rows) == 1:
                        row = rows[0]
                        title_row = next((item for item in row['items'] if item['kind'] == 'title'), None)
                        summary['page'] = row['page']
                        summary['titleShape'] = title_row['shape'] if title_row else ''
                        summary['bodies'] = [item['shape'] for item in row['items'] if item['kind'] == 'body']
                        summary['before'] = [item['before'] for item in row['items'] if item['kind'] == 'body'][:4]
                    if dry:
                        self.send_json(summary)
                        return
                    if not planned:
                        raise ValueError('这些页没有能写进去的文本框')
                    written = 0
                    names = []
                    filled_texts = {}
                    for page, ops in planned:
                        for shape, text, _kind in ops:
                            set_text_keep_format(shape, text)
                            written += 1
                            if shape.name not in names:
                                names.append(shape.name)
                            filled_texts.setdefault(int(page), {})[shape.name] = str(text)
                    # 单文件模式写 .edited.pptx（不动用户原件），并把 deck 指过去，后续按它继续
                    base = Path(getattr(Handler, 'deck_origin', '') or self.deck)
                    target = (str(self.deck) if self.compose
                              else str(base.with_name(base.stem + '.edited.pptx')))
                    save_pptx_inplace(prs, target, notes='page_editor.fill')
                    if not self.compose:
                        Handler.deck = target
                        summary['deck'] = target
                    summary['written'] = written
                    summary['filled'] = names
                    summary['rendered'] = []
                    summary['pendingRender'] = self.mark_dirty_pages(pages_used, reason='fill')
                    self.mark_manual(pages_used, 'text', filled_texts)
                    note = ('第 %s 页自动填文本' % '、'.join(str(n) for n in pages_used)
                            if len(pages_used) <= 3 else '第 %d 页自动填文本（%d 页）' % (pages_used[0], len(pages_used)))
                    if self.compose:
                        self.compose['notes'] = ('%s；%s' % (self.compose.get('notes') or '', note)).strip('；')
                        self.save_compose()
                    self.send_json(summary)
                    return
                elif path == '/api/box':
                    # 分段计时：卡在哪一步一眼能看出来（之前的 300s 超时定位不到行）
                    marks = []
                    started = time.time()

                    def mark(name):
                        marks.append('%s=%.0fms' % (name, (time.time() - started) * 1000))

                    page = int(payload.get('page'))
                    shape_name = str(payload.get('shape') or '')
                    try:
                        x = float(payload.get('x')); y = float(payload.get('y'))
                        w = float(payload.get('w')); h = float(payload.get('h'))
                    except (TypeError, ValueError):
                        raise ValueError('box 参数不全')
                    from pptx import Presentation
                    from pptx.util import Emu
                    from safe_export import save_pptx_inplace
                    prs = Presentation(str(self.deck))
                    mark('open')
                    if not 1 <= page <= len(prs.slides):
                        raise ValueError('页号越界')
                    slide = prs.slides[page - 1]
                    target = next((shape for shape in slide.shapes if shape.name == shape_name), None)
                    if target is None:
                        raise ValueError('这一页没有「%s」：组合里的对象暂不支持拖拽' % shape_name)
                    pw = prs.slide_width / EMU_PER_PT
                    ph = prs.slide_height / EMU_PER_PT
                    w = min(max(6.0, w), pw)
                    h = min(max(6.0, h), ph)
                    x = min(max(0.0, x), max(0.0, pw - w))
                    y = min(max(0.0, y), max(0.0, ph - h))
                    target.left = Emu(int(round(x * EMU_PER_PT)))
                    target.top = Emu(int(round(y * EMU_PER_PT)))
                    target.width = Emu(int(round(w * EMU_PER_PT)))
                    target.height = Emu(int(round(h * EMU_PER_PT)))
                    mark('setbox')
                    save_pptx_inplace(prs, str(self.deck), notes='page_editor.box')
                    mark('save')
                    self.mark_dirty_pages([page], reason='box')
                    self.mark_manual([page], 'box')
                    mark('kick')
                    self.save_compose()
                    mark('json')
                    print('[box]', ' '.join(marks), flush=True)
                    self.send_json({'ok': True, 'page': page, 'shape': shape_name,
                                    'x': x, 'y': y, 'w': w, 'h': h})
                    return
                elif path == '/api/images':
                    files = payload.get('files') or []
                    if not files:
                        raise ValueError('先选图片（可以多选）')
                    only = payload.get('pages') or None
                    only = [int(x) for x in only] if only else None
                    assign = payload.get('assign') or {}
                    if assign and not only:
                        only = [int(key) for key in assign.keys()]
                    result = apply_images(self.deck, files, only, assign)
                    self.mark_dirty_pages(result['pages'], reason='images')
                    self.mark_manual(result['pages'], 'image')
                    if self.compose:      # 单文件模式没有组合状态，别往 None 上写
                        self.compose['imageFill'] = {'count': len(files), 'pages': result['pages'],
                                                     'at': time.strftime('%Y-%m-%dT%H:%M:%S')}
                    self.save_compose()
                    try:
                        inherited = sorted(k for k, v in bg_sources(self.deck).items()
                                           if v in ('layout', 'master'))
                    except Exception:  # noqa: BLE001
                        inherited = []
                    self.send_json({'ok': True, 'replaced': result['replaced'],
                                    'slots': result['slots'], 'images': len(files),
                                    'pages': result['pages'],
                                    'inheritedBgPages': inherited})
                    return
                elif path == '/api/palette':
                    name = str(payload.get('name') or '')
                    if not name:
                        raise ValueError('缺少配色名')
                    # pages=[] 或整册 → 整册换色（连主题一起改）；只给部分页 → 只改这些页（主题是全局的，不动）
                    total_pages = int(Handler.total_pages or 0)
                    picked = sorted({int(p) for p in (payload.get('pages') or [])
                                     if str(p).strip().isdigit() and int(p) > 0})
                    picked = [p for p in picked if not total_pages or p <= total_pages]
                    partial = bool(picked) and (not total_pages or len(picked) < total_pages)
                    args = [sys.executable, str(HERE / 'free_kit.py'), 'recolor',
                            str(self.workspace), self.deck, name, '--in-place']
                    before_xml = slide_part_bytes(self.deck, picked) if partial else {}
                    if partial:
                        args += ['--pages', ','.join(str(p) for p in picked)]
                    # 不要把"先清图"放在改色前：那会启动后台重渲，正好和改色的写文件撞车（实测偶发 zip 写入失败）
                    for attempt in (1, 2):
                        proc = subprocess.run(args, capture_output=True, timeout=300)
                        if proc.returncode == 0:
                            break
                        if attempt == 1:
                            time.sleep(0.6)
                    if proc.returncode != 0:
                        raise RuntimeError((proc.stderr or proc.stdout).decode('utf-8', 'replace')[-400:])
                    self.compose['palette'] = name
                    self.compose['palettePages'] = picked if partial else []
                    waited = 0.0
                    changed = []
                    unchanged = []
                    if partial:
                        self.mark_dirty_pages(picked, reason='palette')
                        self.mark_manual(picked, 'palette')
                        # 用 slideN.xml 的字节比对判断"真的改了没有"（重渲是异步的，靠 png 会算不准）
                        after_xml = slide_part_bytes(self.deck, picked)
                        for page in picked:
                            if before_xml.get(page) and after_xml.get(page) and after_xml[page] != before_xml[page]:
                                changed.append(page)
                            else:
                                unchanged.append(page)
                    else:
                        self.invalidate_previews()
                        # 等这轮重渲染真的出完再回：不然前端立刻取图会拿到换色前的旧图
                        deadline = time.time() + 90
                        while time.time() < deadline and (Handler.prefetch_active or Handler.prefetch_again):
                            time.sleep(0.3)
                        waited = round(90 - max(0.0, deadline - time.time()), 1)
                    self.save_compose()
                    print('[palette]', name, ('页 ' + ','.join(str(p) for p in picked)) if partial else '整册',
                          '改动 %d 页 / 未变 %d 页' % (len(changed), len(unchanged)) if partial else '',
                          '重渲等 %.1fs' % waited, flush=True)
                    self.send_json({'ok': True, 'palette': name, 'pages': picked if partial else [],
                                    'scope': 'partial' if partial else 'all', 'waited': waited,
                                    'changed': changed, 'unchanged': unchanged,
                                    'raw': proc.stdout.decode('utf-8', 'replace')[-160:]})
                    return
                elif path == '/api/render':
                    # 手动渲染：把待渲染的页（或指定页 / 整册）统一出图
                    wanted = payload.get('pages')
                    if payload.get('all'):
                        total = int(getattr(self, 'total_pages', 0) or 0)
                        pages = list(range(1, total + 1))
                    elif wanted:
                        pages = sorted({int(x) for x in wanted if int(x) > 0})
                    else:
                        pages = sorted(self.stale_pages)
                    if not pages:
                        self.send_json({'ok': True, 'pages': [], 'pendingRender': 0})
                        return
                    rendered = self.refresh_pages(pages, reason='manual')
                    self.send_json({'ok': True, 'pages': rendered,
                                    'pendingRender': len(self.stale_pages)})
                    return
                elif path == '/api/page/background-detach':
                    if payload.get('all') or payload.get('pages'):
                        wanted = None if payload.get('all') else [int(x) for x in payload.get('pages')]
                        self.snapshot('批量把背景转成本页自己的')
                        result = detach_backgrounds(self.deck, wanted)
                        done = result.get('pages') or []
                        if done:
                            self.mark_dirty_pages(done, reason='bg-detach')
                            self.mark_manual(done, 'palette')
                            if self.compose:
                                self.save_compose()
                        self.send_json({'ok': True, **result})
                        return
                    page_no = int(payload.get('page') or 0)
                    self.snapshot('把背景转成本页自己的')
                    result = detach_page_background(self.deck, page_no)
                    if result.get('ok'):
                        self.mark_dirty_pages([page_no], reason='bg-detach')
                        self.mark_manual([page_no], 'palette')
                        if self.compose:
                            self.save_compose()
                    self.send_json({'ok': True, **result})
                    return
                elif path == '/api/page/background-master':
                    files = payload.get('files') or ([payload.get('data')] if payload.get('data') else [])
                    if not files:
                        raise ValueError('先选一张图片')
                    self.snapshot('替换母版背景（全册）')
                    result = replace_master_backgrounds(self.deck, files)
                    if result.get('ok'):
                        self.mark_dirty_pages(result['pages'], reason='bg-master')
                        self.mark_manual(result['pages'], 'palette')
                        if self.compose:
                            self.save_compose()
                    self.send_json({'ok': True, **result})
                    return
                else:  # submit
                    # 只覆盖前端明确传来的字段：以前提交会把 palette 清成空
                    if 'palette' in payload:
                        self.compose['palette'] = str(payload.get('palette') or '')
                    if 'effect' in payload:
                        self.compose['effect'] = str(payload.get('effect') or '')
                    if 'notes' in payload:
                        self.compose['notes'] = str(payload.get('notes') or '')
                    self.compose['submittedAt'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
                    # 提交时自动跑清点识别器（只读、约 1 秒）：把清单随组合稿一起交给会话
                    try:
                        inventory = deck_inventory(self.deck, self.compose.get('manual'))
                        if inventory.get('ok'):
                            inv_path = Path(self.deck).parent / 'inventory.json'
                            inv_path.write_text(json.dumps(inventory, ensure_ascii=False, indent=1),
                                                encoding='utf-8')
                            self.compose['inventory'] = {
                                'at': inventory['at'], 'summary': inventory['summary'],
                                'totals': inventory['totals'], 'issues': inventory['issues'],
                                'tables': inventory['tables'], 'charts': inventory['charts'],
                                'smartart': inventory['smartart'],
                                'inheritedBgPages': inventory['inheritedBgPages'],
                            }
                            self.compose['inventoryPath'] = str(inv_path)
                        else:
                            self.compose['inventoryError'] = str(inventory.get('error') or '清点失败')
                    except Exception as error:  # noqa: BLE001
                        self.compose['inventoryError'] = str(error)
                    self.save_compose()
                    self.send_json({'ok': True, 'compose': self.compose,
                                    'inventory': self.compose.get('inventory')})
                    return
                # 插 / 删 / 复制会改页数：总页数和脏页表跟着对账，否则进度条和预览会错位
                # 注意 Handler 是每请求新建实例的：这里必须写类属性，写 self 只落在当前实例上
                try:
                    Handler.total_pages = int(result.get('pages') or Handler.total_pages or 0)
                except Exception:  # noqa: BLE001
                    pass
                self.stale_pages.intersection_update(range(1, (Handler.total_pages or 0) + 1))
                self.invalidate_previews()
                self.save_compose()
                self.send_json({'ok': True, **result, 'compose': ({
                    'pageCount': self.compose.get('pageCount'),
                    'pages': self.compose.get('pages'),
                } if self.compose else None)})
        except ValueError as error:
            self.send_json({'ok': False, 'error': str(error)}, 400)
        except Exception as error:  # noqa: BLE001
            self.send_json({'ok': False, 'error': str(error)}, 500)
        finally:
            self.busy.clear()

    @staticmethod
    def run_checks(pptx):
        checks = {}
        for name, script in (('residue', 'check_copy_residue.py'), ('fit', 'check_text_fit.py')):
            try:
                proc = subprocess.run([sys.executable, str(HERE / script), pptx, '--json'],
                                      capture_output=True, timeout=120)
                payload = json.loads(proc.stdout.decode('utf-8', 'replace') or '{}')
            except Exception as error:  # noqa: BLE001
                checks[name] = {'error': str(error)}
                continue
            if name == 'residue':
                checks[name] = {'high': len(payload.get('high', [])), 'medium': len(payload.get('medium', []))}
            else:
                checks[name] = {'fail': len(payload.get('fail', [])), 'warn': len(payload.get('warn', []))}
        return checks


def show_slideshow(path, page):
    try:
        import win32com.client  # type: ignore
    except Exception:  # noqa: BLE001
        # 没有 pywin32：用系统默认程序打开，用户按 Shift+F5 从当前页放映
        try:
            import os
            os.startfile(str(Path(path).resolve()))  # noqa: S606
            return {'ok': True, 'message': '已用 PowerPoint 打开；按 Shift+F5 从当前页放映'}
        except Exception as error:  # noqa: BLE001
            return {'ok': False, 'error': '打不开 PowerPoint：%s' % error}
    try:
        app = win32com.client.Dispatch('PowerPoint.Application')
        presentation = app.Presentations.Open(str(Path(path).resolve()), WithWindow=True)
        settings = presentation.SlideShowSettings
        settings.StartingSlide = int(page)
        settings.Run()
        return {'ok': True, 'message': '已从第 %d 页开始放映' % page}
    except Exception as error:  # noqa: BLE001
        return {'ok': False, 'error': '放映失败：%s' % error}


def palettes_of(workspace):
    """配色列表（来自 free/assets.json）。"""
    index = Path(workspace) / 'free' / 'assets.json' if workspace else None
    if not index or not index.exists():
        return []
    try:
        data = json.loads(index.read_text(encoding='utf-8'))
    except Exception:  # noqa: BLE001
        return []
    return data.get('palettes') or []


def material_pages(workspace):
    """素材名 → 声明页数（free/assets.json），用来核对插入的页数对不对。"""
    index = Path(workspace) / 'free' / 'assets.json' if workspace else None
    if not index or not index.exists():
        return {}
    try:
        data = json.loads(index.read_text(encoding='utf-8'))
    except Exception:  # noqa: BLE001
        return {}
    out = {}
    for name, item in (data.get('materials') or {}).items():
        if isinstance(item, dict) and item.get('pages'):
            out[name] = int(item['pages'])
    return out


def load_materials(workspace):
    """素材索引：从 free/assets.json 读，补齐 source.pptx 目录与预览图。"""
    index = Path(workspace) / 'free' / 'assets.json'
    if not index.exists():
        return []
    data = json.loads(index.read_text(encoding='utf-8'))
    items = []
    # 素材清单里的路径有相对有绝对：相对 previewDir 按效果库解析，相对 shotDir 按工作区解析
    lib_effects = Path(os.environ.get('PPT_EFFECTS_LIB') or r'D:\DSH效果库\ppt-effects') / 'effects'
    for name, meta in (data.get('materials') or {}).items():
        preview = Path(meta.get('previewDir') or '')
        if str(preview) and not preview.is_absolute():
            preview = lib_effects / preview
        folder = preview.parent if str(preview) else None
        if not folder or not (folder / 'source.pptx').exists():
            continue
        shots = meta.get('shots') or []
        items.append({
            'name': name,
            'category': (name.split('-')[0] if '-' in name else '其他'),
            'kind': meta.get('kind') or '',
            'pages': int(meta.get('pages') or len(shots) or 1),
            'shots': shots,
            'shotDir': str((Path(workspace) / 'free' / Path(meta.get('shotDir')))
                           if meta.get('shotDir') and not Path(meta.get('shotDir')).is_absolute()
                           else (meta.get('shotDir') or '')),
            'dir': str(folder),
            'dyn': meta.get('dynamic') or meta.get('dyn') or None,   # 动态素材：图数 → 页数
            'pageRule': meta.get('pageRule') or None,                 # 可重复结构：head / 单元页 / tail
        })
    order = {'开场': 0, '目录': 1, '内容': 2, '结尾': 3}
    items.sort(key=lambda row: (order.get(row['category'], 9), row['name']))
    return items


def slide_carriers(slide):
    """这一页的四类图片载体各有哪些：bg / bgFill / fill / pic。

    漏一类就会把「形状用幻灯片背景填充」「形状图片填充」当成没问题，
    所以审图位、体检、换图计数都从这里取，不要各写一套。
    """
    xml = slide._element
    out = {'bg': [], 'bgFill': [], 'fill': [], 'pic': []}

    def name_of(node):
        c = node.find('.//{%s}cNvPr' % P_NS)
        return c.get('name') if c is not None else ''

    bg = xml.find('.//{%s}bg' % P_NS)
    if bg is not None and (bg.find('.//{%s}blip' % A_NS) is not None
                           or bg.find('.//{%s}blipFill' % A_NS) is not None):
        out['bg'].append('')
    for sp in xml.iter('{%s}sp' % P_NS):
        if sp.get('useBgFill') == '1':
            out['bgFill'].append(name_of(sp))
        sp_pr = sp.find('{%s}spPr' % P_NS)
        if sp_pr is not None and sp_pr.find('.//{%s}blipFill' % A_NS) is not None:
            out['fill'].append(name_of(sp))
    for pic in xml.iter('{%s}pic' % P_NS):
        out['pic'].append(name_of(pic))
    # 组合级图片填充（grpSpPr 里的 blipFill）也算图片位：007 第 15 页就是 3 个组合图片
    for grp in xml.iter('{%s}grpSp' % P_NS):
        grp_pr = grp.find('{%s}grpSpPr' % P_NS)
        if grp_pr is not None and grp_pr.find('.//{%s}blipFill' % A_NS) is not None:
            out['pic'].append(name_of(grp))
    return out


def load_groups_for(folder, page_count=None, deck=None):
    """读图片分组：优先 image-groups.json；没有就按页数从 image-groups.<变体>.json 里挑。

    002/011/013/017/019 这 5 个效果是「多版本各一份 groups」，以前只认 image-groups.json
    会得到 declared=0（等于没审）。变体文件里的 reference 指向它对应的参考件，用参考件页数对齐。
    """
    from pptx import Presentation
    folder = Path(folder)
    primary = folder / 'image-groups.json'
    if primary.exists():
        try:
            return json.loads(primary.read_text(encoding='utf-8')).get('groups') or [], 'image-groups.json'
        except Exception:  # noqa: BLE001
            return [], 'image-groups.json'
    best = None
    deck_name = Path(str(deck)).name if deck else ''
    for cand in sorted(folder.glob('image-groups.*.json')):
        try:
            data = json.loads(cand.read_text(encoding='utf-8'))
        except Exception:  # noqa: BLE001
            continue
        groups = data.get('groups') or []
        reference = data.get('reference')
        ref_pages = 0
        ref_name = ''
        if isinstance(reference, str) and reference:
            ref_name = Path(reference).name
            for base in (folder, folder / 'reference'):
                rp = base / reference
                if rp.exists():
                    try:
                        ref_pages = len(Presentation(str(rp)).slides)
                    except Exception:  # noqa: BLE001
                        ref_pages = 0
                    break
        if not ref_pages:
            pages = [int(sl.get('page') or 0) for g in groups for sl in (g.get('slots') or [])]
            ref_pages = max(pages or [0])
        # 先按参考件文件名对齐（多个变体页数可能一样），再按页数
        name_score = 0 if (deck_name and ref_name == deck_name) else (2 if deck_name else 1)
        page_score = abs(ref_pages - int(page_count)) if page_count else 0
        score = (name_score, page_score)
        if best is None or score < best[0]:
            best = (score, groups, cand.name)
    if best is None:
        return [], ''
    return best[1], best[2]


def material_health(deck, material, first_page, pages, folder=None):
    """素材插入体检：声明 vs 实际。

    三件事：① 声明的图位（image-groups.json 的 slots）在成品里还在不在；
             ② 底图是不是被全幅不透明形状挡住了；③ 是不是"帧被拍平"（每页形状数一样、都带全幅块）。
    """
    report = {'material': material, 'from': int(first_page or 1), 'missing': [], 'covered': [],
              'flattened': False, 'declared': 0, 'found': 0}
    try:
        from pptx import Presentation
        from pptx.oxml.ns import qn
    except Exception:  # noqa: BLE001
        return report
    try:
        prs = Presentation(str(deck))
    except Exception:  # noqa: BLE001
        return report
    total = len(prs.slides)
    groups = []
    if folder:
        try:
            groups, group_file = load_groups_for(folder, total, deck)
            report['groupsFile'] = group_file
        except Exception:  # noqa: BLE001
            groups = []
    declared = []
    for group in groups:
        for slot in (group.get('slots') or []):
            declared.append((int(slot.get('page') or 1), str(slot.get('carrier') or ''),
                             str(slot.get('shape') or '')))
    report['declared'] = len(declared)
    # 实际插进来的源页（裁剪版本里被去掉的页不算"缺失"）
    kept = [int(x) for x in (pages or [])]
    offsets = 0
    REASONS = {'bg': '整页背景图丢了', 'bgFill': '形状的幻灯片背景填充丢了',
               'fill': '形状的图片填充丢了', 'pic': '插入图片丢了'}
    for index, (src_page, carrier, shape_name) in enumerate(declared):
        if kept and src_page not in kept:
            continue
        page = report['from'] + (kept.index(src_page) if kept and src_page in kept else (src_page - 1))
        if page < 1 or page > total:
            report['missing'].append({'page': page, 'carrier': carrier, 'shape': shape_name,
                                      'reason': '页不存在'})
            continue
        slide = prs.slides[page - 1]
        carriers = slide_carriers(slide)
        names = carriers.get(carrier)
        if names is None:
            ok = True          # 不认识的载体：不拦，但也不算漏
        elif carrier == 'bg':
            ok = bool(names)
        else:
            ok = (shape_name in names) if shape_name else bool(names)
        if not ok:
            report['missing'].append({'page': page, 'carrier': carrier, 'shape': shape_name,
                                      'reason': REASONS.get(carrier, '图位丢了')})
        else:
            report['found'] += 1
    # 全幅不透明形状盖住底图
    slide_w, slide_h = prs.slide_width, prs.slide_height
    for page in range(report['from'], min(total, report['from'] + max(1, len(pages) or 12)) + 1):
        if page < 1:
            continue
        slide = prs.slides[page - 1]
        xml = slide._element
        if xml.find('.//' + qn('p:bg')) is None:
            continue
        covers = []
        for shape in slide.shapes:
            try:
                area = (shape.width or 0) * (shape.height or 0) / float(slide_w * slide_h)
            except Exception:  # noqa: BLE001
                continue
            if area < 0.95:
                continue
            node = shape._element
            if node.find('.//' + qn('a:noFill')) is not None:
                continue
            if node.find('.//' + qn('a:alpha')) is not None:
                continue
            covers.append(shape.name)
        if covers:
            report['covered'].append({'page': page, 'shapes': covers})
    # 帧被拍平：连着的插入页形状数完全一样
    try:
        counts = [len(prs.slides[p - 1].shapes) for p in range(report['from'], report['from'] + (len(pages) or 0))
                  if 1 <= p <= total]
        report['flattened'] = len(counts) >= 3 and len(set(counts)) == 1
    except Exception:  # noqa: BLE001
        report['flattened'] = False
    return report


def deck_inventory(deck, manual=None):
    """清点识别器：这一册到底有什么，提交后给会话前确认。

    覆盖：文本框（textbox/placeholder/autoshape，空框也数）· 四类图片载体
    （bg / bgFill / fill / pic，含组合图片填充）· 母版/版式继承的背景图 ·
    表格/图表/SmartArt（标出，暂不支持编辑）· 动画/转场页数 · 手改框。
    只读，不写盘。
    """
    from pptx import Presentation
    report = {'ok': True, 'deck': str(deck), 'at': time.strftime('%Y-%m-%dT%H:%M:%S'),
              'pageCount': 0, 'size': {}, 'pages': [],
              'totals': {'textBoxes': 0, 'emptyTextBoxes': 0,
                         'textFamilies': {'textbox': 0, 'placeholder': 0, 'autoshape': 0},
                         'imageSlots': 0, 'byCarrier': {'bg': 0, 'bgFill': 0, 'fill': 0, 'pic': 0},
                         'morphPages': 0, 'timingPages': 0, 'navPages': 0},
              'tables': 0, 'charts': 0, 'smartart': 0, 'inheritedBgPages': 0,
              'issues': []}
    try:
        prs = Presentation(str(deck))
    except Exception as error:  # noqa: BLE001
        report['ok'] = False
        report['error'] = str(error)
        return report
    flags = page_flags(deck)
    report['pageCount'] = len(prs.slides)
    report['size'] = {'wPt': round(prs.slide_width / EMU_PER_PT, 1),
                      'hPt': round(prs.slide_height / EMU_PER_PT, 1)}
    totals = report['totals']
    empty_pages = []
    for index, slide in enumerate(prs.slides, 1):
        carriers = slide_carriers(slide)
        texts = []
        stack = [slide.shapes]
        while stack:
            shapes = stack.pop()
            for shape in shapes:
                if getattr(shape, 'shape_type', None) == 6 and hasattr(shape, 'shapes'):
                    stack.append(shape.shapes)
                    continue
                if getattr(shape, 'has_table', False):
                    report['tables'] += 1
                if getattr(shape, 'has_chart', False):
                    report['charts'] += 1
                stype = str(getattr(shape, 'shape_type', '') or '')
                if 'GRAPHIC_FRAME' in stype and shape is not None:
                    xml_shape = ''
                    try:
                        xml_shape = shape._element.xml
                    except Exception:  # noqa: BLE001
                        xml_shape = ''
                    if 'dgm' in xml_shape or 'relIds' in xml_shape:
                        report['smartart'] += 1
                if not getattr(shape, 'has_text_frame', False):
                    continue
                frame = ('placeholder' if 'PLACEHOLDER' in stype
                         else ('textbox' if 'TEXT_BOX' in stype else 'autoshape'))
                text_now = shape.text_frame.text or ''
                if frame == 'autoshape' and not text_now.strip():
                    continue
                row = {'shape': shape.name, 'frame': frame,
                       'empty': not text_now.strip(), 'text': text_now.strip()[:60],
                       'fontPt': shape_font_pt(shape),
                       'boxPt': [round(shape.left / EMU_PER_PT), round(shape.top / EMU_PER_PT),
                                 round(shape.width / EMU_PER_PT), round(shape.height / EMU_PER_PT)]}
                texts.append(row)
                totals['textBoxes'] += 1
                totals['textFamilies'][frame] = totals['textFamilies'].get(frame, 0) + 1
                if row['empty']:
                    totals['emptyTextBoxes'] += 1
        # 母版/版式继承的背景图（外源稿常见：幻灯片自己没 p:bg）
        inherited = []
        for label, part in (('layout', slide.slide_layout),
                            ('master', slide.slide_layout.slide_master)):
            try:
                xml_part = part._element.xml
                segment = xml_part.split('<p:bg>')[1].split('</p:bg>')[0] if '<p:bg>' in xml_part else ''
                if 'blip' in segment:
                    inherited.append(label)
            except Exception:  # noqa: BLE001
                pass
        if inherited:
            report['inheritedBgPages'] += 1
        counts = {'bg': len(carriers.get('bg') or []), 'bgFill': len(carriers.get('bgFill') or []),
                  'fill': len(carriers.get('fill') or []), 'pic': len(carriers.get('pic') or [])}
        for key in totals['byCarrier']:
            totals['byCarrier'][key] += counts[key]
        totals['imageSlots'] += sum(counts.values())
        page_flags_row = flags.get(index) or {}
        if page_flags_row.get('morph'):
            totals['morphPages'] += 1
        if page_flags_row.get('nav'):
            totals['navPages'] += 1
        try:
            if '<p:timing' in slide._element.xml:
                totals['timingPages'] += 1
        except Exception:  # noqa: BLE001
            pass
        if any(t['empty'] for t in texts):
            empty_pages.append(index)
        report['pages'].append({'page': index, 'shapes': len(list(slide.shapes)),
                                'textBoxes': texts, 'carriers': carriers,
                                'inheritedBg': inherited,
                                'flags': {'morph': bool(page_flags_row.get('morph')),
                                          'timing': '<p:timing' in (slide._element.xml or ''),
                                          'nav': bool(page_flags_row.get('nav'))}})
        if manual and str(index) in manual:
            report['pages'][-1]['manual'] = manual.get(str(index))
    if totals['emptyTextBoxes']:
        report['issues'].append('空文本框 %d 个（第 %s 页）——交会话前确认要不要填'
                                % (totals['emptyTextBoxes'], '、'.join(str(x) for x in empty_pages[:8])))
    if report['tables'] or report['charts'] or report['smartart']:
        report['issues'].append('发现表格 %d / 图表 %d / SmartArt %d —— 清点与编辑器暂不处理，需人工确认'
                                % (report['tables'], report['charts'], report['smartart']))
    if report['inheritedBgPages']:
        report['issues'].append('有 %d 页背景图来自母版/版式（换图要改母版，一改全册）'
                                % report['inheritedBgPages'])
    if totals['byCarrier']['bgFill']:
        report['issues'].append('有 %d 个形状用幻灯片背景填充（跟着背景走，不能单独换图）'
                                % totals['byCarrier']['bgFill'])
    report['summary'] = ('%d 页 · 文本框 %d（空 %d：文本框 %d / 占位符 %d / 自选图形 %d）'
                         ' · 图位 %d（背景 %d / 图片形状 %d / 形状图片填充 %d / 背景填充形状 %d）'
                         ' · 平滑 %d 页 · 动画 %d 页'
                         % (report['pageCount'], totals['textBoxes'], totals['emptyTextBoxes'],
                            totals['textFamilies'].get('textbox', 0), totals['textFamilies'].get('placeholder', 0),
                            totals['textFamilies'].get('autoshape', 0), totals['imageSlots'],
                            totals['byCarrier']['bg'], totals['byCarrier']['pic'],
                            totals['byCarrier']['fill'], totals['byCarrier']['bgFill'],
                            totals['morphPages'], totals['timingPages']))
    return report


def _xml_has_bg_picture(xml):
    if not xml or '<p:bg>' not in xml:
        return False
    seg = xml.split('<p:bg>', 1)[1].split('</p:bg>', 1)[0]
    return 'blip' in seg


def page_bg_source(slide):
    """这一页的背景图从哪来：slide（本页自己）/ layout / master / none。"""
    try:
        if _xml_has_bg_picture(slide._element.xml):
            return 'slide'
        if _xml_has_bg_picture(slide.slide_layout._element.xml):
            return 'layout'
        if _xml_has_bg_picture(slide.slide_layout.slide_master._element.xml):
            return 'master'
    except Exception:  # noqa: BLE001
        pass
    return 'none'


def bg_sources(deck):
    from pptx import Presentation
    out = {}
    try:
        prs = Presentation(str(deck))
        for index, slide in enumerate(prs.slides, 1):
            out[index] = page_bg_source(slide)
    except Exception:  # noqa: BLE001
        pass
    return out


def detach_page_background(deck, page, in_place=True):
    """把母版/版式的背景图复制成这一页自己的背景，之后就能单页换图。

    只动这一页：slide 自己加一份 <p:bg> + 一条指向同一张图片的 rel；
    母版/版式原样不动，其他页不受影响。
    """
    from copy import deepcopy
    from pptx import Presentation
    from pptx.oxml.ns import qn
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from safe_export import save_pptx_inplace
    prs = Presentation(str(deck))
    total = len(prs.slides)
    page = int(page or 0)
    if not 1 <= page <= total:
        raise ValueError('页号越界：%s（共 %d 页）' % (page, total))
    slide = prs.slides[page - 1]
    source = page_bg_source(slide)
    if source == 'slide':
        return {'ok': False, 'error': '这页本来就有自己的背景（不用转）'}
    if source == 'none':
        return {'ok': False, 'error': '这页背景不是图片（纯色/无），没有可转的图'}
    part = slide.slide_layout if source == 'layout' else slide.slide_layout.slide_master
    src_bg = part._element.find('.//' + qn('p:bg'))   # 版式/母版的 p:bg 在 p:cSld 里，要深找
    if src_bg is None:
        return {'ok': False, 'error': '版式/母版里没有 p:bg'}
    bg_copy = deepcopy(src_bg)
    mapped = 0
    for blip in bg_copy.iter(qn('a:blip')):
        old = blip.get(qn('r:embed'))
        if not old:
            continue
        try:
            image_part = part.part.related_part(old)
        except Exception:  # noqa: BLE001
            continue
        new_rid = slide.part.relate_to(image_part, RT.IMAGE)
        blip.set(qn('r:embed'), new_rid)
        mapped += 1
    c_sld = slide._element.find(qn('p:cSld'))
    existing = c_sld.find(qn('p:bg'))
    if existing is not None:
        c_sld.remove(existing)
    c_sld.insert(0, bg_copy)   # p:bg 必须在 spTree 前
    output = str(deck)
    save_pptx_inplace(prs, output, notes='page_editor.bg-detach')
    return {'ok': True, 'page': page, 'source': source, 'mapped': mapped, 'file': output}


def detach_backgrounds(deck, pages=None, in_place=True):
    """批量把母版/版式背景复制成本页自己的背景。pages=None = 所有继承背景的页。"""
    from copy import deepcopy
    from pptx import Presentation
    from pptx.oxml.ns import qn
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from safe_export import save_pptx_inplace
    prs = Presentation(str(deck))
    total = len(prs.slides)
    if pages is None:
        pages = [i for i, slide in enumerate(prs.slides, 1)
                 if page_bg_source(slide) in ('layout', 'master')]
    done, skipped = [], []
    for page in pages:
        page = int(page or 0)
        if not 1 <= page <= total:
            skipped.append({'page': page, 'reason': '页号越界'})
            continue
        slide = prs.slides[page - 1]
        source = page_bg_source(slide)
        if source not in ('layout', 'master'):
            skipped.append({'page': page, 'reason': '这页本来就有自己的背景'})
            continue
        part = slide.slide_layout if source == 'layout' else slide.slide_layout.slide_master
        src_bg = part._element.find('.//' + qn('p:bg'))
        if src_bg is None:
            skipped.append({'page': page, 'reason': '版式/母版里没有 p:bg'})
            continue
        bg_copy = deepcopy(src_bg)
        for blip in bg_copy.iter(qn('a:blip')):
            old = blip.get(qn('r:embed'))
            if not old:
                continue
            try:
                image_part = part.part.related_part(old)
            except Exception:  # noqa: BLE001
                continue
            blip.set(qn('r:embed'), slide.part.relate_to(image_part, RT.IMAGE))
        c_sld = slide._element.find(qn('p:cSld'))
        existing = c_sld.find(qn('p:bg'))
        if existing is not None:
            c_sld.remove(existing)
        c_sld.insert(0, bg_copy)
        done.append(page)
    if done:
        save_pptx_inplace(prs, str(deck), notes='page_editor.bg-detach')
    return {'ok': bool(done), 'pages': done, 'skipped': skipped}


def master_bg_parts(prs):
    """{partname: {'part': part, 'pages': [...]}} —— 各页 layout/master 当背景用的图片。"""
    from pptx.oxml.ns import qn
    out = {}
    for index, slide in enumerate(prs.slides, 1):
        source = page_bg_source(slide)
        if source not in ('layout', 'master'):
            continue
        part = slide.slide_layout if source == 'layout' else slide.slide_layout.slide_master
        bg = part._element.find('.//' + qn('p:bg'))
        if bg is None:
            continue
        for blip in bg.iter(qn('a:blip')):
            rid = blip.get(qn('r:embed'))
            if not rid:
                continue
            try:
                target = part.part.related_part(rid)
            except Exception:  # noqa: BLE001
                continue
            row = out.setdefault(str(target.partname), {'part': target, 'pages': []})
            if index not in row['pages']:
                row['pages'].append(index)
    return out


def replace_master_backgrounds(deck, files, in_place=True):
    """换母版/版式里的背景图（一改 N 页）——用第一张图，替换所有作为背景的母版图。"""
    import base64
    from pptx import Presentation
    from safe_export import save_pptx_inplace
    prs = Presentation(str(deck))
    parts = master_bg_parts(prs)
    if not parts:
        return {'ok': False, 'error': '这册没有母版/版式背景图（背景都在幻灯片自己身上）'}
    payloads = []
    for item in files:
        text = str(item)
        if ',' in text:
            text = text.split(',', 1)[1]
        payloads.append(base64.b64decode(text))
    if not payloads:
        return {'ok': False, 'error': '没有图片'}
    pages = set()
    for row in parts.values():
        replace_part_image(row['part'], payloads[0])
        pages.update(row['pages'])
    save_pptx_inplace(prs, str(deck), notes='page_editor.bg-master')
    return {'ok': True, 'parts': len(parts), 'pages': sorted(pages)}


def page_flags(deck):
    """每页两个标志：morph（平滑转场）、nav（导航/章节形状）。

    动效册靠 morph 按"相邻页同名对象"配对，删页/调页序会毁掉；
    学术册的导航高亮按页序算，调页序会错位。编辑器据此提示 + 拦截。
    """
    flags = {}
    try:
        from pptx import Presentation
        prs = Presentation(str(deck))
        for index, slide in enumerate(prs.slides, 1):
            try:
                xml = slide._element.xml
            except Exception:  # noqa: BLE001
                xml = ''
            morph = 'morph' in xml
            anim = '<p:timing' in xml
            nav = False
            for shape in slide.shapes:
                name = str(getattr(shape, 'name', '') or '')
                if '导航' in name:
                    nav = True
                    break
                # 学术册的目录/章节页：形状名认不出时退而看文字（目录、第X章、附录）
                if not nav and getattr(shape, 'has_text_frame', False):
                    text_now = str(shape.text_frame.text or '').strip()
                    if text_now and (text_now == '目录' or re.match(r'^第[一二三四五六七八九十0-9]{1,3}章', text_now)
                                     or text_now == '附录' or text_now == '参考文献'):
                        nav = True
            flags[index] = {'morph': morph, 'nav': nav, 'anim': anim}
    except Exception:  # noqa: BLE001
        return {}
    return flags


def slide_part_bytes(deck, pages):
    """按页号取 slideN.xml 的原始字节（页号以 python-pptx 的顺序为准，不是文件名里的 N）。"""
    out = {}
    if not pages:
        return out
    try:
        from pptx import Presentation
        prs = Presentation(str(deck))
        names = []
        for slide in prs.slides:
            try:
                names.append(str(slide.part.partname).lstrip('/'))
            except Exception:  # noqa: BLE001
                names.append('')
        with zipfile.ZipFile(deck) as z:
            for page in pages:
                if 1 <= page <= len(names) and names[page - 1]:
                    try:
                        out[page] = z.read(names[page - 1])
                    except Exception:  # noqa: BLE001
                        out[page] = b''
    except Exception:  # noqa: BLE001
        return out
    return out


def _pdf_stamp(deck):
    st = Path(deck).stat()
    return '%d-%d' % (st.st_mtime_ns, st.st_size)


def pdf_file(tmp):
    return Path(tmp) / 'deck.pdf'


def ensure_pdf(deck, tmp, lock=None, timeout=420):
    """PowerPoint 导一次 PDF（带 mtime+size 戳）；失败返回 None，调用方回退逐页 COM。"""
    pdf = pdf_file(tmp)
    mark = Path(tmp) / 'deck.pdf.stamp'
    stamp = _pdf_stamp(deck)
    if pdf.exists() and mark.exists() and mark.read_text(encoding='ascii', errors='ignore').strip() == stamp:
        return pdf
    # 先走常驻实例：整册 PDF 不用再起一个 PowerPoint（省 2.5 秒，也不和预览抢实例）
    try:
        if lock is not None:
            with lock:
                quick = RENDER.export_pdf(deck, pdf, timeout)
        else:
            quick = RENDER.export_pdf(deck, pdf, timeout)
    except Exception:  # noqa: BLE001
        quick = False
    if quick:
        try:
            mark.write_text(stamp, encoding='ascii')
        except Exception:  # noqa: BLE001
            pass
        return pdf
    script = ("$ErrorActionPreference='Stop';"
              "$a=New-Object -ComObject PowerPoint.Application;"
              "try{$p=$a.Presentations.Open('%s',-1,0,0);$p.SaveAs('%s',32);$p.Close()}"
              "finally{$a.Quit()}" % (str(deck).replace("'", "''"), str(pdf).replace("'", "''")))
    try:
        if lock is not None:
            with lock:
                proc = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', script],
                                      capture_output=True, timeout=timeout)
        else:
            proc = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', script],
                                  capture_output=True, timeout=timeout)
    except Exception:  # noqa: BLE001
        return pdf if pdf.exists() else None
    if proc.returncode != 0 or not pdf.exists() or pdf.stat().st_size == 0:
        return None
    try:
        mark.write_text(stamp, encoding='ascii')
    except Exception:  # noqa: BLE001
        pass
    return pdf


def pdf_png(pdf, page, width):
    """从 PDF 渲染一页 PNG 字节（PyMuPDF，1280 宽约 0.12 秒）。"""
    try:
        import pymupdf as fitz
    except Exception:  # noqa: BLE001
        import fitz  # 老版本
    doc = fitz.open(str(pdf))
    try:
        page_obj = doc[page - 1]
        zoom = max(0.05, width / float(page_obj.rect.width))
        pix = page_obj.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
        return pix.tobytes('png')
    finally:
        doc.close()


A_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'
P_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'
R_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'


def image_refs(deck):
    """每页所有「图片引用」：背景图 / 形状图片填充 / 图片形状，按文档顺序（≈ 绘制顺序）。"""
    from pptx import Presentation
    prs = Presentation(str(deck))
    pages = []
    for index, slide in enumerate(prs.slides, 1):
        refs = []
        seen = set()
        for blip in slide._element.iter('{%s}blip' % A_NS):
            rid = blip.get('{%s}embed' % R_NS)
            if not rid or rid in seen:
                continue
            seen.add(rid)
            # 找它挂在谁身上：背景 / 某个形状
            parent = blip
            label = '图片'
            carrier = 'pic'
            while parent is not None:
                tag = parent.tag.split('}')[-1]
                if tag == 'sp':
                    name = parent.find('.//{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr')
                    label = '形状图片填充 %s' % (name.get('name') if name is not None else '')
                    carrier = 'fill'
                    break
                if tag == 'pic':
                    name = parent.find('.//{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr')
                    label = '图片形状 %s' % (name.get('name') if name is not None else '')
                    carrier = 'pic'
                    break
                if tag == 'bg':
                    label = '背景图'
                    carrier = 'bg'
                    break
                if tag == 'grpSp':
                    name = parent.find('.//{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr')
                    label = '组合图片 %s' % (name.get('name') if name is not None else '')
                    carrier = 'pic'
                    break
                parent = parent.getparent()
            offscreen = False
            try:
                owner = blip.getparent()
                while owner is not None and owner.tag.split('}')[-1] not in ('sp', 'pic'):
                    owner = owner.getparent()
                if owner is not None:
                    xfrm = owner.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}xfrm')
                    if xfrm is not None:
                        off = xfrm.find('{http://schemas.openxmlformats.org/drawingml/2006/main}off')
                        if off is not None:
                            left = int(off.get('x') or 0)
                            top = int(off.get('y') or 0)
                            offscreen = left < 0 or top < 0
            except Exception:  # noqa: BLE001
                pass
            refs.append({'rid': rid, 'label': label, 'carrier': carrier, 'offscreen': offscreen})
        # 形状用「幻灯片背景填充」（useBgFill=1）：自己没有图片，跟着背景走，所以单独列
        bgfill = []
        for sp in slide._element.iter('{%s}sp' % P_NS):
            if sp.get('useBgFill') == '1':
                name = sp.find('.//{%s}cNvPr' % P_NS)
                bgfill.append(name.get('name') if name is not None else '')
        pages.append({'page': index, 'slots': [row['label'] for row in refs], 'refs': refs,
                      'bgfill': bgfill})
    return pages


def replace_part_image(part, data):
    """把某个图片部件的内容换掉：尽量保持原格式，避免 PPT 里格式不符。"""
    from io import BytesIO
    try:
        from PIL import Image
    except Exception:  # noqa: BLE001
        part._blob = data
        return
    try:
        original = Image.open(BytesIO(part.blob))
        fmt = (original.format or 'PNG').upper()
    except Exception:  # noqa: BLE001
        fmt = 'PNG'
    try:
        fresh = Image.open(BytesIO(data))
        fresh.load()
    except Exception:  # noqa: BLE001
        part._blob = data
        return
    if fmt in ('JPG', 'JPEG'):
        fresh = fresh.convert('RGB')
        fmt = 'JPEG'
    elif fmt == 'PNG':
        if fresh.mode not in ('RGB', 'RGBA'):
            fresh = fresh.convert('RGB')
    buffer = BytesIO()
    fresh.save(buffer, format=fmt)
    part._blob = buffer.getvalue()


def apply_images(deck, files, only_pages=None, assign=None):
    """按页序 + 文档顺序换图；assign={页: [图片下标...]} 时按页指定顺序。"""
    import base64
    from pptx import Presentation
    from safe_export import save_pptx_inplace
    prs = Presentation(str(deck))
    targets = []
    for row in image_refs(deck):
        if only_pages and row['page'] not in only_pages:
            continue
        order = None
        if assign:
            order = assign.get(str(row['page'])) or assign.get(row['page'])
        for index, ref in enumerate(row['refs']):
            if order:
                targets.append((row['page'], ref['rid'], ref['label'], order[index % len(order)]))
            else:
                targets.append((row['page'], ref['rid'], ref['label'], None))
    if not targets:
        raise ValueError('选中的页里没有图片槽')
    payloads = []
    for item in files:
        text = str(item)
        if ',' in text:
            text = text.split(',', 1)[1]
        payloads.append(base64.b64decode(text))
    replaced = 0
    for index, (page, rid, _label, forced) in enumerate(targets):
        try:
            part = prs.slides[page - 1].part.rels[rid].target_part
        except Exception:  # noqa: BLE001
            continue
        pick = forced if forced is not None else index % len(payloads)
        replace_part_image(part, payloads[pick % len(payloads)])
        replaced += 1
    if replaced:
        save_pptx_inplace(prs, str(deck), notes='page_editor.images')
    return {'replaced': replaced, 'slots': len(targets), 'pages': sorted({row[0] for row in targets})}


def text_shapes(slide):
    """这一页的文本框，按阅读顺序（上→下、左→右）；组合里的子形状也算。

    只收「文本框 / 占位符」以及有字的自选图形；没字的装饰矩形（016 的 20 个矩形、
    19 页稿的 67 个图文框）不算——不然自动填文本会往装饰块里塞字。
    """
    rows = []

    def walk(shapes):
        for shape in shapes:
            if getattr(shape, 'shape_type', None) == 6 and hasattr(shape, 'shapes'):
                walk(shape.shapes)
                continue
            if not getattr(shape, 'has_text_frame', False):
                continue
            stype = str(getattr(shape, 'shape_type', '') or '')
            if 'TEXT_BOX' not in stype and 'PLACEHOLDER' not in stype and not shape.text_frame.text.strip():
                continue
            rows.append(shape)

    walk(slide.shapes)
    rows.sort(key=lambda shape: (round((shape.top or 0) / EMU_PER_PT),
                                 round((shape.left or 0) / EMU_PER_PT)))
    return rows


def fill_plan(slide):
    """猜标题框 / 正文框：名字像「标题」的优先，其次字号最大的，再次最上面的。"""
    rows = text_shapes(slide)
    title = None
    for shape in rows:
        if re.search(r'标题|title', shape.name or '', re.I):
            title = shape
            break
    if title is None:
        ranked = sorted(rows, key=lambda shape: -(shape_font_pt(shape) or 0))
        if ranked and (shape_font_pt(ranked[0]) or 0) > 0:
            title = ranked[0]
    if title is None and rows:
        title = rows[0]
    bodies = [shape for shape in rows if shape is not title]
    has_text = any(str(shape.text_frame.text).strip() for shape in rows)
    return {'rows': rows, 'title': title, 'bodies': bodies, 'hasText': has_text}


def fill_ops(slide, title, texts):
    """算出「哪个框写什么」但先不落盘：[(shape, text, 'title'|'body'), ...]。

    规则：标题 → 标题框；正文一行一段 → 正文框（按阅读顺序）；正文比框多时
    剩下的并进最后一个框（保留它原来的字，用换行接在后面）。
    """
    plan = fill_plan(slide)
    target = plan['title']
    bodies = plan['bodies']
    ops = []
    if title and target is not None:
        ops.append((target, title, 'title'))
    remaining = list(texts)
    for shape in bodies:
        if not remaining:
            break
        ops.append((shape, remaining.pop(0), 'body'))
    if remaining:
        host = bodies[-1] if bodies else (target if title else None)
        if host is not None:
            current = str(host.text_frame.text).strip()
            merged = (current + '\n' if current else '') + '\n'.join(remaining)
            replaced = False
            for index, (shape, _text, _kind) in enumerate(ops):
                if shape is host:
                    ops[index] = (shape, merged, 'body')
                    replaced = True
                    break
            if not replaced:
                ops.append((host, merged, 'body'))
    return plan, ops


def fill_slide(slide, title, texts):
    """把标题写进标题框、正文一行一段写进正文框（保留每个框原格式）；返回写过的形状名。"""
    _plan, ops = fill_ops(slide, title, texts)
    done = []
    for shape, text, _kind in ops:
        set_text_keep_format(shape, text)
        if shape.name not in done:
            done.append(shape.name)
    return done


def save_fill_document(tmp, name, data):
    """保存浏览器选中的整份文档临时副本；只允许 docx / txt / md。"""
    import base64
    from uuid import uuid4

    safe = Path(str(name or 'document.docx')).name or 'document.docx'
    suffix = Path(safe).suffix.lower()
    if suffix not in ('.docx', '.txt', '.md', '.markdown'):
        raise ValueError('只支持 docx / txt / md')
    text = str(data or '')
    if ',' in text:
        text = text.split(',', 1)[1]
    try:
        raw = base64.b64decode(text)
    except Exception as error:  # noqa: BLE001
        raise ValueError('文档内容解码失败：%s' % error)
    if not raw:
        raise ValueError('文档为空')
    if len(raw) > 50 * 1024 * 1024:
        raise ValueError('文档太大（上限 50 MB）')
    folder = Path(tmp) / 'fill-documents'
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (Path(safe).stem[:80] + '-' + uuid4().hex[:8] + suffix)
    target.write_bytes(raw)
    return target, safe


def split_for_pages(file, start, count):
    """把一份 docx / txt / md 按页拆：返回 [{page, title, texts}]。

    标题取该页第一个「小标题」段（docx 的 Heading / md 的 #）；没有小标题就用第一段。
    """
    from split_text import read_docx, read_plain, split_blocks  # 同目录

    path = Path(str(file))
    if not path.is_file():
        raise ValueError('文档不存在：%s' % path)
    suffix = path.suffix.lower()
    if suffix == '.docx':
        blocks = read_docx(path)
    elif suffix in ('.txt', '.md', '.markdown'):
        blocks = read_plain(path)
    elif suffix == '.doc':
        raise ValueError('.doc 读不了，先另存为 .docx 或 .txt')
    else:
        raise ValueError('只支持 docx / txt / md，收到：%s' % suffix)
    if not blocks:
        raise ValueError('文档里没有可读的正文')
    chunks = split_blocks(blocks, max(1, int(count)))
    rows = []
    for index, chunk in enumerate(chunks):
        # md 的小标题带 #，写进框里要去掉（docx 的 Heading 本来就没有）
        clean = lambda line: re.sub(r'^\s*#{1,6}\s+', '', line).strip()  # noqa: E731
        lines = [clean(block['text']) for block in chunk if block['text'].strip()]
        heads = [clean(block['text']) for block in chunk if block.get('heading')]
        title = heads[0] if heads else (lines[0] if lines else '')
        texts = [line for line in lines if line != title]
        rows.append({'page': int(start) + index, 'title': title, 'texts': texts})
    return rows



def compose_setup(workspace, run_id, source, mode_name, effect=''):
    """准备组合稿目录与空白/副本工作稿。"""
    compose_dir = Path(workspace) / 'free' / 'compose' / run_id
    compose_dir.mkdir(parents=True, exist_ok=True)
    deck = compose_dir / 'deck.pptx'
    if deck.exists():
        state = {'runId': run_id, 'mode': mode_name, 'deck': str(deck), 'source': source or '',
                 'pages': [], 'pageCount': 0, 'palette': '', 'effect': '', 'notes': '',
                 'updatedAt': time.strftime('%Y-%m-%dT%H:%M:%S%z')}
        if effect:
            state['effect'] = effect
        saved = compose_dir / 'compose.json'
        if saved.exists():
            try:
                state.update(json.loads(saved.read_text(encoding='utf-8')))
            except Exception:  # noqa: BLE001
                pass
        # 用户换了原稿：先把旧稿存快照，再按新原稿重建（否则会一直看到上一份）
        wants = str(Path(source).resolve()) if source else ''
        have = str(Path(state.get('source')).resolve()) if state.get('source') else ''
        if wants and wants != have:
            snaps = compose_dir / 'snapshots'
            snaps.mkdir(exist_ok=True)
            try:
                shutil.copy2(deck, snaps / ('replaced-%s.pptx' % time.strftime('%H%M%S')))
            except Exception:  # noqa: BLE001
                pass
            shutil.copy2(source, deck)
            state = {'runId': run_id, 'mode': '修改', 'deck': str(deck), 'source': wants,
                     'pages': [], 'pageCount': 0, 'palette': '', 'effect': effect or '',
                     'notes': '按新原稿重建', 'updatedAt': time.strftime('%Y-%m-%dT%H:%M:%S%z')}
            info = deck_info(str(deck)) if deck_info else {}
            state['pageCount'] = info.get('pages', 0)
            state['pages'] = info.get('slides', [])
            (compose_dir / 'compose.json').write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
            return state
        if deck_info:
            info = deck_info(str(deck))
            state['pageCount'] = info.get('pages', 0)
            state['pages'] = info.get('slides', [])
        saved_file = compose_dir / 'compose.json'
        if not saved_file.exists():
            saved_file.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
        return state
    if source:
        shutil.copy2(source, deck)
    else:
        if deck_blank is None:
            raise RuntimeError('没有 deck_ops，创建不了空白稿')
        deck_blank(str(deck))
    state = {'runId': run_id, 'mode': mode_name, 'deck': str(deck), 'source': source or '',
             'pages': [], 'pageCount': 0, 'palette': '', 'effect': (effect or ''), 'notes': '',
             'updatedAt': time.strftime('%Y-%m-%dT%H:%M:%S%z')}
    if deck_info:
        info = deck_info(str(deck))
        state['pageCount'] = info.get('pages', 0)
        state['pages'] = info.get('slides', [])
    (compose_dir / 'compose.json').write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
    return state


def prefetch_previews(handler_cls, deck, pages, chunk=8):
    """后台出图：先导一次 PDF，再逐页渲染（每页 ~0.12 秒；PDF 失败就回退逐页 COM）。"""
    total = pages or 0
    tmp = Path(handler_cls.tmp)
    while handler_cls.busy.is_set():
        time.sleep(0.4)
    # 关键：渲染/导 PDF 一律用副本，绝不把工作稿占住（否则 python-pptx 会卡在打开上）
    source = tmp / 'deck-src.pptx'
    try:
        shutil.copy2(deck, source)
    except Exception:  # noqa: BLE001
        source = Path(deck)
    if getattr(handler_cls, 'force_full', False):
        # 整册都变了（换色）：先上一轮留下的旧图必须清掉，否则下面的"已存在就跳过"会把新配色挡在门外
        for pattern in ('p*.png', 't*.png'):
            for path in tmp.glob(pattern):
                try:
                    path.unlink()
                except Exception:  # noqa: BLE001
                    pass
        handler_cls.force_full = False
    first = tmp / 'p01.png'
    if total and not first.exists():          # 先给首屏（走常驻实例，约 0.5s），PDF 后面慢慢导
        if not handler_cls.ensure_render(handler_cls, 1):
            with handler_cls.render_lock:
                if not first.exists():
                    try:
                        subprocess.run([sys.executable, str(HERE / 'render_preview.py'), str(source),
                                        str(tmp), '1', '--force', '--no-compare'],
                                       capture_output=True, timeout=300)
                    except Exception:  # noqa: BLE001
                        pass
    pdf = ensure_pdf(source, tmp, handler_cls.render_lock)
    if pdf is None:
        page = 1
        while page <= total:
            end = min(total, page + chunk - 1)
            missing = [n for n in range(page, end + 1) if not (tmp / ('p%02d.png' % n)).exists()]
            if missing:
                while handler_cls.busy.is_set():
                    time.sleep(0.4)
                with handler_cls.render_lock:
                    span = '%d-%d' % (missing[0], missing[-1]) if len(missing) > 1 else str(missing[0])
                    try:
                        subprocess.run([sys.executable, str(HERE / 'render_preview.py'), str(deck),
                                        str(tmp), span, '--force', '--no-compare'],
                                       capture_output=True, timeout=900)
                    except Exception:  # noqa: BLE001
                        pass
            page = end + 1
        return
    for page in range(1, total + 1):
        if page in (handler_cls.stale_pages or set()):
            continue
        target = tmp / ('p%02d.png' % page)
        if target.exists():
            continue
        while handler_cls.busy.is_set():
            time.sleep(0.4)
        try:
            write_atomic(target, pdf_png(pdf, page, 1280))
        except Exception:  # noqa: BLE001
            # PDF 出图失败（pymupdf 缺失/版本问题）→ 回退到常驻 COM 单页渲，别静默丢页
            try:
                handler_cls.ensure_render(handler_cls, page)
            except Exception:  # noqa: BLE001
                pass


def run_prefetch(handler_cls):
    """整册预渲染的驱动：跑到一半又被 invalidate 就再补一轮，最后才把 prefetch_active 放掉。"""
    try:
        while True:
            handler_cls.prefetch_again = False
            deck = handler_cls.deck
            count = (deck_info(deck) or {}).get('pages', 0) if deck_info else 0
            try:
                stamp = _pdf_stamp(deck)
            except Exception:  # noqa: BLE001
                stamp = ''
            prefetch_previews(handler_cls, deck, count)
            # 记下这一轮是按哪一版出的图：和 deck 当前的戳对不上就说明又有改动没渲
            handler_cls.rendered_stamp = stamp
            if not handler_cls.prefetch_again:
                break
    except Exception as error:  # noqa: BLE001
        print('[prefetch] 失败：%s' % error, flush=True)
    finally:
        handler_cls.prefetch_active = False


def main() -> int:
    parser = argparse.ArgumentParser(description='页级编辑台（单文件 / 组合模式）')
    parser.add_argument('--pptx', help='单文件模式：要编辑的成品')
    parser.add_argument('--compose', action='store_true', help='组合模式：新建或继续一份组合稿')
    parser.add_argument('--run', help='组合模式：runId（组合稿目录名）')
    parser.add_argument('--source', help='组合模式：原稿路径（修改路径用；不填=空白稿）')
    parser.add_argument('--mode', default='创制', choices=['修改', '创制'])
    parser.add_argument('--effect', default='', help='组合模式：要套的效果编号（写进 compose.json）')
    parser.add_argument('--workspace', help='工作区根目录（默认读本机配置）')
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--no-open', action='store_true')
    args = parser.parse_args()

    workspace = Path(args.workspace) if args.workspace else None
    if workspace is None:
        try:
            config = Path.home() / '.dsh' / 'ppt-effects-workbench.json'
            workspace = Path(json.loads(config.read_text(encoding='utf-8'))['workspaceRoot'])
        except Exception:  # noqa: BLE001
            workspace = None

    # 预热常驻 PowerPoint：第一次改字不用再等 2.5 秒拉起实例
    threading.Thread(target=RENDER.warm, daemon=True).start()

    if args.compose:
        if not args.run or workspace is None:
            print('组合模式需要 --run 与 --workspace（或本机配置）', file=sys.stderr)
            return 2
        state = compose_setup(workspace, args.run, args.source, args.mode, args.effect)
        Handler.compose = state
        Handler.materials = load_materials(workspace)
        Handler.workspace = str(workspace)
        deck = Path(state['deck'])
        if not deck.exists():
            print('组合稿创建失败：%s' % deck, file=sys.stderr)
            return 2
        Handler.deck = str(deck)
        Handler.total_pages = int((state or {}).get('pageCount') or 0)
        Handler.tmp = tempfile.mkdtemp(prefix='page-editor-')
        server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
        port = server.server_address[1]
        url = 'http://127.0.0.1:%d/' % port
        print('页级编辑台（组合）：%s' % url)
        print('组合稿：%s（%s，%d 页）' % (deck, state['mode'], state.get('pageCount') or 0))
        if deck_info:
            Handler.prefetch_active = True
            threading.Thread(target=run_prefetch, args=(Handler,), daemon=True).start()
        if not args.no_open:
            threading.Timer(0.3, lambda: webbrowser.open(url)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            RENDER.stop()          # 别留一个看不见的 POWERPNT.EXE 在后台
        return 0

    if not args.pptx:
        print('单文件模式需要 --pptx', file=sys.stderr)
        return 2
    deck = Path(args.pptx)
    if not deck.exists():
        print('文件不存在：%s' % deck, file=sys.stderr)
        return 2
    # 效果库参考件只读：即便绕过工作台入口，也不允许把编辑副本写进库目录
    try:
        config = Path.home() / '.dsh' / 'ppt-effects-workbench.json'
        library = json.loads(config.read_text(encoding='utf-8')).get('libraryRoot') if config.exists() else ''
        if library and str(deck.resolve()).lower().startswith(str(Path(library).resolve()).lower() + os.sep):
            print('效果库参考件只读，不能在这里编辑：%s' % deck, file=sys.stderr)
            return 2
    except Exception:  # noqa: BLE001
        pass
    Handler.deck = str(deck)
    Handler.deck_origin = str(deck)      # 单文件模式：编辑副本永远由这份原件的名字派生
    Handler.tmp = tempfile.mkdtemp(prefix='page-editor-')
    try:
        from pptx import Presentation
        Handler.total_pages = len(Presentation(str(deck)).slides)
    except Exception:  # noqa: BLE001
        Handler.total_pages = 0

    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    port = server.server_address[1]
    url = 'http://127.0.0.1:%d/' % port
    print('页级编辑台：%s' % url)
    print('文件：%s' % deck)
    if deck_info:
        Handler.prefetch_active = True
        threading.Thread(target=run_prefetch, args=(Handler,), daemon=True).start()
    if not args.no_open:
        threading.Timer(0.3, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        RENDER.stop()
    return 0


if __name__ == '__main__':
    sys.exit(main())
