# AI 安装说明（测试版）

这份文档是给 **AI 助手**执行的安装手册。用户只需要把仓库地址/Release 链接交给你，并说"按 AI_INSTALL.md 安装"。

## 0. 先确认（缺一不可）

- 系统：Windows 10/11
- 已安装 **DeepSeek Harness（DSH）桌面版**
- 已安装 **Microsoft PowerPoint 桌面版**（WPS 不行）
- 有可用的 Python 3.10+（能 `python -c "import sys; print(sys.version)"`）
- 已安装 **ppt-master 技能**（`%USERPROFILE%\.dsh\skills\ppt-master`；13 个 `pm_*` 工具与生成路线都依赖它，缺了只能浏览）
- 用户同意插件执行本机 Python / PowerShell / PowerPoint COM

任何一项不满足：**停止安装**，告诉用户缺什么，不要"先装上再说"。

## 1. 下载 Release 资产

从 Releases 下载同一版本的三个文件：

```
ppt-effects-workbench-<ver>.zip         必需（插件）
ppt-effects-library-full-<ver>.zip      必需（素材 + 参考件 + 工具，约 370 MB）
ppt-effects-previews-<ver>.zip          必需（预览图 + 动效视频；不装则点开大图/播放动效空白）

```

> 预览包只影响“点开卡片之后”的大图与动效视频；效果卡上的缩略图是内嵌在插件里的，不装预览包也能看到卡片。

校验（可选但推荐）：Release 里有 `release.json`，包含各资产的 sha256。

## 2. 运行安装脚本

在解压后的插件目录执行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 `
  -PluginZip .\ppt-effects-workbench-<ver>.zip `
  -LibraryZip .\ppt-effects-library-full-<ver>.zip `
  -PreviewsZip .\ppt-effects-previews-<ver>.zip
```

只做浏览、不出稿：加 `-AllowMissingSkill`；确实不要预览包：加 `-SkipPreviews`（不推荐）。

脚本会：

1. 检查 DSH / PowerPoint / Python；
2. 解压插件到 `%USERPROFILE%\Documents\deepseek-harness\default-workspace\ppt-effects-workbench`；
3. 解压效果库到 `%USERPROFILE%\DSH效果库\ppt-effects`；
4. `pip install` 依赖；
5. 写 `%USERPROFILE%\.dsh\ppt-effects-workbench.json`；
6. 跑一次 healthcheck。

预期关键输出：

```
OK  PowerPoint: ...POWERPNT.EXE
OK  Python 3.x
OK  插件: ...\ppt-effects-workbench
OK  效果库: ...\ppt-effects
OK  配置: ...\.dsh\ppt-effects-workbench.json
结果：xx 通过 / x 警告 / 0 失败
```

## 3. 在 DSH 里注册插件

安装脚本只落文件，不直接改 DSH profile。二选一：

- **A（推荐）**：DSH 插件管理里"安装本地 bundle"，选插件目录（或打成 zip 后选 zip）；
- **B**：按仓库 `cordis.patch.example.yml`，把插件路径加进 profile 的 `cordis.patch.yml`，重启 DSH。

完成后打开「PPT 工作台」。

## 4. 验收（必须做）

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\verify.ps1
```

全部 PASS 才算装好。然后做一次最小验收：

1. 打开工作台 → 新手导引能弹出；
2. 自由创作 → 选一个素材 → 预览图能显示；
3. 发起一份 1–2 页的测试稿 → 能生成/预览 → 点「可存」能保存到桌面。

## 5. 失败处理

| 现象 | 处理 |
|---|---|
| 没有 DSH 目录 | 先装 DSH，停止 |
| 找不到 POWERPNT.EXE | 装 Microsoft PowerPoint；WPS 不支持 |
| `pip` 失败 | 换用 DSH 自带 Python（`-Python <path>`），或检查网络/代理 |
| healthcheck FAIL | 按失败项修；常见是 Python 模块缺、效果库路径不对 |
| 插件装了但工作台不显示 | 重启 DSH（客户端 bundle 在启动时构建） |
| 打开 PPT 弹"修复" | 用工作台「可存」前的校验；坏文件不要保存 |
| 动效预览点开空白 / 播放没画面 | 先确认 `<workspace>\free\previews\effects\<效果名>\p01.jpg` 与 `effect-videos\<效果名>.mp4` 是否存在；没有就是没装/装错 previews 包，重跑 `Expand-Archive ppt-effects-previews-*.zip -DestinationPath "<workspace>" -Force`。装了仍空白时，在浏览器 F12 → Network 看 `/ppt-workbench/free-shot`、`/ppt-workbench/free-media` 是否 404，并把 `workspaceRoot` 配置与实际工作区核对 |

## 6. 回滚

安装脚本会先把旧插件目录改名为 `ppt-effects-workbench.bak-<时间>`。

```powershell
Move-Item ...\ppt-effects-workbench ...\ppt-effects-workbench.broken
Move-Item ...\ppt-effects-workbench.bak-<时间> ...\ppt-effects-workbench
```

配置备份：`%USERPROFILE%\.dsh\ppt-effects-workbench.json` 可手动改回旧路径。

## 7. 边界

- 本测试版只支持 Windows + DSH + PowerPoint；
- 效果库只发布 full 包，已包含 reference 参考件（约 129 MB）；
- 不要公开分发效果库里的参考 PPT、图片、模板，除非确认版权。
