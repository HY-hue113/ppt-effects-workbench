# -*- coding: utf-8 -*-
"""一致性守护：素材源与参考件、素材预览与源、页数、image-groups 页界。

用法：python check_material_sync.py  （退出码 0=通过；1=有问题）
"""
import json
import os
import sys
from pathlib import Path

from pptx import Presentation

LIB_ROOT = Path(os.environ.get('PPT_EFFECTS_LIB') or r'D:/DSH效果库/ppt-effects')
EFFECTS = LIB_ROOT / 'effects'
MAT = EFFECTS / '_materials'
WS_ROOT = Path(os.environ.get('DSH_WORKSPACE') or str(Path.home() / 'Documents/deepseek-harness/default-workspace'))
PREV = WS_ROOT / 'free' / 'previews'


def pages(path: Path) -> int:
    try:
        return len(Presentation(str(path)).slides)
    except Exception:
        return 0


def main() -> int:
    catalog = {}
    catalog_path = MAT / '_catalog.json'
    if catalog_path.exists():
        for item in json.loads(catalog_path.read_text(encoding='utf-8')):
            catalog[item.get('effect')] = item.get('pages')

    errors = []
    warnings = []
    for folder in sorted(MAT.iterdir()):
        if not folder.is_dir():
            continue
        manifest_path = folder / 'manifest.json'
        source = folder / 'source.pptx'
        if not manifest_path.exists() or not source.exists():
            continue
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        effect = manifest.get('sourceEffect') or ''
        ref_dir = EFFECTS / effect / 'reference'
        refs = sorted(ref_dir.glob('*.pptx'))
        if not refs:
            warnings.append('%s 无参考件目录（core 包正常）' % folder.name)
            continue
        wanted = Path(manifest.get('source') or '').name
        reference = next((ref for ref in refs if ref.name == wanted), refs[0])
        if source.stat().st_mtime < reference.stat().st_mtime:
            errors.append('%s 的 source 比参考件旧（%s）' % (folder.name, reference.name))
        count = pages(source)
        manifest_pages = manifest.get('pages')
        if manifest_pages is not None and manifest_pages != count:
            errors.append('%s manifest 页数 %s ≠ 实际 %s' % (folder.name, manifest_pages, count))
        if effect in catalog and catalog[effect] not in (None, count):
            errors.append('%s catalog 页数 %s ≠ 素材 %s' % (folder.name, catalog[effect], count))
        group_path = folder / 'image-groups.json'
        if not group_path.exists():
            errors.append('%s 缺 image-groups.json（换图无法按组）' % folder.name)
        else:
            group_data = json.loads(group_path.read_text(encoding='utf-8'))
            slots = [slot.get('page') for group in group_data.get('groups', []) for slot in group.get('slots', [])]
            if slots and max(slots) > count:
                errors.append('%s image-groups 槽位页 %d 超出素材 %d 页' % (folder.name, max(slots), count))
        preview = PREV / folder.name / 'p01.jpg'
        if not preview.exists():
            # 预览包是可选的（-SkipPreviews）：缺预览只提示，预览是否装好由 healthcheck「动效预览资源」单独报
            warnings.append('%s 缺预览 p01.jpg' % folder.name)
        elif preview.stat().st_mtime < source.stat().st_mtime:
            warnings.append('%s 预览比 source 旧' % folder.name)

    for group_file in sorted(EFFECTS.glob('*/image-groups*.json')):
        data = json.loads(group_file.read_text(encoding='utf-8'))
        reference = data.get('reference') or ''
        ref_path = group_file.parent / 'reference' / reference
        if not reference or not ref_path.exists():
            warnings.append('%s 无参考件（core 包正常）' % group_file.name)
            continue
        total = pages(ref_path)
        slots = [slot.get('page') for group in data.get('groups', []) for slot in group.get('slots', [])]
        if slots and max(slots) > total:
            errors.append('%s 槽位页 %d 超出参考件 %d 页' % (group_file.name, max(slots), total))

    for warning in warnings:
        print('WARN', warning)
    for error in errors:
        print('FAIL', error)
    print('检查完成：%d 个问题 / %d 条提示' % (len(errors), len(warnings)))
    return 0 if not errors else 1


if __name__ == '__main__':
    raise SystemExit(main())
