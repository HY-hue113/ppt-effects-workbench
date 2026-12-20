# -*- coding: utf-8 -*-
"""给素材补「页级角色」：过渡页 / 内容页 / 结束页（只在副本上做分析）。

判定规则（可复算，不靠猜）：
  transition  该页所有可见形状都落在画布外（可见面积比 < 0.15）
  end         含"谢谢/感谢/Q&A"等收尾文字
  content     其余

用法：
  python label_material_pages.py            # 全部效果
  python label_material_pages.py 013_模糊遮罩
"""
import json
import sys
from pathlib import Path
from workbench_paths import resolve_lib

from pptx import Presentation
from pptx.oxml.ns import qn

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import layout_geometry as geo  # noqa: E402

MATERIALS = resolve_lib('effects/_materials')
CANVAS = (1280.0, 720.0)
END_WORDS = ('谢谢', '感谢', 'THANK', 'Thank', 'Q&A', 'Q & A', '敬请指正')
VISIBLE_MIN = 0.15


def visible_ratio(slide):
    total = 0.0
    visible = 0.0
    for shape in geo.walk(slide.shapes):
        box = geo.abs_box(shape, getattr(shape, '_parent_group', None))
        area = max(0.0, box[2]) * max(0.0, box[3])
        if area <= 0:
            continue
        if area > 0.5 * CANVAS[0] * CANVAS[1]:
            continue        # 整页背景不参与“内容是否可见”的判定
        left = max(box[0], 0.0)
        top = max(box[1], 0.0)
        right = min(box[0] + box[2], CANVAS[0])
        bottom = min(box[1] + box[3], CANVAS[1])
        inside = max(0.0, right - left) * max(0.0, bottom - top)
        total += area
        visible += inside
    return (visible / total) if total else 0.0


def page_text(slide):
    texts = []
    for shape in geo.walk(slide.shapes):
        if getattr(shape, 'has_text_frame', False):
            text = shape.text_frame.text.strip()
            if text:
                texts.append(text)
    return texts


def main():
    targets = sys.argv[1:]
    for folder in sorted(MATERIALS.iterdir()):
        if not folder.is_dir() or folder.name.startswith('_'):
            continue
        if targets and folder.name not in targets:
            continue
        source = folder / 'source.pptx'
        if not source.exists():
            continue
        deck = Presentation(str(source))
        pages = []
        for index, slide in enumerate(deck.slides, start=1):
            ratio = visible_ratio(slide)
            texts = page_text(slide)
            role = 'content'
            if ratio < VISIBLE_MIN:
                role = 'transition'
            elif any(word in ' '.join(texts) for word in END_WORDS):
                role = 'end'
            pages.append({
                'page': index,
                'role': role,
                'visibleRatio': round(ratio, 3),
                'texts': len(texts),
                'sample': texts[:2],
            })
        out = folder / 'pages.json'
        out.write_text(json.dumps({'effect': folder.name, 'pages': pages},
                                  ensure_ascii=False, indent=1), encoding='utf-8')
        summary = ', '.join('p%d:%s' % (p['page'], p['role']) for p in pages)
        print('%-18s %s' % (folder.name, summary))


if __name__ == '__main__':
    main()
