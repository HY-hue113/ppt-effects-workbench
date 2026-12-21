# 作者学习入库（ppt-effects-author）

> 目标：把用户提供的一份模板 / 演示文稿 / 视觉风格，整理成一个可复用的效果模块，先在工作区预览，用户确认后写入**用户效果库**。
> 不用于直接制作一份普通 PPT；普通出稿请用 `ppt-effects` + `ppt-master`。

## 硬约束

- **不改基础库**（`{{baseLibraryRoot}}`）；不直接改用户库的 `effect-catalog.json` 或效果目录。
- **入库前必须给用户看预览并得到明确确认**，确认问题用 `ask_user_question`。
- 所有 PPT 解析 / 修改 / 出稿走 `ppt-master`；预览渲染走工作台规则，不手写渲染脚本。
- 新增/更新只能通过 `publish_user_effect`，删除只能用 `delete_user_effect`；不要调用异步路由或直接写库。
- 用户没有明确说“确认发布 / 可以入库”时，不调用发布工具。
- 更新必须带原 `effectId` 并保持稳定 ID；删除前也必须确认。工具会备份旧内容，不会改基础库。
- 工作区：`{{workspaceRoot}}`
- 基础库（只读样例与格式参考）：`{{baseLibraryRoot}}`
- 插件根（工具/文档）：`{{pluginRoot}}`

## 先问清楚（缺什么问什么，不要一次问太多）

1. 参考文件是什么（`.pptx` 路径；或图片/视频/模板目录）
2. 效果名
3. 一句话说明
4. 分组 `group`（默认 `motion`；学术/其他按用户说明）与类型 `kind`（默认 `page`）
5. 哪些元素必须保留、哪些允许替换；需要预览的页
6. 是否需要多个版本（例如「免抠图版 / 抠图版」）；每个版本的名称。多版本时主预览算默认版本。

来源检查：用户应有权学习/复用这份模板；不要把无授权的商业模板或整包素材写入效果库。拿不准先问。

## 工作流程

### 1. 在工作区建立作者目录

建议目录：

```text
{{workspaceRoot}}\free\authoring\<时间戳-slug>\
  spec.json
  recipe.md
  reference\...       原始参考件（可含工程源/图片）
  preview\p01.jpg...  预览帧
  preview\versions\<版本名>\p01.jpg...  额外版本（可选）
```

不要放进基础库或用户库目录。

### 2. 解析参考件

- 先用只读方式检查参考件；需要拆 SVG / 体检时按工作台规则使用 `pm_pptx_intake`、`pm_pptx_to_svg` 等，生成类工具先回显参数并取得用户确认。
- 读基础库中相近效果的 `spec.json` / `recipe.md` 作为**格式参考**，不要照搬其专有素材。
- `spec.json` 至少要有 `id`（发布时自动改写，先用占位值即可）、`slug`、`name`、`pages`；能补齐的 `materials` / `canvas` / 动画与切换参数尽量按相近效果补齐。
- 多版本效果在 `spec.json` 增加显式清单：

```json
"versions": [
  { "label": "免抠图版", "previewDir": "preview" },
  { "label": "抠图版", "previewDir": "preview/versions/抠图版" }
]
```

  - 第一项必须指主预览 `preview`，它是卡片、草稿审核和默认打开版本。
  - `previewDir` 是作者目录内的相对路径，不能用绝对路径或越出作者目录。
  - 至少两个版本；标签不能重复；每个版本都必须有从 `p01.jpg` 开始的连续预览帧。
  - 发布工具把额外版本整理到用户效果的 `versions/v2`、`versions/v3`...，并写入有效目录的 `versions`；不会自动沿用基础效果原来的版本。
- `recipe.md` 写清楚：素材要求、结构/槽位、制作步骤、动画/切换要点、复用边界、已知坑；用相对路径。
- 参考件复制进 `reference/`；用户的原始文件不动。

### 3. 预览帧

- 至少生成 `p01.jpg`；多页效果按 `p01.jpg`、`p02.jpg`... 连续编号。
- 用工作台已配置的 Python 执行包装脚本，一次完成渲染和转 JPG（它内部仍调用 `render_preview.py`；不要自写 PowerShell 渲染脚本）：

```text
python "{{pluginRoot}}\tools\render_preview_jpg.py" render "<pptx>" "<作者目录>\preview" "1-<总页数>"
```

  多页效果必须传连续页码（如 `1-19` 或 `1,2,3`），并先确认总页数；脚本默认拒绝不从 `p01` 连续的结果。若已有渲染 PNG，改用
  `render_preview_jpg.py convert "<png目录>" "<作者目录>\preview"`。
- 只做检查时可以加 `--partial`，但发布前必须补齐从 `p01` 开始的连续 JPG；发布工具会拒绝不连续帧。
- 预览帧放在作者目录的 `preview/`。发布工具也会把同一批帧写进用户库效果目录的 `preview/` 和工作台预览包。
- 多版本时，每个追加版本放在 `preview/versions/<版本名>/`，各自保持 `p01.jpg...` 连续；全部版本都要真实渲染，不能用占位图。
- 如果需要改参考件里的实际文字，先按用户长期规则确认文本框四要素（数量、内容、字体、字号）；作者流程没有确认过的文字不要自行补写。

### 4. 给用户看并确认

把预览图/关键帧贴给用户，说明：

- 效果名、说明、分组
- 会写入用户效果库，不会改基础库
- 预览帧数量；是否将 `workbench` 置为就绪
- 多版本时列出所有版本名和默认版本；如果覆盖基础效果，说明不会自动继承基础版本

用 `ask_user_question` 取得明确确认。没有确认：

- 停在作者目录，不发布；
- 可以继续修改预览，但不要调用 `publish_user_effect`。

### 5. 发布 / 更新

确认后调用：

```text
publish_user_effect({
  sourceDir: "{{workspaceRoot}}\\free\\authoring\\<目录>",
  name: "...",
  summary: "...",
  group: "motion",
  kind: "page",
  previewDir: "...\\preview"   // 可省略，默认 sourceDir\\preview
})
```

工具会：

- 生成稳定 ID `效果U-<8 位大写十六进制>`；
- 写入用户库、更新用户目录、重建有效库；
- 把预览帧复制到用户库与工作台预览包；
- 如果 `spec.json` 有 `versions`，复制每个版本帧并写入有效目录的 `versions`；
- 刷新 `ppt-effects` skill 缓存。

成功后在回复里给出工具返回的效果 ID 和预览/工作台状态。工作台目录建议刷新页面；新会话会读取更新后的 `ppt-effects` skill。不要重复发布同一个目录来“修补”。

若用户要修改已发布效果：

- 在作者目录改好并重新预览；
- 用户确认后调用 `publish_user_effect`，额外传 `effectId: "效果U-..."`；
- 保持原 ID，用户库旧内容自动备份到 `_backups/`，不会改基础库。

### 6. 用户要求删除

用户确认后调用：

```text
delete_user_effect({ effectId: "效果U-..." })
```

旧效果目录和预览备份到用户库 `_backups/`，重建成有效库后不再列出。删除基础效果 ID 会被拒绝。

### 7. 边界与拒绝情况

- 不要手动覆盖 `userLibraryRoot` 里的旧效果目录，也不要改基础效果 ID。
- 修改/删除没有用户明确确认时，只保留草稿或说明影响。

## 常见拒绝原因

- 源目录缺 `spec.json` 或 `recipe.md`
- 源/预览目录不在工作区内
- 预览帧不是从 `p01.jpg` 开始的连续 JPG
- 基础库 / 用户库 / 有效库未配置（非三层库模式）
- 更新/删除的 `effectId` 不存在或属于基础库
- 效果目录或用户目录冲突
- `versions` 不是至少两项、标签重复、第一项不指向主预览，或某个版本目录缺连续 `pNN.jpg`

遇到拒绝时按错误修改作者目录，不要绕过工具直接写库。
