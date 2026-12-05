# -*- coding: utf-8 -*-
"""视觉回归矩阵：按效果×页渲染，与基线逐像素比较。

用法：
  python visual_matrix.py --effects 022,017 --pages 1,2 --baseline tools/baseline-matrix
  python visual_matrix.py ... --update            # 生成/更新基线
  python visual_matrix.py ... --limit 5           # 只取前 N 页（冒烟用）

渲染走 render_preview.py（内联 COM，禁止自写 ps1）。
"""
import os
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops
from pptx import Presentation

HERE = Path(__file__).resolve().parent
LIB = Path(os.environ.get('PPT_EFFECTS_LIB') or r'D:/DSH效果库/ppt-effects')
PY = sys.executable


def primary_reference(effect_dir: Path) -> Path:
    refs = sorted((effect_dir / 'reference').glob('*.pptx'))
    if not refs:
        raise SystemExit('无参考件：' + effect_dir.name)
    return refs[0]


def render(pptx: Path, pages: str, out_dir: Path) -> list:
    out_dir.mkdir(parents=True, exist_ok=True)
    result = subprocess.run([PY, str(HERE / 'render_preview.py'), str(pptx), str(out_dir), pages,
                             '--no-compare', '--force'], capture_output=True, text=True, encoding='utf-8', timeout=1800)
    if result.returncode != 0:
        raise SystemExit('渲染失败：' + (result.stderr or result.stdout)[-300:])
    return sorted(out_dir.glob('p*.png'))


THUMB = (320, 180)


def diff_ratio(first: Path, second: Path) -> float:
    with Image.open(first) as a, Image.open(second) as b:
        a = a.convert('RGB')
        b = b.convert('RGB').resize(a.size)
        diff = ImageChops.difference(a, b)
        histogram = diff.convert('L').histogram()
        total = sum(histogram)
        changed = sum(count for value, count in enumerate(histogram) if value > 12)
        return changed / total * 100 if total else 0.0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--effects', required=True)
    parser.add_argument('--pages', default='1')
    parser.add_argument('--baseline', default=str(HERE / 'baseline-matrix'))
    parser.add_argument('--update', action='store_true')
    parser.add_argument('--threshold', type=float, default=1.5)
    args = parser.parse_args()

    baseline = Path(args.baseline)
    baseline.mkdir(parents=True, exist_ok=True)
    effects = [item.strip() for item in args.effects.split(',') if item.strip()]
    pages = [item.strip() for item in args.pages.split(',') if item.strip()]
    rows = []
    with tempfile.TemporaryDirectory(prefix='vis-') as temp:
        for effect in effects:
            folders = [folder for folder in LIB.joinpath('effects').iterdir()
                       if folder.is_dir() and folder.name.startswith(effect)]
            if not folders:
                rows.append({'effect': effect, 'status': 'MISSING'})
                continue
            folder = folders[0]
            deck = primary_reference(folder)
            if pages == ['auto']:
                total = len(Presentation(str(deck)).slides)
                picks = [1]
                if total > 2:
                    picks.append((total + 1) // 2)
                if total > 1:
                    picks.append(total)
                selected = sorted(dict.fromkeys(picks))
            else:
                selected = [int(page) for page in pages]
            rendered = render(deck, ','.join(str(page) for page in selected), Path(temp) / folder.name)
            for image in rendered:
                name = folder.name + '-' + image.stem + '.png'
                target = baseline / name
                if args.update:
                    with Image.open(image) as source_image:
                        source_image.convert('RGB').resize(THUMB).save(target, 'PNG', optimize=True)
                    rows.append({'effect': folder.name, 'page': image.stem, 'status': 'BASELINE'})
                    continue
                if not target.exists():
                    rows.append({'effect': folder.name, 'page': image.stem, 'status': 'NO_BASELINE'})
                    continue
                ratio = diff_ratio(target, image)
                rows.append({'effect': folder.name, 'page': image.stem, 'diff': round(ratio, 2),
                             'status': 'PASS' if ratio <= args.threshold else 'FAIL'})
    print(json.dumps(rows, ensure_ascii=False, indent=1))
    return 0 if all(row['status'] in ('PASS', 'BASELINE') for row in rows) else 1


if __name__ == '__main__':
    raise SystemExit(main())
