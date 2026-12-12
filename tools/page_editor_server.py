# -*- coding: utf-8 -*-
"""页级编辑台（MVP）：本机网页里按页改文字/换图，另存为新 PPTX；可调 PowerPoint 放映看真实动效。

用法：
  python tools/page_editor_server.py --pptx <成品.pptx> [--port 8765]

只绑 127.0.0.1；不改原稿，保存走 safe_export（回执 + 备份）。
"""
from __future__ import annotations

import argparse
import json
import mimetypes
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
HTML = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>页级编辑台</title>
<style>
body{font:14px/1.5 "Microsoft YaHei",sans-serif;margin:0;background:#f4f6f9;color:#1c2430}
header{background:#163a6b;color:#fff;padding:12px 18px;display:flex;gap:14px;align-items:center}
header b{font-size:16px} header span{opacity:.8;font-size:12px}
main{display:grid;grid-template-columns:260px 1fr;gap:16px;padding:16px;height:calc(100vh - 56px);box-sizing:border-box}
aside{overflow:auto;background:#fff;border-radius:10px;padding:10px}
aside button{display:block;width:100%;text-align:left;margin:3px 0;padding:7px 9px;border:1px solid #dbe3ee;background:#fff;border-radius:7px;cursor:pointer}
aside button.on{background:#e8f0fb;border-color:#1d5fa7;font-weight:600}
section{overflow:auto;background:#fff;border-radius:10px;padding:16px}
.row{margin:10px 0;padding:10px;border:1px solid #e3e8f0;border-radius:8px}
.row label{display:block;font-size:12px;color:#667;margin-bottom:4px}
.row input[type=text]{width:100%;box-sizing:border-box;padding:7px 9px;border:1px solid #cfd8e6;border-radius:6px}
.row textarea{width:100%;box-sizing:border-box;padding:7px 9px;border:1px solid #cfd8e6;border-radius:6px;font:inherit;min-height:56px;resize:vertical}
.row .thumb{max-height:72px;border-radius:6px;border:1px solid #dbe3ee;margin-top:6px;display:none}
.row.drag{outline:2px dashed #1d5fa7;background:#f2f7ff}
.row .meta{font-size:11px;color:#889;margin-top:3px}
.pic{display:flex;gap:8px;align-items:center}
.pic input{flex:1}
button.primary{background:#1d5fa7;color:#fff;border:0;border-radius:7px;padding:9px 16px;cursor:pointer}
button.ghost{background:#fff;border:1px solid #cfd8e6;border-radius:7px;padding:9px 14px;cursor:pointer}
.bar{display:flex;gap:10px;align-items:center;margin-bottom:12px}
#shot{max-width:100%;border:1px solid #dbe3ee;border-radius:8px;margin-top:8px}
#msg{white-space:pre-wrap;font-size:12px;color:#245}
</style></head><body>
<header><b>页级编辑台</b><span id="file"></span><span style="margin-left:auto">只改内容，不动动画/版式</span></header>
<main>
<aside id="pages"></aside>
<section>
  <div class="bar">
    <button class="primary" id="save">保存为新文件</button>
    <button class="ghost" id="undo">撤销未保存修改</button>
    <button class="ghost" id="show">在 PowerPoint 中放映本页</button>
    <span id="msg"></span>
  </div>
  <div id="editor"></div>
  <img id="shot" alt="预览">
</section>
</main>
<script>
let data = null, page = 1;
const $ = (id) => document.getElementById(id);
const q = new URLSearchParams(location.search);
async function load() {
  const res = await fetch('/api/data');
  data = await res.json();
  $('file').textContent = data.file;
  const pages = $('pages'); pages.innerHTML = '';
  data.pages.forEach((p) => {
    const b = document.createElement('button');
    b.textContent = `第 ${p.page} 页 · 文字 ${p.shapes.filter(s=>s.kind==='text').length} / 图 ${p.shapes.filter(s=>s.kind==='image').length}`;
    b.onclick = () => showPage(p.page);
    b.dataset.page = p.page; pages.appendChild(b);
  });
  showPage(1);
}
function showPage(n) {
  page = n;
  document.querySelectorAll('#pages button').forEach((b) => b.classList.toggle('on', Number(b.dataset.page) === n));
  const p = data.pages.find((x) => x.page === n);
  const box = $('editor'); box.innerHTML = '';
  p.shapes.forEach((s, i) => {
    const row = document.createElement('div'); row.className = 'row';
    const label = document.createElement('label');
    label.textContent = (s.kind === 'text' ? '文字' : '图片') + ' · ' + s.shape + (s.fontPt ? ` · ${s.fontPt}pt` : '');
    row.appendChild(label);
    if (s.kind === 'text') {
      const input = document.createElement('textarea'); input.value = s.text;
      input.dataset.page = n; input.dataset.shape = s.shape; input.dataset.kind = 'text';
      row.appendChild(input);
    } else {
      const wrap = document.createElement('div'); wrap.className = 'pic';
      const file = document.createElement('input'); file.type = 'file'; file.accept = 'image/*';
      file.dataset.page = n; file.dataset.shape = s.shape; file.dataset.kind = 'image';
      const thumb = document.createElement('img'); thumb.className = 'thumb';
      const accept = (f) => {
        if (!f) return;
        const reader = new FileReader();
        reader.onload = () => { file.dataset.data = reader.result; file.dataset.name = f.name; thumb.src = reader.result; thumb.style.display = 'block'; };
        reader.readAsDataURL(f);
      };
      file.onchange = () => accept(file.files[0]);
      row.ondragover = (event) => { event.preventDefault(); row.classList.add('drag'); };
      row.ondragleave = () => row.classList.remove('drag');
      row.ondrop = (event) => { event.preventDefault(); row.classList.remove('drag'); accept(event.dataTransfer.files[0]); };
      wrap.appendChild(file); row.appendChild(wrap); row.appendChild(thumb);
    }
    const meta = document.createElement('div'); meta.className = 'meta';
    meta.textContent = `框位置 ${s.boxPt.slice(0,2).join(',')} · 尺寸 ${s.boxPt.slice(2).join('×')}pt`;
    row.appendChild(meta); box.appendChild(row);
  });
  $('shot').src = '/api/preview?page=' + n + '&t=' + Date.now();
}
$('save').onclick = async () => {
  const text = [], images = [];
  document.querySelectorAll('#editor textarea[data-kind=text]').forEach((el) => {
    const p = data.pages.find((x) => x.page === Number(el.dataset.page));
    const origin = p.shapes.find((s) => s.shape === el.dataset.shape);
    if (origin && el.value !== origin.text) text.push({page: Number(el.dataset.page), shape: el.dataset.shape, text: el.value});
  });
  document.querySelectorAll('#editor input[data-kind=image]').forEach((el) => {
    if (el.dataset.data) images.push({page: Number(el.dataset.page), shape: el.dataset.shape, data: el.dataset.data, name: el.dataset.name});
  });
  $('msg').textContent = '保存中…';
  const res = await fetch('/api/apply', {method:'POST', headers:{'content-type':'application/json'}, body: JSON.stringify({text, images})});
  const out = await res.json();
  if (out.ok) {
    const c = out.checks || {};
    const notes = [
      c.residue ? `残留 HIGH ${c.residue.high || 0}` : '',
      c.fit ? `溢出 FAIL ${c.fit.fail || 0}` : '',
    ].filter(Boolean).join(' / ');
    $('msg').textContent = '已保存：' + out.file + (notes ? `（${notes}）` : '');
    await load(); showPage(page);
  } else {
    $('msg').textContent = '失败：' + out.error;
  }
};
$('undo').onclick = async () => { await load(); showPage(page); $('msg').textContent = '已撤销未保存修改'; };
$('show').onclick = async () => {
  $('msg').textContent = '正在打开 PowerPoint…';
  const res = await fetch('/api/show?page=' + page);
  const out = await res.json();
  $('msg').textContent = out.ok ? out.message : ('失败：' + out.error);
};
load();
</script></body></html>'''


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
            page = int(parse_qs(url.query).get('page', ['1'])[0])
            out = Path(self.tmp) / ('p%02d.png' % page)
            if not out.exists():
                proc = subprocess.run([sys.executable, str(HERE / 'render_preview.py'), str(self.deck),
                                       str(self.tmp), str(page), '--force'], capture_output=True)
                if proc.returncode != 0:
                    self.send_json({'ok': False, 'error': proc.stderr.decode('utf-8', 'replace')[-400:]}, 500)
                    return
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
