# 效果目录（effect-catalog）接收契约 v1

> 2026-12-18 工作台侧草案；2026-12-19 效果库会话已产出首版（`3ad4b22`），工作台按本版接入。目的：效果库入库一个新效果后，skill 与工作台都能从**同一份目录**发现它；工作台不再自己维护一份效果清单。
> 效果库仍是唯一真源；工作台只读、不写库。

## 文件位置与读取方式

- 库侧在 `libraryRoot/effect-catalog.json` 产出目录文件。
- 工作台 Host 提供只读路由：`GET /ppt-workbench/effect-catalog`。
  - 成功：`{ "ok": true, "catalog": { ... }, "file": "..." }`
  - 文件不存在：HTTP 404，`{ "ok": false, "code": "missing", ... }`
  - JSON 非法 / 校验失败：HTTP 422，`{ "ok": false, "code": "invalid-json" | "invalid", "errors": [...] }`
- 这个路由只是读库和校验，不生成目录、不修改效果库。

## 最小示例

```json
{
  "catalogVersion": 1,
  "generatedAt": "2026-12-18T14:00:00+08:00",
  "previewRoot": "free/previews",
  "library": { "version": "1.0.0", "gitHead": "7e8dc2d" },
  "effects": [
    {
      "id": "效果24",
      "name": "新效果名",
      "group": "motion",
      "kind": "page",
      "summary": "一句话说明",
      "frames": 3,
      "shotDir": "effects/024_新效果名",
      "status": { "library": "ready", "skill": "ready", "workbench": "pending" }
    },
    {
      "id": "效果25",
      "name": "已接工作台的新效果",
      "group": "motion",
      "kind": "page",
      "summary": "一句话说明",
      "frames": 2,
      "shotDir": "effects/025_新效果名",
      "status": { "library": "ready", "skill": "ready", "workbench": "ready" }
    }
  ]
}
```

## 字段

### 顶层

| 字段 | 必填 | 说明 |
|---|---|---|
| `catalogVersion` | 是 | 当前固定为 `1`；字段不兼容时升版本 |
| `effects` | 是 | 效果条目数组 |
| `generatedAt` | 否 | ISO 时间 |
| `previewRoot` | 工作台就绪时 | 预览包根，相对 default-workspace；当前为 `free/previews` |
| `library` | 否 | `{ version, gitHead }`，方便工作台提示兼容版本 |
| `baseDeletions` | 否 | 仅叠加库：被用户层隐藏的基础效果 ID 数组；有效目录已移除这些条目 |
| `baseDeletionDisplayIds` | 否 | 仅叠加库：隐藏基础效果在旧工作台列表中的显示 ID，用于兼容旧映射 |

### 每个 effect

| 字段 | 必填 | 说明 |
|---|---|---|
| `id` | 是 | 用户口述编号，如 `效果24`；全目录唯一 |
| `name` | 是 | 效果名 |
| `group` | 是 | 工作台分组；当前主要是 `motion` / `academic` |
| `kind` | 是 | 工作台展示类型；当前如 `page` / `overview` |
| `summary` | 是 | 一句话说明 |
| `status` | 是 | `{ library, skill, workbench }`，每项为 `ready` / `pending` / `blocked` |
| `frames` | 工作台就绪时必填 | 预览帧数，≥ 1 |
| `shotDir` | 工作台就绪时必填 | 预览目录；相对 `previewRoot`（如 `effects/024_新效果名`） |
| `layout` / `palette` | 否 | 学术模式的版式/配色元数据 |
| `versions` | 否 | 多版本（如 019）子目录；每项 `{ label, dir, frames }`，`dir` 相对 `previewRoot`，`label` 非空、`frames` ≥ 1 |
| `skill` | 否 | 给 skill 的路径提示，例如 `{ spec, recipe }` |
| `sourceDraft` | 否 | 用户效果发布源草稿相对工作区的路径（如 `free/authoring/<slug>`），供工作台「我的草稿」页的作者草稿标记已入库；基础库条目不使用 |
| `layer` | 否 | 仅叠加库：`user` 表示来自用户层；基础条目没有该字段或为 `base` |
| `baseOverride` | 否 | 仅用户层：`true` 表示该用户条目覆盖同名基础效果；有效目录用它替换基础条目 |

## 就绪状态

`status` 是工作台与 skill 判断能否接这个效果的唯一依据：

- `library`：配方、spec、素材与校验完成，已入库。
- `skill`：agent 已经可以按该效果的 recipe 制作；目录里能看到。
- `workbench`：工作台界面所需的 `frames` / `shotDir` 等已齐，可以选择并预览。

约束：

- 所有被列出的效果都应有 `library = ready`；`skill` 可先于 `workbench`。
- `workbench = ready` 时必须同时有 `frames`（≥ 1）和 `shotDir`。
- `versions` 出现时必须是数组；每项 `label` / `dir` 非空、`frames` ≥ 1，`dir` 与 `shotDir` 一样相对 `previewRoot`。
- 工作台只消费 `workbench = ready` 的条目；skill 消费 `skill = ready` 的条目。

## 当前实现范围

- 已实现：`lib/effect-catalog.js` 的校验/读取；Host 路由 `/ppt-workbench/effect-catalog`；`tools/test_effect_catalog.mjs` 校验测试。
- 已实现（2026-12-19）：工作台客户端在「设置 → 高级」增加「动态读取效果库目录（实验）」开关（**默认开启，可关闭**）；开启后只叠加 `status.workbench = ready` 的目录条目，现有静态效果列表作为 fallback 保留。目录读取失败、`previewRoot` 不在 `free/` 下、条目缺少可用预览路径时，不生成坏路径，回退静态列表。
- 接入决定：
  - `previewRoot` 相对 default-workspace；工作台去掉开头 `free/` 后拼 `shotDir`，走现有 `/ppt-workbench/free-shot`（当前 `free/previews` + `effects/...` → `previews/effects/...`）。
  - 已有 23 条动效保留工作台旧 id / 缩略图；`效果23` 通过 `libraryId: 023` 匹配并保留旧 id `023`；新增 ready 条目使用目录 id。`versions` 已消费：工作台按 `previewRoot` 解析 `versions[].dir`，合法时替换静态版本；缺省或不完整时保留静态 `versions`（如效果19 的双版本入口）。
  - 学术 8 条当前 `workbench = pending`，继续保留静态学术列表；等库侧把学术预览并入预览包并改为 ready 后，无需再改工作台代码即可叠加。
  - 用户效果发布（2026-12-21）支持作者 `spec.json.versions`：每项 `{ label, previewDir }`，第一项指主预览；发布工具复制版本帧并写成目录的 `{ label, dir, frames }`。覆盖基础效果时不自动沿用基础版本，显式 `versions` 会完整替换。
- 默认开启后仍保留开关与 fallback；改库或换机后建议刷新页面检查真实预览/详情。
