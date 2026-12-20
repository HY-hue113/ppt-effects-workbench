# -*- coding: utf-8 -*-
"""刷新工作台侧可自动重建的资产，并汇总仍需人工/库侧处理的项。

用法：
  python tools/refresh_workbench_assets.py --check
  python tools/refresh_workbench_assets.py
  python tools/refresh_workbench_assets.py --previews
  python tools/refresh_workbench_assets.py --skip-render
  python tools/refresh_workbench_assets.py --check --visual

默认（不带 --check）会：
  1. 从效果库 spec.preview 重建卡片缩略图（会更新 client.js 内嵌预览块）
  2. 重渲染过期/缺失的素材预览（需要 PowerPoint）
  3. 刷新过期/缺失的动效预览视频（需要 PowerPoint）
  4. --previews 时，额外刷新映射明确的效果预览帧（需要 PowerPoint）

只读检查 --check 不写任何东西。--skip-render 跳过所有 PowerPoint 步骤。
--visual 额外跑全量视觉矩阵对比，只对比不更新基线。

本脚本不改效果库文件、不改视觉基线；效果预览帧只会在加 --previews 时交给
tools/refresh_effect_previews.py 处理映射明确的部分，多版本/学术等映射未确认的项目不会覆盖。
检测到 POWERPNT.EXE 正在运行时，所有 PowerPoint 步骤会自动跳过。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
HOME = Path.home()
DEFAULT_LIB = HOME / "DSH效果库" / "ppt-effects"
DEFAULT_WS = HOME / "Documents" / "deepseek-harness" / "default-workspace"


def _utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _config() -> dict:
    try:
        return json.loads((HOME / ".dsh" / "ppt-effects-workbench.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _expand(value: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(str(value))))


def resolve_paths() -> tuple[Path, Path]:
    cfg = _config()
    lib = os.environ.get("PPT_EFFECTS_LIB") or cfg.get("libraryRoot") or str(DEFAULT_LIB)
    ws = os.environ.get("DSH_WORKSPACE") or cfg.get("workspaceRoot") or str(DEFAULT_WS)
    return _expand(lib), _expand(ws)


def make_env(lib: Path, ws: Path) -> dict:
    env = os.environ.copy()
    env["PPT_EFFECTS_LIB"] = str(lib)
    env["DSH_WORKSPACE"] = str(ws)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def run(cmd: list[str], env: dict, capture: bool = True) -> tuple[int, str]:
    print("$ " + " ".join(cmd), flush=True)
    if capture:
        proc = subprocess.run(
            cmd, cwd=str(PLUGIN), env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace",
        )
        if proc.stdout and proc.stdout.strip():
            print(proc.stdout.rstrip(), flush=True)
        if proc.stderr and proc.stderr.strip():
            print(proc.stderr.rstrip(), file=sys.stderr, flush=True)
        return proc.returncode, proc.stdout or ""
    return subprocess.run(cmd, cwd=str(PLUGIN), env=env).returncode, ""


def sha256(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except Exception:
        return ""


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def powerpoint_running() -> bool:
    if os.name != "nt":
        return False
    try:
        proc = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq POWERPNT.EXE", "/NH"],
            capture_output=True, timeout=30,
        )
        return b"POWERPNT.EXE" in proc.stdout.upper()
    except Exception:
        return False


def manifest_entries() -> list:
    data = read_json(PLUGIN / "preview" / "manifest.json")
    if isinstance(data, dict):
        data = data.get("value") or []
    return data if isinstance(data, list) else []


def library_preview_source(image: str, lib: Path, ws: Path) -> Path | None:
    image = str(image or "").replace("\\", "/").strip()
    if not image:
        return None
    if image.startswith("ppt-effects-workbench/"):
        return ws / image
    if re.match(r"^[A-Za-z]:/", image):
        return Path(image)
    return lib / image


def thumbnail_staleness(lib: Path, ws: Path) -> list[str]:
    entries = manifest_entries()
    if not entries:
        return ["缺少或读不到 preview/manifest.json"]
    stale: list[str] = []
    for entry in entries:
        source = library_preview_source(entry.get("image", ""), lib, ws)
        thumb = PLUGIN / "preview" / str(entry.get("thumbFile") or "")
        if source is None:
            continue
        if not source.exists():
            stale.append("%s（缺源图 %s）" % (entry.get("id"), entry.get("image")))
        elif not thumb.exists() or thumb.stat().st_mtime < source.stat().st_mtime:
            stale.append(entry.get("id") or str(entry.get("thumbFile") or ""))
    catalog = read_json(lib / "effect-catalog.json")
    if isinstance(catalog, dict) and isinstance(catalog.get("effects"), list):
        ready = sum(1 for item in catalog["effects"] if (item.get("status") or {}).get("workbench") == "ready")
        if ready > len(entries):
            stale.append("目录 ready %d 条，但缩略图清单只有 %d 条" % (ready, len(entries)))
    return stale


def parse_material_warnings(text: str) -> tuple[list[str], list[str]]:
    stale: list[str] = []
    source_errors: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        match = re.match(r"^WARN (.+?) (?:缺预览 p01\.jpg|预览比 source 旧)$", line)
        if match:
            stale.append(match.group(1).strip())
            continue
        match = re.match(r"^FAIL (.+?) 的 source 比参考件旧", line)
        if match:
            source_errors.append(match.group(1).strip())
    return sorted(set(stale)), sorted(set(source_errors))


def catalog_frame_check(lib: Path, ws: Path) -> tuple[int, list[str]]:
    catalog = read_json(lib / "effect-catalog.json")
    if not isinstance(catalog, dict) or not isinstance(catalog.get("effects"), list):
        return 0, ["读不到效果目录"]
    root = ws / str(catalog.get("previewRoot") or "free/previews")
    missing: list[str] = []
    checked = 0
    for item in catalog["effects"]:
        if (item.get("status") or {}).get("workbench") != "ready":
            continue
        groups = [(item.get("shotDir"), item.get("frames"), item.get("id"))]
        for version in item.get("versions") or []:
            groups.append((version.get("dir"), version.get("frames"), "%s/%s" % (item.get("id"), version.get("label"))))
        for rel, frames, label in groups:
            try:
                count = int(frames)
            except Exception:
                continue
            folder = root / str(rel or "")
            for page in range(1, count + 1):
                checked += 1
                if not (folder / ("p%02d.jpg" % page)).exists():
                    missing.append("%s p%02d.jpg" % (label, page))
    return checked, missing


def preview_reference_staleness(lib: Path, ws: Path) -> list[str]:
    effects = lib / "effects"
    previews = ws / "free" / "previews" / "effects"
    stale: list[str] = []
    if not effects.exists() or not previews.exists():
        return stale
    for folder in sorted(effects.iterdir()):
        if not folder.is_dir() or not re.match(r"^\d{3}_", folder.name):
            continue
        ref_dir = folder / "reference"
        if not ref_dir.exists():
            continue
        refs = list(ref_dir.glob("*.pptx"))
        if not refs:
            continue
        newest = max(ref.stat().st_mtime for ref in refs)
        preview = previews / folder.name / "p01.jpg"
        if not preview.exists() or preview.stat().st_mtime < newest:
            stale.append(folder.name)
    return stale


def main() -> int:
    _utf8_stdio()
    parser = argparse.ArgumentParser(
        description="刷新工作台侧可自动重建的资产（不改效果库、不改视觉基线）",
    )
    parser.add_argument("--check", action="store_true", help="只读检查，不写文件")
    parser.add_argument("--skip-render", action="store_true", help="跳过所有 PowerPoint 步骤")
    parser.add_argument("--previews", action="store_true", help="额外刷新映射明确的效果预览帧")
    parser.add_argument("--visual", action="store_true", help="额外跑全量视觉矩阵对比（不更新基线）")
    args = parser.parse_args()

    apply = not args.check
    lib, ws = resolve_paths()
    print("== 本地资产刷新 ==")
    print("工作台:", PLUGIN)
    print("效果库:", lib)
    print("工作区:", ws)
    print("模式:", "check（只读）" if args.check else "apply（安全重建）")
    if not lib.exists():
        print("FAIL 效果库目录不存在:", lib)
        return 2
    if not ws.exists():
        print("FAIL 工作区目录不存在:", ws)
        return 2
    env = make_env(lib, ws)

    pending: list[str] = []
    ppt_open = powerpoint_running()
    render_allowed = not args.skip_render and not ppt_open
    if ppt_open:
        print("WARN 检测到 POWERPNT.EXE 正在运行，PowerPoint 步骤会跳过（先关闭 PowerPoint 再重跑）")

    # 1) 卡片缩略图：检测来源图/预览清单；apply 时重跑生成器。
    print("\n== 卡片缩略图 ==")
    stale_thumbs = thumbnail_staleness(lib, ws)
    if apply:
        before = sha256(PLUGIN / "client.js")
        rc, _ = run([sys.executable, str(PLUGIN / "tools" / "build_effect_previews.py")], env)
        after = sha256(PLUGIN / "client.js")
        if rc != 0:
            pending.append("缩略图生成器失败")
        elif before != after:
            print("缩略图/内嵌预览块已更新（client.js 有变化，需预览并提交）")
        else:
            print("缩略图未变化")
    else:
        if stale_thumbs:
            pending.append("缩略图需要重建：" + "、".join(stale_thumbs[:12]))
            print("需要重建:", "、".join(stale_thumbs[:12]))
        else:
            print("OK 缩略图来源与清单一致")

    # 2) 素材预览：先跑检查；过期项在 apply 且可渲染时逐个重渲染。
    print("\n== 素材同步与素材预览 ==")
    rc, output = run([sys.executable, str(PLUGIN / "tools" / "check_material_sync.py")], env)
    material_stale, source_errors = parse_material_warnings(output)
    if rc != 0:
        pending.append("素材源/预览检查有错误")
    if material_stale:
        if apply and render_allowed:
            skipped_sources = set(source_errors)
            for name in material_stale:
                if name in skipped_sources:
                    print("SKIP 素材源仍比参考件旧，先由库侧同步:", name)
                    continue
                run([sys.executable, str(PLUGIN / "tools" / "build_material_previews.py"), "--force", "--only", name], env)
            rc2, output2 = run([sys.executable, str(PLUGIN / "tools" / "check_material_sync.py")], env)
            material_stale, source_errors = parse_material_warnings(output2)
            if rc2 != 0:
                pending.append("素材源/预览检查仍有错误")
            if material_stale:
                pending.append("仍有素材预览过期：" + "、".join(material_stale[:12]))
        elif apply:
            pending.append("素材预览待渲染（PowerPoint 不可用或被跳过）：" + "、".join(material_stale[:12]))
        else:
            pending.append("素材预览需要重建：" + "、".join(material_stale[:12]))
    if source_errors:
        pending.append("素材源比参考件旧（需库侧同步）：" + "、".join(source_errors[:12]))

    # 3) 动效视频：先只读查过期；apply 且可渲染时刷新。
    print("\n== 动效预览视频 ==")
    rc, output = run([sys.executable, str(PLUGIN / "tools" / "refresh_effect_videos.py"), "--check"], env)
    match = re.search(r"过期\s*(\d+)\s*个", output)
    video_stale = int(match.group(1)) if match else (1 if rc != 0 else 0)
    if video_stale:
        print("过期视频:", video_stale, "个")
        if apply and render_allowed:
            run([sys.executable, str(PLUGIN / "tools" / "refresh_effect_videos.py")], env)
            rc2, output2 = run([sys.executable, str(PLUGIN / "tools" / "refresh_effect_videos.py"), "--check"], env)
            match2 = re.search(r"过期\s*(\d+)\s*个", output2)
            if match2 and int(match2.group(1)) > 0:
                pending.append("仍有 %s 个视频过期（可能渲染失败）" % match2.group(1))
        elif apply:
            pending.append("视频待刷新（PowerPoint 不可用或被跳过）")
        else:
            pending.append("视频需要刷新：%d 个" % video_stale)
    else:
        print("OK 无过期视频")

    # 4) 效果目录预览帧：先检查与提示；--previews 时调用安全刷新工具。
    print("\n== 效果目录预览帧 ==")
    checked, missing_frames = catalog_frame_check(lib, ws)
    if missing_frames:
        pending.append("效果目录预览帧缺失：%d 帧" % len(missing_frames))
        print("缺帧:", "；".join(missing_frames[:12]))
    else:
        print("OK 目录 ready 条目/版本的 %d 帧齐全" % checked)
    stale_reference_previews = preview_reference_staleness(lib, ws)
    if stale_reference_previews:
        pending.append("参考件比预览帧新（预览帧重建见 refresh_effect_previews.py）：" + "、".join(stale_reference_previews[:12]))
        print("预览帧需重建（映射明确的可用 refresh_effect_previews.py；其余需库侧映射）:", "、".join(stale_reference_previews[:12]))
    else:
        print("OK 预览帧不早于参考件（自动检查未发现过期）")

    if args.previews:
        print("\n== 效果预览帧（安全映射） ==")
        preview_cmd = [sys.executable, str(PLUGIN / "tools" / "refresh_effect_previews.py"),
                       "--check" if args.check else "--apply"]
        if not render_allowed:
            preview_cmd.append("--skip-render")
        rc, _ = run(preview_cmd, env)
        if rc != 0:
            pending.append("效果预览帧有需处理项（含需库侧映射，详见上方输出）")

    # 5) 视觉矩阵：只对比，不自动更新基线。
    if args.visual:
        print("\n== 视觉矩阵对比（不更新基线） ==")
        if not render_allowed:
            print("SKIP 需要 PowerPoint，当前被跳过")
            pending.append("视觉矩阵对比被跳过（PowerPoint 不可用或 --skip-render）")
        else:
            rc, output = run(
                [sys.executable, str(PLUGIN / "tools" / "visual_matrix.py"),
                 "--effects", "001..023", "--pages", "auto"],
                env,
            )
            if rc != 0:
                pending.append("视觉矩阵对比有失败项（基线未自动更新）")
            else:
                print("OK 视觉矩阵对比通过")
    else:
        print("\n未运行视觉矩阵；需要时加 --visual，基线更新仍需人工确认。")

    print("\n== 汇总 ==")
    if pending:
        print("仍需处理：")
        for item in pending:
            print(" - " + item)
    else:
        print("OK 本次自动检查/刷新范围内没有待处理项")
    print("效果预览帧只在 --previews 时由安全映射工具处理；视觉基线和效果库源文件不会自动覆盖。")
    print("完成后请运行: node tools\\quality_gate.mjs")
    return 1 if pending else 0


if __name__ == "__main__":
    raise SystemExit(main())
