# -*- coding: utf-8 -*-
"""按参考件重建可确定映射的效果预览帧。

默认只读检查：
  python tools/refresh_effect_previews.py --check

写入（PPTX 参考件需要本机 PowerPoint；静态图源不需要）：
  python tools/refresh_effect_previews.py --apply
  python tools/refresh_effect_previews.py --apply --force   # 字体变化但参考件时间没变时

自动范围：
  effects/NNN_xxx 下只有一个参考 PPTX、目录 ready、页数等于 frames 的基础帧。

需要效果库先确认映射的目标目录写在 tools/effect_preview_map.json 的 targets 里：
  {
    "targets": {
      "effects/017_纵横导航栏": {
        "reference": "effects/017_纵横导航栏/reference/效果17.pptx",
        "pages": [1, 2, "…"]
      }
    }
  }

  reference 是效果库根部起的相对路径；pages 可省略（默认按参考件全部页，须与目录
  frames 相同），也可写 [1, 2] 或 "1-3,7"；输出目录仍按顺序写 p01.jpg、p02.jpg。

  exceptions 里的静态图源按 1 帧图处理：
  {
    "exceptions": {
      "effects/academic/配色总览": {
        "source_image": "palette-tools/preview/配色预览.png"
      }
    }
  }

边界：
  - 不写效果库、不改视觉基线、不改素材源；
  - 多参考件、多版本、学术条目没有显式映射时只报告，不猜参考件；
  - 覆盖前把旧帧备份到工作区 tmp/preview-frame-backups/<时间>/；
  - 检测到 POWERPNT.EXE 正在运行时跳过所有渲染。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path, PurePosixPath

from PIL import Image
from pptx import Presentation

PLUGIN = Path(__file__).resolve().parent.parent
HOME = Path.home()
DEFAULT_LIB = HOME / "DSH效果库" / "ppt-effects"
DEFAULT_WS = HOME / "Documents" / "deepseek-harness" / "default-workspace"
MAP_FILE = PLUGIN / "tools" / "effect_preview_map.json"
RENDER = PLUGIN / "tools" / "render_preview.py"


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


def normalize_rel(value: str) -> str:
    return str(value or "").replace("\\", "/").strip("/")


def slide_count(path: Path) -> int:
    return len(Presentation(str(path)).slides)


def parse_pages(spec, total: int) -> list[int]:
    if spec is None:
        return list(range(1, total + 1))
    if isinstance(spec, (list, tuple)):
        raw = [str(item).strip() for item in spec]
    else:
        raw = [part.strip() for part in str(spec).split(",")]
    pages: list[int] = []
    for part in raw:
        if not part:
            continue
        if "-" in part:
            left, right = part.split("-", 1)
            start, end = int(left), int(right)
            if start > end:
                raise ValueError("页码范围反向：" + part)
            pages.extend(range(start, end + 1))
        else:
            pages.append(int(part))
    if not pages:
        raise ValueError("pages 为空")
    for page in pages:
        if page < 1 or page > total:
            raise ValueError("页码超出参考件范围：%s（共 %d 页）" % (page, total))
    return pages


def load_mapping() -> tuple[dict, list[str]]:
    problems: list[str] = []
    if not MAP_FILE.exists():
        return {}, []
    data = read_json(MAP_FILE)
    if not isinstance(data, dict):
        return {}, ["effect_preview_map.json 读不到或不是对象"]
    targets = data.get("targets")
    if not isinstance(targets, dict):
        return {}, ["effect_preview_map.json 缺少 targets 对象"]
    mapping = {}
    for key, value in targets.items():
        if not isinstance(value, dict):
            problems.append("映射不是对象：" + str(key))
            continue
        mapping[normalize_rel(str(key))] = value
    exceptions = data.get("exceptions")
    if exceptions is not None and not isinstance(exceptions, dict):
        problems.append("effect_preview_map.json 的 exceptions 不是对象")
    elif isinstance(exceptions, dict):
        for key, value in exceptions.items():
            if not isinstance(value, dict):
                problems.append("例外映射不是对象：" + str(key))
                continue
            if not value.get("source_image"):
                continue
            normalized = normalize_rel(str(key))
            if normalized in mapping:
                problems.append("目标同时出现在 targets 与 exceptions：" + normalized)
                continue
            mapping[normalized] = value
    return mapping, problems


def target_dir(preview_root: Path, rel: str) -> Path:
    pure = PurePosixPath(normalize_rel(rel))
    if not str(pure) or pure.is_absolute() or ".." in pure.parts:
        raise ValueError("不安全的预览目录：" + rel)
    return preview_root / Path(*pure.parts)


def resolve_reference(lib: Path, raw: str) -> Path:
    return resolve_library_file(lib, raw, "参考件")


def resolve_library_file(lib: Path, raw: str, what: str) -> Path:
    text = normalize_rel(raw)
    if not text:
        raise ValueError("缺少" + what)
    if Path(text).is_absolute() or ".." in PurePosixPath(text).parts:
        raise ValueError(what + "必须是效果库内的相对路径：" + raw)
    root = lib.resolve()
    ref = (lib / text).resolve()
    if root != ref and root not in ref.parents:
        raise ValueError(what + "越出效果库：" + raw)
    if not ref.is_file():
        raise ValueError(what + "不存在：" + raw)
    return ref


def plan(lib: Path, ws: Path, catalog: dict, mapping: dict, force: bool):
    preview_root = ws / str(catalog.get("previewRoot") or "free/previews")
    jobs: list[dict] = []
    eligible = 0
    needs = {"base": [], "version": [], "academic": []}
    problems: list[str] = []
    used_map: set[str] = set()
    for item in catalog.get("effects") or []:
        if (item.get("status") or {}).get("workbench") != "ready":
            continue
        item_id = str(item.get("id") or item.get("shotDir") or "未命名")
        base_rel = normalize_rel(item.get("shotDir"))
        targets = [(base_rel, item.get("frames"), item_id, "base")]
        for version in item.get("versions") or []:
            label = str(version.get("label") or version.get("dir") or "version")
            targets.append((normalize_rel(version.get("dir")), version.get("frames"), item_id + "/" + label, "version"))
        for rel, frames_raw, label, category in targets:
            try:
                frames = int(frames_raw)
            except Exception:
                problems.append("%s：frames 无效" % label)
                continue
            if frames <= 0:
                problems.append("%s：frames 不是正数" % label)
                continue
            mapping_entry = mapping.get(rel)
            is_academic = rel.startswith("effects/academic/")
            source = None
            ref = None
            pages = None
            if mapping_entry is not None and mapping_entry.get("source_image"):
                used_map.add(rel)
                source = "static-image"
                try:
                    static_image = resolve_library_file(
                        lib, str(mapping_entry.get("source_image") or ""), "静态图源")
                    if frames != 1:
                        raise ValueError("静态图源目标只能登记 1 帧")
                    target = target_dir(preview_root, rel)
                except Exception as error:
                    problems.append("%s：%s" % (label, error))
                    continue
                eligible += 1
                try:
                    expected = [target / "p01.jpg"]
                    missing = [str(path.relative_to(preview_root)) for path in expected if not path.exists()]
                    older = []
                    for path in expected:
                        if path.exists() and path.stat().st_mtime < static_image.stat().st_mtime:
                            older.append(str(path.relative_to(preview_root)))
                    stale = force or bool(missing) or bool(older)
                except Exception as error:
                    problems.append("%s：预览目录检查失败（%s）" % (label, error))
                    continue
                if stale:
                    jobs.append({
                        "label": label,
                        "category": category,
                        "target": target,
                        "source_image": static_image,
                        "frames": frames,
                        "source": source,
                        "missing": missing,
                        "older": older,
                    })
                continue
            if mapping_entry is not None:
                used_map.add(rel)
                source = "map"
                try:
                    ref = resolve_reference(lib, str(mapping_entry.get("reference") or ""))
                    total = slide_count(ref)
                    pages = parse_pages(mapping_entry.get("pages"), total)
                except Exception as error:
                    problems.append("%s：%s" % (label, error))
                    continue
            elif category == "base" and not is_academic:
                ref_dir = lib / rel / "reference"
                refs = sorted(ref_dir.glob("*.pptx")) if ref_dir.is_dir() else []
                if len(refs) == 1:
                    source = "auto"
                    ref = refs[0]
                    try:
                        total = slide_count(ref)
                    except Exception as error:
                        problems.append("%s：参考件读取失败（%s）" % (label, error))
                        continue
                    if total != frames:
                        problems.append("%s：参考件 %d 页，目录登记 %d 帧，需补映射" % (label, total, frames))
                        continue
                    pages = list(range(1, frames + 1))
                else:
                    needs[category].append(rel or label)
                    continue
            else:
                needs["academic" if is_academic else category].append(rel or label)
                continue
            try:
                if ref is None or pages is None:
                    raise ValueError("缺少参考件或页码")
                if len(pages) != frames:
                    raise ValueError("映射页码 %d 页，目录登记 %d 帧" % (len(pages), frames))
                target = target_dir(preview_root, rel)
            except Exception as error:
                problems.append("%s：%s" % (label, error))
                continue
            eligible += 1
            try:
                expected = [(target / ("p%02d.jpg" % index)) for index in range(1, frames + 1)]
                missing = [str(path.relative_to(preview_root)) for path in expected if not path.exists()]
                older = []
                if ref.exists():
                    for path in expected:
                        if path.exists() and path.stat().st_mtime < ref.stat().st_mtime:
                            older.append(str(path.relative_to(preview_root)))
                stale = force or bool(missing) or bool(older)
            except Exception as error:
                problems.append("%s：预览目录检查失败（%s）" % (label, error))
                continue
            if stale:
                jobs.append({
                    "label": label,
                    "category": category,
                    "target": target,
                    "reference": ref,
                    "pages": pages,
                    "frames": frames,
                    "source": source,
                    "missing": missing,
                    "older": older,
                })
    unused = sorted(set(mapping) - used_map)
    return jobs, eligible, needs, problems, unused


def backup_targets(ws: Path, jobs: list[dict]) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    root = ws / "tmp" / "preview-frame-backups" / stamp
    for job in jobs:
        target = job["target"]
        if not target.exists():
            continue
        destination = root / str(target.relative_to(ws))
        destination.mkdir(parents=True, exist_ok=True)
        for frame in sorted(target.glob("p??.jpg")):
            shutil.copy2(frame, destination / frame.name)
    return root


def render_group(ref: Path, pages: list[int], tmp_root: Path, env: dict) -> Path:
    out = Path(tempfile.mkdtemp(prefix="effect-preview-", dir=str(tmp_root)))
    try:
        page_arg = ",".join(str(page) for page in pages)
        cmd = [sys.executable, str(RENDER), str(ref), str(out), page_arg, "--force", "--no-compare"]
        print("$ " + " ".join(cmd), flush=True)
        proc = subprocess.run(
            cmd, cwd=str(PLUGIN), env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=1800,
        )
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout or "渲染失败")[-500:])
        for page in pages:
            if not (out / ("p%02d.png" % page)).is_file():
                raise RuntimeError("渲染缺少第 %s 页" % page)
        return out
    except Exception:
        shutil.rmtree(out, ignore_errors=True)
        raise


def apply_jobs(ws: Path, jobs: list[dict], env: dict) -> list[str]:
    failures: list[str] = []
    backup_root = backup_targets(ws, jobs)
    tmp_root = ws / "tmp" / "preview-render"
    tmp_root.mkdir(parents=True, exist_ok=True)
    image_jobs = [job for job in jobs if job.get("source_image")]
    render_jobs = [job for job in jobs if not job.get("source_image")]
    print("旧帧备份:", backup_root)
    for job in image_jobs:
        try:
            target = job["target"]
            target.mkdir(parents=True, exist_ok=True)
            with Image.open(job["source_image"]) as image:
                image.convert("RGB").save(target / "p01.jpg", "JPEG", quality=82, optimize=True)
            print("OK %s（静态图源）-> %s（1 帧）" % (job["label"], target), flush=True)
        except Exception as error:
            failures.append("%s：静态图源写帧失败（%s）" % (job["label"], error))
            print("FAIL 静态图源:", error, flush=True)
    groups: dict[tuple, dict] = {}
    for job in render_jobs:
        key = (str(job["reference"]), tuple(job["pages"]))
        groups.setdefault(key, {"reference": job["reference"], "pages": job["pages"], "jobs": []})["jobs"].append(job)
    for group in groups.values():
        started = time.perf_counter()
        try:
            rendered = render_group(group["reference"], group["pages"], tmp_root, env)
        except Exception as error:
            failures.append("%s：%s" % (group["reference"].name, error))
            print("FAIL", group["reference"].name, error, flush=True)
            continue
        try:
            for job in group["jobs"]:
                target = job["target"]
                target.mkdir(parents=True, exist_ok=True)
                for index, page in enumerate(group["pages"], start=1):
                    with Image.open(rendered / ("p%02d.png" % page)) as image:
                        image.convert("RGB").save(target / ("p%02d.jpg" % index), "JPEG", quality=82, optimize=True)
                print("OK %s -> %s（%d 帧）" % (job["label"], target, job["frames"]), flush=True)
        except Exception as error:
            failures.append("%s：写帧失败（%s）" % (group["reference"].name, error))
            print("FAIL 写帧:", error, flush=True)
        finally:
            shutil.rmtree(rendered, ignore_errors=True)
        print("渲染耗时 %.1fs" % (time.perf_counter() - started), flush=True)
    return failures


def main() -> int:
    _utf8_stdio()
    parser = argparse.ArgumentParser(description="按参考件安全重建效果预览帧（不改效果库/基线）")
    parser.add_argument("--check", action="store_true", help="只读检查（默认）")
    parser.add_argument("--apply", action="store_true", help="写入预览帧；PPTX 目标需要 PowerPoint，写入前自动备份")
    parser.add_argument("--force", action="store_true", help="强制重建可自动判定的目标（字体变化时用）")
    parser.add_argument("--skip-render", action="store_true", help="不调用 PowerPoint")
    args = parser.parse_args()
    apply = bool(args.apply and not args.check)
    lib, ws = resolve_paths()
    catalog = read_json(lib / "effect-catalog.json")
    if not isinstance(catalog, dict):
        print("FAIL 读不到效果目录:", lib / "effect-catalog.json")
        return 2
    mapping, map_problems = load_mapping()
    env = make_env(lib, ws)
    jobs, eligible, needs, problems, unused = plan(lib, ws, catalog, mapping, args.force)
    problems = map_problems + problems
    print("== 效果预览帧安全刷新 ==")
    print("模式:", "apply（写入）" if apply else "check（只读）")
    print("可判定目标:", eligible, "；本次需重建:", len(jobs))
    if unused:
        print("WARN 映射表中存在未匹配目标的键:", "、".join(unused))
    if jobs:
        print("待重建:")
        for job in jobs[:20]:
            print(" - %s（%s，%d 帧%s）" % (
                job["label"], job["source"], job["frames"],
                "，源比帧新" if job["older"] else ("，缺帧" if job["missing"] else ""),
            ))
        if len(jobs) > 20:
            print("   …… 其余 %d 项" % (len(jobs) - 20))
    else:
        print("OK 可自动判定的预览帧均已是最新")
    if needs["base"]:
        print("需效果库补映射的基础效果:", "、".join(needs["base"]))
    if needs["version"]:
        print("需效果库补映射的版本目录:", "、".join(needs["version"]))
    if needs["academic"]:
        print("需效果库补映射的学术条目:", "、".join(needs["academic"]))
    if problems:
        print("需处理的问题:")
        for item in problems[:30]:
            print(" - " + item)
    if not apply:
        if jobs:
            print("只读检查完成；写入请加 --apply。")
        return 1 if (jobs or any(needs.values()) or problems) else 0
    if not jobs:
        return 1 if (any(needs.values()) or problems) else 0
    image_jobs = [job for job in jobs if job.get("source_image")]
    render_jobs = [job for job in jobs if not job.get("source_image")]
    render_allowed = not args.skip_render and not powerpoint_running()
    failures = []
    if not render_allowed and render_jobs:
        if image_jobs:
            failures.extend(apply_jobs(ws, image_jobs, env))
        print("SKIP 需要 PowerPoint：%d 个 PPTX 目标未写入；静态图源%s" % (
            len(render_jobs), "已处理" if image_jobs else "未处理"))
        return 1
    failures.extend(apply_jobs(ws, jobs if render_allowed else image_jobs, env))
    if failures:
        print("有失败项，已写目标的旧帧已备份，请检查后重跑。")
    print("注意：预览帧已写入，视觉基线和效果库源文件未动；请人工看图验收，再按流程更新视频/缩略图。")
    return 1 if (failures or any(needs.values()) or problems) else 0


if __name__ == "__main__":
    raise SystemExit(main())
