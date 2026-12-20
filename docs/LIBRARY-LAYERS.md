# 库分层（基础库 + 用户库 → 有效库）

> 2026-12-20 第 2 期底座。当前只完成“只读基础库 + 新增用户库”的叠加构建器；
> 工作台运行路径仍指向单一 `libraryRoot`，尚未接入发布服务。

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
- 生成的 `effect-catalog.json` 合并基础/用户条目；用户条目带 `layer: "user"`。
- 用户效果说明追加到有效库的 `SKILL.md` / `index.md`；用户库自己的 `SKILL.md` / `index.md` 不采用，构建结果会给出警告。
- 拒绝：基础/用户 ID 重复、用户文件与基础库同名、路径互相包含、源不存在等。

## 当前限制（先记清楚）

- 只支持**新增**用户效果/文件；基础效果修改与覆盖、版本替换、删除基础条目尚未开放。
- 用户效果 ID 命名规则（独立命名空间 + 稳定随机 ID）与发布服务尚未实现；目前仅由调用方保证不撞 ID。
- 有效库预览帧仍走现有 preview 路径，用户效果的预览图生成尚未接入。
- 尚未有界面按钮/自动触发构建，也未接入工作台 `libraryRoot` 配置和运行时 skill provider；
  当前 `ppt-effects` skill 仍读单一 `libraryRoot/SKILL.md`。
- 基础库快照必须由安装/更新服务负责设为只读；构建器不会擅自修改源库属性。

## 验证

`node tools/test_library_overlay.mjs` 覆盖合并、文件叠加、目录契约校验、skill provider 读取、
只读属性、重复 ID、同名文件、replace 备份。

