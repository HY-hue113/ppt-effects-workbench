# -*- coding: utf-8 -*-
"""分类学习成果：按结构与页型给 143 页打标签，输出清单。

用法：python classify_layouts.py <layouts.json> [--out-dir docs]
"""
import argparse
import json
import statistics
from pathlib import Path

PAGE_AREA = 1280.0 * 720.0


def structure_score(slots):
    texts = [s for s in slots if s['role'] in ('正文', '小标题')]
    if len(texts) < 2:
        return 0.0, 0
    lefts = [round(s['x'] / 24) for s in texts]
    tops = [round(s['y'] / 24) for s in texts]
    def cluster(values):
        counts = {v: values.count(v) for v in set(values)}
        return max(counts.values()) / len(values)
    widths = [s['w'] for s in texts]
    mean = statistics.fmean(widths) or 1
    uniform = max(0.0, 1 - (statistics.pstdev(widths) / mean))
    return round(0.5 * cluster(lefts) + 0.2 * cluster(tops) + 0.3 * uniform, 2), len(texts)


def classify(layout):
    slots = layout['slots']
    roles = [s['role'] for s in slots]
    count = {role: roles.count(role) for role in set(roles)}
    texts = count.get('正文', 0) + count.get('小标题', 0)
    pictures = layout['pictures']
    decor = layout['decorations']
    numbers = count.get('序号', 0)
    score, _ = structure_score(slots)

    if texts <= 1 and pictures == 0 and numbers == 0:
        family = '封面 / 大标题'
    elif numbers >= 3 and texts >= 3:
        family = '编号步骤页'
    elif pictures >= 3 and texts <= 4:
        family = '多图展示页'
    elif pictures >= 1 and texts <= 3:
        family = '图文左右页'
    elif texts >= 8:
        family = '四栏以上信息页'
    elif texts >= 4:
        family = '三/四栏信息页'
    elif texts >= 2:
        family = '标题+要点页'
    else:
        family = '过渡 / 装饰页'

    if score >= 0.7:
        style = '网格'
    elif score >= 0.45:
        style = '半网格'
    else:
        style = '自由'

    return {
        'slide': layout['slide'],
        'family': family,
        'style': style,
        'structure': score,
        'title': count.get('标题', 0),
        'subtitle': count.get('小标题', 0),
        'body': count.get('正文', 0),
        'number': numbers,
        'pictures': pictures,
        'decorations': decor,
        'slots': len(slots),
    }


def slide_marks(deck_path):
    """每页标记：是否含表格 / 是否艺术字（竖排、旋转、大字少字）。"""
    from pptx import Presentation
    from pptx.oxml.ns import qn
    prs = Presentation(deck_path)
    marks = {}
    for index, slide in enumerate(prs.slides, start=1):
        tables = 0
        art = 0
        big = 0
        for element in slide.shapes._spTree.iter():
            if element.tag == qn('a:tbl'):
                tables += 1
        for shape in slide.shapes:
            if not getattr(shape, 'has_text_frame', False):
                continue
            text = shape.text_frame.text.strip()
            if not text:
                continue
            sizes = [run.font.size.pt for para in shape.text_frame.paragraphs
                     for run in para.runs if run.font.size]
            if sizes and max(sizes) >= 40:
                big += 1
            try:
                body = shape.text_frame._txBody.find(qn('a:bodyPr'))
                if body is not None and body.get('vert') not in (None, 'horz'):
                    art += 1
                    continue
            except Exception:
                pass
            try:
                xfrm = shape._element.find('.//' + qn('a:xfrm'))
                if xfrm is not None and (xfrm.get('rot') or '0') != '0':
                    art += 1
                    continue
            except Exception:
                pass
            runs = [r for para in shape.text_frame.paragraphs for r in para.runs if r.text.strip()]
            if len(runs) >= 3 and all(len(r.text.strip()) <= 1 for r in runs):
                art += 1
        marks[index] = {'tables': tables, 'art': art, 'bigText': big}
    return marks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('layouts')
    parser.add_argument('--deck', default='')
    parser.add_argument('--out-dir', default=str(Path(__file__).resolve().parent.parent / 'docs'))
    args = parser.parse_args()

    data = json.loads(Path(args.layouts).read_text(encoding='utf-8'))
    marks = slide_marks(args.deck) if args.deck else {}
    rows = []
    for item in data['layouts']:
        row = classify(item)
        mark = marks.get(row['slide']) or {}
        if mark.get('tables'):
            row['family'] = '表格页'
        elif mark.get('art') and row['family'] in ('封面 / 大标题', '图文左右页', '标题+要点页'):
            row['family'] = '艺术字页'
        rows.append(row)

    from collections import Counter
    families = Counter(row['family'] for row in rows)
    styles = Counter(row['style'] for row in rows)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / 'learned-layouts.json').write_text(
        json.dumps({'layouts': rows}, ensure_ascii=False, indent=1), encoding='utf-8')

    lines = ['# 学习到的版式（143 页自动分类）', '',
             '| 家族 | 页数 |', '|---|---|']
    for name, count in families.most_common():
        lines.append('| %s | %d |' % (name, count))
    lines += ['', '| 风格 | 页数 |', '|---|---|']
    for name, count in styles.most_common():
        lines.append('| %s | %d |' % (name, count))
    lines += ['', '## 明细', '',
              '| 页 | 家族 | 风格 | 结构度 | 标题 | 小标题 | 正文 | 序号 | 图 | 装饰 |',
              '|---|---|---|---|---|---|---|---|---|---|']
    for row in rows:
        lines.append('| {slide} | {family} | {style} | {structure:.2f} | {title} | {subtitle} | {body} | {number} | {pictures} | {decorations} |'.format(**row))
    (out_dir / 'learned-layouts.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')

    print('家族分布：')
    for name, count in families.most_common():
        print('  %-14s %d' % (name, count))
    print('风格分布：', dict(styles))
    print('写入：', out_dir / 'learned-layouts.md')


if __name__ == '__main__':
    main()
