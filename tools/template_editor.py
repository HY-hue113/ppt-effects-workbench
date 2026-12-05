# -*- coding: utf-8 -*-
"""模板占位符查看与改名。

用法：
  python template_editor.py inspect <模板.pptx>
  python template_editor.py apply <模板.pptx> <输出.pptx> <edits.json>

edits.json: [{"slide":1,"id":12,"name":"标题"}, ...]
只改 cNvPr/@name，不重建形状；输出新文件。
"""
import json
import sys
import zipfile
from pathlib import Path

from lxml import etree
from pptx import Presentation

P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"


def inspect(source: Path):
    prs = Presentation(str(source))
    data = []
    for index, slide in enumerate(prs.slides, 1):
        shapes = []
        for shape in slide.shapes:
            text = ""
            if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
                text = shape.text_frame.text.strip()
            shapes.append({
                "id": shape.shape_id,
                "name": shape.name,
                "text": text,
                "type": "图片" if shape.shape_type == 13 else ("文本" if text else "其他"),
            })
        data.append({"page": index, "shapes": shapes})
    print(json.dumps({"ok": True, "file": str(source), "slides": data}, ensure_ascii=False))
    return 0


def apply(source: Path, output: Path, edits_path: Path):
    edits = json.loads(edits_path.read_text(encoding="utf-8-sig"))
    if not isinstance(edits, list):
        raise SystemExit("edits must be a list")
    prs = Presentation(str(source))
    parts = [str(slide.part.partname).lstrip("/") for slide in prs.slides]
    allowed = {"标题", "文本", "图片", "学校名称"}
    grouped = {}
    for edit in edits:
        page = int(edit.get("slide") or 0)
        shape_id = str(edit.get("id") or "")
        name = str(edit.get("name") or "")
        if page < 1 or page > len(parts) or not shape_id or name not in allowed:
            raise SystemExit("invalid edit: %s" % edit)
        grouped.setdefault(parts[page - 1], []).append((shape_id, name))

    with zipfile.ZipFile(source) as z:
        items = {n: z.read(n) for n in z.namelist()}
    for part, changes in grouped.items():
        if part not in items:
            raise SystemExit("slide part missing: %s" % part)
        root = etree.fromstring(items[part])
        for shape_id, name in changes:
            hit = None
            for nv in root.iter("{%s}cNvPr" % P):
                if nv.get("id") == shape_id:
                    hit = nv
                    break
            if hit is None:
                raise SystemExit("shape not found: %s" % shape_id)
            hit.set("name", name)
        items[part] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z:
        for name, blob in items.items():
            z.writestr(name, blob)
    print(json.dumps({"ok": True, "output": str(output), "edits": sum(len(v) for v in grouped.values())}, ensure_ascii=False))
    return 0


def main() -> int:
    if len(sys.argv) < 3:
        print(json.dumps({"ok": False, "error": "usage: template_editor.py inspect|apply ..."}, ensure_ascii=False))
        return 1
    command = sys.argv[1]
    source = Path(sys.argv[2])
    if not source.exists():
        print(json.dumps({"ok": False, "error": "missing: %s" % source}, ensure_ascii=False))
        return 1
    if command == "inspect":
        return inspect(source)
    if command == "apply" and len(sys.argv) >= 5:
        return apply(source, Path(sys.argv[3]), Path(sys.argv[4]))
    print(json.dumps({"ok": False, "error": "bad command"}, ensure_ascii=False))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
