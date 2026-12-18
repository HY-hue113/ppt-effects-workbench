# 质量门与集成验收（2026-12-18）

> 用户要求：**先保证质量，再整合工作台 / ppte effects（skill + 效果库）**。  
> 质量门没有通过之前：不合 main、不发 Release、不替换现有可用路径。

## 基线与回滚点

- 冻结基线（2026-12-18）：工作台 `81635fd`（tag `quality-baseline-20261218`）、效果库/skill `7e8dc2d`。
- 集成改动走分支 `quality/integration-gate`；验收通过才合 main。
- 回滚：回到上述 commit/tag；不要用 force push。效果库自己的基线由效果库会话记录。
- 改效果库前先打新的 full backup（需用户另外同意写 `D:\` 根）。
- 当前 Release `1.0.0` 不随本轮改动更新。

## 一、不可突破的边界

1. 生成核心是 **模型 + ppte effects skill + 效果库 recipe/spec/素材 + ppt-master 工具 + 检查**；工作台和独立 skill 只能调用，不另写效果逻辑。
2. 工作台只读效果库；不写库、不覆盖库修复。
3. 效果库/skill 会话负责自己的目录；跨目录改动先写 `default-workspace\协同\状态.md`，等对方回复。
4. 不覆盖现场 `.dsh/skills/ppt-effects`（它是指向效果库的 Junction）；独立 skill 包在临时目录验证。
5. 旧路径不先删：新目录能力必须带开关和 fallback，验证通过后才切。
6. 质量优先时，「开工前一次问完（自动模式）」保持关闭；旧配置里的 `preflightAsk: true` 做一次性迁移关闭。

## 二、自动门禁

工作台侧一键执行（约 1–2 分钟，依赖本机 Node / Python / DSH 环境）：

```powershell
node tools\quality_gate.mjs
```

它依次跑：

1. 语法检查：`client.js`、`lib/index.js`、`lib/effect-catalog.js`
2. `tools\test_view_model.mjs`
3. `tools\test_pages.mjs`
4. `tools\test_ui_smoke.mjs`
5. `tools\test_routes.mjs`
6. `tools\test_image_need.mjs`
7. `tools\test_free_state.mjs`
8. `tools\test_effect_catalog.mjs`
9. `tools\test_release.mjs`
10. `tools\healthcheck.mjs`（含 profile 登记 / 工具注册 / 页面自检）

任何一项失败即停止合并/发布。**自动门禁通过 ≠ 出稿质量通过**，还要跑下面人工验收和对比。

效果库侧（由效果库会话执行）：文档健康、库结构审计、参考件回归、图片分组检查、视觉基线和必要时的 e2e。结果写回 `状态.md`。

## 三、人工验收（每次影响 UI / 生成流程的改动都要做）

- [ ] 工作台能打开，效果列表和预览正常（动效 / 学术）。
- [ ] 选效果 → 填素材 → 确认发起 → 会话启动正常。
- [ ] 提问卡：工作台内可见、切到对话再切回仍在、能在对话页回答。
- [ ] 保存弹窗：预览 / 可存 / 存草稿 / 删除并返回正常。
- [ ] 我的草稿、最近成品、页级编辑器等既有入口正常。
- [ ] 换图面板：默认只显示本页；源图可逐张移除/清空；替换前写明影响范围；全册/按页分配在高级区并带确认。
- [ ] 填文本：整份文档可用「插入文档」选择 docx / txt / md；预览、写入正常，原文件不被改动。
- [ ] 页级编辑器只改内容：文字/图片可点选改内容，但画布上没有拖动和缩放控制点；位置/大小保持不变。
- [ ] 之前修过的点逐条核对（不只看新功能）：库工具修复、提示词门禁、配图/分组/保存检查。
- [ ] 独立 skill（若本轮涉及）：在隔离环境安装后，旧效果仍可用；不覆盖现场 skill。
- [ ] 生成文件可用 PowerPoint 打开，实际跑交付检查 / OPC 校验。

## 四、新效果的质量门

新效果进入目录前，至少要有：

1. recipe / spec / 素材 / 预览完整，库侧审计和参考件回归通过；
2. 新效果至少生成一次代表性成品，跑 check_against_plan / check_slots / 视觉基线（适用项）和交付检查；
3. 人工确认文字、版式、动画/morph 无阻断问题；
4. 目录里的 `status.library` / `status.skill` 按验证结果填写；工作台 UI 字段未齐前 `status.workbench` 只能是 `pending`；
5. 质量证据（测试名/日期/结果）写入库侧记录，并在目录/交接文档中可追溯。

目录字段见 [EFFECT-CATALOG.md](EFFECT-CATALOG.md)。当前只定义就绪状态，质量证据字段待库侧确认后补入。

## 五、出稿质量对比（回答“哪个入口更好”）

在发布或切换默认入口前，做一次固定题目的对比：

- 同模型、同素材、同内容，选 3 个代表性效果（如：文字型 016、图片型 014、学术模板）。
- 两条路径：工作台发起的会话 vs 独立 ppte effects skill 会话。
- 盲评维度：参考件还原、内容准确、文字溢出/重叠、动画/切换、文件可打开、返工次数、完成时间。
- 任一路径出现质量阻断，则该路径暂不作为默认入口。

没有这组数据前，不宣称工作台或 skill “质量更好”；只把已验证的生成核心作为质量基线。

## 六、收尾记录

每次通过质量门后，在 `default-workspace\协同\状态.md` 追加：

```
时间 | 会话 | HEAD | 改了什么 | 影响了什么 | 质量门结果 | 回滚点
```

并在 `D:\PPT\p0\ops-log.txt` 记一行。未通过的项目按实测结果写，不用“应该没问题”代替。
