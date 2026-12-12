# -*- coding: utf-8 -*-
"""交付前文案残留检查：抓示例名、占位词、未替换的模板文案。

用法：
  python tools/check_copy_residue.py <成品.pptx>
  python tools/check_copy_residue.py <成品.pptx> --json
  python tools/check_copy_residue.py <成品.pptx> --allow "示例数据"   # 允许某段文本出现

退出码：0 = 只发现提示项/无问题；1 = 有 HIGH 级残留；2 = 参数或文件错误。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from pptx import Presentation

HIGH = [
    ('示例同学', '示例人名'),
    ('示例教授', '示例人名'),
    ('示例老师', '示例人名'),
    ('示例数据', '示例数据'),
    ('示意数据', '示意数据'),
    ('请输入文本', '模板占位'),
    ('请输入标题', '模板占位'),
    ('请输入', '模板占位'),
    ('待补充', '未完成标记'),
    ('待填写', '未完成标记'),
    ('待填', '未完成标记'),
    ('此处添加', '模板占位'),
    ('单击此处', '模板占位'),
    ('在此输入', '模板占位'),
    ('XXX', '占位'),
    ('×××', '占位'),
    ('TBD', '占位'),
    ('TODO', '占位'),
    ('Lorem ipsum', '占位'),
]

MEDIUM = [
    ('标题 1', '模板样式名'),
    ('标题1', '模板样式名'),
    ('正文 1', '模板样式名'),
    ('正文1', '模板样式名'),
    ('文本框 1', '默认形状名'),
]


def iter_text_frames(prs):
    """遍历所有页的文本框（含组合递归）与表格单元格。"""
    def walk(shapes, page_no):
        for shape in shapes:
            if shape.shape_type == 6 and hasattr(shape, 'shapes'):  # group
                yield from walk(shape.shapes, page_no)
                continue
            if getattr(shape, 'has_text_frame', False):
                yield page_no, shape.name, shape.text_frame.text
            if getattr(shape, 'has_table', False):
                for row in shape.table.rows:
                    for cell in row.cells:
                        yield page_no, shape.name + '/cell', cell.text

    for index, slide in enumerate(prs.slides, 1):
        yield from walk(slide.shapes, index)


def scan(prs, allow):
    hits = []
    for page, name, text in iter_text_frames(prs):
        for pattern, kind in HIGH + MEDIUM:
            if pattern in text:
                if any(text.strip() == item or item in text for item in allow):
                    continue
                level = 'HIGH' if (pattern, kind) in HIGH else 'MEDIUM'
                hits.append({
                    'page': page, 'shape': name, 'pattern': pattern,
                    'kind': kind, 'level': level, 'text': text.strip()[:80],
                })
    # 去重：同一页、同一形状、同一类别只留最长的那条命中
    buckets = {}
    for hit in hits:
        key = (hit['page'], hit['shape'], hit['kind'])
        current = buckets.get(key)
        if current is None or len(hit['pattern']) > len(current['pattern']):
            buckets[key] = hit
    return list(buckets.values())


def main() -> int:
    parser = argparse.ArgumentParser(description='交付前文案残留检查')
    parser.add_argument('pptx', help='成品 .pptx')
    parser.add_argument('--json', action='store_true', help='输出 JSON')
    parser.add_argument('--allow', action='append', default=[], help='允许出现的文本（可多次）')
    args = parser.parse_args()

    path = Path(args.pptx)
    if not path.exists():
        print('文件不存在：%s' % path, file=sys.stderr)
        return 2
    try:
        prs = Presentation(str(path))
    except Exception as error:  # noqa: BLE001
        print('打不开 PPTX：%s' % error, file=sys.stderr)
        return 2

    hits = scan(prs, set(args.allow))
    high = [hit for hit in hits if hit['level'] == 'HIGH']
    medium = [hit for hit in hits if hit['level'] == 'MEDIUM']

    if args.json:
        print(json.dumps({'file': str(path), 'high': high, 'medium': medium}, ensure_ascii=False, indent=2))
    else:
        print('文件：%s' % path)
        print('页数：%d  文本形状：%d' % (len(prs.slides), sum(1 for _ in iter_text_frames(prs))))
        if not hits:
            print('文案残留：无')
        for hit in high + medium:
            print('[%s] 第 %d 页 %s：命中「%s」（%s）  %s'
                  % (hit['level'], hit['page'], hit['shape'], hit['pattern'], hit['kind'], hit['text']))
        print('合计：HIGH %d / MEDIUM %d' % (len(high), len(medium)))

    return 1 if high else 0


if __name__ == '__main__':
    sys.exit(main())
