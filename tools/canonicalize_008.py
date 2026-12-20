# -*- coding: utf-8 -*-
"""把 008 的参考件统一为「职业规划-纯版式.pptx」：

1) 素材副本换成纯版式；
2) 大学版移入 _superseded/（不再作为参考件，但保留可追溯）；
3) spec.json 的 source_reference 更新；
4) 重算素材登记。
"""
import hashlib
import json
import shutil
from pathlib import Path
from workbench_paths import resolve_lib

from pptx import Presentation

EFFECT = resolve_lib('effects/008_纯矢量动画')
MATERIALS = resolve_lib('effects/_materials/008_纯矢量动画')
CANON = EFFECT / 'reference' / '职业规划-纯版式.pptx'
OLD = EFFECT / 'reference' / '职业规划-大学版.pptx'


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    if not CANON.exists():
        raise SystemExit('找不到纯版式参考件')

    # 1) 素材副本换成纯版式
    shutil.copy2(CANON, MATERIALS / 'source.pptx')
    deck = Presentation(str(MATERIALS / 'source.pptx'))
    manifest_file = MATERIALS / 'manifest.json'
    manifest = json.loads(manifest_file.read_text(encoding='utf-8'))
    manifest.update({
        'source': str(CANON),
        'copy': str(MATERIALS / 'source.pptx'),
        'pages': len(deck.slides),
        'sha256': sha(MATERIALS / 'source.pptx'),
        'others': [],
        'note': '唯一参考件：职业规划-纯版式.pptx',
    })
    manifest_file.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding='utf-8')

    # 2) 大学版移出参考目录
    superseded = EFFECT / '_superseded'
    superseded.mkdir(exist_ok=True)
    if OLD.exists():
        shutil.move(str(OLD), str(superseded / OLD.name))

    # 3) spec.json 更新
    spec_file = EFFECT / 'spec.json'
    spec = json.loads(spec_file.read_text(encoding='utf-8'))
    spec['source_reference'] = '职业规划-纯版式.pptx（唯一参考件）'
    spec['reference_files'] = ['reference/职业规划-纯版式.pptx']
    spec_file.write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding='utf-8')

    print('副本页数:', len(deck.slides))
    print('参考目录:', [p.name for p in (EFFECT / 'reference').glob('*')])
    print('_superseded:', [p.name for p in superseded.glob('*')])


if __name__ == '__main__':
    main()
