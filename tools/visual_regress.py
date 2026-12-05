# -*- coding: utf-8 -*-
"""视觉回归：把渲染图和基线图逐像素比对，防止“核对过了但看不下眼”。

用法：
  python tools/visual_regress.py --renders <渲染目录> [--baseline tools/baseline] [--threshold 0.015]
  python tools/visual_regress.py --renders <渲染目录> --update     # 把当前渲染存成新基线

判定：像素差超过 pixelTolerance 的点占比 > threshold 视为回归。
退出码：0 通过（或无可比对的基线）；1 有回归；2 参数问题
"""
import argparse
import shutil
import sys
from pathlib import Path

from PIL import Image, ImageChops

HERE = Path(__file__).resolve().parent
DEFAULT_BASELINE = HERE / 'baseline'


def diff_ratio(baseline_path, render_path, pixel_tolerance=16):
    base = Image.open(baseline_path).convert('RGB')
    shot = Image.open(render_path).convert('RGB')
    if base.size != shot.size:
        return 1.0, '尺寸不同 %s vs %s' % (base.size, shot.size)
    delta = ImageChops.difference(base, shot)
    grey = delta.convert('L')
    threshold = pixel_tolerance
    mask = grey.point(lambda value: 255 if value > threshold else 0)
    changed = mask.histogram()[255]
    total = base.size[0] * base.size[1]
    return changed / float(total), ''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--renders', required=True)
    parser.add_argument('--baseline', default=str(DEFAULT_BASELINE))
    parser.add_argument('--threshold', type=float, default=0.015)
    parser.add_argument('--pixel-tolerance', type=int, default=16)
    parser.add_argument('--update', action='store_true')
    parser.add_argument('--prefix', default='p')
    args = parser.parse_args()

    renders = Path(args.renders)
    baseline = Path(args.baseline)
    if not renders.is_dir():
        print('renders missing:', renders)
        return 2

    shots = sorted(renders.glob(args.prefix + '*.png'))
    if not shots:
        print('no renders in', renders)
        return 2
    baseline.mkdir(parents=True, exist_ok=True)

    failures = 0
    compared = 0
    for shot in shots:
        target = baseline / shot.name
        if args.update:
            shutil.copy2(shot, target)
            print('UPDATED', shot.name)
            continue
        if not target.exists():
            print('SKIP   %-10s 没有基线' % shot.name)
            continue
        ratio, note = diff_ratio(target, shot, args.pixel_tolerance)
        compared += 1
        ok = ratio <= args.threshold and not note
        if not ok:
            failures += 1
        print('%-5s %-10s 差异 %.2f%%%s' % ('PASS' if ok else 'FAIL', shot.name, ratio * 100,
                                          ('  ' + note) if note else ''))

    if args.update:
        print('baseline:', baseline, '更新', len(shots), '张')
        return 0
    print('compared:', compared, 'fail:', failures, 'threshold: %.1f%%' % (args.threshold * 100))
    return 0 if failures == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
