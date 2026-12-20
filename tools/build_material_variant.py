# -*- coding: utf-8 -*-
"""按 pageRule 生成「页数可调」的素材变体：重复 / 删减可重复单元。

用法：
  python build_material_variant.py --material 内容-图片轮播 --repeat 3 --out free/v-轮播3.pptx
  python build_material_variant.py --material 内容-中式滑块 --repeat 2 --out free/v-滑块2.pptx
  python build_material_variant.py --material 内容-图片轮播 --repeat 0 --out ...   # 只要头尾

规则：
  新页序 = head + (unit 重复 N 次) + tail
  N=0 表示删掉中间单元，只留头尾（如果 pageRule 允许）
"""
import argparse
import json
from pathlib import Path
from workbench_paths import resolve_lib

from pptx import Presentation

MATERIALS = resolve_lib('effects/_materials')


def reorder_keep(deck, keep_indices):
    """按给定顺序保留页（1 基），其余删除。"""
    xml = deck.slides._sldIdLst
    ids = list(xml)
    keep = [ids[i - 1] for i in keep_indices if 1 <= i <= len(ids)]
    for element in list(xml):
        if element in keep:
            continue
        rid = element.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        deck.part.drop_rel(rid)
        xml.remove(element)
    for element in keep:
        xml.remove(element)
    for element in keep:
        xml.append(element)


def duplicate_page(deck, source_index, copies):
    """把某一页再复制 copies 份（只复制同一页的 XML，图片关系复用）。"""
    import copy as _copy

    xml = deck.slides._sldIdLst
    ids = list(xml)
    source = ids[source_index - 1]
    for _ in range(copies):
        new_id = _copy.deepcopy(source)
        xml.append(new_id)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--material', required=True)
    parser.add_argument('--repeat', type=int, required=True, help='中间单元重复次数')
    parser.add_argument('--drop-head', type=int, default=0, help='去掉开头几页（从 0 起）')
    parser.add_argument('--drop-tail', type=int, default=0, help='去掉结尾几页')
    parser.add_argument('--out', required=True)
    args = parser.parse_args()

    folder = MATERIALS / args.material
    source = folder / 'source.pptx'
    materials = json.loads((folder / 'materials.json').read_text(encoding='utf-8'))
    rule = materials.get('pageRule') or {}
    if not rule.get('repeatable'):
        raise SystemExit('该素材没有可重复单元：%s' % (rule.get('note') or '未知'))

    first, last = rule['pages']
    head = list(rule.get('head') or [])
    tail = list(rule.get('tail') or [])
    if args.drop_head:
        head = head[args.drop_head:]
    if args.drop_tail:
        tail = tail[:-args.drop_tail] if args.drop_tail else tail

    deck = Presentation(str(source))
    total = len(deck.slides)
    unit_pages = list(range(first, last + 1))
    unit_len = len(unit_pages)

    if args.repeat <= 0:
        keep = head + tail
        reorder_keep(deck, keep)
    else:
        # 先按“头 + 1 份单元 + 尾”裁好，再复制单元到 N 份
        keep = head + unit_pages + tail
        reorder_keep(deck, keep)
        extra = args.repeat - 1
        if extra > 0:
            for _ in range(extra):
                for offset in range(unit_len):
                    duplicate_page(deck, len(head) + unit_len + offset + 1, 1)
        # 复制出来的页排在末尾，需要重排成 head + unit*N + tail
        order = []
        new_total = len(head) + unit_len * args.repeat + len(tail)
        head_count = len(head)
        # 原顺序：head(1..h) + unit(1份) + tail + 追加的副本
        tail_count = len(tail)
        order = list(range(1, head_count + 1))
        for rep in range(args.repeat):
            base = head_count + 1
            order.extend(base + rep * unit_len + k for k in range(unit_len))
        tail_start = head_count + unit_len * args.repeat + 1
        order.extend(range(tail_start, tail_start + tail_count))
        reorder_keep(deck, order)

    deck.save(args.out)
    result = Presentation(args.out)
    print('%s × %d ｜ 头 %d 页 / 尾 %d 页 → %d 页 ｜ 输出 %s'
          % (args.material, args.repeat, len(head), len(tail), len(result.slides), args.out))


if __name__ == '__main__':
    main()
