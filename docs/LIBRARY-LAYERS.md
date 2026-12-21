# 库分层（基础库 + 用户库 → 有效库）

> 2026-12-20 第 2 期底座。当前完成“只读基础库 + 新增用户库”的叠加构建器、
> Host 的配置/启动接入、安装器 `-UseLayers`、用户效果发布和基础库内容更新；
> 基础效果覆盖/隐藏、显式多版本替换已开放；基础库条目仍不能被删除。

## 目标

- **基础库**：套件发行/更新提供，只读；文件改动只能来自官方更新。
- **用户库**：用户自己新增的效果，单独存放；基础库更新不能覆盖。
- **有效库**：工作台和 skill 读取的只读视图；由基础库与用户库合并生成。
- **ID**：基础效果 ID 不复用；可用用户条目 `baseOverride` 覆盖基础效果，基础库文件不改。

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
- 拒绝：未标 `baseOverride` 的基础/用户 ID 重复、用户文件与基础库同名、路径互相包含、源不存在等。

## 当前限制（先记清楚）

- 用户库支持新增、更新、删除用户效果；基础效果可通过带 `baseOverride` 的用户条目覆盖，通过 `baseDeletions` 隐藏/恢复，不修改基础库文件。
- 用户效果使用 `效果U-<8 hex>` 稳定 ID；更新保留 ID，删除和更新都保留 `_backups/` 备份。
- 发布时可从源效果的 `preview/pNN.jpg` 复制预览帧到用户库和工作台预览包；作者流程已提供 `tools\render_preview_jpg.py`（渲染并转 JPG，或转换已有 PNG）；工作台「我的草稿」页的「作者草稿」来源可审核并二次确认入库/更新。
- Host 已接入启动、配置保存、用户效果发布/更新/删除路由和基础库内容更新工具/路由；工作台左侧「模板学习与更新」页里的「更新工作台」弹窗可从 GitHub Releases 在线检查/下载，也可使用本地套件；源目录变化需经发布、安装或基础库更新触发重建。
- 安装器 `-UseLayers` 会把基础库快照设为只读；构建器本身不会擅自修改源库属性。基础库内容更新已实现，但需要本地套件包；1.1.2 起插件本体可在更新弹窗内单独更新（插件更新后需重启 DSH），`ppt-master` 技能仍按需从安装包更新。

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

已完成：作者审核界面；更新弹窗展示基础库/用户库/有效库版本详情；基础效果覆盖、隐藏/恢复和显式多版本替换。未做：自动/后台更新（当前按设计只手动点击或显式同步）。

## 基础效果覆盖与隐藏

- **覆盖**：用户目录 `effects` 中写入 `id` 等于基础效果 ID、`baseOverride: true` 的条目。叠加时用该条目替换基础目录项，文件来自用户库独立目录，不变基础库文件。发布工具 `publish_user_effect` 可带 `baseEffectId`（与 `effectId` 互斥）；更新已覆盖条目时传该 ID 作为 `effectId`。
- **隐藏**：用户目录 `baseDeletions` 列出基础效果 ID；叠加时从有效目录移除，但基础库文件不删。`set_base_effect_visibility` 或 `POST /ppt-workbench/base-effect/visibility` 在用户层写入/移除。
- 有效目录会带 `baseOverride` / `layer: 'user'`（覆盖条目）以及 `baseDeletions`、`baseDeletionDisplayIds`（兼容旧显示 ID）。工作台效果列表会按这两个字段移除隐藏项。
- 覆盖/隐藏都重建有效库并备份用户目录；不能删除基础库效果 ID 的文件，只能通过覆盖或隐藏改变有效视图。用户文件与基础文件同名仍拒绝。
- 覆盖条目的多版本 `versions` 不会自动沿用基础版本；作者重做时要在 `spec.json.versions` 显式提供并确认后发布。显式多版本会完整替换基础版本；基础预览文件在隐藏后保留，但目录不再引用。

## 原库与基础快照同步

`D:\DSH效果库\ppt-effects`（或安装时的源仓库）是效果维护源；`ppt-effects-base` 是发布快照，`ppt-effects-user` 是用户层，`ppt-effects-effective` 是供工作台/skill 读取的有效库。三者用途不同：

- 原仓库的后续修改**不会自动**进入基础库快照，也不会自动进入有效库；这是有意隔离，避免维护中的改动直接影响正在使用的工作台。
- 要把原仓库改动变为基础库内容：可以继续走套件更新/安装器；2026-12-21 起也可在更新弹窗的「从原效果库同步」里先「检查差异」再「确认同步」，或运行 `node tools/source-sync.mjs --source <原库> --apply`。同步会把原库和预览包打成临时 suite，再交给现有 `updateLibraryFromSuite` 做预览校验、版本检查、备份、覆盖和回滚。
- 更新弹窗的「当前库状态」会展示当前基础库版本、gitHead、效果数、用户效果数和有效库生成时间；它只读本地文件，不检查原仓库是否有未同步改动。
- 只读对账：`node tools\source-snapshot-diff.mjs --source <原效果库仓库> --base <基础库快照>` 比较两边文件的新增/移除/变更；不写任何文件，适合判断是否需要重新打包套件。
- 明确不做后台轮询/启动自动同步；当前是显式触发。`sourceLibraryRoot` 配置可选，未配置时从 `baseLibraryRoot` 去掉 `-base` 推导；`POST /ppt-workbench/library/source-sync` 默认只返回差异计划，`confirm:true` 才写入。原库和用户层都不改。

## 基础库内容更新（2026-12-20）

- 工具 `update_effect_library` / 路由 `POST /ppt-workbench/library/update`，输入本地 suite zip 或已解压套件目录（含 `suite.json`）。默认只检查，`confirm: true` 才写入。
- 读取套件里的 `library` / `previews` 组件并校验 sha256；支持无 `workbench` / `ppt-master-skill` 组件的测试包，但只会更新基础库和预览。
- 结构兼容检查：`catalogVersion` 必须保持 1，`previewRoot` 不得变化；不兼容时拒绝并提示需要迁移。基础库 `library.version` 降级默认拒绝（`force: true` 才允许）。
- 写入时先把旧基础库改名为 `<base>.bak-<时间>`，复制新基础库并锁定只读；预览包覆盖基础文件，覆盖前把旧文件备份到工作区 `.backups/previews-<时间>`。用户效果目录和用户预览路径不允许被基础预览覆盖。
- 重建有效库；任何一步失败都恢复旧基础库与旧预览文件，旧有效库保持不变（旧有效库的替换由构建器自身事务保护）。
- 预览包只做覆盖，不删除新包里已移除的旧基础预览文件；这类旧文件可能残留但不会被目录引用。
- **在线更新（2026-12-20）**：`GET /ppt-workbench/library/latest` 通过 GitHub Releases API 检查最新套件；`POST /ppt-workbench/library/update` 带 `{remote:true, confirm:true}` 时先下载套件资产、校验后调用同一个更新引擎。仓库默认 `HY-hue113/ppt-effects-workbench`，可用配置键 `updateRepo`（owner/repo）或环境变量 `PPT_EFFECTS_UPDATE_REPO` 覆盖。私有仓库 token 可在更新弹窗保存到 DSH 凭据存储（`PPT_EFFECTS_GITHUB_TOKEN` 这个 CredentialRef；也可继续用环境变量 `GITHUB_TOKEN` / `GH_TOKEN` 回退）；每次请求时解析，只作为 GitHub 请求的 Authorization 头发送，不写工作台配置、不返回界面或结果；带 token 下载时优先使用 Release 资产 API 地址。
- **token 界面（2026-12-21）**：`GET /ppt-workbench/github-token` 返回是否配置、来源（凭据库 / 环境变量）和存储可用性（不含值）；`POST /ppt-workbench/github-token` 写入/清除 `PPT_EFFECTS_GITHUB_TOKEN`，通过 DSH `credentials` 服务完成，未挂载凭据服务时拒绝保存并提示继续使用环境变量。`/library/status` 同步返回 `githubTokenConfigured` / `githubTokenSource` / `githubTokenStored` / `githubTokenStoreAvailable`。token 不进入工作台配置文件。
- **库状态（2026-12-20）**：`GET /ppt-workbench/library/status` 只读返回基础库/用户库目录摘要与有效库标记（版本、gitHead、catalogVersion、效果数、生成时间、路径）；不检查网络、不写文件。更新弹窗打开时读取，更新成功后重新读取。
- **不联网时不请求**：检查/下载只在用户点击工作台「联网检查最新版」/「下载并更新」后由 Host 发起；打开弹窗不会自动检查，也不会后台轮询。
- **插件本体自更新（1.1.2）**：在线入口除基础库/预览外，还提供独立「下载并更新插件」。仅授权正式发行包安装目录（包名 `dsh-ppt-workbench`）；从最新正式 Release 下载插件包、校验大小/sha256、备份旧目录后替换，更新插件包内的 `install.ps1`/`verify.ps1`；保留旧 `cordis.patch.yml` 和未知旧文件；失败恢复旧目录。Git 源码目录与 `@local` 开发链接拒绝，更新后必须重启 DSH（不自动重启）。
- **不更新** `ppt-master` 技能：该技能仅在版本需要时单独更新。源码开发链接仍走源码/安装器，不走插件自更新。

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

## 用户效果发布（2026-12-20）

Host 路由 `POST /ppt-workbench/user-effect/publish`，核心在 `lib/user-publish.js`：

```json
{
  "sourceDir": "工作区内准备好的效果目录",
  "name": "效果名",
  "summary": "一句话说明",
  "group": "motion",
  "kind": "page"
}
```

- `sourceDir` 必须在工作区内；必须含 `spec.json` 和 `recipe.md`。
- 发布生成稳定用户 ID `效果U-<8 位大写十六进制>`，目录为 `effects/U-<hex>`。
- 只写用户库；`spec.json` 的 `id` / `slug` / `name` 在用户库副本里回写，源目录不改。
- 如果源效果目录有 `preview/p01.jpg` 起的连续 JPG 帧，发布时同步到用户库和工作台预览包，目录条目为 `workbench=ready`；否则为 `pending`。`library` / `skill` 均为 `ready`。
- 用户目录更新前备份到用户库 `_backups/`；有效库重建失败时恢复旧用户目录并移除新效果目录。
- 成功后调用 skill provider 的 `invalidate`。
- 用户目录条目会记录 `sourceDraft`（发布源相对工作区路径，如 `free/authoring/<slug>`），工作台据此把草稿标为已入库；外部已有条目没有该字段时不强行推断。
- `publish_user_effect` 新增效果；带 `effectId` 时更新同一用户效果（保持 ID）；`delete_user_effect` 删除；都不修改基础效果，基础效果覆盖/版本在后续阶段。

## 作者学习入库（2026-12-20）

插件 Host 注册运行时 skill `ppt-effects-author`（内容来自 `docs/skills/ppt-effects-author.md`）和工具
`publish_user_effect`。流程是：

1. 用户给出参考件和效果信息；
2. 模型按 skill 在工作区准备 `spec.json`、`recipe.md`、`reference/`、`preview/pNN.jpg`；
3. 展示预览并用 `ask_user_question` 取得用户明确确认；
4. 调用 `publish_user_effect` 写入用户库并重建有效库。

未确认前不得发布。`publish_user_effect` 与 Host 发布路由使用同一发布服务；`ppt-effects` / `ppt-effects-author`
均是运行时 skill，不依赖 `~/.dsh/skills` 安装。工作台左侧已有「模板学习与更新」页：其中的「学习模板」先确认完全权限，再创建
`ppt-effects-author` 会话；「我的草稿」页的作者草稿来源扫描 `free/authoring`，展示预览并在二次确认后入库或更新（更新用原 ID）；
当前仍不是独立整页，也没有自动审核模型。

## 验证

`node tools/test_library_overlay.mjs` 覆盖合并、文件叠加、目录契约校验、skill provider 读取、
只读属性、重复 ID、同名文件、replace 备份和标记保护；
`node tools/test_library_overlay_host.mjs` 在临时 HOME 下验证启动构建、配置保存重建、provider 换库和发布路由；
`node tools/test_user_publish.mjs` 验证稳定 ID、用户库写入、有效库重建、备份和失败回滚。
`node tools/test_authoring_drafts.mjs` 验证草稿扫描、预览帧校验、sourceDraft 已入库映射和错误草稿提示。
