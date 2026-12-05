# -*- coding: utf-8 -*-
"""按清单核对成品：形状数量、文框组合、字号字体、导航贴边、图片填充。

用途：生成完先跑这个，回答“是不是按我选的样式/槽位做的”，而不是靠肉眼看预览。

用法：
  python tools/check_against_plan.py <成品.pptx> [--manifest <清单.json>] [--page 1]
  （不给 manifest 时取工作区 free/manifests 里最新的一份）

输出：控制台 ASCII 摘要 + JSON 明细（默认写到 %TEMP%\\dsh-plan-check.json）
退出码：0 全过；1 有 FAIL；2 参数/文件问题
"""
import argparse
import glob
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PX = 9525.0
TOL = 0.15  # 槽位重合度/宽高允许误差


def latest_manifest(workspace):
    files = sorted(glob.glob(os.path.join(workspace, 'free', 'manifests', 'material-manifest-*.json')), key=os.path.getmtime)
    return files[-1] if files else ''


def group_children(shapes):
    out = []
    for shape in shapes:
        out.append(shape)
        try:
            if shape.shape_type == 6:  # GROUP
                out.extend(group_children(shape.shapes))
        except Exception:
            pass
    return out


def count_descendants(shape, depth=0):
    """递归数组合里的形状总数（不含自身）。"""
    if shape is None or depth > 6:
        return 0
    try:
        if shape.shape_type != 6:
            return 0
        total = 0
        for child in shape.shapes:
            total += 1 + count_descendants(child, depth + 1)
        return total
    except Exception:
        return 0


def bbox(shape):
    try:
        return (shape.left / PX, shape.top / PX, shape.width / PX, shape.height / PX)
    except Exception:
        return None


def group_map(group):
    """组合把子坐标映射到父坐标：parent = off + (child - chOff) * (ext/chExt)。"""
    try:
        xfrm = group._element.grpSpPr.xfrm
        off, ext, ch_off, ch_ext = xfrm.off, xfrm.ext, xfrm.chOff, xfrm.chExt
        if None in (off, ext, ch_off, ch_ext):
            return None
        sx = (ext.cx / ch_ext.cx) if ch_ext.cx else 1.0
        sy = (ext.cy / ch_ext.cy) if ch_ext.cy else 1.0
        return (off.x, off.y, sx, sy, ch_off.x, ch_off.y)
    except Exception:
        return None


def iter_abs(shapes, base=None, depth=0):
    """遍历形状并给出幻灯片坐标下的 (shape, box)；组合子形状会按父级变换换算。"""
    if depth > 8:
        return
    for shape in shapes:
        left, top = float(shape.left), float(shape.top)
        width, height = float(shape.width), float(shape.height)
        if base is not None:
            ox, oy, sx, sy, cx, cy = base
            left = ox + (left - cx) * sx
            top = oy + (top - cy) * sy
            width *= sx
            height *= sy
        box = (left / PX, top / PX, width / PX, height / PX)
        yield shape, box
        if getattr(shape, 'shape_type', None) == 6:
            mapping = group_map(shape)
            child_base = None
            if mapping is not None:
                ox, oy, sx, sy, cx, cy = mapping
                if base is not None:
                    px, py, psx, psy, pcx, pcy = base
                    ox = px + (ox - pcx) * psx
                    oy = py + (oy - pcy) * psy
                    sx *= psx
                    sy *= psy
                child_base = (ox, oy, sx, sy, cx, cy)
            yield from iter_abs(shape.shapes, child_base, depth + 1)


def overlap_ratio(inner, outer):
    ix = max(0.0, min(inner[0] + inner[2], outer[0] + outer[2]) - max(inner[0], outer[0]))
    iy = max(0.0, min(inner[1] + inner[3], outer[1] + outer[3]) - max(inner[1], outer[1]))
    area = max(1.0, inner[2] * inner[3])
    return (ix * iy) / area


def text_sizes(shapes):
    sizes = []
    fonts = []
    for shape in shapes:
        if not getattr(shape, 'has_text_frame', False):
            continue
        for para in shape.text_frame.paragraphs:
            for run in para.runs:
                if run.font.size:
                    sizes.append(round(run.font.size.pt, 1))
                if run.font.name:
                    fonts.append(run.font.name)
    return sizes, fonts


def has_picture_fill(shape):
    """图片填充：图片形状是 p:blipFill，形状的图片填充是 a:blipFill，两种都算。"""
    try:
        if getattr(shape, 'shape_type', None) == 13:  # PICTURE
            return True
        xml = shape._element.xml
        return 'blipFill' in xml or '<a:blip ' in xml
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pptx')
    ap.add_argument('--manifest', default='')
    ap.add_argument('--page', type=int, default=1)
    ap.add_argument('--all', action='store_true', help='逐页核对整册（按清单页序）')
    ap.add_argument('--pages', default='', help='只核对这几页，逗号分隔（如 3,5,7-9）')
    args = ap.parse_args()

    pptx = Path(args.pptx)
    if not pptx.exists():
        print('pptx missing:', pptx)
        return 2

    if args.all or args.pages:
        from pptx import Presentation
        total = len(Presentation(str(pptx)).slides)
        if args.pages:
            wanted = []
            for part in args.pages.split(','):
                part = part.strip()
                if not part:
                    continue
                if '-' in part:
                    start, end = part.split('-', 1)
                    wanted.extend(range(int(start), int(end) + 1))
                else:
                    wanted.append(int(part))
            pages = [p for p in wanted if 1 <= p <= total]
        else:
            pages = list(range(1, total + 1))
        worst = 0
        for page in pages:
            code, log = run_page(pptx, args.manifest, page)
            head = [line for line in log.splitlines() if line.startswith('FAIL')]
            print('第 %d 页：%s' % (page, 'PASS' if code == 0 else ('FAIL ' + ', '.join(h.split()[1] for h in head))))
            for line in head:
                print('    ' + line)
            worst = max(worst, code)
        print('总页数:', total, '结果:', 'PASS' if worst == 0 else 'FAIL')
        return worst

    return run_page_verbose(pptx, args.manifest, args.page)


def run_page(pptx, manifest_arg, page):
    """跑单页核对（子进程调用自己），返回 (exitcode, log)。"""
    import subprocess
    cmd = [sys.executable, str(Path(__file__)), str(pptx), '--page', str(page)]
    if manifest_arg:
        cmd += ['--manifest', str(manifest_arg)]
    proc = subprocess.run(cmd, capture_output=True)
    return proc.returncode, (proc.stdout or b'').decode('utf-8', 'replace') + (proc.stderr or b'').decode('utf-8', 'replace')


def run_page_verbose(pptx, manifest_arg, page):
    ap_args = argparse.Namespace(pptx=str(pptx), manifest=manifest_arg, page=page)
    return _check(ap_args)


def _check(args):
    pptx = Path(args.pptx)
    workspace = str(Path(__file__).resolve().parent.parent.parent)
    manifest_path = args.manifest or latest_manifest(workspace)
    if not manifest_path or not os.path.exists(manifest_path):
        print('manifest missing:', manifest_path)
        return 2
    manifest = json.loads(Path(manifest_path).read_text(encoding='utf-8'))
    pages = manifest.get('buildPages') or []
    page = next((item for item in pages if int(item.get('index') or 0) == int(args.page)), None)
    if page is None:
        page = pages[args.page - 1] if len(pages) >= args.page else {}
    plan = page.get('slotPlan') or []

    from pptx import Presentation
    prs = Presentation(str(pptx))
    # 页序说明（build_page 生成）：章节页没有内容槽位，直接跳过结构检查；
    # 内容页以 sidecar 里的“实际槽位”为准（导航让位后内容会整体下移，和清单原始坐标不同）。
    sidecar = Path(str(pptx)[:-5] + '.pages.json')
    if sidecar.exists():
        try:
            meta = json.loads(sidecar.read_text(encoding='utf-8'))
            entry = next((row for row in meta.get('pages') or [] if int(row.get('slide') or 0) == int(args.page)), None)
            if entry and entry.get('type') and entry.get('type') != 'content':
                report = {'pptx': str(pptx), 'manifest': manifest_path, 'page': args.page, 'checks': []}
                report['checks'].append({'name': 'page_slots', 'ok': True,
                                         'detail': {'note': entry.get('type') + ' 页，跳过结构检查'}})
                out = Path(tempfile.gettempdir()) / 'dsh-plan-check.json'
                out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
                print('PASS page_slots     ' + json.dumps({'note': entry.get('type') + ' 页，跳过结构检查'}, ensure_ascii=True))
                print('report:', out)
                print('fail:', 0)
                return 0
            if entry and isinstance(entry.get('slotPlan'), list) and entry['slotPlan']:
                plan = entry['slotPlan']
        except Exception:
            pass
    slide = prs.slides[min(args.page, len(prs.slides)) - 1]
    shapes = list(slide.shapes)
    children = group_children(shapes)

    report = {'pptx': str(pptx), 'manifest': manifest_path, 'page': args.page, 'checks': []}

    def add(name, ok, detail):
        report['checks'].append({'name': name, 'ok': bool(ok), 'detail': detail})

    # 1) 图片填充数量 vs 图形框槽位数（该页没有这类槽位就跳过）
    image_slots = [s for s in plan if s.get('role') == '图形框']
    if not image_slots and not [s for s in plan if s.get('role') == '文框']:
        add('page_slots', True, {'note': '该页没有槽位（章节页/空页），跳过结构检查'})
    filled = [s for s in shapes if has_picture_fill(s)]
    if image_slots:
        add('image_frames',
        len(filled) >= len(image_slots) and bool(image_slots) or (not image_slots and not filled),
        {'slots': len(image_slots), 'filled': len(filled)})

    # 2) 文框：每个槽位里是否有一个“组合”盖住它（组合=从样式库复制来的典型结构）
    text_slots = [s for s in plan if s.get('role') == '文框']
    groups = [s for s in shapes if getattr(s, 'shape_type', None) == 6]
    matched = 0
    matched_shapes = []
    per_slot = []
    for slot in text_slots:
        rect = (slot['x'], slot['y'], slot['w'], slot['h'])
        hit = None
        for group in groups:
            box = bbox(group)
            if box and overlap_ratio(rect, box) >= 0.5:
                hit = group
                break
        per_slot.append({'slot': [round(v) for v in rect], 'group': bool(hit)})
        if hit:
            matched += 1
            matched_shapes.append(hit)
    if text_slots:
        add('textbox_groups', matched == len(text_slots),
            {'slots': len(text_slots), 'matched_groups': matched, 'detail': per_slot})

    # 2b) 结构：槽位里的组合，子形状数是否与样式库那个组合一致（一致才说明是“复制”的，不是自绘）
    style = None
    for part in page.get('parts') or []:
        if part.get('kind') == 'textbox' and part.get('style'):
            style = part['style']
            break
    if style and style.get('sourcePptx') and style.get('page') and text_slots:
        try:
            from pptx import Presentation as _Prs
            deck = _Prs(str(style['sourcePptx']))
            src_slide = deck.slides[int(style['page']) - 1]
            src_groups = [s for s in src_slide.shapes if getattr(s, 'shape_type', None) == 6]
            src_group = None
            if style.get('shapeName'):
                src_group = next((s for s in src_groups if s.name == style['shapeName']), None)
            if src_group is None and len(src_groups) == 1:
                src_group = src_groups[0]
            want_children = count_descendants(src_group) if src_group is not None else None
            got_children = []
            for slot in text_slots:
                rect = (slot['x'], slot['y'], slot['w'], slot['h'])
                for group in groups:
                    box = bbox(group)
                    if box and overlap_ratio(rect, box) >= 0.5:
                        got_children.append(count_descendants(group))
                        break
            add('textbox_structure',
                want_children is not None and bool(got_children) and all(c == want_children for c in got_children),
                {'stylePage': style.get('page'), 'wantChildren': want_children, 'gotChildren': got_children})
        except Exception as exc:  # noqa: BLE001
            add('textbox_structure', False, {'error': str(exc)})

    # 3) 字号/字体：文框槽位范围内的文本
    defaults = None
    for part in page.get('parts') or []:
        if part.get('kind') == 'textbox':
            defaults = part.get('defaults')
            break
    in_slots = []
    if text_slots:
        # 正文有两类：①样式组合里的直接文本框（复制样式时）②覆盖在槽位上的独立文本框（A1 方案）
        for group in matched_shapes:
            in_slots.extend([child for child in group.shapes if getattr(child, 'has_text_frame', False)])
        rects = [(s['x'], s['y'], s['w'], s['h']) for s in text_slots]
        for shape, box in iter_abs(shapes):
            if not box or not getattr(shape, 'has_text_frame', False):
                continue
            if any(shape is existing for existing in in_slots):
                continue
            if any(overlap_ratio(box, rect) >= 0.5 for rect in rects):
                in_slots.append(shape)
    sizes, fonts = text_sizes(in_slots)
    want_size = (defaults or {}).get('sizePt')
    want_font = (defaults or {}).get('font')
    size_ok = bool(sizes) and want_size is not None and all(abs(s - want_size) <= 0.6 for s in sizes)
    font_ok = bool(fonts) and (not want_font or all(f == want_font for f in fonts))
    if text_slots:
        add('text_size', size_ok, {'want': want_size, 'got': sorted(set(sizes))})
        add('text_font', font_ok, {'want': want_font, 'got': sorted(set(fonts))})

    # 4) 导航：宽度拉满 1280、贴顶/贴左、厚度 ≥72
    nav_slots = [s for s in plan if s.get('role') == '导航']
    nav_shapes = [s for s in shapes if (bbox(s) or [0, 0, 0, 0])[2] >= 1200 or (bbox(s) or [0, 0, 0, 0])[3] >= 640]
    if nav_slots:
        slot = nav_slots[0]
        horizontal = float(slot.get('w') or 0) >= float(slot.get('h') or 0)
        best = None
        for shape in nav_shapes:
            box = bbox(shape)
            if not box:
                continue
            if horizontal and box[2] >= 1200:
                best = box
                break
            if not horizontal and box[3] >= 640:
                best = box
                break
        ok = bool(best) and (round(best[2]) >= 1270 if horizontal else round(best[3]) >= 710)
        add('nav_full_bleed', ok, {'slot': [round(float(slot.get(k) or 0)) for k in ('x', 'y', 'w', 'h')], 'found': [round(v) for v in best] if best else None})

    out = Path(tempfile.gettempdir()) / 'dsh-plan-check.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')

    fails = [c for c in report['checks'] if not c['ok']]
    for check in report['checks']:
        print('%-4s %-16s %s' % ('PASS' if check['ok'] else 'FAIL', check['name'], json.dumps(check['detail'], ensure_ascii=True)))
    print('report:', out)
    print('fail:', len(fails))
    return 0 if not fails else 1


if __name__ == '__main__':
    raise SystemExit(main())
