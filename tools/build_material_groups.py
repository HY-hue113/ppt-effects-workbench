# -*- coding: utf-8 -*-
"""为切片素材生成图片分组草稿（同媒体哈希 = 同一张图）。

输出到工作区 free/material-groups/<素材名>.json，供审核后再写入素材目录。
"""
import hashlib
import json
import os
import sys
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.oxml.ns import qn

P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'

MATS = Path(r'D:/DSH效果库/ppt-effects/effects/_materials')
OUT = Path(os.environ.get('DSH_WORKSPACE') or str(Path.home() / 'Documents/deepseek-harness/default-workspace')) / 'free' / 'material-groups'


def media_key(slide, rid):
    try:
        part = slide.part.related_part(rid)
        blob = part.blob
        return hashlib.sha1(blob).hexdigest()[:12], part.partname
    except Exception:
        return rid, None


def slots_of(slide, page):
    out = []
    root = slide._element
    bg_key = ''
    bg_part = ''
    bg = root.find('.//' + qn('p:bg'))
    if bg is not None:
        for blip in bg.iter(qn('a:blip')):
            rid = blip.get(qn('r:embed'))
            if rid:
                key, part = media_key(slide, rid)
                bg_key, bg_part = key, str(part)
                out.append({'page': page, 'carrier': 'bg', 'shape': '', 'order': len(out), 'key': key, 'part': str(part)})
    for pic in root.iter(qn('p:pic')):
        blip = pic.find('.//' + qn('a:blip'))
        if blip is None:
            continue
        rid = blip.get(qn('r:embed'))
        name = ''
        c_nv = pic.find('.//' + qn('p:cNvPr'))
        if c_nv is not None:
            name = c_nv.get('name', '')
        key, part = media_key(slide, rid) if rid else ('', None)
        out.append({'page': page, 'carrier': 'pic', 'shape': name, 'order': len(out), 'key': key, 'part': str(part)})
    for shape in root.iter(qn('p:sp')):
        if shape.get('useBgFill') == '1':
            # 形状用「幻灯片背景填充」：没有自己的图片，跟本页背景同源
            c_nv = shape.find('.//' + qn('p:sp') + '/../..')  # 占位，下面取自己
            c_nv = shape.find('.//' + qn('p:cNvPr'))
            name = c_nv.get('name', '') if c_nv is not None else ''
            out.append({'page': page, 'carrier': 'bgFill', 'shape': name, 'order': len(out),
                        'key': bg_key, 'part': bg_part})
            continue
        fill = shape.find('.//' + qn('a:blipFill'))
        if fill is None:
            continue
        blip = fill.find('.//' + qn('a:blip'))
        if blip is None:
            continue
        rid = blip.get(qn('r:embed'))
        c_nv = shape.find('.//' + qn('p:cNvPr'))
        name = c_nv.get('name', '') if c_nv is not None else ''
        key, part = media_key(slide, rid) if rid else ('', None)
        out.append({'page': page, 'carrier': 'fill', 'shape': name, 'order': len(out), 'key': key, 'part': str(part)})
    # 组合级图片填充（grpSpPr 里的 blipFill）——之前漏了：内容-环形转盘 p11 的三个组合就是这种
    for group in root.iter(qn('p:grpSp')):
        grp_pr = group.find(qn('p:grpSpPr'))
        if grp_pr is None:
            continue
        fill = grp_pr.find(qn('a:blipFill'))
        if fill is None:
            continue
        blip = fill.find('.//' + qn('a:blip'))
        if blip is None:
            continue
        rid = blip.get(qn('r:embed'))
        c_nv = group.find('.//' + qn('p:cNvPr'))
        name = c_nv.get('name', '') if c_nv is not None else ''
        key, part = media_key(slide, rid) if rid else ('', None)
        out.append({'page': page, 'carrier': 'pic', 'shape': name, 'order': len(out),
                    'key': key, 'part': str(part)})
    return out


def build(folder):
    src = folder / 'source.pptx'
    if not src.is_file():
        return None
    prs = Presentation(str(src))
    groups = {}
    for page, slide in enumerate(prs.slides, start=1):
        for slot in slots_of(slide, page):
            if not slot['key']:
                continue
            groups.setdefault(slot['key'], []).append(slot)
    items = []
    for number, (key, slots) in enumerate(sorted(groups.items()), start=1):
        names = ' '.join(s['shape'] for s in slots).lower()
        decoration = any(word in names for word in ('logo', '遮罩', '纹理', '光', '线', '背景板'))
        parts = sorted({s['part'] for s in slots if s['part']})
        items.append({
            'id': 'img-%d' % number,
            'media': parts[0] if parts else key,
            'variants': [p.rsplit('/', 1)[-1] for p in parts],
            'replaceable': 'decoration' if decoration else 'photo',
            'slots': [{'page': s['page'], 'carrier': s['carrier'], 'shape': s['shape'], 'order': s['order']} for s in slots],
        })
    return {'version': 1, 'reference': 'source.pptx', 'groups': items}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for folder in sorted(p for p in MATS.iterdir() if p.is_dir()):
        data = build(folder)
        if data is None:
            continue
        (OUT / (folder.name + '.json')).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
        slots = sum(len(g['slots']) for g in data['groups'])
        rows.append((folder.name, len(data['groups']), slots))
    print('| 素材 | 组 | 槽位 |')
    print('|---|---|---|')
    for row in rows:
        print('| %s | %d | %d |' % row)
    print('materials', len(rows), 'groups', sum(r[1] for r in rows), 'slots', sum(r[2] for r in rows))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
