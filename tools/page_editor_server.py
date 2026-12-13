# -*- coding: utf-8 -*-
"""页级编辑台（MVP）：本机网页里按页改文字/换图，另存为新 PPTX；可调 PowerPoint 放映看真实动效。

用法：
  python tools/page_editor_server.py --pptx <成品.pptx> [--port 8765]

只绑 127.0.0.1；不改原稿，保存走 safe_export（回执 + 备份）。
"""
from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from page_editor import apply, scan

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


class Handler(BaseHTTPRequestHandler):
    deck = None
    tmp = None
    lock = threading.Lock()
    render_lock = threading.Lock()   # PowerPoint COM 不能并发：预览渲染串行
    rendering = set()                # 正在后台渲染的页（'p03' 这种 key）
    busy = threading.Event()         # 有页操作在跑：后台预渲染暂停
    prefetch_active = False          # 是否已有一轮后台预渲染在跑
    stale_pages = set()              # 这些页的 PDF 已过期，必须单页重渲
    compose = None       # 组合模式状态（dict）或 None
    materials = None     # 素材索引（list）或 None
    workspace = None     # 工作区根（组合模式用）

    # ---------- 组合模式小工具 ----------
    def compose_dir(self):
        return Path(self.compose['deck']).parent if self.compose else None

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
        """页内容变了：清掉已渲染的预览，后台重渲染一轮。"""
        for pattern in ('p*.png', 't*.png'):
            for path in Path(self.tmp).glob(pattern):
                try:
                    path.unlink()
                except Exception:  # noqa: BLE001
                    pass
        try:  # 内容变了：PDF 也过期，下次重新导出
            (Path(self.tmp) / 'deck.pdf.stamp').unlink()
        except Exception:  # noqa: BLE001
            pass
        if self.prefetch_active:
            return
        self.prefetch_active = True

        def work():
            try:
                count = (deck_info(self.deck) or {}).get('pages', 0) if deck_info else 0
                prefetch_previews(Handler, self.deck, count)
            finally:
                Handler.prefetch_active = False

        threading.Thread(target=work, daemon=True).start()

    def snapshot(self):
        """快照：内容没变就跳；复制丢后台，绝不让请求等 30MB 的拷贝。"""
        if not self.compose:
            return
        snaps = self.compose_dir() / 'snapshots'
        snaps.mkdir(parents=True, exist_ok=True)
        keep = sorted(snaps.glob('*.pptx'))
        while len(keep) >= 20:            # 先删最旧的（快），再考虑复制
            try:
                keep.pop(0).unlink()
            except Exception:  # noqa: BLE001
                break
        deck = Path(self.compose['deck'])
        try:
            st = deck.stat()
        except Exception:  # noqa: BLE001
            return
        token = '%d-%d' % (int(st.st_mtime), st.st_size)
        stamp_file = snaps / 'last-token.txt'
        try:
            if stamp_file.exists() and stamp_file.read_text(encoding='ascii').strip() == token:
                return                    # 这份内容已经存过，别重复拷
        except Exception:  # noqa: BLE001
            pass
        try:
            stamp_file.write_text(token, encoding='ascii')
        except Exception:  # noqa: BLE001
            pass
        target = snaps / ('%s.pptx' % time.strftime('%H%M%S'))

        def work():
            try:
                shutil.copy2(deck, target)
            except Exception:  # noqa: BLE001
                pass

        threading.Thread(target=work, daemon=True).start()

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
            body = HTML.encode('utf-8')
            self.send_response(200)
            self.send_header('content-type', 'text/html; charset=utf-8')
            self.send_header('content-length', str(len(body)))
            self.end_headers()
            self._write(body)
            return
        if url.path == '/api/data':
            data = scan(self.deck)
            if self.compose is not None:
                data['compose'] = {
                    'runId': self.compose.get('runId'),
                    'mode': self.compose.get('mode'),
                    'pageCount': self.compose.get('pageCount', len(data.get('pages', []))),
                    'submitted': bool(self.compose.get('submittedAt')),
                    'palette': self.compose.get('palette') or '',
                    'effect': self.compose.get('effect') or '',
                }
            self.send_json(data)
            return
        if url.path == '/api/compose':
            self.send_json({'ok': True, 'compose': self.compose})
            return
        if url.path == '/api/render-status':
            done = len(list(Path(self.tmp).glob('p*.png')))
            total = int(getattr(self, 'total_pages', 0) or 0)
            self.send_json({'ok': True, 'done': done, 'total': total, 'busy': self.busy.is_set()})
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
            self.send_json({'ok': True, 'pages': pages, 'parts': parts, 'total': total})
            return
        if url.path == '/api/materials':
            self.send_json({'ok': True, 'materials': self.materials or []})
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
            out = Path(self.tmp) / ('p%02d.png' % page)
            if not out.exists():
                # 后台正在重渲：最多等 2 秒，拿不到锁就先给占位图，不阻塞请求
                got = self.render_lock.acquire(timeout=2.0)
                if not got:
                    body = placeholder_png()
                    self.send_response(200)
                    self.send_header('content-type', 'image/png')
                    self.send_header('x-pending', '1')
                    self.send_header('content-length', str(len(body)))
                    self.end_headers()
                    self._write(body)
                    return
                self.render_lock.release()
                if thumb:
                    self.kick_render(page)
                    body = placeholder_png()
                    self.send_response(200)
                    self.send_header('content-type', 'image/png')
                    self.send_header('content-length', str(len(body)))
                    self.end_headers()
                    self._write(body)
                    return
                if not self.ensure_render(page):
                    self.send_json({'ok': False, 'error': '这一页渲染失败'}, 500)
                    return
            if thumb:
                small = Path(self.tmp) / ('t%02d.png' % page)
                if not small.exists():
                    try:
                        from PIL import Image
                        image = Image.open(out)
                        ratio = 480 / image.width
                        image = image.resize((480, max(1, int(image.height * ratio))), Image.LANCZOS)
                        image.save(small, optimize=True)
                    except Exception:  # noqa: BLE001
                        small = out
                out = small
            body = out.read_bytes()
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
        if path not in ('/api/apply', '/api/page/insert', '/api/page/delete', '/api/page/move',
                        '/api/page/duplicate', '/api/submit', '/api/palette', '/api/images', '/api/box'):
            self.send_json({'ok': False, 'error': 'not found'}, 404)
            return
        length = int(self.headers.get('content-length', '0'))
        payload = json.loads(self.rfile.read(length).decode('utf-8') or '{}')
        if path == '/api/apply':
            out = Path(self.deck) if self.compose else Path(self.deck).with_name(Path(self.deck).stem + '.edited.pptx')
            try:
                with self.lock:
                    if self.compose:
                        self.snapshot()
                    result = apply(str(self.deck), payload, str(out), in_place=bool(self.compose))
                self.invalidate_previews()
                result['checks'] = self.run_checks(str(out))
                self.send_json({'ok': True, **result})
            except SystemExit as error:
                self.send_json({'ok': False, 'error': str(error)}, 400)
            except Exception as error:  # noqa: BLE001
                self.send_json({'ok': False, 'error': str(error)}, 500)
            return
        if self.compose is None:
            self.send_json({'ok': False, 'error': '当前是单文件编辑模式，没有组合状态'}, 400)
            return
        try:
            # 不再设置 busy：页操作和后台渲染互不等待（之前 busy 与渲染线程互等，/api/box 会挂死）
            # 只拿状态锁：COM/渲染锁交给后台，页操作拿不到锁会挂死（实测 /api/box 300s 超时）
            with self.lock:
                self.snapshot()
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
                    result = deck_insert(self.deck, source, pages,
                                         int(index) if index not in (None, '') else None)
                    inserted = int(result.get('inserted') or 0)
                    first = int(result.get('index') or (int(index or 0) + 1) or 1)
                    if inserted:
                        parts = self.compose.setdefault('parts', [])
                        parts.append({'name': material, 'from': first, 'to': first + inserted - 1})
                        self.compose['parts'] = parts
                elif path == '/api/page/delete':
                    result = deck_delete(self.deck, int(payload.get('page')))
                elif path == '/api/page/move':
                    result = deck_move(self.deck, int(payload.get('from')), int(payload.get('to')))
                elif path == '/api/page/duplicate':
                    result = deck_duplicate(self.deck, int(payload.get('page')),
                                            payload.get('index'))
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
                    self.stale_pages.add(page)
                    for pattern in ('p%02d.png' % page, 't%02d.png' % page):
                        try:
                            (Path(self.tmp) / pattern).unlink()
                        except Exception:  # noqa: BLE001
                            pass
                    def _rerender(target_page=page):
                        png = Path(self.tmp) / ('p%02d.png' % target_page)
                        try:
                            png.unlink()
                        except Exception:  # noqa: BLE001
                            pass
                        got = self.render_lock.acquire(timeout=30)
                        try:
                            subprocess.run([sys.executable, str(HERE / 'render_preview.py'), str(self.deck),
                                            str(self.tmp), str(target_page), '--force', '--no-compare'],
                                           capture_output=True, timeout=300)
                        except Exception:  # noqa: BLE001
                            pass
                        finally:
                            if got:
                                self.render_lock.release()
                        self.stale_pages.discard(target_page)

                    threading.Thread(target=_rerender, daemon=True).start()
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
                    self.invalidate_previews()
                    self.save_compose()
                    self.send_json({'ok': True, 'replaced': result['replaced'],
                                    'slots': result['slots'], 'images': len(files),
                                    'pages': result['pages']})
                    return
                elif path == '/api/palette':
                    name = str(payload.get('name') or '')
                    if not name:
                        raise ValueError('缺少配色名')
                    self.invalidate_previews()
                    proc = subprocess.run([sys.executable, str(HERE / 'free_kit.py'), 'recolor',
                                           str(self.workspace), self.deck, name, '--in-place'],
                                          capture_output=True, timeout=300)
                    if proc.returncode != 0:
                        raise RuntimeError((proc.stderr or proc.stdout).decode('utf-8', 'replace')[-400:])
                    self.compose['palette'] = name
                    self.invalidate_previews()
                    self.save_compose()
                    self.send_json({'ok': True, 'palette': name, 'raw': proc.stdout.decode('utf-8', 'replace')[-160:]})
                    return
                else:  # submit
                    self.compose['palette'] = str(payload.get('palette') or '')
                    self.compose['effect'] = str(payload.get('effect') or '')
                    self.compose['notes'] = str(payload.get('notes') or '')
                    self.compose['submittedAt'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
                    self.save_compose()
                    self.send_json({'ok': True, 'compose': self.compose})
                    return
                self.invalidate_previews()
                self.save_compose()
                self.send_json({'ok': True, **result, 'compose': {
                    'pageCount': self.compose.get('pageCount'),
                    'pages': self.compose.get('pages'),
                }})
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
    for name, meta in (data.get('materials') or {}).items():
        preview = Path(meta.get('previewDir') or '')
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
            'shotDir': str(meta.get('shotDir') or ''),
            'dir': str(folder),
        })
    order = {'开场': 0, '目录': 1, '内容': 2, '结尾': 3}
    items.sort(key=lambda row: (order.get(row['category'], 9), row['name']))
    return items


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
            while parent is not None:
                tag = parent.tag.split('}')[-1]
                if tag == 'sp':
                    name = parent.find('.//{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr')
                    label = '形状 %s' % (name.get('name') if name is not None else '')
                    break
                if tag == 'bg':
                    label = '背景图'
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
            refs.append({'rid': rid, 'label': label, 'offscreen': offscreen})
        pages.append({'page': index, 'slots': [row['label'] for row in refs], 'refs': refs})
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
    first = tmp / 'p01.png'
    if total and not first.exists():          # 先给首屏（约 4s），PDF 后面慢慢导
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
        handler_cls.prefetch_active = False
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
            target.write_bytes(pdf_png(pdf, page, 1280))
        except Exception:  # noqa: BLE001
            pass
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
            count = deck_info(str(deck)).get('pages', 0)
            Handler.prefetch_active = True
            threading.Thread(target=prefetch_previews, args=(Handler, deck, count), daemon=True).start()
        if not args.no_open:
            threading.Timer(0.3, lambda: webbrowser.open(url)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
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
        count = deck_info(str(deck)).get('pages', 0)
        threading.Thread(target=prefetch_previews, args=(Handler, deck, count), daemon=True).start()
    if not args.no_open:
        threading.Timer(0.3, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
