# 库分层（基础库 + 用户库 → 有效库）

> 2026-12-20 第 2 期底座。当前完成“只读基础库 + 新增用户库”的叠加构建器，
> 以及 Host 的配置/启动接入；安装链路、发布服务和基础效果覆盖尚未接入。

## 目标

- **基础库**：套件发行/更新提供，只读；文件改动只能来自官方更新。
- **用户库**：用户自己新增的效果，单独存放；基础库更新不能覆盖。
- **有效库**：工作台和 skill 读取的只读视图；由基础库与用户库合并生成。
- **ID**：基础效果 ID 不复用；当前叠加层暂不处理用户修改基础效果的覆盖，下一阶段再加。

## 当前构建器

`lib/library-overlay.js` 的 `buildEffectiveLibrary({ baseRoot, userRoot, effectiveRoot, replace })`
以及命令行：

```powershell
node lib\library-overlay.js --base <基础库> --user <用户库> --out <有效库>
```

行为：

- 基础库必须可读，且带合法 `effect-catalog.json`；用户库可为空目录。
- 基础库根级 `effect-catalog.json`、`SKILL.md`、`index.md` 不直接复制，由构建器生成。
- 基础库源文件只读时，用硬链接（跨盘或权限不允许时退回复制）；基础库可写时复制，避免共享写风险。
- 用户库文件复制进有效库并设只读；基础库文件同样最终只读。
- 排除 `.git`、`_backups`、`__pycache__`、`node_modules` 等目录。
- 有效库已存在时默认拒绝；显式 `replace: true` / `--replace` 才把旧有效库改名为 `.bak-<时间>` 后替换，不删除备份。
  只有带 `effective-library.json` 标记的本构建器产物才允许被替换。
- 生成的 `effect-catalog.json` 合并基础/用户条目；用户条目带 `layer: "user"`。
- 用户效果说明追加到有效库的 `SKILL.md` / `index.md`；用户库自己的 `SKILL.md` / `index.md` 不采用，构建结果会给出警告。
- 拒绝：基础/用户 ID 重复、用户文件与基础库同名、路径互相包含、源不存在等。

## 当前限制（先记清楚）

- 只支持**新增**用户效果/文件；基础效果修改与覆盖、版本替换、删除基础条目尚未开放。
- 用户效果 ID 命名规则（独立命名空间 + 稳定随机 ID）与发布服务尚未实现；目前仅由调用方保证不撞 ID。
- 有效库预览帧仍走现有 preview 路径，用户效果的预览图生成尚未接入。
- Host 已接入启动和配置保存，但还没有“重建叠加库”按钮或用户发布服务；源目录变化后需经安装/更新服务或后续发布服务触发重建。
- 安装器 `-UseLayers` 会把基础库快照设为只读；构建器本身不会擅自修改源库属性。基础库升级/合并尚未实现。

## Host 接入（2026-12-20）

配置键（`~/.dsh/ppt-effects-workbench.json`）：

- `libraryRoot`：工作台/skill 读取的有效库路径（叠加模式下由构建器生成）；
- `baseLibraryRoot`：基础库路径，建议只读；
- `userLibraryRoot`：用户库路径。

启用规则：`baseLibraryRoot` 和 `userLibraryRoot` 同时非空才启用叠加模式，否则保持原来的单一
`libraryRoot` 行为。启动时若有效库不存在则自动构建；配置保存时若叠加路径变化或有效库缺失，
先构建再保存并调用 skill provider 的 `invalidate`；已有有效库但未变化时不会重复重建。
普通目录/已有单库目录不会在无标记时被替换。

当前 Host 读取路径：

- skill provider：有效库 `libraryRoot/SKILL.md` 和资源根；
- 工作台效果目录：有效库 `effect-catalog.json`；
- 各 Python/PM 脚本：有效库下对应工具/效果（通过叠加层只读访问）。

尚未做：用户效果发布/删除；界面展示基础库/用户库；重建按钮；基础效果覆盖和用户 ID 命名空间；基础库更新/合并。

## 安装器接入（可选，2026-12-20）

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 -UseLayers
```

- `-BaseLibrary` 默认 `%USERPROFILE%\DSH效果库\ppt-effects-base`，从 LibraryZip 解压只读快照；已有有效基础库（有 `effect-catalog.json` / `SKILL.md` / `index.md`）时沿用，不用本次 zip 覆盖。
- `-UserLibrary` 默认 `%USERPROFILE%\DSH效果库\ppt-effects-user`，不存在则创建空目录。
- `-Library` 默认 `%USERPROFILE%\DSH效果库\ppt-effects`，是生成的有效库；已有有效库必须带 `effective-library.json`，否则安装器拒绝覆盖；重建时旧库先备份。
- 写入配置的 `libraryRoot` 是有效库，`baseLibraryRoot` / `userLibraryRoot` 是两个源。
- 默认不加 `-UseLayers` 时保持原来的单一效果库安装，不改变旧用户路径。
- 需要 Node 执行叠加构建；可用 `-NodeExe` 指定。

## 验证

`node tools/test_library_overlay.mjs` 覆盖合并、文件叠加、目录契约校验、skill provider 读取、
只读属性、重复 ID、同名文件、replace 备份和标记保护；
`node tools/test_library_overlay_host.mjs` 在临时 HOME 下验证启动构建、配置保存重建和 provider 换库。
