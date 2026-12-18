# 效果目录（effect-catalog）接收契约 v0

> 2026-12-18，工作台侧草案。目的：效果库入库一个新效果后，skill 与工作台都能从**同一份目录**发现它；工作台不再自己维护一份效果清单。
> 这份契约先由工作台侧提出，**待效果库会话确认/调整**。效果库仍是唯一真源；工作台只读、不写库。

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
  "library": { "version": "1.0.0", "gitHead": "7e8dc2d" },
  "effects": [
    {
      "id": "效果24",
      "name": "新效果名",
      "group": "motion",
      "kind": "page",
      "summary": "一句话说明",
      "frames": 3,
      "shotDir": "previews/effects/024_新效果名",
      "status": { "library": "ready", "skill": "ready", "workbench": "pending" }
    },
    {
      "id": "效果25",
      "name": "已接工作台的新效果",
      "group": "motion",
      "kind": "page",
      "summary": "一句话说明",
      "frames": 2,
      "shotDir": "previews/effects/025_新效果名",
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
| `library` | 否 | `{ version, gitHead }`，方便工作台提示兼容版本 |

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
| `shotDir` | 工作台就绪时必填 | 预览目录；沿用工作台现有预览约定（相对预览包根） |
| `layout` / `palette` | 否 | 学术模式的版式/配色元数据 |
| `versions` | 否 | 多版本（如 019）的 `{ label, dir, frames }` 子目录 |
| `skill` | 否 | 给 skill 的路径提示，例如 `{ spec, recipe }` |

## 就绪状态

`status` 是工作台与 skill 判断能否接这个效果的唯一依据：

- `library`：配方、spec、素材与校验完成，已入库。
- `skill`：agent 已经可以按该效果的 recipe 制作；目录里能看到。
- `workbench`：工作台界面所需的 `frames` / `shotDir` 等已齐，可以选择并预览。

约束：

- 所有被列出的效果都应有 `library = ready`；`skill` 可先于 `workbench`。
- `workbench = ready` 时必须同时有 `frames`（≥ 1）和 `shotDir`。
- 工作台只消费 `workbench = ready` 的条目；skill 消费 `skill = ready` 的条目。

## 当前实现范围

- 已实现：`lib/effect-catalog.js` 的校验/读取；Host 路由 `/ppt-workbench/effect-catalog`；`tools/test_effect_catalog.mjs` 校验测试。
- 尚未实现：工作台客户端从该目录动态渲染效果列表/预览。等库侧产出第一份目录（或确认字段）后再接。
- `shotDir` 的预览基路径、是否需要独立 `skill` 字段、学术模板条目怎么建模，均待库会话确认；确认后可以升 `catalogVersion` 或补字段。
