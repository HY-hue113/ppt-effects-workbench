# AI 安装说明

这份文档是给 **AI 助手**执行的安装手册。用户把仓库 / Release 链接交给你，并说"按 AI_INSTALL.md 安装"时照做。

> 对应 **v1.1.2**：Release 插件的包名是 `dsh-ppt-workbench`。该版本只支持 Windows 10/11 + DSH 桌面版 + Microsoft PowerPoint。`install.ps1` 默认检查最新正式套件并自更新，离线安装加 `-NoSelfUpdate`。

## 0. 先确认（缺一不可）

- 系统：Windows 10/11
- 已安装 **DeepSeek Harness（DSH）桌面版**
- 已安装 **Microsoft PowerPoint 桌面版**（WPS 不行）
- 有可用的 Python 3.10+（能 `python -c "import sys; print(sys.version)"`）
- 可提供 **ppt-master 技能**：套件自带的 `ppt-master-<skillver>.zip` 会安装到 `%USERPROFILE%\.dsh\skills\ppt-master`；本机已安装也可沿用。`pm_*` 工具与生成路线依赖它，缺了只能浏览
- 用户同意插件执行本机 Python / PowerShell / PowerPoint COM

任何一项不满足：**停止安装**，告诉用户缺什么，不要"先装上再说"。

## 1. 下载 Release 资产

从 Releases 下载 `dsh-ppt-suite-<ver>.zip` 并解压；四个组成 zip 和 `install.ps1` 已在同一目录中。

公开 Release 只上架 suite 和 `ppt-effects-workbench-<ver>.zip`：

- `dsh-ppt-suite-<ver>.zip`：普通安装用，包含四个组件（workbench / library-full / previews / ppt-master-skill）和安装脚本；
- `ppt-effects-workbench-<ver>.zip`：单独上架只用于插件本体在线自更新，普通安装不必单独下载；
- 四个组件 zip（library-full / previews / ppt-master / workbench）已包含在 suite 内，不要再从 Release 单独找。

如果是人工首次安装、不想手敲命令，可以在解压后的 suite 根目录双击 `安装工作台.cmd`；它等价于 `install.ps1 -UseLayers`，并会在结束后暂停显示结果。它仍需要先准备好 DSH、PowerPoint、Python；安装后仍需在 DSH 插件管理里安装/启用 bundle，再双击 `验收工作台.cmd` 或运行 `verify.ps1`。

校验（推荐）：`release.json` 列出公开的 suite 与插件包 sha256；suite 内组件的哈希见 `suite.json`。

## 2. 运行安装脚本

在解压后的插件目录执行（组件 zip 已在 suite 解压目录中；手动指定组件时使用）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 `
  -PluginZip .\ppt-effects-workbench-<ver>.zip `
  -LibraryZip .\ppt-effects-library-full-<ver>.zip `
  -PreviewsZip .\ppt-effects-previews-<ver>.zip `
  -SkillZip .\ppt-master-<skillver>.zip
```

只做浏览、不出稿：加 `-AllowMissingSkill`；确实不要预览包：加 `-SkipPreviews`（不推荐）。已有 ppt-master 时不会覆盖；要升级到套件自带版本加 `-UpdateSkill`。安装器默认先检查最新正式套件并切换到新版安装器；离线/受控安装加 `-NoSelfUpdate`。

新装推荐三层库（基础库 + 用户库 → 有效库）：在命令中加 `-UseLayers`。默认：

- 基础库：`%USERPROFILE%\DSH效果库\ppt-effects-base`（只读快照）
- 用户库：`%USERPROFILE%\DSH效果库\ppt-effects-user`
- 有效库：`-Library`（默认 `%USERPROFILE%\DSH效果库\ppt-effects`）

安装器会解压基础库、锁定只读、创建用户库并生成有效库，写入 `baseLibraryRoot` / `userLibraryRoot` / `libraryRoot`。已有有效基础库会沿用，不会用本次 zip 覆盖；已有有效库需带 `effective-library.json` 标记才会重建（旧库备份改名）。`-NodeExe` 可指定 node.exe。

脚本会：

1. 检查 DSH / PowerPoint / Python / ppt-master；
2. 解压插件到 `%USERPROFILE%\Documents\deepseek-harness\default-workspace\ppt-effects-workbench`；
3. 解压效果库到 `%USERPROFILE%\DSH效果库\ppt-effects`；
4. 缺少 ppt-master 时解压技能到 `%USERPROFILE%\.dsh\skills\ppt-master`；
5. `pip install` 依赖（含 `pymupdf<2`）；
6. 写 `%USERPROFILE%\.dsh\ppt-effects-workbench.json`（含 `skillDir`）；
7. 跑一次 healthcheck（带 `--preinstall`）。

预期关键输出：

```
OK  PowerPoint: ...POWERPNT.EXE
OK  Python 3.x
OK  插件: ...\ppt-effects-workbench
OK  效果库: ...\ppt-effects
OK  配置: ...\.dsh\ppt-effects-workbench.json
结果：xx 通过 / 2 警告 / 0 失败
```

> 此时「profile 登记 / profile 链接」可能是 **WARN**：插件还没装进 DSH，属正常；下一步装完再复查。

## 3. 在 DSH 里注册插件

安装脚本只落文件，不直接改 DSH profile。推荐：

- 在 DSH 的插件管理里安装 / 启用本地 bundle：选解压后的插件目录（`...\ppt-effects-workbench`）或插件 zip；
- 确认 profile 的 `dependencies` 与 `dsh.profile.bundles` 里出现包名 **`dsh-ppt-workbench`**（本地链接方式可参考根目录 `cordis.patch.example.yml`，本地开发用仓库源码时包名以 `package.json` 为准）。

完成后重启 DSH / 刷新页面，打开「PPT 工作台」。

插件 Host 会在启动时向 DSH 注册 `ppt-effects` 和 `ppt-effects-author` 运行时 skill，前者资源根指向当前效果库，后者用于作者学习入库；不需要把效果库复制到 `~/.dsh/skills/ppt-effects` 或建立 Junction。重启后可在新会话里直接调用。

## 4. 验收（必须做）

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\verify.ps1
```

全部 PASS 才算装好（此时 healthcheck 不应再有 profile 警告）。然后做一次最小验收：

1. 打开工作台 → `? 引导` 能弹出小浮窗并选模式；
2. 自由创作 / 动效 → 预览图能显示（看预览包是否解压正确）；
3. 发起一份 1–2 页的测试稿 → 能生成 / 预览 → 「可存」能保存到桌面，或「保存到草稿」进「我的草稿」；
4. 效果库 → 我的草稿 / 最近成品 → 帮助页自检。

## 5. 失败处理

| 现象 | 处理 |
|---|---|
| 没有 DSH 目录 | 先装 DSH，停止 |
| 找不到 POWERPNT.EXE | 装 Microsoft PowerPoint；WPS 不支持 |
| `pip` 失败 | 换用 DSH 自带 Python（`-Python <path>`），或检查网络 / 代理 |
| healthcheck `profile 登记`/`profile 链接` FAIL | 说明插件还没装进 DSH；先完成第 3 步，再跑 `verify.ps1` |
| 其它 healthcheck FAIL | 按输出逐项修；常见是 Python 模块缺、效果库路径不对、包名对不上（确认用的是 Release 包而不是旧版） |
| 插件装了但工作台不显示 | 重启 DSH（客户端 bundle 启动时加载），确认包名是 `dsh-ppt-workbench` |
| 打开 PPT 弹"修复" | 用工作台「可存」前的校验；坏文件不要保存 |
| 动效预览空白 / 播放没画面 | 确认 `<workspace>\free\previews\effects\<效果名>\p01.jpg` 与 `effect-videos\<效果名>.mp4` 是否存在；没有就是没装 / 装错 previews 包，重跑 `Expand-Archive ppt-effects-previews-*.zip -DestinationPath "<workspace>" -Force`。装了仍空白时 F12 → Network 看 `/ppt-workbench/free-shot`、`/ppt-workbench/free-media` 是否 404，并把 `workspaceRoot` 配置与实际工作区核对 |

## 6. 回滚

安装脚本会先把旧插件目录改名为 `ppt-effects-workbench.bak-<时间>`。

```powershell
Move-Item ...\ppt-effects-workbench ...\ppt-effects-workbench.broken
Move-Item ...\ppt-effects-workbench.bak-<时间> ...\ppt-effects-workbench
```

配置备份：`%USERPROFILE%\.dsh\ppt-effects-workbench.json` 可手动改回旧路径。

## 7. 边界

- 只支持 Windows + DSH + PowerPoint；不支持 WPS / macOS / Linux / 非 DSH 的 AI 客户端；
- 效果库只发布 full 包，已包含 reference 参考件；
- 不要公开分发效果库里的参考 PPT、图片、模板，除非确认版权；
- 插件代码是 PolyForm Noncommercial 1.0.0，不是 OSI 开源；商用需单独书面授权。
