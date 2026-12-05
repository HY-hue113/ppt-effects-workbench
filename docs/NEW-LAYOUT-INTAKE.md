# 新版式入库流程（2026-11-25 起）

> 自动搭建区已停用，等新版式逐页入库。本文件是**每加一页版式**的操作清单。

## 一、一页版式要准备什么

| 项 | 说明 |
|---|---|
| pptx 文件 | 一页一个文件，或一本多页（每页算一个版式） |
| 标签 | 至少一个一级：`cover` / `toc` / `section` / `content` / `end`；可多挂 |
| 二级标签 | `content` 页建议给：`content.cards` / `content.twocol` / `content.quad` / `content.steps` / … |
| 图片约束 | `none` / `optional` / `required` |
| 要点区间 | `bullets: [最少, 最多]` |
| 文字位 | 由脚本从 pptx 计算，不手填 |

## 二、操作步骤

```powershell
cd ppt-effects-workbench

# 1) 放文件到工作区（示例）
mkdir free\layouts
copy <你的版式.pptx> free\layouts\p-new-01.pptx

# 2) 生成文字位图（会打印每页文本框数量与容量）
python tools\build_text_map.py --deck free\layouts\p-new-01.pptx --out docs\text-map-new.json

# 3) 渲染确认（人眼看一遍）
python tools\render_preview.py free\layouts\p-new-01.pptx free\layouts\prev 1

# 4) 填到 usable-layouts.json（示例条目）
```

```json
"new-01": {
  "file": "free/layouts/p-new-01.pptx",
  "tags": ["content", "content.cards"],
  "images": "none",
  "bullets": [3, 4],
  "verified": true,
  "note": "四列卡，文字位 10 个"
}
```

## 三、判定标准（verified 只能给一次机会）

| 检查 | 通过条件 |
|---|---|
| 文字是否落在内容区 | 不压图片、不进深色块、不飞出卡片 |
| 字号 | 自动缩后 ≥11pt，仍可读 |
| 图片约束 | 需要图的页真能放图且不挡字 |
| 图层 | 文字在卡片之上、在装饰之下（不遮关键图形） |
| 渲染 | 与设计预览一致，无错位/缺角 |

任一条不过 → 先修版式（改 pptx），不要标 verified。

## 四、常见问题（来自 LESSONS.md）

| 现象 | 先查什么 |
|---|---|
| 文字全挤到一处 | 嵌套组合坐标（`layout_geometry.abs_box` 是否逐层换算） |
| 某个“矩形”没被当文字位 | `build_text_map` 的 hadText（原始 deck 该位置是否有字） |
| 文字被图形压住 | z 序（`restore_zorder.py`）；组内也要递归 |
| 选不到这页 | `tags` 缺 `content` 或 `verified` 未置 true |

## 五、入库后

```powershell
python tools\free_pipeline.py --content docs\内容.md --dry-run   # 看页序与选页
python tools\free_pipeline.py --content docs\内容.md            # 出初稿
```

- 缺哪类版式，流水线会明确报「缺 X 个 Y 版式」；
- 按报缺清单补，不要一次性铺满。

## 六、当前库状态

```json
{ "version": 3, "taxonomy": {...}, "pages": {} }
```

`pages` 为空 → 自动搭建不可用，属预期状态（选择 A：等新版式）。
