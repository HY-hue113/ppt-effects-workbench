# -*- coding: utf-8 -*-
"""检查 PPTX 指定接缝页的 morph 退化风险；可选改成淡入。

用法：
  python seam_check.py <file.pptx> <pages: 4,9,14> [--fix]
输出 JSON：{ok, file, lines, fixed}
"""
import json
import sys
import os
from pathlib import Path

LIB = Path(os.environ.get("PPT_EFFECTS_LIB") or r"D:\DSH效果库\ppt-effects")
sys.path.insert(0, str(LIB / "free-mode"))

from free_kit import inspect_seams  # noqa: E402


def main() -> int:
    if len(sys.argv) < 3:
        print(json.dumps({"ok": False, "error": "usage: seam_check.py file pages [--fix]"}, ensure_ascii=False))
        return 1
    source = Path(sys.argv[1])
    if not source.exists():
        print(json.dumps({"ok": False, "error": "missing: %s" % source}, ensure_ascii=False))
        return 1
    pages = [int(item) for item in sys.argv[2].replace("，", ",").split(",") if item.strip().isdigit()]
    fix = "--fix" in sys.argv[3:]
    try:
        lines, fixed = inspect_seams(str(source), pages, fix)
    except Exception as error:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, "file": str(source), "lines": lines, "fixed": fixed}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
