# 插件本体与安装器自更新（1.1.2）

## 范围

1.1.2 起，工作台更新弹窗除了更新基础库/预览，还可以在线更新**插件本体**；
`install.ps1` 在运行时默认检查并切换到最新正式套件，**安装器本身**也可以更新。

仍然不做后台自动检查/静默安装：所有联网动作都由用户点击按钮或运行安装器触发。

## 插件本体自更新

- 入口：工作台「更新工作台」弹窗 →「联网检查最新版」→「下载并更新插件」。
- 在线检查同时返回基础库和插件版本；显示当前插件版本、最新插件版本和是否可更新。
- 更新目标只接受发行包安装目录（包名 `dsh-ppt-workbench`）：
  - Git 源码 checkout（存在 `.git`）拒绝自动覆盖；
  - 开发用 `@local/ppt-effects-workbench` 链接拒绝自动更新。
- 从最新正式 Release 下载 `ppt-effects-workbench-<版本>.zip`，校验 GitHub 资产大小与
  sha256；插件包缺少摘要时拒绝更新。
- 校验通过后：
  - 备份旧插件目录到同级 `ppt-effects-workbench.bak-<时间>`；
  - 替换 `lib/`、`client.js`、`docs/`、`install.ps1`、`verify.ps1` 等插件包内容；
  - 保留旧 `cordis.patch.yml` 配置，以及新包中不存在的旧目录内文件；
  - 失败时恢复旧插件目录，保留旧备份供人工恢复。
- 替换成功后当前 DSH Host 仍运行已加载的旧模块，必须**重启 DSH**后加载新版本，不自动重启。
- 替换会触发客户端重载：更新前先把待确认状态写入会话存储，重载后自动重新打开工作台并显示更新结果提示，同时用 `/library/status` 的 `pluginVersion` 校验实际版本；确认失败时提示到更新工作台重新检查。提示条可手动关闭，重启浏览器/DSH 后不重复。
- 替换插件包会同时更新插件目录里的 `install.ps1` / `verify.ps1`。

## 安装器自更新

- `install.ps1` 默认在读取本地 zip 之前，查询 GitHub 最新**正式** Release；
  当前版本取同目录 `suite.json` 的 `suiteVersion`，没有时取 `package.json` 的 `version`。
- 发现新版 `dsh-ppt-suite-<版本>.zip` 时：
  - 下载到系统临时目录，校验大小和 GitHub 资产的 sha256；缺少摘要、摘要/大小不符会抛出错误，不执行下载的代码；
  - 解压到临时目录，定位 `suite.json`，用子 PowerShell 运行新版 `install.ps1`；
  - 转发原调用的路径/开关参数，丢弃本地 zip 参数，以便使用新版套件内的 zip，并传 `-NoSelfUpdate` 防止递归；
  - 子安装器的退出码原样返回，临时目录清理；
  - 仓库可用 `PPT_EFFECTS_UPDATE_REPO` 覆盖；API 地址可用 `PPT_EFFECTS_INSTALLER_API_BASE` 覆盖（默认 `https://api.github.com`）。
- 检查网络失败、最新 Release 没有 suite 资产、或下载套件缺少 `suite.json` / `install.ps1` 时，告警并继续使用本地安装包。
- `-NoSelfUpdate` 跳过在线检查，完全使用本地文件；适合离线或受控安装。
- 不新增 GitHub token/私有仓库支持；自动检查只针对公开仓库的最新正式 Release。

## 边界与限制

- **1.1.1 及更早的插件/安装器没有自更新代码**：从旧版切换到 1.1.2 必须手动安装一次；
  自更新能力从 1.1.2 起生效。
- 只有正式 Release 会被检查；pre-release 不会出现在 `/releases/latest`。因此 1.1.2 需要成为正式版后，在线更新才可用。
- 不更新 `ppt-master` 技能；该技能按安装包/人工更新。
- 自动检查没有后台轮询；打开弹窗不开网络，只有点击「联网检查最新版」才会请求。
- 安装器自更新会下载并运行最新套件的安装脚本；因此要求 GitHub 资产提供 sha256 摘要，且用户应确认运行来源。

## 验收

- `tools/test_plugin_update.mjs`：发行包识别、元数据检查、下载摘要校验、解压替换、配置/未知文件保留、备份、已最新拒绝、Git/@local 拒绝、摘要不匹配/版本不一致拒绝；12 项通过。
- `tools/test_install_self_update.mjs`：新版套件选择、参数转发、zip 参数丢弃、子安装器 `-NoSelfUpdate`、退出码、临时目录清理、无更新不执行、`-NoSelfUpdate`、摘要/大小/缺摘要中止、网络回退、缺 suite 回退、tag/版本选择；19 项通过。
- 两项测试均使用本地 mock HTTP 与伪造套件，不访问真实 GitHub。
- 质量门包含上述两项；全量自动项通过。
- 1.1.2 晚修订在隔离 DSH web 中实测 1.1.2→模拟 1.1.3：更新后客户端重载、自动回到工作台、成功提示保留且版本确认为 1.1.3；同时复现并修复了「模板学习与更新」状态恢复时左侧高亮错配的问题。
