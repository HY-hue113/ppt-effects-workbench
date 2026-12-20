# -*- coding: utf-8 -*-
"""只读审计：从参考件抽取「媒体 → 槽位（页/承载/形状名）」，生成 image-groups 草稿。

原则（2026-11-28 与用户确认）：
  1. 同媒体 = 同一张图；不同媒体 = 不同图 —— 但如果两张媒体画面上是同一张（重新编码/模糊/清晰版），
     用低分辨率模糊比对合并为一组（variants 记录变体），典型：013 背景模糊版 + 前景清晰版。
  2. 背景填充 p:bg → carrier=bg；形状 useBgFill → carrier=bgFill（归本页背景组）；
     形状自己的图片填充 → fill；插入图片 → pic。
  3. 有多个参考件的效果（如 002 短版/长版）分别生成 `<effect>@<参考件名>.json`。

只读，不修改任何 pptx。
"""
import os
import json
import re
import zipfile
from pathlib import Path
from workbench_paths import resolve_lib

import numpy as np
from lxml import etree
from PIL import Image, ImageFilter

LIB = resolve_lib('effects')
WS = Path(os.environ.get('DSH_WORKSPACE') or str(Path.home() / 'Documents/deepseek-harness/default-workspace'))
OUT = WS / 'free' / 'image-groups'
OVERRIDES = OUT / '_overrides.json'
THRESHOLD_STRICT = 0.1  # 只合并"同一张图重新编码/轻微处理"级别；其余靠 overrides 显式声明

P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'


def tag(local, ns=P):
    return '{%s}%s' % (ns, local)


def rels_map(archive, name):
    if name not in archive.namelist():
        return {}
    data = archive.read(name).decode('utf-8')
    return {m.group(1): m.group(2) for m in re.finditer(r'Id="([^"]+)"[^>]*Target="([^"]+)"', data)}


def ordered_slides(archive):
    pres = etree.fromstring(archive.read('ppt/presentation.xml'))
    rels = rels_map(archive, 'ppt/_rels/presentation.xml.rels')
    out = []
    for sld in pres.iter(tag('sldId')):
        target = rels.get(sld.get(tag('id', R)), '')
        if target:
            out.append('ppt/' + target.replace('../', ''))
    return out


def signature(archive, media):
    try:
        name = media if media in archive.namelist() else 'ppt/' + media.lstrip('/')
        image = Image.open(__import__('io').BytesIO(archive.read(name))).convert('L')
        image = image.resize((64, 36)).filter(ImageFilter.GaussianBlur(3))
        return np.asarray(image, dtype=float)
    except Exception:
        return None


def slot_of(blip):
    carrier = 'pic'
    shape = ''
    node = blip
    while node is not None:
        local = etree.QName(node).localname
        parent = node.getparent()
        if parent is not None and etree.QName(parent).localname == 'bg':
            carrier = 'bg'
        if local in ('sp', 'pic'):
            carrier = 'pic' if local == 'pic' else 'fill'
            c_nv = node.find('.//' + tag('cNvPr'))
            shape = c_nv.get('name', '') if c_nv is not None else ''
            break
        node = parent
    return carrier, shape


def audit(deck: Path, overrides=None, effect='', skip_name_check=False) -> dict:
    groups = {}
    warnings = []
    signatures = {}
    with zipfile.ZipFile(deck) as archive:
        slides = ordered_slides(archive)
        for index, slide in enumerate(slides, start=1):
            if slide not in archive.namelist():
                continue
            rels = rels_map(archive, 'ppt/slides/_rels/' + Path(slide).name + '.rels')
            root = etree.fromstring(archive.read(slide))
            page_bg = None
            for blip in root.iter(tag('blip', A)):
                target = rels.get(blip.get(tag('embed', R)), '')
                if 'media/' not in target:
                    continue
                key = target.replace('..', '').lstrip('/')
                carrier, shape = slot_of(blip)
                groups.setdefault(key, []).append({'page': index, 'carrier': carrier, 'shape': shape})
                if carrier == 'bg':
                    page_bg = key
                if key not in signatures:
                    signatures[key] = signature(archive, key)
            for shape_node in root.iter(tag('sp')):
                if (shape_node.get('useBgFill') or '').lower() not in ('1', 'true'):
                    continue
                c_nv = shape_node.find('.//' + tag('cNvPr'))
                shape = c_nv.get('name', '') if c_nv is not None else ''
                if page_bg:
                    groups[page_bg].append({'page': index, 'carrier': 'bgFill', 'shape': shape})

    # 同名对象一致性检查：同名 = 同一张图
    name_media = {}
    for media, slots in groups.items():
        for slot in slots:
            if slot.get('carrier') == 'bgFill':
                # useBgFill 形状没有自己的图，显示的是本页背景；同名跨页对应不同背景是正常的
                continue
            shape = (slot.get('shape') or '').strip()
            if shape:
                name_media.setdefault(shape, set()).add(media)
    if not skip_name_check:
        for shape, medias in name_media.items():
            if len(medias) > 1:
                warnings.append('同名对象「%s」对应多个媒体：%s（应改为同一张）' % (shape, sorted(medias)))

    # 合并：严格阈值自动合并 + overrides 显式声明的变体对
    explicit = set()
    rule = (overrides or {}).get(effect) or {}
    for pair in (rule.get('mergeVariants') or []):
        if len(pair) == 2:
            explicit.add(tuple(sorted(pair)))
    keys = list(groups)
    parent = {key: key for key in keys}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    pairs = []
    suspicious = []
    for i, first in enumerate(keys):
        for second in keys[i + 1:]:
            a, b = signatures.get(first), signatures.get(second)
            if a is None or b is None:
                continue
            diff = float(np.abs(a - b).mean())
            pair = tuple(sorted((first.split('/')[-1], second.split('/')[-1])))
            if diff <= 1.5 or pair in explicit:
                suspicious.append((first.split('/')[-1], second.split('/')[-1], round(diff, 2)))
            if pair in explicit:
                pairs.append((first, second, round(diff, 2)))
                parent[find(first)] = find(second)
    merged = {}
    for key in keys:
        merged.setdefault(find(key), []).extend(groups[key])

    items = []
    for number, (root_key, slots) in enumerate(sorted(merged.items()), start=1):
        variants = sorted({key.split('/')[-1] for key in keys if find(key) == root_key})
        names_text = ' '.join(slot['shape'] for slot in slots).lower()
        decoration = any(word in names_text for word in ('logo', '遮罩', '纹理', '光', '线', '背景板'))
        items.append({
            'id': 'img-%d' % number,
            'media': root_key,
            'variants': variants,
            'replaceable': 'decoration' if decoration else 'photo',
            'slots': slots,
        })
    return {'groups': items, 'mergedPairs': pairs, 'suspiciousPairs': suspicious, 'warnings': warnings}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    overrides = {}
    if OVERRIDES.exists():
        overrides = {k: v for k, v in json.loads(OVERRIDES.read_text(encoding='utf-8')).items()
                     if not k.startswith('_')}
    policy_path = Path(__file__).resolve().parent / 'image_name_policy.json'
    skip_set = set()
    if policy_path.exists():
        skip_set = set(json.loads(policy_path.read_text(encoding='utf-8')).get('skipNameCheck') or [])
    report = ['# 图片槽位审计', '', '| 效果 | 参考件 | 媒体组 | 合并对 | 总槽位 |', '|---|---|---|---|---|']
    for folder in sorted(LIB.iterdir()):
        if not folder.is_dir() or folder.name in ('_materials', 'academic'):
            continue
        refs = sorted((folder / 'reference').glob('*.pptx'))
        if not refs:
            continue
        for ref_index, ref in enumerate(refs):
            data = audit(ref, overrides, folder.name, skip_name_check=folder.name in skip_set)
            data['effect'] = folder.name
            data['reference'] = ref.name
            rule = overrides.get(folder.name)
            if rule and rule.get('default'):
                for group in data['groups']:
                    group['replaceable'] = rule['default']
                data['overrideNote'] = rule.get('note', '')
            suffix = '' if len(refs) == 1 else '@' + ref.stem
            name = folder.name + suffix + '.json'
            (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
            slots = sum(len(group['slots']) for group in data['groups'])
            report.append('| %s | %s | %d | %d | %d |' % (folder.name, ref.name, len(data['groups']), len(data['mergedPairs']), slots))
    (OUT / '_report.md').write_text('\n'.join(report) + '\n', encoding='utf-8')
    print('\n'.join(report[-8:]))
    print('草稿目录：', OUT)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
