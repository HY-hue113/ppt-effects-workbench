# 1.1.2 候选：插件本体与安装器自更新（2026-12-21）

## 定位

- 在 1.1.1 安装器修复基础上，新增**插件本体自更新**与**安装器启动自更新**。
- 版本：插件 / 基础库快照 / 有效库 / 套件统一 **1.1.2**；内容（31 个效果）不变。
- 1.1.1 的 tag 和资产不重写；1.1.2 使用独立提交、tag 与资产。
- 当前状态：**已于 2026-12-21 发布**为 `v1.1.2` 正式版（非 pre-release，GitHub latest）；本文件同时保留候选构建记录。

## 本版改动

### 插件本体

- 更新弹窗（更名「更新工作台」）新增「下载并更新插件」，与「下载并更新基础库」分开。
- 在线检查新增当前/最新插件版本、可更新/支持状态及不可用原因。
- Host 新路由 `POST /ppt-workbench/plugin/update`；从最新**正式** Release 下载
  `ppt-effects-workbench-<版本>.zip`，校验大小与 sha256，备份旧插件目录后替换。
- 保留旧 `cordis.patch.yml` 和旧目录中的未知文件；失败恢复旧目录。
- 只接受发行包名 `dsh-ppt-workbench` 的安装目录；Git 源码目录和 `@local` 开发链接拒绝覆盖。
- 替换后需重启 DSH 才能加载新 Host，界面只提示、不自动重启；插件包内的
  `install.ps1` / `verify.ps1` 随包更新。

### 安装器

- `install.ps1` 默认在读取本地 zip 前检查 GitHub 最新正式 Release；发现新套件时下载、
  校验大小与 sha256，解压并运行新版套件内的安装器。
- 新安装器继承路径/开关参数，丢弃旧 zip 参数，传 `-NoSelfUpdate` 防递归并回传子进程退出码。
- 新增 `-NoSelfUpdate` 跳过在线检查；网络/API 检查失败、无 suite 资产、下载套件缺结构时告警并回退本地。
- 缺少摘要、摘要/大小不符时中止，不执行未校验脚本。不新增私有仓库 token 支持。

### 版本对齐与界面

- 原效果库提交 `8d91499`，`LIBRARY_VERSION` / `library.version` = 1.1.2；
  基础快照 / 有效库也更新到 1.1.2（内容不变，用户层保留）。
- 左侧入口与弹窗标题改为「更新工作台」；本地 base/effective 在本次开发环境已对齐 1.1.2。

### 2026-12-21 晚修订

- 修复更新插件后客户端被 HMR 重载、成功提示丢失：更新前写入会话级待确认状态，
  重载后自动打开工作台并用全局提示条确认版本；`/library/status` 新增 `pluginVersion` 校验。
- 修复「模板学习与更新」页恢复状态时的导航高亮错配：`views` 白名单补 `template`，
  `navActive` 从当前 `view` 推导，旧错配状态也会被纠正。
- 作者学习流程新增对象命名规则：`ppt-effects-author` 技能、学习弹窗与启动提示都要求记录
  跨页同名/成对命名（尤其 Morph 配对），没有依赖时写“无”。
- 学习模板弹窗新增参考文件 / 模板选择区：支持「插入文件」「插入模板目录」与拖入，路径写入作者会话首条消息；作者技能要求已有路径不再重复问。
- 作者学习后续修改：会话 ID 写入草稿 `spec.json` 的 `authoringSessionId`；学习弹窗和草稿审核提示后续回作者会话（完全权限）预览和修改，满意后再入库；「我的草稿」的「继续修改」优先打开原作者会话，原会话找不到时二次确认后新开完全权限作者会话继续。
- `prepare_release.mjs` 跳过 worktree 的 `.git` 文件，避免发行包被误判为 Git 源码 checkout。

## 验证

- 质量门 **25 项全过**（`node tools/quality_gate.mjs`；独立工作树运行时用
  `DSH_WORKSPACE` 指向当前库配置，使路由契约测试使用同一工作区）。
- 2026-12-21 晚修订后：`test_pages.mjs`、`test_effects_skill.mjs`、`test_library_overlay_host.mjs`
  已复跑通过；隔离 DSH web 实测 1.1.2→模拟 1.1.3 插件更新，HMR 重载后成功提示与版本校验通过。
- `tools/test_plugin_update.mjs`：12 项通过；`tools/test_install_self_update.mjs`：19 项通过；
  均使用本地 mock，不访问真实网络。
- 候选目录：`D:\PPT\p0\release-candidate-1.1.2\`；6 个 manifest 资产的
  `release.json` sha256 与文件实际 hash 一致；插件/套件内 `install.ps1` 保留 UTF-8 BOM；
  suite 组件齐全（workbench/library/previews/ppt-master-skill 均对应正确版本）。
- 插件包内 `lib/plugin-update.js` 存在；安装器自带 `-NoSelfUpdate`。

## 发布结果（2026-12-21 23:27 +08:00）

- 合并：`main` fast-forward 到 `d7c2b01`（与 `feature/1.1.2-self-update` 同一提交），已 push。
- Tag：附注标签 `v1.1.2`（`0eae2e2d8bd4f8e60ad12bf99c434bd6df497214`），已 push。
- GitHub Release：`v1.1.2 插件本体与安装器自更新`（非 draft、非 pre-release，已是 latest）：
  <https://github.com/HY-hue113/ppt-effects-workbench/releases/tag/v1.1.2>
- 首发资产 8 个：6 个 zip + `release.json` + `RELEASE_NOTES_v1.1.2.md`；大小与 SHA-256 已和本地产物核对通过。发布后按 suite-only 清理：公开资产只保留 `dsh-ppt-suite-1.1.2.zip`、`ppt-effects-workbench-1.1.2.zip`、`release.json`、`RELEASE_NOTES_v1.1.2.md`；四个组成/分体 zip 已从 Release 移除，`release.json` 改为列出两个公开资产。
- `v1.1.1` 仍保持 pre-release，不重写它的 tag 与资产。

## 尚未完成 / 限制

- 未在真实 GitHub 正式版下验证插件自更新（1.1.2 本身必须先成为 latest；
  插件自更新的“从 1.1.2 到更新版”需要后续版本才能真实演练）。
- 未在一台全新 Windows 上完整安装；未接 Claude Desktop/Cursor 真实宿主；未迁移 v2 目标。
- 1.1.1 及更早的插件/安装器没有自更新代码，首次切换到 1.1.2 必须手动安装一次。
- 不后台自动检查/安装；不自动重启 DSH；不更新 `ppt-master` 技能；安装器自更新只支持公开仓库。
