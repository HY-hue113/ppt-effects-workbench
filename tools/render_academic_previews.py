# -*- coding: utf-8 -*-
"""用 PowerPoint COM 重渲染学术预览（以当前参考件为准，避免使用库内过期/重复的 preview PNG）。

输出到 plugin/preview-src/：
  nav-blue.png            （学术导航0，第 1 页；整页配色示例暂只提供学术蓝）
  layout-1.png … layout-6.png（学术模板1 六版式，第 7 页，带顶部/左侧导航）

依赖：pywin32 + 本机 PowerPoint。用法（runtime python）：
  <runtime>\\python.exe tools\\render_academic_previews.py
"""
import os
from pathlib import Path

import win32com.client

LIB = Path(os.environ.get("PPT_EFFECTS_LIB") or r"D:\DSH效果库\ppt-effects")
PLUGIN = Path(__file__).resolve().parent.parent
SRC_DIR = PLUGIN / "preview-src"

NAV_REF = LIB / "effects" / "academic" / "学术导航0" / "reference" / "学术导航0-纵横导航栏-偏学术.pptx"
LAYOUT_REF = LIB / "effects" / "academic" / "templates" / "学术模板1" / "reference"


def main() -> int:
    SRC_DIR.mkdir(parents=True, exist_ok=True)
    app = win32com.client.DispatchEx("PowerPoint.Application")
    app.Visible = True
    try:
        presentation = app.Presentations.Open(str(NAV_REF), ReadOnly=True, WithWindow=False)
        out = SRC_DIR / "nav-blue.png"
        presentation.Slides(1).Export(str(out), "PNG", 1600, 900)
        presentation.Close()
        print(f"nav -> {out.name} ({out.stat().st_size} bytes)")

        for number in range(1, 7):
            source = LAYOUT_REF / f"学术蓝-导航栏{number}-可编辑模板.pptx"
            presentation = app.Presentations.Open(str(source), ReadOnly=True, WithWindow=False)
            out = SRC_DIR / f"layout-{number}.png"
            presentation.Slides(7).Export(str(out), "PNG", 1600, 900)
            presentation.Close()
            print(f"layout {number} -> {out.name} ({out.stat().st_size} bytes)")
    finally:
        app.Quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
