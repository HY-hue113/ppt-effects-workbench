# -*- coding: utf-8 -*-
"""从效果库生成预览缩略图，并把 base64 数据嵌入 client.js。

用法（runtime python）：
  <runtime>\\python.exe tools\\build_effect_previews.py

覆盖：
  - 动效：效果库 effects/ 下全部编号效果（spec.json 的 id/name/summary/preview）
  - 学术：配色总览 / 学术导航0 / 学术模板1 六版式
输出：
  preview/effect-*.jpg、preview/manifest.json
  client.js 中 BEGIN/END EFFECT PREVIEWS 之间的 EFFECT_PREVIEWS 常量
"""
import base64
import io
import json
import re
import os
from pathlib import Path

from PIL import Image

LIB = Path(os.environ.get("PPT_EFFECTS_LIB") or r"D:\DSH效果库\ppt-effects")
PLUGIN = Path(__file__).resolve().parent.parent
CLIENT = PLUGIN / "client.js"
PREVIEW_DIR = PLUGIN / "preview"
MAX_WIDTH = 900
QUALITY = 68
BEGIN = "    // BEGIN EFFECT PREVIEWS"
END = "    // END EFFECT PREVIEWS"


def catalog_version_specs():
    """按库侧 effect-catalog.json 的 versions 顺序返回 {效果目录: [(目录名, 标签)]}。

    目录文件缺失（如 core 包）时返回空字典，仍按预览子目录名排序兜底。
    """
    orders = {}
    path = LIB / "effect-catalog.json"
    try:
        catalog = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return orders
    for entry in catalog.get("effects") or []:
        versions = entry.get("versions")
        if not isinstance(versions, list) or not versions:
            continue
        shot = str(entry.get("shotDir") or "").replace("\\", "/").rstrip("/")
        effect_name = shot.rsplit("/", 1)[-1] if shot else ""
        specs = []
        for version in versions:
            if not isinstance(version, dict):
                continue
            rel = str(version.get("dir") or "").replace("\\", "/").rstrip("/")
            sub = rel.rsplit("/", 1)[-1] if rel else ""
            if sub:
                specs.append((sub, str(version.get("label") or sub)))
        if effect_name and specs:
            orders[effect_name] = specs
    return orders


def pick_image(effect_dir: Path, spec: dict):
    preview = spec.get("preview")
    if isinstance(preview, str):
        candidate = LIB / preview
        if candidate.is_file():
            return candidate
    preview_dir = effect_dir / "preview"
    if preview_dir.is_dir():
        for name in ("基准帧.png", "基准帧_p01.png", "高亮帧_p06.png"):
            candidate = preview_dir / name
            if candidate.is_file():
                return candidate
        images = sorted(
            p for p in preview_dir.iterdir()
            if p.suffix.lower() in (".png", ".jpg", ".jpeg")
        )
        if images:
            return images[0]
    return None


def motion_entries():
    effects_dir = LIB / "effects"
    catalog_versions = catalog_version_specs()
    for effect_dir in sorted(effects_dir.iterdir(), key=lambda p: p.name):
        if not effect_dir.is_dir() or not re.match(r"^\d{3}_", effect_dir.name):
            continue
        spec = {}
        spec_path = effect_dir / "spec.json"
        if spec_path.is_file():
            spec = json.loads(spec_path.read_text(encoding="utf-8"))
        effect_id = spec.get("id") or f"效果{int(effect_dir.name[:3])}"
        name = spec.get("name") or effect_dir.name.split("_", 1)[-1]
        summary = spec.get("summary") or ""
        image = pick_image(effect_dir, spec)
        if image is None:
            continue
        preview_dir = PLUGIN.parent / "free" / "previews" / "effects" / effect_dir.name
        frames = len(list(preview_dir.glob("p*.jpg"))) if preview_dir.is_dir() else 1
        # 多版本效果（如 019 免抠/抠图）：每个版本一个子目录，lightbox 底部 bar 出切换按钮
        versions = []
        if preview_dir.is_dir():
            sub_dirs = [p for p in preview_dir.iterdir() if p.is_dir()]
            tree = catalog_versions.get(effect_dir.name, [])
            order_index = {sub: index for index, (sub, _label) in enumerate(tree)}
            label_by_sub = {sub: label for sub, label in tree}
            ordered_subs = sorted(
                sub_dirs,
                key=lambda p: (order_index.get(p.name, len(order_index)), p.name),
            )
            for sub in ordered_subs:
                count = len(list(sub.glob("p*.jpg")))
                if count:
                    versions.append({
                        "label": label_by_sub.get(sub.name, sub.name),
                        "dir": "previews/effects/%s/%s" % (effect_dir.name, sub.name),
                        "frames": count,
                    })
        yield {
            "id": effect_id,
            "name": name,
            "summary": summary,
            "image": image,
            "group": "motion",
            "kind": "page",
            "layout": None,
            "palette": None,
            "frames": max(1, frames),
            "shotDir": "previews/effects/" + effect_dir.name,
            **({"versions": versions} if len(versions) > 1 else {}),
        }


def academic_entries():
    academic = LIB / "effects" / "academic"
    src_dir = PLUGIN / "preview-src"
    overview = LIB / "palette-tools" / "preview" / "配色预览.png"
    if overview.is_file():
        yield {
            "id": "配色总览",
            "name": "11 套配色总览",
            "summary": "主推四色（蓝/红/绿/紫）+ 7 套学科配色；点图放大看色值",
            "image": overview,
            "group": "academic",
            "kind": "overview",
            "frames": 1,
            "layout": None,
            "palette": None,
        }
    nav_image = src_dir / "nav-blue.png"
    if not nav_image.is_file():
        nav_image = academic / "学术导航0" / "preview" / "学术蓝_p01.png"
    if nav_image.is_file():
        yield {
            "id": "学术导航0",
            "name": "学术导航0（学术蓝示例）",
            "summary": "纵横导航栏 · 偏学术风；整页配色示例暂只展示学术蓝，其余配色见总览并在生成时重渲染",
            "image": nav_image,
            "group": "academic",
            "kind": "page",
            "frames": 1,
            "layout": "学术导航0",
            "palette": "学术蓝",
        }
    template_preview = academic / "templates" / "学术模板1" / "preview"
    for number in range(1, 7):
        rendered = src_dir / f"layout-{number}.png"
        image = rendered if rendered.is_file() else template_preview / f"导航栏{number}_p07.png"
        if not image.is_file():
            continue
        nav = "左侧导航" if number == 6 else "顶部导航"
        yield {
            "id": f"学术模板1·导航栏{number}",
            "name": f"学术模板1 · 导航栏{number}（{nav}）",
            "summary": f"{nav} · 内容页（含导航栏）；先定配色，再填标题/正文/图片",
            "image": image,
            "group": "academic",
            "kind": "page",
            "frames": 1,
            "layout": f"导航栏{number}",
            "palette": None,
        }


def thumb_data_url(image_path: Path, thumb_name: str, max_width: int, quality: int) -> str:
    with Image.open(image_path) as image:
        image = image.convert("RGB")
        if image.width > max_width:
            height = round(image.height * max_width / image.width)
            image = image.resize((max_width, height), Image.LANCZOS)
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=quality, optimize=True)
        data = buffer.getvalue()
    (PREVIEW_DIR / thumb_name).write_bytes(data)
    return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")


def thumb_name_for(entry: dict) -> str:
    if entry.get("kind") == "overview":
        return "palette-overview.jpg"
    if entry.get("group") == "build":
        return f"build-{entry['kind']}-{entry['id']}.jpg"
    if entry.get("layout") == "学术导航0":
        palette = {"学术蓝": "blue", "学术红": "red", "学术绿": "green", "学术紫": "purple"}
        return f"academic-nav-{palette.get(entry.get('palette'), 'x')}.jpg"
    if str(entry.get("id", "")).startswith("学术模板1·导航栏"):
        number = int(entry["id"].split("导航栏")[-1])
        return f"academic-layout-{number:02d}.jpg"
    match = re.search(r"\d+", entry["id"])
    if match:
        return f"{entry['group']}-{int(match.group()):03d}.jpg"
    return re.sub(r"[^0-9A-Za-z_-]", "_", entry["id"])[:40] + ".jpg"


def manifest_image(path: Path) -> str:
    """manifest 里的 image 一律写相对路径 + 正斜杠（库里/插件目录各取相对根）。"""
    target = Path(path)
    for root in (LIB, PLUGIN.parent):
        try:
            return target.relative_to(root).as_posix()
        except ValueError:
            continue
    return str(target).replace("\\", "/")


def main() -> int:
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    items = []
    manifest = []
    # 2026-11-26：搭建模式已删除，文框/标题/导航/图片框预览不再需要，只保留动效 + 学术
    for entry in list(motion_entries()) + list(academic_entries()):
        thumb_name = thumb_name_for(entry)
        width = 300 if entry.get("kind") in ("title", "nav", "textbox", "image") and entry["group"] == "build" else (480 if entry["group"] == "build" else MAX_WIDTH)
        quality = 62 if entry.get("kind") in ("title", "nav", "textbox", "image") and entry["group"] == "build" else (68 if entry["group"] == "build" else QUALITY)
        data_url = thumb_data_url(entry["image"], thumb_name, width, quality)
        item = {
            "id": entry["id"],
            "group": entry["group"],
            "kind": entry["kind"],
            "layout": entry["layout"],
            "palette": entry["palette"],
            "name": entry["name"],
            "summary": entry["summary"],
            "thumb": data_url,
        }
        if entry.get("frames"):
            item["frames"] = int(entry["frames"])
        if entry.get("shotDir"):
            item["shotDir"] = entry["shotDir"]
        if entry.get("versions"):
            item["versions"] = entry["versions"]
        items.append(item)
        manifest.append({
            "id": entry["id"],
            "group": entry["group"],
            "kind": entry["kind"],
            "layout": entry["layout"],
            "palette": entry["palette"],
            "name": entry["name"],
            "summary": entry["summary"],
            # 库里一律写相对路径，别把本机绝对路径提交进仓库
            "image": manifest_image(entry["image"]),
            "thumbFile": thumb_name,
        })
    (PREVIEW_DIR / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    block = (
        BEGIN + " (generated by tools/build_effect_previews.py)\n"
        + "    const EFFECT_PREVIEWS = "
        + json.dumps(items, ensure_ascii=False, indent=6)
        + "\n" + END
    )
    lines = CLIENT.read_text(encoding="utf-8").splitlines()
    start = next((i for i, line in enumerate(lines) if "BEGIN EFFECT PREVIEWS" in line), None)
    end = next((i for i, line in enumerate(lines) if "END EFFECT PREVIEWS" in line), None)
    if start is None or end is None or end <= start:
        raise SystemExit("client.js 中未找到 EFFECT PREVIEWS 标记")
    updated = "\n".join(lines[:start] + block.splitlines() + lines[end + 1:]) + "\n"
    CLIENT.write_text(updated, encoding="utf-8", newline="\r\n")
    total = sum(len(item["thumb"]) for item in items)
    counts = {}
    for item in items:
        counts[item["group"]] = counts.get(item["group"], 0) + 1
    print(f"previews: {len(items)} {counts}, embedded {total / 1024:.1f} KiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
