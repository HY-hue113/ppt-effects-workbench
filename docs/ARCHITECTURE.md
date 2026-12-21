# 工作台架构与功能（现状快照 2026-11-25）

> 本页是 2026-11-25 的历史快照，部分工具/效果数量已过时；当前总览见 [WORKBENCH-OVERVIEW.md](WORKBENCH-OVERVIEW.md)。

## 一、总体架构（四层）

```
┌───────────────────────────────────────────────────────────┐
│ ① DSH 插件层  @local/ppt-effects-workbench                │
│    lib/index.js (128KB)  服务端：注册工具、调度脚本        │
│    client.js   (2.4MB)   Web 面板：三模式启动器/预览/文档  │
│    locale/*.json  icon.svg  cordis.patch.yml（bundle patch）│
├───────────────────────────────────────────────────────────┤
│ ② 脚本层  ppt-effects-workbench/tools/*.py（48 个）       │
│    生成：build_page / free_kit（build_deck、slot_plan 已删） │
│    转换：pptx_to_svg / svg_to_pptx（ppt-master 流程）      │
│    质检：svg_quality / opc_validation / check_against_plan │
│    渲染/回归：render_preview / visual_regress / e2e_smoke  │
├───────────────────────────────────────────────────────────┤
│ ③ 资产层                                                   │
│    D:\DSH效果库\ppt-effects\                              │
│      effects/001–017（动效）、effects/academic/（学术）    │
│      layout-tools/（版式库，现已清空+归档）                │
│      image-tools/ palette-tools/ text-tools/ template-tools│
│    工作区 free/（历史成品与试验，非库）                    │
├───────────────────────────────────────────────────────────┤
│ ④ 文档层  docs/*.md                                        │
│    WORKFLOW / DETAIL / COMPATIBILITY / LAYOUT_TAXONOMY     │
│    WORKFLOW-BUILD / LESSONS / RESET / _archive（历史文档）  │
└───────────────────────────────────────────────────────────┘
```

## 二、面板功能（client.js）

### 入口：三模式启动器

| 模式 | 用途 | 依赖 |
|---|---|---|
| **动效模式** | 效果库 `effects/001–017`（17 套动效版式） | 效果库 + SVG 往返 |
| **学术模式** | 效果库 `effects/academic/`（学术排版） | 效果库 + SVG 往返 |
| **自由创作** | 改版 / 拼接 / 搭建 | 版式库 + 脚本 |

### 自由创作内部

| 区块 | 功能 | 状态 |
|---|---|---|
| **自动搭建区** | 选版式 → 槽位填字填图 → 出整册 | ⚠️ **当前不可用**（见第四节） |
| **手动搭建区** | 导入待改 PPT → 读回每页文字 → 改完导出 | 可用（依赖渲染/导入） |
| **灰块选择模式** | 旧版“手画槽位” | 已隐藏（按钮不显示、G 键禁用） |
| **草稿区** | 存草稿 / 载入草稿 / 转素材 | 可用 |

### 通用能力

- **效果预览**：缩略图网格、可放大查看；
- **工具搜索**：按名称/说明检索工具；
- **文档入口**：打开 `docs/` 下的流程与说明。

## 三、注册的工具（服务端）

`lib/index.js` 注册的 `pm_*` 工具（工作台调用 ppt-master 脚本）：

```
pm_pptx_to_svg     PPTX → 逐页 SVG（生成类，需确认）
pm_svg_to_pptx     SVG → PPTX（生成类，需确认）
pm_template_import 导入模板（--manifest-only 也会写目录）
pm_template_preview 模板预览（生成类）
pm_apply_template  应用模板（先 dryRun）
pm_shape_boolean   SVG 形状布尔（只读源）
pm_delivery_check  交付前检查（只读）
pm_opc_validate    OPC 包结构校验（只读）
pm_svg_quality     SVG 质检（只读）
pm_text_measure    文本测量（只读）
pm_preset_shape    预设形状片段（只读）
pm_animations      动画/切换注册表（只读）
ppt_split_text     文档按页拆正文（只读）
```

## 四、当前状态（清空版式之后）

| 项 | 状态 |
|---|---|
| 版式库 `docs/usable-layouts.json` | **空库 v3**（pages: {}，含分类定义） |
| 库 `layout-tools/` | 参考件 + preview + slots 全部移入 `D:\DSH效果库\_archive-2026-11-25/`（2026-11-26 移出库目录，302.6MB） |
| **自动搭建区** | **不可用**：依赖 `slots-22.json` + 参考件 pptx，两者都已归档 |
| 手动搭建区 / 效果库 / 模板工具 | 不受影响，仍可用 |
| 新搭建流水线 | 工具就绪（`free_pipeline.py` / `fill_outline.py` / `build_text_map.py`），等新版式入库 |

> 结论：**动效模式、学术模式、手动搭建区、模板工具正常；自动搭建区需重灌版式后恢复。**

**2026-11-25 决策（A）**：保持空库，等新版式逐页入库；不恢复旧 slots-22 与旧参考件。入库流程见 docs/NEW-LAYOUT-INTAKE.md。

## 五、质量体系（保留）

| 工具 | 作用 |
|---|---|
| `e2e_smoke.py` | 清单→生成→渲染→自检→脚手架→视觉比对，6 项 |
| `visual_regress.py` | 与 `tools/baseline/` 逐像素比（阈值 1.5%） |
| `build_visual_matrix.py` | 22 版式 + 40 导航矩阵（阈值 0.1%） |
| `check_against_plan.py` | 成品按清单核对（图片/组合/字号/导航贴边） |
| `check_slots.py` | 槽位越界/重叠检查 |
| `audit_text_styles.py` | 样式库全量体检（文框/标题/导航） |

## 六、清空后要恢复自动搭建，需要补三样

1. **版式文件**（pptx）+ 每页的标签/图片约束/要点区间；
2. **文字位图**（`build_text_map.py` 从新版式生成）；
3. **选版式数据**（`usable-layouts.json` 的 pages 逐页填 `verified: true`）。

补完后走 `docs/WORKFLOW-BUILD.md` 的六步流程出初稿。
