# -*- coding: utf-8 -*-
"""扫描 PPTX 的文本溢出/字号风险，不修改文件。

用法：
  python typeset_scan.py <file.pptx>
输出 JSON：{ok, total, changes, overflow, report}
"""
import json
import sys
import os
from pathlib import Path

LIB = Path(os.environ.get("PPT_EFFECTS_LIB") or r"D:\DSH效果库\ppt-effects")
sys.path.insert(0, str(LIB / "tools"))

from pptx import Presentation  # noqa: E402
from typeset import fit_block  # noqa: E402

EMU = 9525


def current_pt(shape):
    point = None
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            if run.font.size is not None:
                point = max(point or 0, float(run.font.size.pt))
    return point


def main() -> int:
    if len(sys.argv) < 2:
        print(json.dumps({"ok": False, "error": "usage: typeset_scan.py file.pptx"}, ensure_ascii=False))
        return 1
    source = Path(sys.argv[1])
    if not source.exists():
        print(json.dumps({"ok": False, "error": "missing: %s" % source}, ensure_ascii=False))
        return 1
    prs = Presentation(str(source))
    total = 0
    changes = []
    overflow = []
    for page, slide in enumerate(prs.slides, 1):
        for shape in slide.shapes:
            if not getattr(shape, "has_text_frame", False) or not shape.has_text_frame:
                continue
            text = shape.text_frame.text.strip()
            if not text:
                continue
            total += 1
            width = max(12, int((shape.width or 0) / EMU) - 24)
            height = max(10, int((shape.height or 0) / EMU) - 20)
            before = current_pt(shape)
            max_lines = 1 if height < 50 else 3
            result = fit_block(text, width, height, max_pt=before or 28, min_pt=20, max_lines=max_lines)
            entry = {
                "page": page,
                "shape": shape.name,
                "text": text[:18],
                "box_h": height,
                "need_h": result["need_h"],
                "pt": result["pt"],
                "before": before,
                "lines": len(result["lines"]),
                "overflow": bool(result["overflow"]),
            }
            if entry["overflow"]:
                overflow.append(entry)
            elif before is not None and result["pt"] != before:
                changes.append(entry)
    print(json.dumps({
        "ok": True,
        "file": str(source),
        "total": total,
        "changes": len(changes),
        "overflow": len(overflow),
        "report": (overflow + changes)[:12],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
