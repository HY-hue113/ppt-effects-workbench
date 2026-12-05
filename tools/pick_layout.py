# -*- coding: utf-8 -*-
"""按内容挑版式：图片数 / 文段数 / 页型偏好 → Top3 候选 + 理由。

用法：
  python pick_layout.py                 # 跑一组典型内容画像，打印推荐表
  python pick_layout.py --images 4 --texts 4 [--type 成果展示] [--style 网格]
"""
import argparse
import json
from pathlib import Path

TAGS = Path(__file__).resolve().parent.parent / 'docs' / 'layout-tags.json'

TYPE_BONUS = {
    '封面 / 大图页': 6,
    '图文过渡页': 5,
    '四卡并列页': 5,
    '要点罗列页': 4,
    '多论点页': 4,
    '成果展示 / 多图对比': 4,
    '通用图文页': 3,
    '纯文字正文页': 2,
}


def load_tags():
    data = json.loads(TAGS.read_text(encoding='utf-8'))
    return data.get('pages') or []


def score(row, images, texts, want_type='', want_style=''):
    reasons = []
    score_value = 0.0

    # 容量：不能超过标签上限；图位富余太多也不好（版面空）
    # 图可以少于内容（多图循环复用），但版面必须有图位；文段不能超过文框数
    if texts > row['textboxes']:
        return None, []
    if images > 0 and row['images'] == 0:
        return None, []
    img_slack = row['images'] - images
    txt_slack = row['textboxes'] - texts
    if img_slack >= 0:
        score_value += 4 - min(4, img_slack) * 0.8
    else:
        score_value += 1 - min(3, -img_slack) * 0.8   # 图比槽多：循环复用，扣分
    score_value += 4 - min(4, txt_slack) * 0.8
    if img_slack or txt_slack:
        reasons.append('图位 %d vs 图 %d、文框 %d vs 文 %d' % (row['images'], images, row['textboxes'], texts))

    # 页型匹配
    if want_type:
        if row['fit'] == want_type:
            score_value += 6
            reasons.append('页型首选')
        elif want_type in row['fit'] or row['fit'] in want_type:
            score_value += 3
            reasons.append('页型相近')
    else:
        score_value += TYPE_BONUS.get(row['fit'], 2) * 0.5

    # 密度余量：内容多时避开偏挤页
    density = row['density']
    load = images * 0.6 + texts * 0.35
    if '偏挤' in row['hold']:
        if load >= 3:
            score_value -= 5
            reasons.append('内容偏多 × 版面挤')
        else:
            score_value += 1
    elif row['hold'] == '宽松':
        score_value += 1

    # 风格偏好
    if want_style:
        if row['style'] == want_style:
            score_value += 3
            reasons.append('风格匹配')
        elif want_style == '网格' and row['style'] == '半网格':
            score_value += 1

    # 结构度：结构越强越稳（卡多时更重要）
    score_value += row['structure'] * 2

    return round(score_value, 2), reasons


def pick(images, texts, want_type='', want_style='', top=3):
    rows = load_tags()
    ranked = []
    for row in rows:
        value, reasons = score(row, images, texts, want_type, want_style)
        if value is None:
            continue
        ranked.append((value, row, reasons))
    ranked.sort(key=lambda item: -item[0])
    return ranked[:top]


def describe(row, value, reasons):
    return '%s｜%s｜%s｜图%d 文%d｜密度%.2f 结构%.2f｜得分%.1f｜%s' % (
        row['page'], row['fit'], row['style'], row['images'], row['textboxes'],
        row['density'], row['structure'], value, '、'.join(reasons) or '容量匹配',
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--images', type=int, default=None)
    parser.add_argument('--texts', type=int, default=None)
    parser.add_argument('--type', default='')
    parser.add_argument('--style', default='')
    args = parser.parse_args()

    if args.images is not None and args.texts is not None:
        print('内容：图 %d / 文 %d  页型=%s 风格=%s' % (args.images, args.texts, args.type or '-', args.style or '-'))
        for value, row, reasons in pick(args.images, args.texts, args.type, args.style):
            print('  ' + describe(row, value, reasons))
        return

    profiles = [
        (1, 2, '', ''), (2, 2, '图文过渡页', ''), (4, 4, '四卡并列页', ''),
        (0, 6, '要点罗列页', ''), (3, 1, '成果展示 / 多图对比', ''),
        (9, 3, '成果展示 / 多图对比', ''), (3, 3, '', '网格'),
    ]
    for images, texts, want_type, want_style in profiles:
        print('\n=== 内容：图 %d / 文 %d（页型 %s，风格 %s）' % (images, texts, want_type or '不限', want_style or '不限'))
        for value, row, reasons in pick(images, texts, want_type, want_style):
            print('  ' + describe(row, value, reasons))


if __name__ == '__main__':
    main()
