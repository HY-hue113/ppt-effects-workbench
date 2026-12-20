# -*- coding: utf-8 -*-
"""为动效素材做「复制件工作区」：参考件原样复制过来，之后的处理都只动副本。

产物：
  effects/_materials/<effect>/source.pptx      参考件副本（字节复制，不动原件）
  effects/_materials/<effect>/manifest.json    副本信息（页数、来源、哈希）
  effects/_materials/_index.json               总索引
"""
import hashlib
import json
import shutil
from pathlib import Path
from workbench_paths import resolve_lib

from pptx import Presentation

EFFECTS = resolve_lib('effects')
MATERIALS = EFFECTS / '_materials'


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    MATERIALS.mkdir(parents=True, exist_ok=True)
    index = {}
    copied = 0
    for effect in sorted(EFFECTS.iterdir()):
        if not effect.is_dir() or effect.name.startswith('_') or effect.name == 'academic':
            continue
        refs = sorted((effect / 'reference').glob('*.pptx')) if (effect / 'reference').exists() else []
        if not refs:
            continue
        source = refs[0]
        target_dir = MATERIALS / effect.name
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / 'source.pptx'
        if not target.exists() or sha256(target) != sha256(source):
            shutil.copy2(source, target)
            copied += 1
        deck = Presentation(str(target))
        manifest = {
            'effect': effect.name,
            'source': str(source),
            'copy': str(target),
            'pages': len(deck.slides),
            'sha256': sha256(target),
            'others': [str(p.name) for p in refs[1:]],
        }
        (target_dir / 'manifest.json').write_text(
            json.dumps(manifest, ensure_ascii=False, indent=1), encoding='utf-8')
        index[effect.name] = {'pages': manifest['pages'], 'copy': manifest['copy']}

    (MATERIALS / '_index.json').write_text(
        json.dumps(index, ensure_ascii=False, indent=1), encoding='utf-8')
    print('副本工作区：%s' % MATERIALS)
    print('效果 %d 个 ｜ 本次新复制 %d 个 ｜ 索引：%s'
          % (len(index), copied, MATERIALS / '_index.json'))


if __name__ == '__main__':
    main()
