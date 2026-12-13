# PPT 效果库工作台（P1）

把 `ppt-master` 的脚本层与 `ppt-effects` 库封装成 DSH 工具。

## 一、本轮范围（P1）

只接 **13 个 pm_* 高频脚本 + 1 个文本拆分工具**，全部走「子进程调 python 脚本」的直通方式，不改脚本本身。

| 工具 | 对应脚本 | 用途 |
|---|---|---|
| `pm_pptx_to_svg` | `pptx_to_svg.py` | PPTX 拆成逐页 SVG（可 `--roundtrip`），需 `confirm` |
| `pm_svg_to_pptx` | `svg_to_pptx.py` | 项目目录 → 可编辑 PPTX；**位置参数是项目根目录**（往返模式指向 `*-rt` 工作区），需 `confirm` |
| `pm_pptx_intake` | `pptx_intake.py` | 结构体检素材；`out` 必填（脚本要求 `-o`） |
| `pm_delivery_check` | `pptx_delivery_check.py` | 交付前风险检查 |
| `pm_opc_validate` | `pptx_opc_validation.py` | OPC 包校验 |
| `pm_svg_quality` | `svg_quality_checker.py` | SVG 质检 |
| `pm_text_measure` | `text_measure.py` | 文本测量与换行；子命令 `measure / wrap / box / calibrate` |
| `pm_preset_shape` | `preset_shape_svg.py` | 预设形状 SVG 片段；子命令 `list / describe / render / render-batch`，`fill`/`stroke` 至少一个 |
| `pm_animations` | `pptx_animations.py` | 动画/切换注册表查询（只读；脚本不改 PPTX） |
| `pm_template_import` | `pptx_template_import.py` | 模板导入；会写出 `<pptx_stem>_template_import/`，用 `-o` 指定位置 |
| `pm_apply_template` | `apply_template.py` | 套用模板工作区；先 `dryRun` 再 `confirm` |
| `pm_template_preview` | `template_preview_pptx.py` | 模板预览，需 `confirm` |
| `pm_shape_boolean` | `shape_boolean_svg.py` | 形状/文本轮廓布尔运算（union/combine/fragment/intersect/subtract）；源 SVG 不改，片段写到文件 |

以上参数已按脚本真实 CLI 核对（2026-11-16）。此前 3 个工具的示例参数是猜的，会导致调用失败，已修正。

## 二、配置

`cordis.patch.yml` 的 `config`：

| 键 | 默认 |
|---|---|
| `skillDir` | `C:\Users\<you>\.dsh\skills\ppt-master` |
| `libraryRoot` | `D:\DSH效果库\ppt-effects` |
| `pythonPath` | 当前 runtime 的 python 绝对路径 |
| `timeoutMs` | 600000 |

## 三、纪律

1. 每次调用都用**绝对路径**，不 `cd`、不改脚本
2. 子进程强制 `PYTHONUTF8=1`，避免中文乱码
3. 脚本失败原样返回 stderr，不做"猜修"
4. 本插件**不写库**、不 `git commit`

## 四、尚未接入

- 流程层：已落地为 [`WORKFLOW.md`](WORKFLOW.md)（P3 v1，规则层：入口「ppt启动」→ 模式 → 结构 → 四要素 →
  执行 → 检查 → 预览 → 入库；含工具映射与门禁）。独立 agent preset 暂不做。
- `image_search` / `image_gen`：需 API key，暂不接

## 五、工具参数 schema 的写法（2026-11-16 修复）

`ctx.tools.register()` 的 `parameters` 必须是**原始 JSON Schema**：

```js
parameters: {
  type: 'object',
  properties: { pptx: { type: 'string' }, confirm: { type: 'boolean' } },
  required: ['pptx'],
}
```

不能把 DSH 的“参数 DSL”（`defineTool` 用的 `{ pptx: { type, required: true } }` 形式）直接交给 `register()`——
它会原样作为 `input_schema` 发给模型接口。DeepSeek 的 Messages 接口校验很严：缺少根级 `type: 'object'`
时，属性名（如 `format`）会被当成根级关键字，于是报
`Invalid schema for function 'pm_svg_to_pptx': {...} is not of type "string"` 并整轮 400。

本插件统一用 `toParameters()` 把 DSL 转成原始 schema，新增工具也走 `register()` 包装，不要再直接调
`ctx.tools.register()`。

## 六、实测记录（2026-11-16 01:30）

- 13 个 pm_* 工具 schema + `ppt_split_text` 全部被 DeepSeek Messages 接口接受（HTTP 200）；见 `tools/workbench_schema_check.mjs`
- 布尔运算依赖 `skia-pathops 0.9.2` / `uharfbuzz 0.57.0` 已装进 runtime python，`pip check` 通过
- `pm_shape_boolean` 实测：两个矩形 union 输出正确 path 片段；失败输入（不存在的 id）返回可读 stderr
- 实跑通过：`pm_delivery_check`、`pm_opc_validate`、`pm_svg_quality`、`pm_text_measure measure`、
  `pm_preset_shape render`、`pm_pptx_intake`（含 out）、`pm_animations --list`、`pm_template_import --manifest-only`
- 往返链路实测通过：`pm_pptx_to_svg`（roundtrip，2 页）→ `pm_svg_to_pptx`（roundtrip，project 指向工作区，
  2 页 passthrough，postflight passed-with-warnings）
- 生成类闸门通过：`pm_pptx_to_svg` / `pm_template_preview` 不带 `confirm` 只返回「待确认」，不落盘
- 必填参数守卫通过：缺 `pptx` / 缺 `out` / 缺 `project` 时返回可读错误，不再抛 TypeError
- 布尔运算冒烟测试：两个矩形 union 输出正确 path；`uharfbuzz` 对 Arial 的 “Hi” 整形出 2 个 glyph
- 注意：`pm_pptx_to_svg` / `pm_svg_to_pptx` / `pm_animations` 的真实脚本能力与最初的设想不同——
  `pptx_animations.py` 只是注册表查询，不能给 PPTX 注入动画；注入切换要用 `svg_to_pptx.py -t`

## 七、版本管理

本目录是独立 git 仓库（本地，不配远端）。改完先 `git status` / `git diff`，
确认只动 `lib/`、`docs/` 等源码再提交；`node_modules/`、日志、`*.bak*` 已写入 `.gitignore`。
插件源码丢失过一次，之后所有修改都必须先提交再上线。

自检：`tools\workbench_healthcheck.cmd`（或插件内 `tools/healthcheck.mjs（已内置 `test_ui_smoke.mjs` / `test_free_state.mjs` / `test_image_need.mjs` 三项）`）检查插件文件、profile 登记/链接、
技能脚本、python 依赖、13 个 pm_* + 1 个文本拆分工具 schema、DeepSeek HTTP 200 和 git 状态；`--offline` 跳过联网。

DSH 重装或修复 runtime 后，runtime python 里的额外依赖可能被清空（2026-11-16 01:20 就发生过一次，
PyYAML 被清掉）。重装：`<runtime>\python.exe -m pip install pyyaml skia-pathops uharfbuzz`，然后重跑自检。

## 八、界面（侧边栏页面，单一入口）

bundle 带客户端半 `client.js`：

- 在左侧 `sidebar.panellist` 注册「PPT 工作台」入口，并在布局 `main` 的同名 key 注册整页内容——
  点侧边栏图标直接打开独立页面（可搜索工具、复制指令、打开文档，可折叠分组）。
- **左侧导航栏（2026-12-12）**：整页左侧 148px 深色栏，五个目的地「新建 / 效果库 / 我的草稿 / 最近成品 / 帮助」；
  侧栏与主区用 flex 并排（不再用 padding 让位），主区独立滚动，窄屏（≤900px）自动隐藏。底部仍是单条工作进度卡。
- **三个整页视图（2026-12-12）**：侧栏五个目的地都是整页，`view` 取 `new / gallery / drafts / results / help`；
  主区加 `.w-content` 标记，用 `[data-view="…"] .w-content > *:not(.w-page-…)` 只留当前页，不再弹窗：
  - **效果库**：`PreviewGallery` 的 `page` 模式，分类（全部 / 动效 / 学术）+ 关键词搜索；点选后写回效果编号或版式，
    并回到「新建」第 2 步；
  - **我的草稿**：`DraftsModal` 的 `page` 模式，保留导入、查看、继续编辑 / 继续修改、可存？、移除、删除文件、全选删除；
  - **最近成品**：`ResultsPage` 读 `/ppt-workbench/recent`（桌面成品目录 + 工作区 `out/`，按 mtime 倒序，带同名预览图），
    每行给 预览图 / 页级编辑 / 打开 PPT / 复制路径 / 在文件夹中显示。
- **分模式步骤（2026-12-13）**：`MODE_STEPS` 给每个模式声明自己的步骤，根节点带 `data-mode` + `data-step`，
  收口 CSS 由步骤表生成（`div:has(> div > .w-k-<key>)` 隐藏整张卡，不是只隐藏标题）；卡片标题上的
  `w-k-mode / w-k-effect / w-k-material / w-k-params / w-k-confirm` 对应各步。
  - 动效 4 步：选模式 → 选效果（大号编号 + 效果库）→ 填素材（张数 / 复用）→ 确认发起（摘要 chips）；
  - 学术 5 步：选模式 → 选配色（大色块）→ 选版式（7 张大卡）→ 校徽与校名 → 确认发起；
  - 自由创作 5 步：选模式 → 选路径（两条大条）→ 排页序（原稿 / 素材 / 拖动）→ 图片与文案 → 确认发起；
  - 卡片 key：`w-k-mode / w-k-effect / w-k-material / w-k-palette / w-k-layout / w-k-logo / w-k-path / w-k-queue / w-k-assets / w-k-confirm`；
  - 上一步 / 下一步在内容**下方**的页脚（44px 高，旁边写「下一步：xxx」）；顶部只留 `第 N / M 步` 和圆点进度。
  - 「下一步建议」卡已删除（所有模式都不再显示），避免和当步任务抢注意力。
  - 自由创作的页序预览区加大到 250px 高、缩略图 120px，空队列时给居中的空态提示（为以后接入页级编辑留位置）；
  - 「基础准备 / 修改工具」两行收进「高级工具（工作区 / 换图 / 拼字）」折叠，默认不展开。
- **页级编辑台·组合模式（2026-12-13，P1）**：自由创作的两条路径准备搬进编辑器，
  `page_editor_server.py --compose --run <runId> [--source <pptx>] [--mode 修改|创制]` 会在
  `free/compose/<runId>/` 准备 `deck.pptx`（原稿副本或 16:9 空白稿）与 `compose.json`；
  接口：`/api/compose`、`/api/materials`、`/api/material-shot`、`/api/page/{insert,delete,move,duplicate}`、`/api/submit`。
  页面上多了组合工具条（素材页 / 复制 / 删除 / 上移 / 下移 / 提交）与素材抽屉（分类 + 缩略图，点一下就把该素材的页插到当前页后）。
  页操作：插入 / 复制走 PowerPoint COM（`tools/deck_ops.py`，3–30 秒，有进度提示），
  删除 / 移动用 python-pptx 直接改 `sldIdLst`（毫秒级）；预览与页操作共用一把 COM 锁，
  页操作期间暂停后台预渲染；缩略图渲染中返回占位图，前端轮询刷新。
- **自由创作四步流程（2026-12-13，P3）**：选模式 → 选路径 → **打开编辑器** → 确认发起。
  - 第 3 步卡片：修改路径带原稿路径输入；「打开编辑器 / 刷新状态 / 打不开？用旧版队列」；
    「要套的效果编号（可选）」会写进提示词与 `compose.json`；下方 chips 显示
    组合稿页数 / 模式 / 配色 / 效果 / 是否已提交 与组合稿编号（存在 `localStorage`）。
  - 宿主路由：`/ppt-workbench/compose-open`（resource 型，按 run 算固定端口 38700–38899 起服务、立即返回 URL、同 run 复用）、
    `/ppt-workbench/compose`（读 `compose.json`）。**必须是 resource 路由，handler 型不会把响应发回前端**。
  - 修改模式没填原稿 → 拦住并提示（不静默开空白稿）；编辑器起不来可切 `LEGACY_FREE_STEPS`，也能一键切回。
  - 提示词在 `compose` 存在时替换为「组合稿已定 + 只重建动效 + 接缝/排版检查」。
- **页级编辑器：选框 / 换图 / 预览渲染（2026-12-13）**
  - 画布上点文字或图片 → 2px 实线选框 + 8 个控制点 + 「文字 · 标题 1」标签；右侧检查器给内容与「恢复此框」。
    （此前选中样式被 CSS 里的字面量 `\n` 破坏，表现为「点了没框」。）
  - 换图：组合条「换图」→ 抽屉显示**整册共 N 个图片槽**（按素材分段：`素材名 k 张`）与当前页槽数；
    选本地图片（可多选）→「一键换图（全册）」或「只换当前页」；按**页序 + 页内从左到右**填，
    图片不够循环用、多的忽略；只换 blip 关系，版式/裁切/动画绑定不动；换完自动重渲染。
    接口：`GET /api/images`（槽位 + 素材分段）、`POST /api/images`（`files` 为 dataURL、`pages` 可选）。
  - 拖拽：画布上的文字/图片可以直接拖动移动，八个控制点缩放；坐标按点写回 `left/top/width/height`（EMU），
    `POST /api/box` 走 `save_pptx_inplace`，形状 id / 动画绑定不变；前端与服务端都夹在页面范围内，
    组合内的子形状暂不支持（会提示）。改框只失效本页预览，后台单页重渲，不等整册 PDF。
  - 预览引擎换成 **PowerPoint 导一次 PDF + PyMuPDF 出图**（`ensure_pdf` / `pdf_png`），
    PDF 失败自动回退旧的逐页 COM；缩略图 480px，按 `/api/render-status` 的进度轮询刷新。
    实测 19 页 / 30MB 外源稿：首屏 5.0s、19 页全出 7.2s（逐页 COM 约 95s）。
- 页面顶部是**三模式启动器**：
  - 动效：效果编号 + 图片张数/复用
  - 学术：配色（11 套色块，另可填自定义主色 hex）+ 版式（导航0、导航栏1–6）+ 校徽/学校名称
  - 自由创作（v3）：先选**修改 / 创制**（`修改` 管加页/减页/换页，`创制` 从零搭），再走同一套表单：
    - **修改**：插入 / 拖入原稿（`PathInput`：点「插入文件」选、或直接把 pptx 拖进来）→「加入原稿」——会先调 `/ppt-workbench/import-deck` 读页数，按实际页数一页一张 `原-P1…PN` 卡（无文字的页标「无文案」），不是一张「待解析」；随后调 `/ppt-workbench/orig-preview` 用 `render_preview.py` 把每页渲成 960×540 PNG 缓存到 `free/orig-previews/<文件名>-<hash>/pNN.png`，页序卡片直接显示该页预览（素材页卡片显示素材参考件图）。
    - **创制**：页序（只加素材页）+ 配色 + 图片 + 文案/资料 + 补充要求，然后直接发起（页数由页序决定，结构要求写进补充要求）
    - **页序预览区（第 2 步）**：一页一张卡，从左到右即成品页序；`×` 删除、按住拖动排序、
      超过 8 张自动变窄并隐藏缩略占位；页序写进提示词（`1) 原-P3 2) 新-内容-动态时间轴 1/10 …`）
    - **素材弹窗 + 备选区（第 3 步）**：点「选择素材」开弹窗，顶部按 `开场 / 目录 / 内容 / 结尾`
      分标签（数量取 `free/assets.json`），每项显示素材名、类型、页数；**左键**选入备选区（可连选），
      **右键**放大预览，`‹ ›` 或 ←/→ 只翻该素材的页，底部显示 `第 N / M 页`。
      **动态素材（2026-11-26）**：`free/assets.json` 每个素材带 `dynamic`（`rule` / `images` 范围 / `pages` 序列 / `sourceEffect`，
      由 `tools/free_assets.py` 从源效果 `spec.materials` 推导）。可调的三类：
      `内容-中式滑块`（2–9 图 → 3–10 页）、`内容-图片轮播`（3–10 图 → 4–11 页）、`开场-love字动`（1–5 图 → 4/6/8/10/12 页）；
      其余素材 `rule=fixed`，只换图/改字。素材卡显示「可调 N–M 张图 → … 页」；点选动态素材会先弹「这次准备给几张图？」
      选择张数（默认最小），确认后写入备选区 `imgCount`，页序标签显示「（N 图 → M 页）」，提示词追加「动态素材」与
      「页数必须按上面的值、用对应效果构建脚本重建」两条。
      **整册换图（2026-11-26）**：修改路径的工具行多了「整册换图」——弹窗填目标 pptx + 图片列表（+ 可选页码），
      调 `/ppt-workbench/refill-images` 执行效果库 `tools/refill_images.py`：背景图 / `p:pic` / 图片填充形状按顺序换，
      形状按框 cover 裁切，页数、几何、动画都不动；输出写到 `free/refill/<名>-换图-<时间>.pptx`。
      适合 012 六边形旋转、013 模糊遮罩、007 环形开场、020 照片接力这类"页数固定只换图"的素材。
      **动态构建脚本（2026-11-26）**：效果库 `tools/` 下三个可执行入口，提示词里由 `dyn.builder` 指定：

      | 素材 | 脚本 | 规则 |
      |---|---|---|
      | 开场-love字动 | `build_effect3_dynamic.py` | 1–5 图 → 2N+2 页 |
      | 内容-中式滑块 | `build_effect11_dynamic.py` | 2–9 图 → N+1 页（包装原始 `eff11_multi.py`）|
      | 内容-图片轮播 | `build_effect14_dynamic.py` | 3–10 图 → N+1 页 |

      三个脚本都不重建形状：effect3 保留 slide XML 只换媒体/删页；effect11 复制 p2/p3 骨架再改名填图；
      effect14 trim 页 + `srcRect` 裁切 + 标签重排。验收口径：页数、每页图片引用、`p:timing`/`p:transition` 与模板对照 + 渲染抽检。
      **复制本页**：页序卡片左上角 `⧉` 复制当前页（排在后面），复制的是队列行，生成时按同一页重复排；
      段内动画/切换由生成脚本（如 `build_effect3_dynamic.py`）保证。
      **列表分页（2026-11-26）**：一页固定 9 个（3×3 栅格），底部「‹ 上一页 / 下一页 ›」并显示「第 x / y 页 · 共 N 个」；
      切换 开场/目录/内容/结尾 标签会回到第 1 页；某分类 ≤9 个时不显示分页条。弹窗宽度放宽到 1120px 容纳 3 列。
      **重复「加入原稿」不堆卡（2026-11-26）**：同一文件同一页只保留一张卡，新渲染的预览会覆盖旧卡；
      以前每点一次就追加一批「无预览」卡的问题已修。`/orig-preview` 也不再限制输入文件必须在允许目录内（只校验是存在的 `.pptx`，
      输出始终写工作区），桌面 `ppt练习` 这类目录也能出预览；渲染失败会在「加入原稿」下方直接报错，不再静默。
      **一键清空（2026-11-26）**：页序与备选区各有「一键清空」按钮，点第一次变成「再点一次清空…」并在 3 秒内等待二次确认（超时自动取消），避免误点；原稿/图片/文案三个路径栏自带「一键清空」。
      **右键放大 / 逐页翻看（2026-11-26）**：预览区任意卡片右键打开放大浮层，`‹ ›` 或 ←/→ 在**页序**里前后翻，
      标题显示该卡标签与「第 i / N 张卡」；原稿页显示该页渲染图，素材页显示参考件图并注明「共 M 页 · 本页需 x 张 · 整册需 y 张」；
      页数多（>8）时卡片自动变窄、隐藏缩略图并提示「右键放大」，右键仍可放大；缺图的页给文字兜底说明。
      预览图用**参考件的逐页渲染图**：`tools/build_material_previews.py` 调 `render_preview.py` 把每个素材渲染到
      工作区 `free/previews/<素材>/pNN.png`，列表显示首帧缩略图、放大按页切换；没渲染过的素材退回占位文字。
      备选区在预览区上方：可改页号、`×` 移除、点「插入到末尾」，或按住拖到任意两张卡之间
      （末尾有「追加到末尾」投放区）。弹窗数据由 `tools/free_assets.py --inline client.js` 生成
      （标记 `FREE_ASSET_INDEX BEGIN/END`），素材变动后重跑；`--check` 比对是否同步。
    - **编号与旧栏（2026-11-26 清理）**：页面固定为 `1. 选择模式 → 2. 路径与页序（页序是带分隔线的子块）
      → 3. 素材与要求 → 4. 进阶：旧搭建流程（v2，仅创制）→ 发起`。
      v2 的「拼接 / 改版」表单已在 2026-11-26 整块删除（连同 splice 选择、外部 PPT、类别/效果/版式状态）；
      v2 搭建区已在 2026-11-26 整块删除：4. 进阶卡、导入待修改 PPT、我的搭建草稿、
      整份文本素材、逐页搭建、示意幕布（BuildPreview）、版式槽位面板与相关状态/接口
      （`/slots`、`/split-text`、`/deck-drafts`、`/deco-marks`）全部移除；
      唯一保留的旧接口是 `/import-deck`（v3 文本校验要读原稿有没有文字）。
      阶段条按 v3 重排：`1 页序 / 2 素材与要求 / 3 进阶（仅创制）/ 4 生成 / 检查 · 后期`，点「进阶」会先展开再跳转；
      重复的「导出预览」已删。
    - **图片 / 文本校验（第 4 步）**：`3. 素材与要求` 里新增「图片」和「文本」两栏。
      图片需要几张 = 页序里每个素材页自己那页的图片引用数（来自 `free_assets.json` 的 `images`，由
      `tools/free_assets.py --images` 统计 `r:embed` 并刨掉背景图；只数 PICTURE 形状会漏掉图片填充的形状）。
      点「开始制作」时依次过两道弹窗：图片少 →「图片太少啦，默认复用最后一张哦」（确定 / 再加点），
      图片多 →「图片太多了，最后一张会走丢哦」（确定 / 减一减）；文本有值 → 原稿已有文案时提示
      「自动填写可能会覆盖原有文字」，否则「自动填写存在一定误差」；「确定」后把调整写进提示词。
    - **配色三态（2026-11-26）**：`3. 素材与要求` 的配色支持三种选法——预设色板（11 套）、
      **自定义主色**（填 `#RRGGBB`，优先于预设）、**「无（不改配色）」**（保留参考件原色，不换色/不套主题色）。
      提示词分别写「配色：不改…」「配色：自定义主色 #XXXXXX…」「配色：<预设名>（主色/辅色）」；
      manifest 的 `free.palette` 对应写 `null` / `{name:"自定义",primary:"#…"}` / 预设色值；三态随进度一起本地保存。
    - **三栏收敛（2026-11-26）**：`3. 素材与要求` 只剩「配色 / 图片 / 文案·资料 / 页数 / 补充要求」。
      原来的「素材/路径」先更名「其他素材」，再确认和原稿、素材页、图片、文案都重叠后整块删除；
      内容来源统一走「文案 / 资料」一栏（docx/txt/md 按页拆分，pdf 先读要点），提示词里不再有「其他素材」行。
    - **同一素材可重复加入**：素材弹窗连点同一行会进多张备选区卡片，插入页序后按各自页号计算；
      队列/备选区都没有去重逻辑（`trayAdd`、`queueAdd` 都是 append）。
    - **图片需求按页累计**：每个素材页取该页图片数（`img[pageNo-1]`）相加，重复加入同一页会重复计；
      原稿页不计图。界面在「图片」栏下方给出明细：`图片轮播 P3×4 + 中式滑块 P2×2 = 6 张`。
    - **进度自动保存**：页序、备选区、原稿路径、图片/文本、素材/页数/补充要求、配色写入 localStorage `ppt-workbench-free-v3`，
      切换回会话、刷新页面或重开工作台后自动恢复（换会话不清空，只有删卡片/清空栏才会变）。
    - 旧版三条路（改版 / 拼接 / 搭建）的表单仍在同一区块，只作为工具入口保留：
      **搭建（已删除，2026-11-26）**：原逐页设置配色 / 版式 / 图片框 / 文框 / 标题 / 导航栏（曾用 224 张编号预览：
      标题 100 + 导航栏 40 + 文框 52 + 图片框 10 + 版式 22；这些 build 预览图已从 client.js 摘除），
      带页计数、「上一页 / 下一页 / 新增页数」（新页继承设置、素材与要求留空）和实时示意幕布
      （幕布用所选版式/图片框/标题/文框/导航栏的预览图合成，不是只换编号）；
      图片框 / 文框 / 标题支持**同种或不同种多次添加**：幕布左右两侧按「图片框、文框、标题、
      导航、版式」大类别集中排列，列可上下滚动；每项带「×」和数量输入框，点「×」移除该项全部实例，
      改数字调整实例数量。版式 / 导航每页各限 1 个；导航的数量框改为 `P起~P止`，
      设置后该区间内所有页实际共用同一导航，提示词按共享区间输出。
      每页有「一键清空」清空当前页内容块。
      **版式槽位面板（已删除，2026-11-26）**：原选版式后显示 `layout-tools/slots-22.json` 的槽位与
      `flex_slots` 自动分配（输入字数/图片数重算），每行可改「标题/文框/图形框/导航/页脚」；
      覆盖按槽位序号提交，匹配不到时显示未匹配项。槽位可带 `points`/`curves`，支持多边形与曲边。
      「开始工作流」把所有搭建页按页序写入提示词
  - 所有素材路径框都支持**拖入文件**或**「插入文件」**（经 `window.__DSH_HOST_PATHS__.pathFor` 取绝对路径）；
  文件选择器接受图片、PPTX 和文档（docx / doc / pdf / md / txt / rtf / csv / xlsx）；
  文档会作为素材路径写进提示词，要求 agent 先读正文再规划。
  所有可放多个素材的路径框都会把每个素材显示成带「×」的小标签，
  旁边有「一键清空」；点「×」只移除该素材，清空移除整个框的素材。
  一键 `startSession` 新建会话并发送结构化 prompt（含 WORKFLOW 门禁），也可只复制提示词。
- **效果预览按模式过滤**：
  - 动效 20 个（效果1–20）；
  - 学术 8 个：11 套配色总览（点开放大）+ 学术导航0（学术蓝内容页）+ 六版式（内容页，标注顶部/左侧导航）。
  - 六版式预览由 `tools/render_academic_previews.py` 用 PowerPoint COM **从当前参考件重渲染**（第 7 页），
    不再使用库内过期/重复的 PNG；配色整页示例只有学术蓝，其余配色看总览、生成时重渲染。
  - 弹窗按页浏览：每页 15 个，底部「上一页 / 下一页」翻页，缩略图 `object-fit: contain` 完整显示；
    **左键选中**、**右键放大**；放大后可点左右「‹ / ›」或按 ←/→ 切换（Esc / 遮罩关闭）；
    动效/学术源图 900px，标题/导航/文框卡 300px，版式等 480px；页面整体可上下滚动。
  缩略图由 `tools/build_effect_previews.py` 生成并 base64 嵌入 `client.js`；效果库更新后重跑两个脚本即可。
- 只在 Sidebar 注册入口 + Main 注册整页内容；不再注册 `settings.section`，
  避免设置页和主页面各出现一套「生成结果 / 保存 / 查看 PPT」。
  设置仍由页面内的「工作台设置」卡片负责。
- 「后台运行（实验）」：确认后创建后台会话并提交提示词，成功后显示 sessionId、可打开会话或停止运行；
  「开始制作（工作台）」和草稿转用途也走同一条后台会话链路，不跳转到聊天页面。
  同时订阅 `observeEvent`，显示事件数/回合数/工具数、最近事件类型，并把事件解析成时间线
  （步骤 / 助手回复 / 工具调用 / 工具结果 / 等待回答）；等待 `ask_user_question` 时显示问题与选项，
  可点选、补填自由文本后「提交回答」：工作台用 prepend 注册 `user-questions/request` 瀑布监听，
  对自己启动的后台会话直接 resolve 该次提问（真正结束工具等待）；已 continued 的问题再走
  `userQuestions.answer(sessionId, callId, {answers})`（选项 `selected`、文本 `custom`）。
  刷新或聊天已接管时，工作台不再显示可提交按钮，改为「取消等待并继续」：先取消当前等待，再把已选答案作为新一轮消息发回同一会话；同时保留「打开会话」作为备用。
  工作台会把当前运行的 sessionId 注册为 active session；刷新恢复后，后续问题会重新认领，不会一直 stale。
- **纯文本提问兜底**：本轮已结束、没有等待中的问题、也没有生成结果时，显示「本轮已结束」输入框；
  可直接把补充回答发回同一会话，另给「打开会话」。提示词与 WORKFLOW 仍要求 agent 优先用 `ask_user_question`。
- **生成结果**：收到 `turn/end` 或正在等待保存类提问时显示最新 PPTX 与「查看 PPT / 在文件夹中显示 / 查看预览图」；
  运行过程中不显示，避免中间路径形成乱码按钮。预览图优先由 Host 路由内嵌显示，不再拉起外部看图程序；
  多张预览图以缩略图网格显示，点图放大，用户不必进入会话或外部看图器。
- **保存门禁（v3 第七节）**：一轮生成结束、助手问「存 / 不存」时，工作台用自己的保存弹窗接管：
  只给「预览 PPT」，外加 **可存 / 保存到草稿 / 删除并返回** 三个分支，**不显示任何预览图**（草稿分支也不给）。
  `可存` 走 `/ppt-workbench/file?action=save` 复制到桌面成品目录；`保存到草稿` 走 `action=draft` 写入 `drafts\`
  并直接进「我的草稿」，**保留当前进程**；`删除并返回` 走 `action=delete` 删掉本次成品、**保留生成前状态**。
  三条都直接走 Host 路由，并把结果发回会话继续，用户不需要进入会话。
  「预览 PPT」旁新增 **「页级编辑」**：走 `/ppt-workbench/page-editor-open` 带当前成品路径启动本机编辑台（随机端口，同一文件复用实例），新标签页打开；只允许工作区/桌面成品目录，效果库参考件只读、不开放编辑。
  「版面体检」：调 `/ppt-workbench/layout-check` 跑学术版面 + 结构 + 视觉检查，回显 blocker/warn；有 blocker 只提示，硬门禁仍由交付自检负责。
- **我的草稿（整页）**：侧栏「我的草稿」进入整页，列出保留在工作区的草稿；进入页面时通过
  `/ppt-workbench/drafts` 自动扫描 `default-workspace\drafts\*.pptx` 并与本地记录合并。
  合并后**以 drafts 目录为准**：目录里已经删掉的文件，本地记录也一起清掉
  （响应里的 `dir` 缺失时按路径里的 `\drafts\` 段判断）。
  可「查看」内嵌预览、「继续编辑」选择 动效 / 学术 / 自由创作 后直接发起编辑会话、
  「继续修改」直接进自由创作并**先选 修改 / 创制**再继续原进程（v3 第七节）、
  「可存？」→ 存（Host 直接复制到桌面成品目录）/ 不存、
  「移除」只删记录、「删除文件」经确认后删除草稿 pptx；支持全选/多选后「删除选中」，逐份走 Host 删除并同步列表。
- **保存问答（v3）**：助手问「存 / 不存」时不再渲染它的选项，改用工作台的保存弹窗（见上）；
  三个分支分别打 `/ppt-workbench/file?action=save|draft|delete`，再把结果发回会话。原始事件可展开复制，不自动确认工具。
- **工作台输入**：会话创建后，运行卡片底部固定显示「工作台输入」，修改要求、补充回答、继续对话都在这里发，
  不要求用户进入会话；上方有 live 提问时优先用问题卡片。
- **Host 本地路由**（需重启 DSH 生效）：`/ppt-workbench/open`（启动 PowerPoint）、
  `/ppt-workbench/preview`（返回图片字节）、`/ppt-workbench/drafts`（扫描草稿）、
  `/ppt-workbench/recent`（最近成品：桌面成品目录 + 工作区 `out/`，按 mtime 倒序）、
  `/ppt-workbench/file`（save/delete/draft）、`/ppt-workbench/claim`（登记工作台会话）、
  `/ppt-workbench/question`（领取 Host 暂存的待答问题）、`/ppt-workbench/answer`（回答）。
  只接受工作区、桌面成品目录和 drafts 下的绝对路径。
- **素材工具（free_kit）**：工作台内折叠面板，操作白名单为
  `list / shape / render / recolor / text / place / merge`；Host `/ppt-workbench/freekit`
  用参数数组调 `free-mode/free_kit.py`，不经过 shell。路径限制在工作区/桌面成品/drafts；
  `text` 改原文件前必须勾选确认，其余写文件操作输出到工作区。输出日志直接显示在面板里。
- **版式槽位路由**：`/ppt-workbench/slots?page=p07&text=…&images=…&overrides=…`，
  读取 `slots-22.json`，调用库内 `flex_slots` 返回 `plan` 与 `unmatched`；
  覆盖数组按槽位序号 `{index, role}`。
- **自动排版**：`/ppt-workbench/typeset?file=…&outdir=…` 调 `typeset_pptx.py`，
  对全部文本框中继断行/字号适配（20pt 下限，装不下加高），输出 `*-typeset.pptx` 和逐框报告，不改原文件。
- **接缝检查**：`/ppt-workbench/seams?file=…&pages=4,9&fix=0` 调 `seam_check.py`，
  逐接缝检查 morph 同名对象数；`fix=1` 把风险页改成淡入。面板显示逐页结果。
- **模板填充**：free_kit 面板新增 `fill`，选工作区 + 模板 pptx + 内容 JSON，
  调 `fill_template.py` 输出到工作区 `out/`；也可直接填页号/标题/正文/图片路径，
  面板生成临时 JSON；模板、内容不允许越过工作区边界。
- **工作区入口**：free_kit 面板新增 `new`（建 free\<日期>-<主题>）和 `add`（复制效果参考件到 assets），
  只在 `default-workspace/free` 下操作。
- **预览直出**：结果卡「直接导出预览」调 free_kit `render`，不再向会话发提示词；
  导出后直接打开对照图，失败时才显示错误。
- **P2 体验**：`/ppt-workbench/library-log` 读取效果库最近提交，面板可刷新；
  free_kit 执行失败后显示「重试」；槽位面板显示 `unmatched`。
- **批量改字 diff**：`/ppt-workbench/text-diff?file=…&pairs=…` 先统计每个 old=new 的命中位置和次数，
  确认后再执行 `text`。
- **拼接前后对照**：merge 成功后解析产物路径，分别 render 目标与产物，面板并排显示两张对照图。
- **工作进度导航**：顶部只保留「搭建 / 版式 / 生成 / 检查 / 后期」三个阶段入口和「助手记录 / 手动兜底」开关；
  不把素材、模板、库、路径等工具塞进流程栏。导航条固定在顶部并高亮当前阶段。
- **助手记录 / 手动兜底**：高级区按「素材 / 模板 / 后期检查 / 系统与记录」切换，标注“这些工具由我调用”，
  默认收起；保留参数、状态和手动兜底，不作为用户主操作区。
- **主流程内入口**：自由创作路径下方直接给「新建工作区 / 加入参考件 / 取景形状 / 改色」；
  学术模式给「模板占位符 / 填充」；生成后结果卡给后期建议；高级工具 tab 带“何时用”说明。
  再按路径给专用动作：改版=改色/批改字/预览；拼接=拼接/接缝/预览；搭建=取景/放图/填充/预览。
- **下一步建议**：主流程顶部根据状态推荐一个动作：接缝风险、排版风险、导出预览、
  拼接前加参考件、学术模板、搭建槽位；可「收起」，执行后自动隐藏，状态变化后重新出现。
- **输出目录预检**：`pm_pptx_to_svg` / `pm_svg_to_pptx` / `pm_pptx_intake` 执行前创建目录并写探针，
  失败直接返回「输出目录不可写」，不启动转换；提示改用工作区 `.tmp/` 或修权限。
- **自动检查**：工作台启动自动跑环境检查；新成品出现后自动做文字扫描/接缝扫描并显示状态条，
  只读、不自动改文件；结果缩略图优先自动提取，完整导出仍手点。
- **模板卡片折叠**：形状列表默认收起，读取后展开；内容 JSON 默认折叠，可展开/复制。
  形状列表支持按名称/文字搜索。
- **状态记忆**：高级工具展开状态和当前 tab 存 localStorage，刷新后保持。
- **耗时统计**：运行区「耗时统计」显示总耗时、首事件延迟、回合耗时、工具聚合（次数/累计/平均/最慢）和最慢单次，
  `ask_user_question` 的耗时单列为「等待你回答」不计入工具执行；`pwsh` 记录命令首行，方便定位具体脚本。
- **素材清单**：每次发起会话前把当前所有素材选择写成 `free\manifests\material-manifest-*.json`，
  含效果/版式/配色/文框/导航/槽位/素材路径；提示词要求生成端先读清单和各素材 recipe/spec/reference，缺文件停止。
- **字体字号不是定死值**：清单里样式库只作默认值，`manifest.text.overrides` 记录用户四要素回答；
  优先级为 `用户本次回答 > 页面补充要求 > 样式默认 > 参考件推断`。
- **版式图层（编辑器已删除，2026-11-26）**：原版式编辑器右侧列表按图层从高到低排列，可拖动或 ↑/↓ 调整；保存/导出的槽位带 `z`，
  自定义版式预览按 `z` 叠放；列表会标出被上方框压住的对象。图片框应压在装饰上，导航/标题/文框应压在图片上。
- **搭建图片/装饰规则**：图片严格按版式图形框的位置、形状、大小裁切填满；灰/黑形状只要未被某槽位完全覆盖（含大部分覆盖/只露一部分）
  都算自带装饰，保留并按配色换色；被框压住时放在覆盖对象下一层，不删除、不提到上层、不当图片框；没有图片框时也填版式自带图形框。
  含 `curves` 的图形框生成前做 1–2px 内的轻量平滑，去掉抖动/重复点/毛边，保持位置、大小和整体轮廓不变。
- **生成中保护**：顶部显示「工作台正在运行，您的 ppt 在路上啦，请稍等」；生成完成前不显示当前成品/复制路径/打开；
  运行中第二行显示**当前工具 + 参数摘要 + 已耗时秒数**（如「正在执行：pwsh · python build.py · 42s」），
  第三行显示**阶段累计**（如「阶段：构建 1m20s · 渲染 4s ▶ 自检」）。阶段由工具名 + 参数归类：
  探素材（read/glob/grep）、写脚本（write/edit）、构建/渲染（pwsh 看命令）、自检（pm_delivery_check / opc / text_measure 等）、
  转换（其余 pm_*）、看图（read_image）、等你回答（ask_user_question）；只做归集与展示，不改变助手行为。
  用来判断卡在哪一步，不用再猜。完成后才显示成品行，生成中「打开」统一拦截。保存前预览放进浮窗，带预览图后再选存 / 草稿 / 删除 / 按建议修改。
  预览放大层 z-index 高于保存/提问浮窗，左右箭头可切换。图片默认保持原色，不自动套双色调；
  是否允许改色由交互弹窗询问「保持原色 / 允许改色」，默认原色，不做独立卡片。
- **交互浮窗**：生成过程中需要用户回答时，以居中遮罩弹窗显示，问题 17px、标题 20px、选项大按钮；
  底部固定「确定 / 取消」；取消会显式告诉助手“用户取消回答”，不会静默消失。
  问题参数没解析出来（工具参数 JSON 被截断）时，浮窗改给一个输入框 + 提示，可「取消等待并继续」让我重问。
- **回合异常要显式**：`turn/end` 带 `reason.kind = error`（如 `MALFORMED_RESPONSE`：模型这一轮工具参数
  JSON 被截断，工具没执行、卡片弹不出来）时，顶部显示红条「本回合异常结束，交互卡片可能没弹出」+ 具体报错
  + 「继续这一轮」；点继续时若判定是 JSON 截断，会自动附带“拆小重发（一次 ≤2 问、标签 ≤16 字）”的要求。
  刷新页面后从保存的事件里恢复这条红条，不会因为刷新就看不到异常。
- **提问体量上限**（写进提示词）：一次 `ask_user_question` 最多 2 个问题、每问最多 4 个选项、
  标签 ≤16 字、中文用「」不用英文双引号；问不完分两轮。事件缓存从 80 条提到 400 条，
  避免保存提问、成品检测被后面的日志挤出窗口。
  日志默认折叠，点「查看生成过程」展开，原始事件再点一次展开。
- **窄屏适配**：≤760px 时阶段栏、工具 tab、结果按钮换行并两列；搭建网格和模板形状行改单列。
- **预览懒加载**：结果预览、拼接前后对照用 IntersectionObserver 进入视口才请求图片，减少首屏请求。
- **问答预填（本地记忆）**：样式类问题（字体/字号/配色/颜色/模板/版式/导航/文框/标题）提交后记到
  `localStorage[ppt-workbench-answer-memory]`，下次同类问题自动预选上次的选项/文本，并提示「已按上次同类选择预填，可以直接改」。
  **保存/删除/草稿/落盘类一律不记**，避免手一滑就把成品存了；选项已不存在时不会预选。
- **重启后恢复运行态**：`runStorage` 里多存 `savedAt`；恢复时若**最后一个事件不是 `turn/end`** 且
  `savedAt` 在 2 小时内，就认为这一轮还在跑，恢复 `runActive/turnRunning`，并从事件里找回**未返回的 tool/call**
  当作「正在执行」的那一行。避免重启后运行条消失、成品行提前出现，也避免崩溃残留导致“永远在跑”。
- **最近运行（runs.jsonl）**：每轮 `turn/end` 时把本轮统计 POST 到 `/ppt-workbench/run-stats`，写入
  `~/.dsh/ppt-effects-workbench/runs.jsonl`（每行一条，保留最近 500 条）。字段：耗时、工具次数/总耗时、等你回答的时长、
  失败次数（`isError` 的 tool/result 计数）、渲染次数、阶段耗时、成品路径、模式。
  「助手记录 → 系统与记录」里有「最近运行」卡片，可刷新查看最近 10 次，用来判断是不是变慢了、哪个环节总失败。
- **素材预检（manifest.preflight）**：发起时在宿主侧算好并写进清单——每个素材是否存在、图片宽高（读 PNG/JPEG 头，
  不依赖第三方库）、每页图形框的宽高比，以及「最合适的图 cover 裁切后还剩多少画面」。保留比例 < 55% 记
  `aspect_crop`、有框没图记 `no_image`、文件不存在记 `missing_material`，`ok` 置 false；提示词要求先把 warnings
  报给用户确认（含裁掉多少），missing 直接停。
- **成品定位优先级（2026-11-21）**：①助手按约定打的 `【成品】<绝对路径>` 标记 →
  ②文件名带本次 `runId`（发起时生成并写进提示词，成品必须命名 `<runId>.pptx`）→ ③host `/resolve` 里最新的存在文件。
  三者都排除库内参考件（`D:\DSH效果库`、`reference\`）与含替换字符的乱码路径；打开前还要先验存在。
  目的：不再靠 mtime 猜成品，避免“预览打开的是别的项目/参考件”。
- **样式几何下发**：manifest 里每个部件（文框/标题/导航）除了 `defaults`（字体/字号/行距/预览图），
  还带 `style`：`sourcePptx`（分页样式集绝对路径）、`page`（编号数字=页号）、`shapeName`、`bbox`（宽高比依据）。
  `parts[].image` 不再留空，缺省填样式预览图。提示词据此要求**复制原生组合**（文框/标题按 shapeName 取组合；
  导航复制整页所有形状），按 bbox 比例缩放，禁止用圆角矩形+六边形自绘近似。
  已核对：文框/标题的分页样式集每页恰有一个组合且宽高与 `styles.json` 一致（各抽样 9 个全中）；导航页为 13–17 个独立形状、无外层组合。
  **预览路径解析（2026-12-08）**：`styles.json` 里 `textbox` 的 `preview` 是相对路径，`title`/`nav` 仍是历史绝对路径；
  服务端按「绝对路径原样用 → 相对路径拼库目录 → 都不存在就试 `preview-split/<id>.jpg` / `preview/<id>.jpg`」解析，
  不要再直接 `path.join(库目录, preview)`（会把 `C:\…` 拼成垃圾路径，140 条预览因此取不到）。
- **预览的时机与位置（v3 修订）**：成品页预览图只出现在「生成结果」卡里（点图放大），
  由 Host 路由内嵌显示，不拉起外部看图程序；**保存弹窗不再显示、也不再要求预览图**
  （规格第七节：只给「预览 PPT」按钮，可存与草稿都一样）。
  预览只收**成品页渲染图**（`p01.png` / `slide01.png` / `page1.png` 这种），按页号排序、同名去重；`crop_*`、`compare`、`prev`、`sheet`、
  样式参考图一律不进预览（它们属于过程产物）。换成品（事件里出现新的 `.pptx`）时清空旧预览，避免混着上一版；
  读不出来的图整块隐藏，不留破图占位。
- **交付自检门禁**：面板从事件流里认 `pm_delivery_check` / `pm_opc_validate` 的结果（工具调用，或 `pwsh` 命令行里
  跑同名脚本），并把结果**绑定到具体 pptx 路径**（路径统一小写、斜杠归一）。顶部常驻一行
  「交付自检：✅ 0 错误 · OPC 通过 / ❌ 报错 N 条 / ⛔ 还没跑 / ⚠️ 助手称已自检（面板没读到记录）」。
  **判定口径（2026-11-21 用户确认）**：能证明就硬拦、证明不了只警告。读得到两条通过记录 → 放行；
  读不到但助手在问题里明确写了「自检已过 / errors 0 / OPC exit 0」→ 放行并标 ⚠️，不把用户锁在存/不存外面；
  两者都没有 → 显示红块、禁用「可存」，只留「再补一次」。
  （v3 起不再把「预览图」算作存盘前置；保存弹窗本身不给预览图。）
  解析口径：`errors` 里 `"code"` 计数为 0 且文本含 `OK (exit 0)` 才算通过，避免工具本身失败被误判成通过。
- **槽位计数**：搭建页把 `slotPlan` 的角色计数写进提示词（如「文框×4 / 图形框×5」），并明确「图形框有几个填几个，
  禁止合并成大框」。`flex_slots` 已去掉“多余图片槽并成并集矩形”的老逻辑（p18 曾因此把 5 格并成 2 格，
  产出 1198×552 的巨框），~~`slot_plan.py` 额外返回 `nativeFrames` 供核对~~（该脚本 2026-11-26 已删）。
- **预览渲染**：只走 `tools/render_preview.py <pptx> <outDir> <页>`（内联 PowerShell `-Command`，不碰执行策略）
  或 `free_kit.py render`；禁止自写 `render.ps1` / `-ExecutionPolicy Bypass`（安全软件告警 + 实测 230s vs 4.4s）。
  一轮最多渲染 2 次，默认 1280×720 单页，渲染前先用形状表自检。
  脚本按 `(pptx 的 mtime+size, 页号, 分辨率)` 做缓存，命中时**不启动 PowerPoint**（实测 3.3s → 0.0s）；
  重渲染前把旧图留成 `pNN.prev.png` 并生成 `compare.png`（BEFORE/AFTER 并排），`--force` 强制重渲、
  `--no-compare` 关闭对比。
- **当前成品共享**：生成/解析出的 `latestFile` 自动带入自动排版、接缝检查；模板、free_kit 的
  render/text 也提供「用当前成品」按钮，顶部可复制路径或打开。
- **槽位叠加图**：`/ppt-workbench/slot-image?page=p07` 返回 `layout-tools/preview/slots/p07.png`
  （带用户修正形状的版式预览）；版式素材选择、已选版式缩略图都用这个版本。
- **槽位指示框**：`slots-22.json` 的 `points`/`curves` 用于预览精确轮廓（虚线 + 低透明度填充）；
  预览和素材选择按修正后的形状显示，不退回矩形。实际生成时指示框只表示大致位置范围，不限制素材最终形状与大小。
- **槽位与版式同步**：换版式时先清空旧槽位并显示「槽位计算中」；只有 `slotPlan.page` 与当前版式一致时
  才画幕布框/显示叠加图和槽位表，避免旧页槽位套到新页上。
- **整份文本拆分**：`/ppt-workbench/split-text?file=…&pages=N` 调 `tools/split_text.py`，
  支持 `docx/txt/md`，按页数在段落边界拆分并尽量把标题和正文留在一起；拆完先预览，确认后填入每页
  `text`（正文）。`.doc` 需先转 `.docx`。提示词按页写「正文：…」，不跨页合并。
  搭建页支持「新增页数 / 删除当前页」；「清空所有页正文」只清 `text`，保留页面设置、素材和要求。
- **自建版式（2026-11-26 整块删除）**：原「新建版式」打开 `/ppt-workbench/layout-editor`；可「添加版式」复制
  `p01–p22` 之一作底稿，或「添加空白画布」。保存只写 `~/.dsh/ppt-effects-workbench/layouts/layouts.json`，
  不改效果库。`save-draft` 进「我的草稿」，`export` 出现在版式素材；素材卡右上「×」把该版式退回草稿。
  编辑页复用标注器的顶点/曲边/快捷键/缩放。
- **命令历史**：free_kit 面板保留最近 6 次操作的时间、命令、成功/失败，失败可重试。
- **命令队列**：可把当前参数加入队列，按顺序串行执行；中途失败即暂停，保留失败项可重试。
  free_kit 不再维护独立队列，统一走同一个任务队列。
- **模板统一入口**：主入口「模板：占位符与填充」完成读取/改名/填内容/生成 JSON/填充；
  free_kit 的 `fill` 保留为高级兜底，并可直接跳到统一入口。旧的会话预览提示已删除，只保留直接导出。
- **统一任务记录**：自动排版、接缝、模板改名/填充、free_kit 的最近结果都写入同一张「任务记录」；
  各卡片保留自己的重试入口。
- **统一任务队列**：自动排版、接缝、free_kit 可加入同一队列串行执行；失败暂停并保留失败项，
  可清空、逐项移除。
- **队列预设**：「排版 + 预览」一次加入自动排版和 render；「接缝 + 预览」加入接缝检查和 render。
  当前队列可命名保存到 localStorage（最多 10 个），下次一键「加入」。
- **生成后推荐队列**：结果卡「加入推荐队列」根据上下文自动选择「接缝 + 预览」或「排版 + 预览」，
  并展开任务队列。
- **接缝自动扫描**：`/ppt-workbench/seam-scan?file=…` 扫描全篇 morph 和同名对象风险；
  发现风险页时结果卡显示「检查接缝（检测到风险）」，并自动填入接缝页。
- **排版自动扫描**：`/ppt-workbench/typeset-scan?file=…` 统计文本溢出和字号变化；
  结果卡显示「自动排版（N 处溢出/字号）」；无问题时推荐队列只导出预览。
- **队列标签诊断**：自动排版标签带「N 溢 / M 字号」，接缝标签带「N 页风险」，
  队列里能直接看出为什么排这步。
- **队列写文件确认**：队列包含 `text`、`merge`、`place` 或 `fix-seams` 时，执行前弹确认；
  确认后按顺序执行，取消则队列保留。
- **队列暂停/继续**：运行中点「暂停」会在当前任务结束后暂停，保留剩余队列；点「继续」从下一项开始。
- **队列排序**：运行前可拖拽 `⋮⋮` 手柄调整任务顺序；运行中禁用拖拽。
- **队列预检**：`/ppt-workbench/preflight` 在运行前检查文件存在、pptx、路径、接缝页格式；
  有问题列出，不开始执行；也可单独点「预检」。
- **预检自动修复**：可自动补当前成品到缺失文件、用接缝扫描结果补接缝页、清空非法输出目录，
  修完自动重新预检；修不了的项目保留提示。
- **预检定位**：点预检问题会跳到对应卡片（自动排版/接缝/free_kit），并聚焦文件或接缝页输入。
- **失败项重试**：队列失败后保留失败项，按钮变为「重试失败项（N）」，直接重新预检并执行。
- **失败原因分类**：区分文件占用、超时、文件不存在、路径不允许、接缝页格式、参数缺失，
  显示对应处理建议和原始错误。
- **失败建议动作**：失败卡片提供「重试失败项」「预检并定位」「自动修复」快捷按钮。
- **执行报告**：队列结束/失败/暂停后显示成功数、失败数、耗时、产物路径，可复制报告。
- **报告存档**：`/ppt-workbench/report` 把报告写入 `workspace/reports/queue-<时间>.md` + `.json`，
  面板显示存档路径。
- **环境兼容性**：`/ppt-workbench/portability` 检查 Windows、工作区、效果库、Python、
  PowerPoint、微软雅黑和插件文件；换电脑时先点「检查环境」。
- **可选能力（2026-11-26）**：`layout-tools/slots-22.json` 标记为 `optional`——2026-11-25 把版式库
  清成空库并归档了 slots-22 与旧参考件（`docs/RESET-2026-11-25.md`；归档 2026-11-26 移到 `D:\DSH效果库\_archive-2026-11-25/`，302.6MB），
  缺它只影响「逐页搭建 → 版式槽位面板 / 算整册槽位」，不再让整页显示「环境未就绪」；
  环境检查列表里显示成 `△ 名称（可选）`（次要色），提示里写明归档原因。
- **可配置路径**：`workspaceRoot / desktopDir / libraryRoot / pythonPath / powerPointExe`
  从插件 config 或 `DSH_WORKSPACE / DSH_DESKTOP / PPT_EFFECTS_LIB / DSH_PYTHON / POWERPNT_EXE`
  读取；Python 工具也读 `PPT_EFFECTS_LIB`。`package.json` 已包含 `tools/`、`preview/`、`data/`。
- **首次使用**：第一次打开弹首次检查，调 `/portability` 检查环境；完成后记 localStorage。
  缺项时顶部显示「环境未就绪」横幅，可直接重新检查。
- **首次配置**：向导里可填工作区 / 效果库 / 桌面目录 / Python / PowerPoint，
  保存到 `~/.dsh/ppt-effects-workbench.json`，并立即重载 Host 路径；`/ppt-workbench/config` GET/POST。
- **能力门禁**：缺效果库/Python 时禁用 free_kit、模板填充、自动排版、接缝和队列运行；
  缺 PowerPoint 时额外禁用 render/merge/place 和预览。
- **生成后建议**：结果卡根据当前成品给出「自动排版 / 检查接缝（拼接时）/ 加入推荐队列」快捷入口。
- **结果卡分层**：主操作只保留「查看 PPT / 直接导出预览 / 更多」；复制路径、文件夹显示、查看预览图收进「更多」。
- **Host 问题桥**：Host 在 agent 作用域监听 `user-questions/request`，只接管已 claim 的工作台会话；
  问题先存入 Host，页面刷新后可通过 `/question` 重新领取，再经 `/answer` 回答，不依赖刷新前的 live 监听。
- **完全权限门禁**：所有新会话（含草稿编辑）都先弹「新会话需要完全权限」，用户同意后才创建会话并通过 `/permission` 切到
  `danger-full-access` 再发提示词；拒绝则停止，不先建会话再补权限。未经完全权限时 PowerPoint COM 可能无法打开/导出，
  会拖慢甚至反复重试。
- **审批桥**：Host 监听 `approval/request`，工作台弹「允许一次 / 拒绝」，通过 `/approval-answer`
  把 `allowed-once` / `rejected` 送回；审批不再要求进入会话。
- **成品路径解析**：从日志里提取到多个 `.pptx` 后，客户端调用 `/resolve` 按实际
  `mtime` 选最新且存在的文件；查看、保存、草稿、删除都以这个文件为准，避免
  同名旧工程目录（例如 `效果1-…` 与 `效果1_…`）混入导致“查看”和“保存”打开不同版本。
  「查看 PPT」还会在失败时按候选依次回退，缺失文件不会再卡住。
- **乱码路径修复**：PowerShell 输出编码把中文文件名变成 `Ч��2` 这类替换字符时，
  `/resolve` 与 `/open` 会在目标目录只有一个非临时 `.pptx` 的情况下回退到该文件，
  避免实际存在却被 `file missing` 拒绝。
- 「运行（实验）」卡片：只调用 Host `session` remote 做**只读检测**（列出可用方法、模型数），
  不创建会话、不发送提示词、不写文件；后续运行面板在此基础上接入 create/prompt/events。
- 内置「工作台设置」卡片：默认模式 / 配色 / 版式、默认输出目录、页面最大宽度、预览每页数量、正文字号；
  用 `localStorage` 保存，可一键恢复默认；设置立即作用于当前界面和后续提示词。
- 纯展示与本地交互，不执行生成类操作；打开文档优先走 Host `/ppt-workbench/open`，
  预览图走 `/ppt-workbench/preview`，失败再回退 `remote.session.openWorkspacePath`。
- 改 `client.js` 或 `package.json` 的 `dsh.client` 后，需要刷新页面（或完全退出重开）才会加载。




## 动效预览（2026-11-27）

- 效果选择弹窗一页 **9 个**（原 15）；右键放大、‹ › 切换、底部显示「当前 / 总数」。
- 效果21「词云开场」已加入动效预览（单页 12 文本框，缩略图由参考件渲染）。

## 动效预览逐页（2026-11-27）

- 每个效果参考件已逐页渲染到工作区 ree/previews/effects/<效果目录>/pNN.jpg（21 个效果 / 220 页 / 17.6MB，不进仓库），索引 ree/previews/effects/index.json。
- EFFECT_PREVIEWS 每条带 shotDir + rames；放大弹窗 ‹ › 按页翻，底部显示「第 x / y 页」；只有 1 页的效果退回按效果切换。
- 效果预览一页 9 个（旧本地设置存 15 的自动迁移为 9，新增迁移逻辑）。
- 效果19「情景演绎（双版本）」生成前必须用 ask_user_question 确认抠图版/免抠图版与素材清单。

## 2026-11-27 晚调整

- 动效预览与素材列表都改为**一页 12 个**（旧设置 15/9 自动迁移为 12）；冒烟用例同步为 12/页。
- 效果19 双版本：放大弹窗底部 bar 内有「免抠图版 / 抠图版」切换（避免被黑幕/图片盖住），各自 13 页可逐页翻；卡片缩略图仍是免抠图版。

## 效果22 与「开场-相机取景」（2026-11-27）

- 动效预览加入效果22 园林摄影集（33 页，逐页预览 + 卡片缩略图走预览图）。
- 新素材「开场-相机取景」：效果22 的 p1–19（19 页整段开场），固定页，不做页数公式。
- 生成规则：整段插入、禁止拆页/复制/重排；换图用 
efill_images.py（已支持**组合内的 p:pic / blipFill**，可用 --page N）。
- 门禁：固定页素材的期望页数按素材页数算（19），不再按 1 页算。
- preview：效果 33 张 + 素材 19 张都在 ree/previews，相对路径 + ree-shot。

## 内容稿台账（Page Spec，2026-11-28）

- 页序面板新增「内容稿」：逐页标题/要点/数字/来源；保存到 `free/spec/<名>.json`（可确认锁定、导出 Markdown 讲稿）。
- 锁定后改动会列出受影响页；「只复查受影响页」调用 `check_against_plan.py --pages`，不整册重跑。
- 路由：`/ppt-workbench/page-spec`（GET/POST）、`/ppt-workbench/page-spec/export`、`/ppt-workbench/recheck-pages`。

## 交付检查卡 + 断点恢复（2026-11-28）

- 保存弹窗自动调 `/ppt-workbench/delivery-report`：把「平滑/占位/字母数」「图文重叠」「清单核对（传 manifest 时）」合成一张检查卡，带规则版本（2026-11-28），FAIL 项直接进 blockers。
- 发起卡片新增「继续上次」：最近一次真正发送的提示词存 `localStorage`（`ppt-workbench-last-run`），重开会话可一键载回再确认，不用重新拼页序。

## 动效视频预览（人工导出，2026-11-28）

- 视频由用户在 PowerPoint「导出→创建视频」人工导出，放 `free/previews/effect-videos/<效果目录>.mp4`；
- `tools/register_effect_videos.py` 只做文件校验与 `index.json`（不碰 PowerPoint，避免安全软件告警）；
- 客户端放大弹窗底部出现「播放动效」，用 `<video>` 播放，可切回「看静态图」；路由 `/ppt-workbench/free-media`；
- 流程见 `docs/动效视频导出.md`。

## 单页效果静态预览用视频中段帧（2026-11-28）

- 静态渲染常停在动画初始态（发暗/错位），单页效果（006/015/016/021）改用 	ools/render_video_frames.py 从动效视频取 55% 处帧作为 p01.jpg；
- 006 另用了库内 preview/第1页.png（更亮）；原始静态图备份在 effect-videos/_old-p01/。

## 2026-11-28 更新汇总

- **内容稿台账（Page Spec）**：页序面板「内容稿」逐页标题/要点/数字/来源，保存/锁定/导出 Markdown；锁定后改动列出受影响页，可只复查（`check_against_plan --pages`）。路由 `/page-spec`、`/page-spec/export`、`/recheck-pages`。
- **交付检查卡**：保存弹窗调 `/delivery-report`，合并「平滑/占位/字母数」「图文重叠」「清单核对（可选）」，带规则版本 2026-11-28。
- **断点恢复「继续上次」**：最近一次发送的提示词存 localStorage（`ppt-workbench-last-run`），重开会话可载回再确认。
- **动效视频预览**：`free/previews/effect-videos/*.mp4`（人工/工具导出），`free-media` 路由 + 放大弹窗「播放动效」；单页效果静态图取视频中段帧（`render_video_frames.py`）。
- **多段动效安全拼接**：`splice_anim.py` = COM 搬页 → `normalize_carrier.py`（**只处理接缝相邻页**，背景图转图片对象，保留 srcRect/透明度）→ `seam_stitch.py`（接缝补同名对象，不可补则降级淡入）→ 接缝自检。仅自由创作模式提示；动效/学术模式不启用。
- **规则作用域**：Page Spec 与多段拼接提示词仅在 `mode === 'free'` 注入。

- 归一化补充：顶层「图片填充形状」也会转成图片对象；组合（p:grpSp）内部的填充形状暂不转换（022 这类接缝仍走 fade 兜底）。

## 修改模式的结构前置（2026-11-29）

- 改稿前先跑 	ools/analyze_text_structure.py --brief（页级标题/正文块/阅读顺序）和 	ools/deck_ir.py，确认后再动稿。
- 交付检查卡新增「结构报告」：页数 / 有标题页数（来自 analyze_text_structure）。

## 视觉矩阵与拼接 IR（2026-11-29）

- isual_matrix.py --pages auto：每效果取首/中/尾页建基线（共 84 张，3.5MB），复跑 0 FAIL；
- healthcheck 要求多页效果必须有尾页基线；
- splice_anim.py 新增 irCheck：拼接产物按 deck IR 比对页数与图片槽总数（两段相机取景：ok=true）。
