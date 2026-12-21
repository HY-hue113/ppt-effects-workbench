# 发布就绪评估（2026-12-21）

> 后续：1.1.0 pre-release 隔离验收发现安装器依赖名错误（`pathops` → `skia-pathops`），已由 1.1.1 修复版取代；本文件保留 1.1.0 当时的评估记录。

## 结论

- **内部测试 / 受控试用：可以。**
- **面向普通用户的正式公开版本：暂不建议直接发布。**
- 它是一个需要 Windows + PowerPoint + DSH 桌面版 + `ppt-master` 技能的 **DSH 插件**，不是装上就能独立运行的单文件应用；有 suite 安装器和双击安装/验收入口，但仍不会自动安装 DSH/PowerPoint/Python，也不会自动注册插件。

## 已通过

- 质量门 `tools/quality_gate.mjs`：23 项全过（语法、视图、路由、目录、叠加库、用户发布、基础库更新、Release 检查、预览转换、作者草稿、MCP、引导、原库同步、发布包一致性、offline healthcheck）。
- 本轮新增作者草稿删除：
  - 详情里可删除；二次确认后整目录移动到 `free/authoring/.trash`；
  - 不删除已入库的用户效果，不改基础库；
  - 禁止删除作者根目录和越界路径；
  - 单元测试与 Host 路由注册断言通过。
- 学习模板：
  - 弹窗有输入清单、可复制的模板参数复刻示例提示词；
  - 明确复杂形状、创赛风格图片修饰等复刻边界；
  - 发布前必须用实际 PPT 渲染预览帧并确认。
- 真实用户库已清理：
  - 验收测试效果已删除；用户库 0 个、有效库 31 个；
  - 基础效果19回到「情景演绎（双版本）」；基础库未改。
- 需求文档：
  - 工作台总览、发布打包、按钮用途文案、验收方案和手工步骤均已有文件。
- 1.1.0 试验候选构建（2026-12-21）：当前源码成功生成 plugin / library core / library full / previews / ppt-master skill / suite；6 个资产 SHA-256 与 `release.json` 一致；plugin/suite 内的 `install.ps1`、`verify.ps1` 保留 UTF-8 BOM。候选在 `D:\PPT\p0\release-candidate-1.1.0\`，未上传、未发 Release、未 push。
- 首次安装入口：新增 `安装工作台.cmd`（调用 `install.ps1 -UseLayers`）和 `验收工作台.cmd`（调用 `verify.ps1`），已进入 plugin zip 和 suite 总包；用桩脚本验证了调用参数与 `-UseLayers`。
- 临时 DSH home 安装测试：使用独立临时 DSH home、临时 workspace、临时基础/用户/有效库运行 suite 安装，插件、ppt-master 技能、预览、基础库、用户库、有效库和配置均生成；有效库 31 个效果。未触碰当前 DSH profile。
- 模拟 clean DSH profile 验证（2026-12-21）：在临时 home 中写入注册了 `dsh-ppt-workbench` 的 profile，运行 `verify.ps1` 通过（17 PASS / 3 WARN / 0 FAIL）。验证覆盖文件、profile 登记/链接、健康检查；没有启动真实 DSH 加载插件。
- 真实 DSH 试加载（2026-12-21）：用隔离的 DSH CLI web profile + 临时 `DSH_HOME`/`USERPROFILE` 启动 DSH web，发布包 `dsh-ppt-workbench` 成功加载；`/ppt-workbench/library/status` 返回 200，基础/有效库 31 个效果、用户库 0 个；HTML 中出现插件 id。当前 DSH 未被改动，测试服务已停止。详见 `docs/DSH-LOAD-VERIFICATION-2026-12-21.md`。
- 修复 Windows PowerShell 5.1 配置 BOM 问题：`install.ps1` 写配置改为无 BOM，Host 与 healthcheck 同时兼容旧 BOM。修复前新装配置在 PowerShell 5.1 下会带 BOM，导致路径/Python 配置读不到；已由真实 5.1 安装 + `verify.ps1` 回归验证。
- 修复新装用户库为空目录的问题：真实 DSH 访问状态路由时发现缺少 `user\effect-catalog.json`，导致 HTTP 400。现安装器初始化空用户目录后再构建有效库；重跑安装后路由恢复 200。
- DSH Desktop UI 目标流程验收（2026-12-21）：当前窗口打开工作台，作者草稿列表/详情/删除确认、学习模板提示词与边界、更新弹窗均正常；未执行删除/入库/学习/下载等写操作。截图与结果见 `docs/DESKTOP-UI-VERIFICATION-2026-12-21.md`。
- 本地独立 MCP 客户端（2026-12-21）：独立 Node 客户端通过 stdio 连接服务，`initialize` 成功，三个只读工具均可用，`get_effect` 返回 recipe/spec；见 `docs/MCP-EXTERNAL-VERIFICATION-2026-12-21.md`。
- GitHub 联网检查（2026-12-21）：公开仓库默认 `HY-hue113/ppt-effects-workbench` 的 Releases API 可访问；UI 点击「联网检查最新版」后实际报错——当前 v1.0.0 Release 缺少 `dsh-ppt-suite-<版本>.zip` 资产。仓库保持公开，不需要 token；更新弹窗的 token 设置入口已移除。
- 版本策略（2026-12-21）：插件/套件升到 `1.1.0`；基础库快照的 `library.version` 已同步升到 `1.1.0`（内容未变），有效库已重建，基础/有效库 31 个效果。公开仓库不显示 token 设置入口；底层 token 支持保留但不走普通用户流程。
- 本地 suite 更新测试（2026-12-21）：用隔离的 `1.0.0` 基础库 + `1.1.0` 候选 suite 执行先计划后应用，base 1.0.0 → 1.1.0 成功，有效库 31 个效果，用户库 0 个效果。
- 1.1.0 候选隔离 DSH web profile 复跑：插件 Host 路由 200，基础/有效库版本 1.1.0、31 个效果；当前 GUI 未受影响，测试服务已停止。
- 原效果库版本对齐（2026-12-21）：`D:\DSH效果库\ppt-effects` 已升到 1.1.0（库提交 `c826ed3`），生成器加 `LIBRARY_VERSION` 常量；与基础库快照版本一致，后续 `source-sync` 不会触发降级拒绝。
- GitHub 发布（2026-12-21）：`main` 已推到 `a02c27e`，tag `v1.1.0` 已推送；GitHub Release「v1.1.0 试验候选版」已作为 **pre-release** 上传，8 个资产全部上传，`release.json` 中 6 个资产 SHA-256 与 GitHub digest 一致。`/releases/latest` 仍是 v1.0.0（稳定版），在线检查仍会因旧 release 缺 suite 报错，直到 v1.1.0 转正。

## 仍未完成（正式发布前的门槛）

| 项 | 状态 | 影响 |
|---|---|---|
| 干净环境安装验证（全新 Windows / 全新 DSH profile → `install.ps1` → 注册插件 → `verify.ps1`） | **大部分完成**：临时安装、模拟 clean profile `verify.ps1`、真实 DSH web Host 加载发布包均通过；DSH Desktop 目标 UI 流程也已验收；全新 Windows 和写操作未验证 | 正式发布前必须做 |
| 实际构建 Release 包（`prepare_release.mjs` + `make_release.py --suite`）并检查哈希 | **1.1.0 试验候选已构建并上传为 pre-release**；6 个 manifest 哈希与 GitHub digest 一致 | 需验收后转正 |
| 最新改动后的真实界面目视/点击验收（删除作者草稿、按钮文案、提示词弹层） | **目标流程通过**（未删除、未入库、未创建学习会话） | 保留写操作验收 |
| 真实 GitHub Release 检查/下载 | **部分完成**：v1.1.0 pre-release 已上传；`latest` 仍是缺 suite 的 v1.0.0，在线检查仍报错 | 验收后把 v1.1.0 转为 latest 再测 |
| 真实正式 suite 更新、真实作者会话入库 | **本地 suite 1.0.0 → 1.1.0 更新通过**；GitHub 官方更新、作者会话入库未验证 | 正式发布前仍需公开 Release 更新与作者写入验收 |
| 外部 MCP 客户端接入 | **本地独立客户端通过**；第三方客户端未测 | Claude Desktop/Cursor 等需安装配置 |
| 授权/素材审计（插件、ppt-master、效果库、参考 PPT、字体） | **初查完成；用户 2026-12-21 确认素材可用**；见 `docs/LICENSE-AUDIT-2026-12-21.md` | 建议公开分发前补书面授权/来源留档 |
| 迁移执行/界面（无 catalogVersion/previewRoot v2 目标） | 未实现 | 不影响首版本地使用，但要写入限制说明 |

## 用户拿到后的可理解性

### 应当能看懂的

- 新建 → 效果库 → 模板学习与更新 → 我的草稿 → 最近成品 的主路径；
- 「学习模板」需要给什么、可以复制什么示例提示词；
- 发布前会看到实际 PPT 渲染预览帧；
- 作者草稿可以入库、覆盖、更新或删除；删除作者草稿不删用户效果；
- 更新弹窗的首屏只强调库状态和 GitHub Releases；其余默认折叠；
- 大多数按钮已经改成动作 + 对象。

### 仍需要教程/技术背景的

- 首次准备 DSH、PowerPoint、Python、`ppt-master` 技能和路径配置；
- 基础库/用户库/有效库、预览包、套件 zip 的概念；
- 自由创作、页级编辑、源库同步、MCP 等高级功能；
- “完全权限会话”的概念。

### 总体判断

对一个熟悉 DSH / Windows 的试用用户，**核心出稿和效果学习路径基本可用，也基本能看懂**。  
对一个拿到 zip 就期望“双击安装、零配置使用”的普通用户，**目前还不够**：前置环境、套件安装和高级功能仍需要说明。

## 正式发布前的最小门槛

1. 在一台干净 Windows 机器/全新 DSH profile 上跑通 suite 安装、插件注册、`verify.ps1`。
2. 生成并验证正式 Release 包，确认版本号、包名、哈希和发布清单。
3. 找一位非开发者按 README + 工作台首页走一遍：新建、模板学习、预览确认、作者草稿删除、更新检查。
4. 完成素材/字体/技能授权审计。
5. 给尚未验证的外部链路（公开仓库的 1.1.0 GitHub 更新、正式 suite、第三方 MCP）明确标注“需授权/受控验证”。
6. 把迁移当前无 v2 目标的限制写进发布说明。

在这些完成前，建议以**内部测试版**发布，而不是作为面向普通用户的稳定公开版。
