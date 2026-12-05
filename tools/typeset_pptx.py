# -*- coding: utf-8 -*-
"""把整份 PPTX 的所有文本框交给 typeset 自动断行/字号适配，输出新文件。

用法：
  python typeset_pptx.py <src.pptx> <dst.pptx>
输出 JSON：{ok, output, shapes, report, errors}
"""
import json
import sys
import os
from pathlib import Path

LIB = Path(os.environ.get("PPT_EFFECTS_LIB") or r"D:\DSH效果库\ppt-effects")
sys.path.insert(0, str(LIB / "tools"))

from pptx import Presentation  # noqa: E402
from typeset import process_pptx  # noqa: E402


def main() -> int:
    if len(sys.argv) < 3:
        print(json.dumps({"ok": False, "error": "usage: typeset_pptx.py src dst"}, ensure_ascii=False))
        return 1
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    if not src.exists():
        print(json.dumps({"ok": False, "error": "missing: %s" % src}, ensure_ascii=False))
        return 1
    prs = Presentation(str(src))
    entries = []
    for slide in prs.slides:
        part = str(slide.part.partname).lstrip('/')
        for shape in slide.shapes:
            if not getattr(shape, "has_text_frame", False) or not shape.has_text_frame:
                continue
            text = shape.text_frame.text.strip()
            if not text:
                continue
            max_pt = 32.0
            for paragraph in shape.text_frame.paragraphs:
                for run in paragraph.runs:
                    if run.font.size is not None:
                        max_pt = max(max_pt, float(run.font.size.pt))
            entries.append((part, shape.name, text, max_pt, 20.0, 20))
    if not entries:
        print(json.dumps({"ok": False, "error": "no text shapes"}, ensure_ascii=False))
        return 1
    try:
        report = process_pptx(str(src), str(dst), entries, grow=True)
    except Exception as error:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        return 1
    print(json.dumps({
        "ok": True,
        "output": str(dst),
        "shapes": len(entries),
        "report": report,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
