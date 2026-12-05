# 工作台交接说明（2026-11-22 收尾）

> 工作台暂时搁置，此处记录当前状态、已知问题、恢复方式与下一步建议。

## 一、可用状态（已验证）

| 模块 | 状态 | 验证方式 |
|---|---|---|
| 版式库 103 页（学术蓝、无占位词、无 logo） | ✅ | `slots-22.json` + `preview/p001-p103.png` |
| 版式选择弹窗（家族标签 / 每页 15 个） | ✅ | 面板手点 |
| 版式编辑器（底版与页选择器动态 103） | ✅ | 手点 |
| 自动搭建（文档→拆页→选版式→生成→逐页预览） | ✅ 可用 | 表单 demo 4 页正常 |
| 结果弹窗（可存 / 立即修改→手动区 / 保存草稿 / 打开 PPT） | ✅ | `/save-deck`、`/save-draft-deck`、`/open-file` 实测 200 |
| 手动搭建区（导入待修改 PPT / 草稿继续修改 / 逐页搭建） | ✅ | `/import-deck` 实测 |
| 文字落位 | ✅ 14pt（按槽位新建文本框） | 表单 demo 诊断 |
| e2e 冒烟 | ✅ failed: 0 | `tools/e2e_smoke.py` |
| 视觉矩阵 103 例 | ✅ 0 失败 | `tools/build_visual_matrix.py --kinds layout` |

## 二、关键设计决定（勿回退）

1. **槽位仍决定“几段文字、能占多大地方”**，但文字写进**按槽位尺寸新建的文本框**；
2. **文框样式只作装饰底板**，其自带文字形状在复制时被删除（一行高 509×11 的框会把字压到 9pt）；
3. **导航仅用于结构，不显示重复总标题**（表单页底部标题已清）；
4. **表单型文档**（≥40% 行是「字段：值」）→ 每页 6 字段、不配图、白底版式、不放章节页。

## 三、已知问题（下次接手先看这里）

| 问题 | 现象 | 定位线索 |
|---|---|---|
| 旧成品文本很少 | 用户桌面 `Deepseek的ppt\Deepseek的ppt\deck.pptx` 是修复前产物：封面无标题、标题位写“正文”、8pt | 用 `tools/diagnose_deck.py <pptx>` 复核；重新生成即改善 |
| 文框样式装饰过重 | 某些样式（如 文框013 红飘带）会压住文字 | 表单页已跳过底板；一般页仍需按“样式朴素度”挑选 |
| 版式选择打分简单 | 仅按槽位面积 + 亮度排序 | `build_deck.choose_layout()` |
| 灰块选择模式残留 | 入口隐藏、G 键禁用，代码仍在（约 200 行，跨 6 个交互处理器） | 彻底删除需浏览器实测配合 |
| 渲染缓存曾导致误判 | 已改为内容哈希并输出 `OPENED=...` 诊断 | `tools/render_preview.py` |

## 四、恢复与回滚

```powershell
# 回到本次收尾点
git -C ppt-effects-workbench log --oneline -1     # d486c48

# 版式库回滚（原 22 页）
Copy-Item "D:\DSH效果库\ppt-effects\layout-tools\slots-22.old22.bak" `
          "D:\DSH效果库\ppt-effects\layout-tools\slots-22.json" -Force

# 参考件回滚
# layout-tools\reference\版式库-参考件-103页.pptx.before-clean / .before-logo3
```

## 五、建议的下一步（按价值排序）

1. **文框样式“朴素度”筛选**：按样式预览图的色块占比排序，表单/长文页只选素净样式；
2. **灰块模式彻底删除**：需配合浏览器实测；
3. **手工画布**（面板内拖拽）——目前用手调走 PowerPoint + 重新导入；
4. 样式库 `text-tools/*/reference` 里残留的「正文/标题」文字清理（与参考件清理同法）。

## 六、常用命令

```powershell
python tools/diagnose_deck.py <成品.pptx>            # 逐页文本/字号/溢出/重叠
python tools/e2e_smoke.py                            # 端到端冒烟
python tools/build_visual_matrix.py --kinds layout   # 版式视觉回归（103 例）
python tools/diagnose_deck.py --help
```


> ⚠️ **历史文档（2026-11-26 标注）**：以下内容描述 2026-11-25 清空前的 103 页版式库与 v2「自动搭建」。
> 当前状态：版式库是空库（`docs/usable-layouts.json`，pages: {}），`slots-22.json` 与旧参考件已归档到
> `layout-tools/_archive-2026-11-25/`；工作台已删除 `/build-deck`、`/save-deck`、`/save-draft-deck` 三个接口，
> 自由创作走 v3（见 `FREE-CREATE-V3-SPEC.md`）。
