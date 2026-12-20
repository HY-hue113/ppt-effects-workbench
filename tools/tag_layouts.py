# -*- coding: utf-8 -*-
"""版式能力标签 v2：细分页型 + 更准的风格/密度判定。

输出：docs/layout-tags.md / docs/layout-tags.json
"""
import json
import statistics
from pathlib import Path
from workbench_paths import resolve_lib

LIB = resolve_lib('layout-tools/slots-22.json')
OUT_MD = Path(__file__).resolve().parent.parent / 'docs' / 'layout-tags.md'
OUT_JSON = Path(__file__).resolve().parent.parent / 'docs' / 'layout-tags.json'
PAGE_AREA = 1280.0 * 720.0


def area(slot):
    return max(0.0, float(slot.get('w') or 0)) * max(0.0, float(slot.get('h') or 0))


def cluster_score(values, step=24):
    """同一坐标聚集度：最常见聚类的占比（0–1）。"""
    if len(values) < 2:
        return 0.0
    keys = [round(v / step) for v in values]
    counts = {k: keys.count(k) for k in set(keys)}
    return max(counts.values()) / len(keys)


def size_uniform(boxes):
    """尺寸一致性：宽高变异系数的补值（0–1，越大越一致）。"""
    if len(boxes) < 2:
        return 1.0
    widths = [float(b.get('w') or 0) for b in boxes]
    heights = [float(b.get('h') or 0) for b in boxes]
    def cv(values):
        mean = statistics.fmean(values) or 1.0
        return statistics.pstdev(values) / mean
    return max(0.0, 1.0 - min(1.0, (cv(widths) + cv(heights)) / 2))


def symmetry_score(boxes):
    """左右对称度：盒子中心相对页面中线的镜像匹配度。"""
    if len(boxes) < 2:
        return 1.0
    centers = sorted(round((float(b.get('x') or 0) + float(b.get('w') or 0) / 2)) for b in boxes)
    mirrored = sorted(1280 - c for c in centers)
    diffs = [abs(a - b) for a, b in zip(centers, mirrored)]
    return max(0.0, 1.0 - (statistics.fmean(diffs) / 240.0))


def tag_page(page):
    slots = page.get('slots') or []
    images = [s for s in slots if s.get('role') == '图形框']
    texts = [s for s in slots if s.get('role') == '文框']
    navs = [s for s in slots if s.get('role') == '导航']
    decos = [s for s in slots if s.get('role') == '装饰']
    cuts = [s for s in slots if s.get('role') == '占位']

    img_ratio = sum(area(s) for s in images) / PAGE_AREA
    txt_ratio = sum(area(s) for s in texts) / PAGE_AREA
    density = img_ratio + txt_ratio

    # ---- 页型（细分）----
    cards = texts
    card_grid = len(cards) in (2, 4, 6) and size_uniform(cards) >= 0.75
    if navs and len(images) >= 2 and len(texts) <= 2:
        fit = '图文过渡页'
    elif len(cards) == 4 and card_grid and sum(area(s) for s in cards) / PAGE_AREA >= 0.25:
        fit = '四卡并列页'
    elif len(texts) >= 5 and len(images) <= 1:
        fit = '要点罗列页'
    elif 3 <= len(texts) <= 4 and len(images) <= 1:
        fit = '多论点页'
    elif len(images) >= 3:
        fit = '成果展示 / 多图对比'
    elif len(images) == 0 and len(texts) <= 3:
        fit = '纯文字正文页'
    elif img_ratio >= 0.4 and len(texts) <= 2:
        fit = '封面 / 大图页'
    else:
        fit = '通用图文页'

    # ---- 风格（x/y 对齐 + 尺寸一致 + 对称）----
    axes_x = cluster_score([float(s.get('x') or 0) for s in texts])
    axes_y = cluster_score([float(s.get('y') or 0) for s in texts])
    uniform = size_uniform(texts)
    sym = symmetry_score(texts)
    structure = 0.4 * axes_x + 0.2 * axes_y + 0.2 * uniform + 0.2 * sym
    if structure >= 0.72:
        style = '网格'
    elif structure >= 0.5:
        style = '半网格'
    else:
        style = '自由拼贴'

    # ---- 密度 ----
    if density >= 0.65:
        hold = '偏挤（宜短文本/减图）'
    elif density >= 0.4:
        hold = '适中'
    else:
        hold = '宽松'

    return {
        'page': 'p%02d' % int(page.get('page')),
        'fit': fit,
        'style': style,
        'hold': hold,
        'images': len(images),
        'textboxes': len(texts),
        'decorations': len(decos),
        'cuts': len(cuts),
        'imgRatio': round(img_ratio, 2),
        'textRatio': round(txt_ratio, 2),
        'density': round(density, 2),
        'structure': round(structure, 2),
    }


def main():
    data = json.loads(LIB.read_text(encoding='utf-8'))
    rows = [tag_page(page) for page in data.get('pages') or []]

    lines = ['# 版式能力标签 v2（细分页型 + 结构度）', '',
             '| 页 | 适用页型 | 风格 | 密度 | 图 | 文框 | 装饰 | 删占位 | 图占比 | 文占比 | 结构度 |',
             '|---|---|---|---|---|---|---|---|---|---|---|']
    for row in rows:
        lines.append('| {page} | {fit} | {style} | {hold} | {images} | {textboxes} | {decorations} | {cuts} '
                     '| {imgRatio:.2f} | {textRatio:.2f} | {structure:.2f} |'.format(**row))
    OUT_MD.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    OUT_JSON.write_text(json.dumps({'pages': rows}, ensure_ascii=False, indent=1), encoding='utf-8')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
