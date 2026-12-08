# -*- coding: utf-8 -*-
"""全量检查 文框/标题/导航 样式素材：编号↔分页、组合/形状、bbox、预览图、字体字号行距。

用法：python tools/audit_text_styles.py [--json OUT]
输出：控制台只打印计数；明细写入 JSON（UTF-8），便于排查。
"""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

LIB = Path(os.environ.get('PPT_EFFECTS_LIB') or r'D:\DSH效果库\ppt-effects')
TEXT = LIB / 'text-tools'
KINDS = [
    ('textbox', '文框', '文框-分页-52.pptx'),
    ('title', '标题', '标题-分页-100.pptx'),
    ('nav', '导航', '导航-分页-40.pptx'),
]
TOL = 0.02  # bbox 宽高允许 2% 误差


def style_number(style_id):
    digits = ''.join(ch for ch in str(style_id or '') if ch.isdigit())
    return int(digits) if digits else 0


def resolve_preview(kind_dir, item):
    """styles.json 的 preview 可能是相对路径、历史绝对路径或缺失；统一兜底到 preview-split/<id>.jpg。"""
    raw = str(item.get('preview') or '').strip()
    if not raw:
        return None
    direct = Path(raw) if Path(raw).is_absolute() else kind_dir / raw
    if direct.exists():
        return direct
    for folder in ('preview-split', 'preview'):
        for ext in ('.jpg', '.png'):
            fallback = kind_dir / folder / (str(item.get('id') or '') + ext)
            if fallback.exists():
                return fallback
    return direct


def audit_kind(key, label, deck_name):
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    styles_path = TEXT / key / 'styles.json'
    deck_path = TEXT / key / 'reference' / deck_name
    result = {
        'kind': key,
        'label': label,
        'styles': 0,
        'pages': 0,
        'fail': [],
        'warn': [],
        'noPreview': 0,
        'stalePreview': 0,
        'noFont': 0,
        'noSize': 0,
        'noSpacing': 0,
    }
    if not styles_path.exists():
        result['fail'].append({'code': 'styles_missing', 'path': str(styles_path)})
        return result
    if not deck_path.exists():
        result['fail'].append({'code': 'deck_missing', 'path': str(deck_path)})
        return result

    styles = json.loads(styles_path.read_text(encoding='utf-8'))
    prs = Presentation(str(deck_path))
    result['styles'] = len(styles)
    result['pages'] = len(prs.slides)
    if len(styles) != len(prs.slides):
        result['warn'].append({'code': 'count_mismatch', 'styles': len(styles), 'pages': len(prs.slides)})

    for item in styles:
        sid = item.get('id') or ''
        num = style_number(sid)
        entry = {'id': sid, 'page': num}
        if not (1 <= num <= len(prs.slides)):
            entry['code'] = 'page_out_of_range'
            result['fail'].append(entry)
            continue

        slide = prs.slides[num - 1]
        shapes = list(slide.shapes)
        w = int(item.get('width') or 0)
        h = int(item.get('height') or 0)

        if key in ('textbox', 'title'):
            groups = [s for s in shapes if s.shape_type == MSO_SHAPE_TYPE.GROUP]
            if len(groups) != 1:
                entry['code'] = 'group_count'
                entry['groups'] = len(groups)
                entry['shapes'] = len(shapes)
                result['fail'].append(entry)
            else:
                g = groups[0]
                entry['shapeName'] = g.name
                if abs(int(g.width) - w) > w * TOL or abs(int(g.height) - h) > h * TOL:
                    entry['code'] = 'bbox_mismatch'
                    entry['expected'] = [w, h]
                    entry['actual'] = [int(g.width), int(g.height)]
                    result['fail'].append(entry)
                if item.get('name') and g.name != item.get('name'):
                    result['warn'].append({'code': 'shape_name_differs', 'id': sid, 'stylesJson': item.get('name'), 'deck': g.name})
        else:
            if len(shapes) < 3:
                entry['code'] = 'too_few_shapes'
                entry['shapes'] = len(shapes)
                result['fail'].append(entry)
            left = min(int(s.left) for s in shapes)
            top = min(int(s.top) for s in shapes)
            right = max(int(s.left) + int(s.width) for s in shapes)
            bottom = max(int(s.top) + int(s.height) for s in shapes)
            bbox_w, bbox_h = right - left, bottom - top
            entry['bbox'] = [bbox_w, bbox_h]
            if w and h and (abs(bbox_w - w) > w * TOL or abs(bbox_h - h) > h * TOL):
                result['warn'].append({'code': 'nav_bbox_differs', 'id': sid, 'stylesJson': [w, h], 'deckUnion': [bbox_w, bbox_h]})

        preview = item.get('preview') or ''
        preview_path = resolve_preview(TEXT / key, item)
        if preview_path is None or not preview_path.exists():
            result['noPreview'] += 1
            result['fail'].append({'id': sid, 'code': 'preview_missing', 'preview': preview})
        elif preview:
            expected = Path(preview) if Path(preview).is_absolute() else (TEXT / key / preview)
            if preview_path != expected:
                result['stalePreview'] += 1
        if not (item.get('font') or '').strip():
            result['noFont'] += 1
        if not item.get('sizePt'):
            result['noSize'] += 1
        if item.get('lineSpacing') in (None, ''):
            result['noSpacing'] += 1

    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', default='')
    args = ap.parse_args()
    report = {'library': str(LIB), 'kinds': []}
    for key, label, deck in KINDS:
        try:
            report['kinds'].append(audit_kind(key, label, deck))
        except Exception as exc:  # noqa: BLE001
            report['kinds'].append({'kind': key, 'label': label, 'fail': [{'code': 'exception', 'message': str(exc)}]})

    out = Path(args.json) if args.json else (Path(tempfile.gettempdir()) / 'dsh-style-audit.json')
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')

    total_fail = 0
    for row in report['kinds']:
        total_fail += len(row.get('fail') or [])
        print('%-9s styles=%-4s pages=%-4s fail=%-3s warn=%-3s noPreview=%-3s stalePreview=%-3s noFont=%-3s noSize=%-3s noSpacing=%-3s'
              % (row.get('kind'), row.get('styles'), row.get('pages'), len(row.get('fail') or []),
                 len(row.get('warn') or []), row.get('noPreview'), row.get('stalePreview'), row.get('noFont'),
                 row.get('noSize'), row.get('noSpacing')))
    print('report:', out)
    print('total_fail:', total_fail)
    return 0 if total_fail == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
