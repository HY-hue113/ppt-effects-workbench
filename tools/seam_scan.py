# -*- coding: utf-8 -*-
"""扫描整份 PPTX：哪些页使用 morph、哪些接缝有退化风险。

用法：
  python seam_scan.py <file.pptx>
输出 JSON：{ok, total, morphPages, riskPages}
"""
import json
import sys
import os
from pathlib import Path

LIB = Path(os.environ.get("PPT_EFFECTS_LIB") or r"D:\DSH效果库\ppt-effects")
sys.path.insert(0, str(LIB / "free-mode"))

from pptx import Presentation  # noqa: E402
from free_kit import _has_morph, _slide_names  # noqa: E402


def main() -> int:
    if len(sys.argv) < 2:
        print(json.dumps({"ok": False, "error": "usage: seam_scan.py file.pptx"}, ensure_ascii=False))
        return 1
    source = Path(sys.argv[1])
    if not source.exists():
        print(json.dumps({"ok": False, "error": "missing: %s" % source}, ensure_ascii=False))
        return 1
    total = len(Presentation(str(source)).slides)
    morph_pages = []
    risk_pages = []
    for page in range(2, total + 1):
        try:
            morph = _has_morph(str(source), page)
            common = len(_slide_names(str(source), page - 1) & _slide_names(str(source), page))
        except Exception:  # noqa: BLE001
            continue
        if morph:
            morph_pages.append(page)
            if common < 2:
                risk_pages.append(page)
    print(json.dumps({
        "ok": True, "file": str(source), "total": total,
        "morphPages": morph_pages, "riskPages": risk_pages,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
