# -*- coding: utf-8 -*-
"""把 011/012/014 做成内容参考件（只改副本）；012 额外删掉前两页。"""
import json
import shutil
from pathlib import Path
from workbench_paths import resolve_lib

from pptx import Presentation

MATERIALS = resolve_lib('effects/_materials')

RENAMES = {
    '011_中式滑转': '内容-中式滑块',
    '012_六边形旋转': '内容-六边形旋转',
    '014_图片轮播': '内容-图片轮播',
}
DROP_FIRST = {'内容-六边形旋转': 2}      # 删掉前 2 页（P1 过渡帧 + P2 预备帧）


def rewrite_meta(folder, name, source_effect):
    manifest_file = folder / 'manifest.json'
    manifest = {}
    if manifest_file.exists():
        manifest = json.loads(manifest_file.read_text(encoding='utf-8'))
    manifest['name'] = name
    manifest['sourceEffect'] = source_effect
    manifest_file.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding='utf-8')

    for filename in ('materials.json', 'pages.json'):
        path = folder / filename
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding='utf-8'))
        old = data.get('effect')
        data['effect'] = name
        data['sourceEffect'] = source_effect
        for unit in data.get('units', []):
            unit['effect'] = name
            if old:
                unit['id'] = unit['id'].replace(old, name)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    return manifest


def drop_first_pages(folder, count):
    """删掉副本的前 count 页（只动副本）。"""
    source = folder / 'source.pptx'
    deck = Presentation(str(source))
    xml = deck.slides._sldIdLst
    ids = list(xml)
    for element in ids[:count]:
        rid = element.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        deck.part.drop_rel(rid)
        xml.remove(element)
    deck.save(str(source))
    return len(deck.slides)


def main():
    for old, new in RENAMES.items():
        source = MATERIALS / old
        target = MATERIALS / new
        if not source.exists():
            print('缺少副本目录:', old)
            continue
        if target.exists():
            shutil.rmtree(target)
        source.rename(target)
        manifest = rewrite_meta(target, new, old)
        kept = None
        if new in DROP_FIRST:
            kept = drop_first_pages(target, DROP_FIRST[new])
        print('%s → %s%s' % (old, new, '' if kept is None else '（删前 %d 页，剩 %d 页）' % (DROP_FIRST[new], kept)))
    print('完成')


if __name__ == '__main__':
    main()
