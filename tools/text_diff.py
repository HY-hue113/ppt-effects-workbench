# -*- coding: utf-8 -*-
"""检查 PPTX 里 old=new 的命中次数，不修改文件。

用法：
  python text_diff.py <file.pptx> <old=new> [old2=new2 ...]
输出 JSON：{ok, pairs:[{old,new,count,shapes}], total}
"""
import json
import sys
from pathlib import Path

from pptx import Presentation


def main() -> int:
    if len(sys.argv) < 3:
        print(json.dumps({"ok": False, "error": "usage: text_diff.py file old=new"}, ensure_ascii=False))
        return 1
    source = Path(sys.argv[1])
    if not source.exists():
        print(json.dumps({"ok": False, "error": "missing: %s" % source}, ensure_ascii=False))
        return 1
    prs = Presentation(str(source))
    texts = []
    for slide_index, slide in enumerate(prs.slides, 1):
        for shape in slide.shapes:
            if not getattr(shape, "has_text_frame", False) or not shape.has_text_frame:
                continue
            text = shape.text_frame.text
            if text.strip():
                texts.append((slide_index, shape.name, text))
    pairs = []
    total = 0
    for pair in sys.argv[2:]:
        old, _, new = pair.partition("=")
        if not old:
            continue
        shapes = []
        count = 0
        for slide_index, name, text in texts:
            hits = text.count(old)
            if hits:
                count += hits
                shapes.append({"slide": slide_index, "shape": name, "hits": hits})
        total += count
        pairs.append({"old": old, "new": new, "count": count, "shapes": shapes})
    print(json.dumps({"ok": True, "file": str(source), "pairs": pairs, "total": total}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
