# 自由创作模式 · 结构与参考件（2026-11-25 快照）

工作台「自由创作」下有三条路径：**改版 / 拼接 / 搭建**。本文只讲当前实现，不涉流程规范。

## 一、路径与入口

| 路径 | 作用 | 用到的参考件 |
|---|---|---|
| **改版** | 针对已有版式做修改：先选动效类/学术类，再选具体效果或版式 | 效果库 `effects/`、`effects/academic/` |
| **拼接** | 多选动效与学术版式混拼，可并入用户自己的 pptx | 同上 + 外来 pptx |
| **搭建** | 从零搭页，分「自动搭建区」与「手动搭建区」 | 版式 103 页 + 文框 52 / 标题 100 / 导航 40 |

## 二、搭建模式的面板结构

```
【自动搭建区】
  1. 素材与要求        配色（11 套）｜素材/路径（文档+图片）｜页数｜补充要求
  2. 一键搭建          → 已删除（2026-11-26）；原 POST /build-deck
      结果弹窗：逐页预览 ｜ 可存 ｜ 立即修改(导入手动区) ｜ 保存草稿 ｜ 打开 PPT

【手动搭建区】
  我的搭建草稿          [继续修改] 直接导入手动区 ｜ [打开] ｜ [删除] ｜ [刷新]
  导入待修改 PPT        填路径 → /import-deck 读每页文字与图片数
  3. 整份文本素材        一份文档按页拆分，填进各页「本页正文」
  4. 逐页搭建            配色/版式/导航/标题/文框/图片（逐页选）＋本页正文＋本页要求
                          → 开始制作（走工作台会话生成）
```

## 三、参考件一览

![参考件总览](free-mode-refs.png)

| 类别 | 位置 | 数量 | 索引文件 | 预览 |
|---|---|---|---|---|
| **版式** | `D:\DSH效果库\ppt-effects\layout-tools\` | **103 页**（p001–p103） | `slots-22.json`（每页 role + x/y/w/h） | `preview/p001–p103.png` |
| 版式参考件 | `layout-tools\reference\` | 1 份 | `版式库-参考件-103页.pptx`（学术蓝） | — |
| **文框** | `text-tools\textbox\` | 52 个 | `styles.json`（id/page/font/sizePt/lineSpacing/textSample） | `preview/p01–p52.png` |
| **标题** | `text-tools\title\` | 100 个 | `styles.json` | `preview/p01–p100.png` |
| **导航** | `text-tools\nav\` | 40 个 | `styles.json`（bbox 为统一画布 1280×144） | `preview/p01–p40.png` |
| 配色 | `client.js` `PALETTES` | 11 套（学术蓝/红… + 7 学科） | — | 面板色卡 |

每条版式记录（`slots-22.json` 摘录）：

```json
{ "page": 12,
  "slots": [
    {"role": "标题",  "x": 64, "y": 40,  "w": 520, "h": 70},
    {"role": "文框",  "x": 64, "y": 160, "w": 700, "h": 300},
    {"role": "图形框","x": 780,"y": 160, "w": 420, "h": 300},
    {"role": "装饰",  "x": 0,  "y": 620, "w": 1280,"h": 100}
  ] }
```

## 四、生成流水线（自动搭建）

```
文档(docx/md/txt/pdf) + 图片 + 配色 + 导航开关
  → plan_deck.py       判表单型/叙述型 → 拆章定页（表单 6 字段/页；叙述 1–4 段/页）
  → pick_layout.py     按 图数/文数/页型 出候选
  → choose_layout()    硬条件：白底(≥200 亮度)/槽位够大/表单页不配图 → 打分取最优
  → pick_materials.py  按槽位比例选 标题/文框/导航 样式
  → build_page.py      复制版式底 + 装饰换色 + 文字（按槽位新建文本框，14pt）+ 导航
  → render_preview.py  逐页 PNG（内容哈希缓存）
  → 结果弹窗
```

手动搭建则跳过 1–4 步：直接按用户逐页选择的素材生成。

## 五、相关接口（宿主 `lib/index.js`）

| 接口 | 用途 |
|---|---|
| `GET /layout-list` | 103 个版式（id/名称/家族/缩略图） |
| `GET /layout-image?page=pNNN` | 版式预览图 |
| `GET /layout-source?page=` | 版式槽位 + 底图（编辑器用） |
| ~~`POST /build-deck`~~ | 已删除（2026-11-26） |
| `POST /import-deck` | 读 pptx 每页文字/图片数 |
| ~~`POST /save-deck`~~ | 已删除，改用 `GET /file?action=save` |
| ~~`POST /save-draft-deck`~~ | 已删除，改用 `GET /file?action=draft` |
| `GET /deck-drafts` | 草稿列表（POST 可删除） |
| `POST /open-file` | 用系统默认程序打开 |
| `POST /custom-layouts` 等 | 自建版式（编辑器） |

## 六、当前限制（与设计选择）

1. **文框样式只作装饰底板**：其自带文字形状会被删除，文字统一由「按槽位新建的文本框」承载（14pt）；
2. **表单型文档**：不配图、白底版式、每页 6 字段、不放章节页；
3. **灰块选择模式**已停用（入口隐藏、G 键禁用），代码仍保留；
4. 版式库剔除过 33 个渲染失败页与 p017/p045，编号已重排为 p001–p103。


> ⚠️ **历史文档（2026-11-26 标注）**：以下内容描述 2026-11-25 清空前的 103 页版式库与 v2「自动搭建」。
> 当前状态：版式库是空库（`docs/usable-layouts.json`，pages: {}），`slots-22.json` 与旧参考件已归档到
> `layout-tools/_archive-2026-11-25/`；工作台已删除 `/build-deck`、`/save-deck`、`/save-draft-deck` 三个接口，
> 自由创作走 v3（见 `FREE-CREATE-V3-SPEC.md`）。
