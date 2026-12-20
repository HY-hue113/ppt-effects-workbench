# -*- coding: utf-8 -*-
"""工作台维护脚本共用的路径解析。

优先级：环境变量 > ~/.dsh/ppt-effects-workbench.json > 默认值。
由 refresh_workbench_assets.py 启动的子脚本会继承这些环境变量。
"""
from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath

HOME = Path.home()


def _read_config() -> dict:
    try:
        return json.loads((HOME / ".dsh" / "ppt-effects-workbench.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _expand(value) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(str(value))))


CONFIG = _read_config()
LIB_ROOT = _expand(
    os.environ.get("PPT_EFFECTS_LIB")
    or CONFIG.get("libraryRoot")
    or (HOME / "DSH效果库" / "ppt-effects")
)
WS_ROOT = _expand(
    os.environ.get("DSH_WORKSPACE")
    or CONFIG.get("workspaceRoot")
    or (HOME / "Documents" / "deepseek-harness" / "default-workspace")
)
EFFECTS = LIB_ROOT / "effects"
MATERIALS = EFFECTS / "_materials"


def _safe_relative(value: str) -> PurePosixPath:
    pure = PurePosixPath(str(value or "").replace("\\", "/").strip("/"))
    if str(pure) == ".":
        return PurePosixPath()
    if pure.is_absolute() or ".." in pure.parts:
        raise ValueError("路径必须位于效果库内：" + str(value))
    return pure


def resolve_lib(relative: str = "") -> Path:
    """返回 LIB_ROOT 下的路径，relative 示例：effects/_materials。"""
    pure = _safe_relative(relative)
    return LIB_ROOT.joinpath(*pure.parts) if pure.parts else LIB_ROOT


def resolve_workspace(relative: str = "") -> Path:
    """返回 WS_ROOT 下的路径。"""
    pure = _safe_relative(relative)
    return WS_ROOT.joinpath(*pure.parts) if pure.parts else WS_ROOT
