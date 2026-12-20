# -*- coding: utf-8 -*-
"""把开场类效果复制成「开场-xxx」参考件（只动副本）。

- 7 个单版本：直接重命名副本目录 + 更新 manifest
- 019 双版本：拆成两个素材（抠图版 / 免抠图版），各用对应参考件
"""
import json
import shutil
from pathlib import Path
from workbench_paths import resolve_lib

MATERIALS = resolve_lib('effects/_materials')
EFFECTS = resolve_lib('effects')

RENAMES = {
    '001_湖景斜切': '开场-斜切',
    '003_哲学字动': '开场-love字动',
    '004_扇形展开': '开场-扇形展开',
    '006_加载指针': '开场-指针',
    '015_枫叶飘动': '开场-枫叶飘动',
    '016_扫光动画': '开场-扫光动画',
    '018_摄像机转场': '开场-摄像机转场',
}
DOUBLE = {
    '019_情景演绎双版本': {
        '开场-报纸动画（抠图版）': '参考件-抠图版.pptx',
        '开场-报纸动画（免抠图版）': '参考件-免抠图版.pptx',
    }
}


def rewrite_meta(folder, name, source_effect, extra=None):
    manifest_file = folder / 'manifest.json'
    manifest = {}
    if manifest_file.exists():
        manifest = json.loads(manifest_file.read_text(encoding='utf-8'))
    manifest['name'] = name
    manifest['sourceEffect'] = source_effect
    if extra:
        manifest.update(extra)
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


def main():
    for old, new in RENAMES.items():
        source = MATERIALS / old
        target = MATERIALS / new
        if source.exists():
            if target.exists():
                shutil.rmtree(target)
            source.rename(target)
        else:
            print('缺少副本目录，跳过:', old)
            continue
        rewrite_meta(target, new, old)
        print('%s → %s' % (old, new))

    for old, variants in DOUBLE.items():
        source_dir = MATERIALS / old
        effect_dir = EFFECTS / old
        for name, ref_name in variants.items():
            ref_path = effect_dir / 'reference' / ref_name
            target = MATERIALS / name
            target.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ref_path, target / 'source.pptx')
            rewrite_meta(target, name, old, {'variant': ref_name})
            print('%s : %s ← %s' % (old, name, ref_name))
        if source_dir.exists():
            shutil.rmtree(source_dir)
            print('已删除旧副本目录:', old)

    print('完成')


if __name__ == '__main__':
    main()
