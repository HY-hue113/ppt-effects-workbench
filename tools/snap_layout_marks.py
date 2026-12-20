# -*- coding: utf-8 -*-
"""把“打空”的装饰/占位标记吸附到覆盖最多的灰块上（只改 <50% 的），并打印前后对照。"""
import json
import shutil
from pathlib import Path
from workbench_paths import resolve_lib

LIB = resolve_lib('layout-tools/slots-22.json')
GRAY = Path(__file__).resolve().parent.parent / 'data' / 'gray-blocks.json'


def ratio(mark, block):
    ix = max(0, min(block['x'] + block['w'], mark['x'] + mark['w']) - max(block['x'], mark['x']))
    iy = max(0, min(block['y'] + block['h'], mark['y'] + mark['h']) - max(block['y'], mark['y']))
    return (ix * iy) / max(1.0, block['w'] * block['h'])


def main():
    lib = json.loads(LIB.read_text(encoding='utf-8'))
    gray = json.loads(GRAY.read_text(encoding='utf-8'))
    shutil.copy2(LIB, LIB.with_suffix('.json.snapbak'))

    changed = []
    unresolved = []
    for page in lib['pages']:
        key = 'p%02d' % page['page']
        blocks = (gray.get('pages') or {}).get(key) or []
        for slot in page.get('slots') or []:
            if slot.get('role') not in ('装饰', '占位'):
                continue
            best = -1.0
            best_block = None
            for block in blocks:
                value = ratio(slot, block)
                if value > best:
                    best = value
                    best_block = block
            if best >= 0.5:
                continue
            if best_block is not None and best >= 0.15:
                # 不直接套用灰块 bbox（可能出画布），而是把标记扩成“标记 ∪ 灰块”，再裁到页面内
                x0 = max(0, min(slot['x'], best_block['x']))
                y0 = max(0, min(slot['y'], best_block['y']))
                x1 = min(1280, max(slot['x'] + slot['w'], best_block['x'] + best_block['w']))
                y1 = min(720, max(slot['y'] + slot['h'], best_block['y'] + best_block['h']))
                before = (round(slot['x']), round(slot['y']), round(slot['w']), round(slot['h']))
                slot['x'], slot['y'] = x0, y0
                slot['w'], slot['h'] = x1 - x0, y1 - y0
                slot.pop('points', None)
                slot.pop('curves', None)
                slot['snapped'] = True
                changed.append((key, slot['role'], before,
                                (round(slot['x']), round(slot['y']), round(slot['w']), round(slot['h'])),
                                round(best, 2)))
            else:
                unresolved.append((key, slot['role'],
                                   (round(slot['x']), round(slot['y']), round(slot['w']), round(slot['h'])),
                                   round(best, 2)))

    LIB.write_text(json.dumps(lib, ensure_ascii=False, indent=1), encoding='utf-8')
    print('=== 已吸附 %d 条 ===' % len(changed))
    for key, role, before, after, score in changed:
        print('  %s %s  %s → %s  覆盖 %.0f%%' % (key, role, before, after, score * 100))
    if unresolved:
        print('=== 仍无法匹配 %d 条（原样保留，不生效）===' % len(unresolved))
        for row in unresolved:
            print('  ', row)


if __name__ == '__main__':
    main()
