# -*- coding: utf-8 -*-
"""页级编辑台（MVP）：本机网页里按页改文字/换图，另存为新 PPTX；可调 PowerPoint 放映看真实动效。

用法：
  python tools/page_editor_server.py --pptx <成品.pptx> [--port 8765]

只绑 127.0.0.1；不改原稿，保存走 safe_export（回执 + 备份）。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from page_editor import apply, scan

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

HERE = Path(__file__).resolve().parent
HTML = (HERE / 'page_editor.html').read_text(encoding='utf-8')


class Handler(BaseHTTPRequestHandler):
    deck = None
    tmp = None
    lock = threading.Lock()

    def log_message(self, *args):  # 静音
        pass

    def send_json(self, payload, code=200):
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('content-type', 'application/json; charset=utf-8')
        self.send_header('content-length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == '/':
            body = HTML.encode('utf-8')
            self.send_response(200)
            self.send_header('content-type', 'text/html; charset=utf-8')
            self.send_header('content-length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if url.path == '/api/data':
            self.send_json(scan(self.deck))
            return
        if url.path == '/api/preview':
            query = parse_qs(url.query)
            page = int(query.get('page', ['1'])[0])
            thumb = query.get('thumb', ['0'])[0] == '1'
            out = Path(self.tmp) / ('p%02d.png' % page)
            if not out.exists():
                proc = subprocess.run([sys.executable, str(HERE / 'render_preview.py'), str(self.deck),
                                       str(self.tmp), str(page), '--force'], capture_output=True)
                if proc.returncode != 0:
                    self.send_json({'ok': False, 'error': proc.stderr.decode('utf-8', 'replace')[-400:]}, 500)
                    return
            if thumb:
                small = Path(self.tmp) / ('t%02d.png' % page)
                if not small.exists():
                    try:
                        from PIL import Image
                        image = Image.open(out)
                        ratio = 320 / image.width
                        image = image.resize((320, max(1, int(image.height * ratio))), Image.LANCZOS)
                        image.save(small, optimize=True)
                    except Exception:  # noqa: BLE001
                        small = out
                out = small
            body = out.read_bytes()
            self.send_response(200)
            self.send_header('content-type', 'image/png')
            self.send_header('content-length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if url.path == '/api/show':
            page = int(parse_qs(url.query).get('page', ['1'])[0])
            self.send_json(show_slideshow(self.deck, page))
            return
        self.send_json({'ok': False, 'error': 'not found'}, 404)

    def do_POST(self):
        if urlparse(self.path).path != '/api/apply':
            self.send_json({'ok': False, 'error': 'not found'}, 404)
            return
        length = int(self.headers.get('content-length', '0'))
        ops = json.loads(self.rfile.read(length).decode('utf-8'))
        out = Path(self.deck).with_name(Path(self.deck).stem + '.edited.pptx')
        try:
            with self.lock:
                result = apply(str(self.deck), ops, str(out))
            result['checks'] = self.run_checks(str(out))
            self.send_json({'ok': True, **result})
        except SystemExit as error:
            self.send_json({'ok': False, 'error': str(error)}, 400)
        except Exception as error:  # noqa: BLE001
            self.send_json({'ok': False, 'error': str(error)}, 500)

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


def main() -> int:
    parser = argparse.ArgumentParser(description='页级编辑台（MVP）')
    parser.add_argument('--pptx', required=True)
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--no-open', action='store_true')
    args = parser.parse_args()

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

    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    port = server.server_address[1]
    url = 'http://127.0.0.1:%d/' % port
    print('页级编辑台：%s' % url)
    print('文件：%s' % deck)
    if not args.no_open:
        threading.Timer(0.3, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
