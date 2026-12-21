# PPT 效果库工作台（dsh-ppt-workbench）

DeepSeek Harness（DSH）的 PPT 工作台插件：把 ppt-master 脚本层和 `ppt-effects` 效果库封装成可视化工作台。

> 当前定位：**Windows 10/11 + Microsoft PowerPoint + DeepSeek Harness 桌面版**的插件。
> 不是独立应用，**不支持 macOS / Linux 的生成与预览，也不能装到 DSH 以外的 AI 客户端**。
> 兼容范围与原因见 [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md)。

[![演示动画 · 点击播放](docs/demo/poster.png)](docs/demo/workbench-demo.mp4)

[▶ 演示视频（68 秒 / 1080p MP4）](docs/demo/workbench-demo.mp4) · [网页版动画（单文件 HTML，可重录）](docs/demo/workbench-demo.html) · [分镜与提示词](docs/demo/PROMPT.md)

> 演示里的 **DSH、工作台、页级编辑台** 是真实界面截图；成品页是 **PowerPoint 实际渲染**；生成中进度卡为界面示意（演示不调用模型、不消耗额度）。

![效果预览](preview/motion-022.jpg)

## 能力

- 动效 / 学术 / 自由创作三种模式；新手引导（`? 引导` 可选功能总览 / 动效 / 学术 / 自由创作·修改 / 自由创作·创制）、空态「一键体验示例」
- 开工前一次问完（设置项，默认关闭、按需开启）：开启后先只读分析素材并集中问完，需要新写的正文由 AI 按论文自动写，生成中不再逐项确认（最后保存确认仍保留）；质量优先时建议保持关闭
- 全局提问 / 授权浮层：切到对话、草稿、效果库或其他页面时问题不会消失；保存类确认会引导回工作台的保存门禁
- 效果、配色、版式浏览（效果库整页，缩略图内嵌，大图/动效视频走预览包）
- 自由创作改稿 / 创制；页级编辑台（组合模式）：排页序、换图、换色、背景脱钩 / 母版背景替换、清点识别、手动「渲染」、提交前提醒
- 文本填充统一回工作台：动效 / 学术 / 自由创作表单的「确认发起」里都有「文案 / 资料」文件入口，写进提示词交给后台会话处理；页级编辑器不再改字、填文本
- 「我的草稿」草稿箱：继续编辑（选择模式）/ 继续修改（改版）、存到成品区、移除 / 删除文件；「最近成品」
- 自动排版、接缝检查、前后对照、预览、交付检查等
- 13 个 `pm_*` 工具（依赖 ppt-master 技能）+ 本插件补充的脚本
- 作者学习入库：`ppt-effects-author` 运行时 skill + `publish_user_effect` / `delete_user_effect` 工具；左侧「模板学习与更新」页中的「学习模板」可在完全权限确认后发起作者会话；作者草稿已并入「我的草稿」页的作者草稿来源，可看预览并二次确认后入库/更新；预览渲染/PNG→JPG 由 `tools/render_preview_jpg.py` 统一完成；先在工作区生成 spec/recipe，并**用实际 PPT 渲染预览帧给用户确认**，再新增/更新/删除用户效果库条目（不改基础库）
- 作者草稿详情提供「删除作者草稿」：二次确认后把工作区草稿移到 `free/authoring/.trash`；不会删除已入库的用户效果，也不改基础库
- 后续修改回到作者会话：作者会话 ID 写入草稿 `spec.json` 的 `authoringSessionId`；「我的草稿」里点「继续修改」优先打开原作者会话，原会话不可用时二次确认后新开完全权限作者会话，从草稿继续预览和改；满意后才入库。学习弹窗和草稿审核弹窗都明确提示“先预览、后入库”。
- 学习模板弹窗：列出需要提供的参考文件、效果名、说明、分组/类型、预览页、保留/替换元素和多版本名；可在弹窗里点「插入文件」「插入模板目录」选择参考件/模板，所选路径会写进作者会话的首条消息；提供按“参考模板 PPT 第 x–x 页、读取切换/背景/图片/形状/文本框参数”的示例提示词，并明确复杂形状/创赛风格图片修饰的复刻边界
- 更新工作台：`update_effect_library` 工具 / `/ppt-workbench/library/update` 路由从本地套件 zip 或解压目录更新基础库与预览，保留用户层；默认只检查，用户确认后 `confirm=true` 才写入。左侧「模板学习与更新」页的「更新工作台」弹窗可从公开 GitHub Releases 匿名检查/下载（只在点击后联网）：可分别「下载并更新基础库」「下载并更新插件」；插件本体更新后需重启 DSH。发行版安装器启动时默认检查最新正式套件并自更新（`-NoSelfUpdate` 可跳过）；`ppt-master` 技能不在这里更新
- 更新弹窗首屏以库状态和 GitHub Releases 为主；查看路径详情、用本地套件更新、从原效果库同步和基础效果可见性（隐藏/恢复）默认折叠
- 库状态详情：更新弹窗读取 `/ppt-workbench/library/status`，展示基础库/用户库/有效库版本、gitHead、效果数与生成时间；不改文件、不联网。原效果库仓库是维护源，基础库是发布快照。
- 原库→基础快照显式同步：更新弹窗展开「从原效果库同步」后可先「检查差异」、再「确认同步」；也可用 `POST /ppt-workbench/library/source-sync` 或 `node tools/source-sync.mjs --source <原库> [--apply]`。源码位置取 `sourceLibraryRoot` 配置，未配时从 `...-base` 推导；同步只在确认后把原库和预览打成临时 suite，交给现有基础库更新引擎做校验、备份和回滚；不改原库、不删用户层；不做后台轮询或启动自动同步。
- 原库/快照对账：`node tools/source-snapshot-diff.mjs --source <原库> --base <基础快照>` 只读比较新增/移除/变更文件；不改库、不改预览。
- MCP 只读服务：`tools/mcp-server.mjs` 通过 stdio 暴露 `library_status` / `list_effects` / `get_effect` 三个工具，外部 MCP 客户端可读取当前有效库、recipe 与 spec；不提供写入或发布能力。
- 基础效果覆盖与隐藏：`publish_user_effect` 可带 `baseEffectId` 写用户层覆盖；`set_base_effect_visibility` 隐藏/恢复基础条目（只写用户层，不改基础库）。工作台作者草稿详情可选覆盖目标，更新弹窗可管理基础效果可见性。
- 多版本替换：作者目录可在 `spec.json` 显式声明 `versions[].label` + `previewDir`（第一项指向主预览 `preview`），发布/更新时复制全部版本帧，覆盖基础效果时完整替换版本集合；不自动沿用基础版本，未写 `versions` 时有效目录不残留基础版本。
- 现有引导扩展：顶部「? 引导」的步骤气泡内嵌 DSH 小鲸娘 2D 形象，并新增「功能总览」引导，覆盖新建、效果库、模板学习与更新、我的草稿、最近成品、帮助和设置；首次引导默认先看总览。形象从已安装的 `dsh-whale-widget` 读取，不复制进插件仓库；也可用 `PPT_EFFECTS_MASCOT_IMAGE` 指定本地图片。
- 会话 skill：Host 启动时通过 DSH `skills` 服务直接注册 `ppt-effects`（读取当前 `libraryRoot/SKILL.md`，库目录即资源根），不需要把效果库复制到 `~/.dsh/skills` 或建 Junction
- 自建版式编辑器：基于已有版式或空白画布，保存草稿 / 导出为可添加版式
- 搭建文本素材：docx / txt / md 按页数自动拆分正文
- 模板占位符读取、改名、填内容、生成 JSON、填充
- `free_kit` 素材工具：新建工作区、加入参考件、取景形状、改色、批改字、放图、拼接、填充
- 队列：预检、自动修复、暂停 / 继续、拖拽排序、失败重试、任务报告存档

## 兼容性（先看这里）

| 环境 | 界面 | 生成 / 渲染 / 排版 | 说明 |
|---|---|---|---|
| Windows + DSH + PowerPoint | 完整 | 完整 | 正式支持的组合 |
| Windows + DSH，无 PowerPoint | 可开 | 受限 | 预览、拼接、接缝不可用 |
| macOS / Linux + DSH | 可能可开 | 不支持 | 无 PowerPoint COM；部分 Python 文件工具可能可跑 |
| 非 DSH 的其他 AI 客户端 | 不可安装 | 不可用 | 本仓库是 DSH bundle，用到 DSH 的工具 / 会话 / 审批 / 页面槽位 |

- **换 AI 模型**：在 DSH 里换用任何 DSH 支持的模型都可以（插件不绑定模型；由模型按工具与提示词调用），但演示 / 生成质量取决于模型的工具调用与指令遵循；**换到别的 AI 产品**不能直接装（需要把 `workbench-core` 拆出来另做 CLI / Web，`docs/COMPATIBILITY.md` 里有路线）。
- **换系统**：PowerPoint COM、PowerShell、Windows 路径与微软雅黑是硬依赖；macOS 没有等价 COM，Linux 用 LibreOffice 渲染结果与 PowerPoint 不一致。因此只承诺 Windows。
- WPS 不支持。

## 环境要求

- Windows 10/11
- DeepSeek Harness 桌面版
- Microsoft PowerPoint 桌面版（生成、渲染、拼接、接缝检查依赖 COM；检测 `Program Files` 与 `Program Files (x86)`）
- Python 3.10+：`python-pptx`、`lxml`、`Pillow`、`numpy`、`PyYAML`、`xlsxwriter`、`skia-pathops`（导入名 `pathops`）、`uharfbuzz`、`pymupdf`
- **ppt-master 技能**（`~/.dsh/skills/ppt-master`；13 个 `pm_*` 工具与生成路线依赖它，缺了只能浏览；套件安装包可提供）
- 本地 `ppt-effects` 效果库（不包含在本仓库，单独放置并配置 `libraryRoot`；官方的效果库 / 预览包在 `release/` 生成后作为 GitHub Release 资产上传）
- 微软雅黑 / Noto Sans SC / Noto Serif SC（缺字体会被替换）
- 可选：`pillow-heif`（HEIC 直接导入）

> PowerShell / PowerPoint COM 走 Windows 内联命令，不需要 `pywin32`。

## 配置

普通使用不需要手改配置文件：路径默认自动识别。进入工作台的「帮助 → 位置与设置」可以确认当前成品区和工作区；只有换电脑、换桌面文件夹或环境检查失败时，才需要点「修改保存位置 / 路径配置」。

路径弹窗里的成品区、工作区、效果库字段旁都有「选择文件夹」按钮（走 DSH 客户端目录选择器），选完点「保存配置」后会自动重跑环境检查，不用手输路径。

遇到问题不用先理解整份环境检查表：到「帮助 → 疑难与文档」点「检查并修复」。它会自动检查、只列出需要处理的项目；路径用「选择文件夹」、Python / PowerPoint 用「选择文件」，改完点「保存并重新检查」。这个流程不会自动安装软件；装好后再重新检查。仍无法解决，再展开「高级诊断」，里面有自检命令、文档和 Host 诊断。

每类缺项都有对应动作；字体或插件文件这类问题会给出具体处理步骤。弹窗底部有「复制诊断信息」和「查看高级诊断」：前者生成带当前路径和环境检查结果的报告，后者直接跳到高级诊断。当前只提供复制，尚未接入自动上报渠道。

不要把本机路径写死在代码里。参考根目录 `cordis.patch.example.yml`，复制为 `cordis.patch.yml` 后填本机路径（`cordis.patch.yml` 已在 `.gitignore`，不提交）。

| 配置 | 环境变量 | 说明 |
|---|---|---|
| `workspaceRoot` | `DSH_WORKSPACE` | DSH 工作区（草稿 / 报告 / free） |
| `desktopDir` | `DSH_DESKTOP` | 成品保存目录 |
| `libraryRoot` | `PPT_EFFECTS_LIB` | 效果库根目录 |
| `pythonPath` | `DSH_PYTHON` | Python 可执行文件 |
| `powerPointExe` | `POWERPNT_EXE` | PowerPoint 可执行文件（可留空自动找） |
| `skillDir` | — | ppt-master 技能目录 |
| `updateRepo` | `PPT_EFFECTS_UPDATE_REPO` | 在线更新使用的 GitHub 仓库（owner/repo，默认 `HY-hue113/ppt-effects-workbench`） |

配置优先级：Host 启动时为「`~/.dsh/ppt-effects-workbench.json` 保存的配置 > 插件显式 config > 环境变量 > 默认值」；命令行维护脚本为「环境变量 > 保存的配置 > 默认值」。默认值：`libraryRoot` 为 `%USERPROFILE%\DSH效果库\ppt-effects`，`workspaceRoot` 为 `%USERPROFILE%\Documents\deepseek-harness\default-workspace`，`desktopDir` 为 `%USERPROFILE%\Desktop\Deepseek的ppt`。

示例（`~/.dsh/ppt-effects-workbench.json` 或 profile 的 `cordis.patch.yml` config）：

```json
{
  "workspaceRoot": "C:\\Users\\me\\Documents\\deepseek-harness\\default-workspace",
  "desktopDir": "C:\\Users\\me\\Desktop\\Deepseek的ppt",
  "libraryRoot": "C:\\Users\\me\\DSH效果库\\ppt-effects",
  "pythonPath": "C:\\...\\python.exe",
  "powerPointExe": "C:\\Program Files\\Microsoft Office\\root\\Office16\\POWERPNT.EXE"
}
```

## 安装（Release 包，推荐）

> 当前仓库版本是 **v1.1.2 自更新候选（尚未发布）**；上一版是已发布的 v1.1.1 pre-release。待发布后再从 Releases 选择 v1.1.2；在 v1.1.2 成为 latest 前，在线自动检查仍会看到旧稳定版或旧 pre-release。
> 1.1.1 及更早的插件/安装器没有自更新代码，首次切到 1.1.2 必须手动安装一次；从 1.1.2 起才具备插件与安装器自更新。
> v1.1.0 pre-release 的安装器存在 pip 依赖名错误，请勿使用。

到 Releases 下载同版本的四个 zip：

```
ppt-effects-workbench-1.1.2.zip        插件（必需）
ppt-effects-library-full-1.1.2.zip     效果库完整包（必需，约 350+ MB）
ppt-effects-previews-1.1.2.zip         预览图 + 动效视频（必需，约 70+ MB；不装则点开大图 / 播放动效空白）
ppt-master-<skillver>.zip              ppt-master 技能（若本机尚未安装）
```

也可以直接使用维护者打包的 `dsh-ppt-suite-<ver>.zip`：解压后目录里已包含四个 zip 和 `install.ps1`，直接运行该脚本即可。

**给不熟悉 PowerShell 的首次安装用户**：解压 suite 后双击 `安装工作台.cmd`。它会自动调用 `install.ps1 -UseLayers`，结束时暂停；DSH、Microsoft PowerPoint 和 Python 仍需事先安装。它不会替你改 DSH profile：安装完成后仍要在 DSH 插件管理里安装/启用这个本地 bundle，重启后在目录里双击 `验收工作台.cmd`。已有单一库安装的用户请直接用 `install.ps1`。

1. 解压 / 放到任意目录，打开 PowerShell 执行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 `
  -PluginZip .\ppt-effects-workbench-1.1.2.zip `
  -LibraryZip .\ppt-effects-library-full-1.1.2.zip `
  -PreviewsZip .\ppt-effects-previews-1.1.2.zip `
  -SkillZip .\ppt-master-6.7.3.zip
```

`install.ps1` 会检查 DSH / PowerPoint / Python / ppt-master（缺少时从 `-SkillZip` 解压到 `%USERPROFILE%\.dsh\skills\ppt-master`，不会覆盖已有技能，除非加 `-UpdateSkill`），解压插件到 `%USERPROFILE%\Documents\deepseek-harness\default-workspace\ppt-effects-workbench`，解压效果库到 `%USERPROFILE%\DSH效果库\ppt-effects`，`pip install` 依赖，写 `%USERPROFILE%\.dsh\ppt-effects-workbench.json`，最后跑一次自检。

> 此时自检里「profile 登记 / profile 链接」会是警告——因为插件还没装进 DSH，这是正常的。
> 接着在 DSH 的插件管理里安装 / 启用这个本地 bundle（或按下面的「从仓库运行」手动登记），再打开「PPT 工作台」。

2. 验收：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\verify.ps1
```

全部 PASS 才算装好。也可以单独跑：

```powershell
.\ppt-effects-workbench\tools\workbench_healthcheck.cmd --offline
```

`install.ps1` 的更多参数：`-Python <python.exe>`、`-Workspace`、`-Library`、`-BaseLibrary`、`-UserLibrary`、`-UseLayers`、`-NodeExe`、`-DshHome`、`-Profile`、`-SkillZip`、`-UpdateSkill`、`-SkipDeps`、`-SkipPreviews`、`-AllowMissingSkill`、`-SkipHealth`、`-NoSelfUpdate`。`-NoSelfUpdate` 跳过安装器对最新正式套件的自动检查（离线/受控安装）。AI 助手安装请看 [AI_INSTALL.md](AI_INSTALL.md)。

### 可选：三层库（基础库 + 用户库 → 有效库）

新安装推荐启用叠加模式：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 -UseLayers
```

- `-BaseLibrary`（默认 `%USERPROFILE%\DSH效果库\ppt-effects-base`）：只读基础库快照
- `-UserLibrary`（默认 `%USERPROFILE%\DSH效果库\ppt-effects-user`）：用户层
- `-Library`（默认 `%USERPROFILE%\DSH效果库\ppt-effects`）：生成的只读有效库

安装器会解压基础库、锁定只读、创建用户库并构建有效库，把 `baseLibraryRoot` / `userLibraryRoot` / `libraryRoot` 写入配置。已有有效基础库会沿用（不会用本次 zip 覆盖）；已有有效库必须带 `effective-library.json` 标记才会被重建（旧有效库先备份）。`-NodeExe` 可指定 node.exe。

## 从仓库运行 / 开发

> Release 包里的包名是 **`dsh-ppt-workbench`**；这个仓库的 `package.json` 是本地开发用的名字。发布包由 `node tools/prepare_release.mjs` 生成到 `dist/dsh-ppt-workbench`（同时改包名 / `client.js` 模块 id / `cordis.patch.example.yml`，并脱敏本机路径），`tools/make_release.py` 只从 `dist/` 打包。

本地方式：

1. 克隆仓库后，复制一份 `cordis.patch.example.yml` 为 `cordis.patch.yml` 并填好路径（至少 `libraryRoot` / `pythonPath`，缺省可走 `~/.dsh/ppt-effects-workbench.json`）。
2. 在 DSH profile 的 `dependencies` 和 `dsh.profile.bundles` 里登记仓库 `package.json` 的 `name`（本地用 junction / link 或让 DSH 插件管理安装本地目录）；改了 `lib/index.js` 后重启 DSH，改 `client.js` 后刷新页面（链接安装时）。
3. 自检：`tools\workbench_healthcheck.cmd --offline`；发布包一致性：`node tools/test_release.mjs`。

## 自检与测试

```powershell
# 语法
node --check client.js
node --check lib/index.js

# 环境 / 依赖 / 工具注册 / 页面自检（推荐）
tools\workbench_healthcheck.cmd --offline
# 或
node tools/healthcheck.mjs --offline

# 完整质量门（全部测试 + healthcheck，约 1-2 分钟）
node tools\quality_gate.mjs

# 单项测试
node tools/test_pages.mjs
node tools/test_ui_smoke.mjs
node tools/test_routes.mjs
node tools/test_view_model.mjs
node tools/test_free_state.mjs
node tools/test_image_need.mjs
node tools/test_effect_catalog.mjs
node tools/test_release.mjs
```

`healthcheck` 里 `--preinstall` 用于 `install.ps1` 装完但还没注册进 DSH 的阶段：profile 两项只警告；正常使用 / `verify.ps1` 时不要加它，未登记就是失败。

发布前 / 合并主分支前的完整验收和人工清单见 [docs/QUALITY-GATE.md](docs/QUALITY-GATE.md)。

## 本地资产刷新（维护者）

效果库换参考件或字体后，工作台侧可自动重建的资产用一条命令收口：

```powershell
python tools\refresh_workbench_assets.py --check   # 只读检查
python tools\refresh_workbench_assets.py           # 重建缩略图 + 过期素材预览/视频
python tools\refresh_workbench_assets.py --previews   # 连带重建可安全判定的效果预览帧
python tools\refresh_workbench_assets.py --skip-render   # 跳过所有 PowerPoint 步骤
python tools\refresh_workbench_assets.py --check --visual   # 额外跑全量视觉矩阵对比

python tools\refresh_effect_previews.py --check   # 单独只查效果预览帧
python tools\refresh_effect_previews.py --apply   # 写入预览帧（PPTX 需 PowerPoint；静态图源除外；先备份）
```

- 默认会从效果库 `spec.preview` 重跑卡片缩略图、重渲染过期/缺失的素材预览、刷新过期/缺失的动效视频；检测到 `POWERPNT.EXE` 正在运行时会自动跳过所有 PowerPoint 步骤。
- 效果预览帧由 `tools/refresh_effect_previews.py` 负责，也可通过上面 `--previews` 连带触发。`tools/effect_preview_map.json` 已写入效果库确认的 22 个 PPTX 目标（5 基础 + 10 版本 + 7 学术）和 1 个静态图源例外（配色总览，`exceptions.source_image`，转为 `p01.jpg`）；当前 `--check` 为 41 个目标全部最新、无待映射。未确认的映射仍只报告、不覆盖。写入前会把旧帧备份到工作区 `tmp/preview-frame-backups/<时间>/`；PPTX 目标检测到 `POWERPNT.EXE` 正在运行会跳过，静态图源不受影响。
- 预览帧工具默认只读，`--apply` 才写入；字体变了但参考件时间没变时用 `--apply --force`。自动重建后仍需跑 `node tools\quality_gate.mjs` 并人工看图；视觉矩阵只做对比，基线更新仍需人工验收后单独执行。
- 资产刷新链中的预览帧/缩略图/素材预览/视频脚本都读取 `PPT_EFFECTS_LIB` 和 `DSH_WORKSPACE`；父脚本会把当前配置传入，换库目录或工作区后不会只刷一半旧路径。
- 其余库内维护脚本的库路径统一通过 `tools/workbench_paths.py` 解析（环境变量 > 保存配置 > 默认值）；需要换效果库时不用再改脚本里的绝对路径。
- 自动重建后仍需跑 `node tools\quality_gate.mjs`；若素材源比参考件旧，脚本会明确列出，需要效果库会话先同步源。

## 数据位置

- 草稿：`<workspaceRoot>/drafts`（另有「我的草稿」列表在浏览器 localStorage）
- 队列报告：`<workspaceRoot>/reports`
- free 工作区：`<workspaceRoot>/free`（草稿放在 `free/<日期-主题>/`）
- 队列预设：浏览器 localStorage（不跨设备同步）

## 发布（维护者）

```bash
node tools/prepare_release.mjs                 # → dist/dsh-ppt-workbench（正式包名 + 脱敏）
python tools/make_release.py --with-full --with-previews --with-skill --suite
```

`--suite` 会自动要求完整库、预览和 ppt-master skill，产出 `dsh-ppt-suite-<ver>.zip`（内含四个组成 zip、安装脚本、许可证和 `suite.json`）。`release/` 被 `.gitignore` 忽略；把生成的套件 / 组成 zip、`release.json`（sha256）和 `release/RELEASE_NOTES_v<ver>.md` 上传到 GitHub Releases。不要提交效果库、参考 PPT、字体、用户草稿或本机 `cordis.patch.yml`。

## 安全说明

工作台会执行本地 Python、PowerShell 和 PowerPoint COM，并读写工作区 / 桌面成品目录 / drafts / free。
请只在可信的本地 DSH 环境使用；不要把 Web 端口暴露到公网。

## 授权与素材

插件代码采用 **PolyForm Noncommercial License 1.0.0**：

```text
源码公开，但不是 OSI 开源软件。
允许个人、研究、教育、非营利机构等非商业用途。
禁止商业用途；商业使用需要单独的书面授权。
```

完整条款见 [LICENSE](LICENSE)，SPDX 标识：`PolyForm-Noncommercial-1.0.0`。

`ppt-effects` 效果库、模板、参考 PPT、图片、字体与插件代码分开授权。不要重新分发微软雅黑或没有授权的商业素材 / 模板。

## 相关文档

- [docs/WORKBENCH-OVERVIEW.md](docs/WORKBENCH-OVERVIEW.md)：插件名称/定位、界面功能、三层库、工具与主流程总览
- [docs/READINESS-2026-12-21.md](docs/READINESS-2026-12-21.md)：发布就绪自检、用户可用性判断和正式发布前门槛
- [docs/LICENSE-AUDIT-2026-12-21.md](docs/LICENSE-AUDIT-2026-12-21.md)：授权与素材初查；用户 2026-12-21 确认效果库素材可继续使用，公开前建议补书面授权留档
- [docs/DSH-LOAD-VERIFICATION-2026-12-21.md](docs/DSH-LOAD-VERIFICATION-2026-12-21.md)：独立 DSH web profile 真实加载发布包插件的记录与已知限制
- [docs/DESKTOP-UI-VERIFICATION-2026-12-21.md](docs/DESKTOP-UI-VERIFICATION-2026-12-21.md)：DSH Desktop 工作台 UI 验收记录
- [docs/MCP-EXTERNAL-VERIFICATION-2026-12-21.md](docs/MCP-EXTERNAL-VERIFICATION-2026-12-21.md)：本地独立 MCP 客户端验证记录
- [docs/RELEASE-CANDIDATE-1.1.1.md](docs/RELEASE-CANDIDATE-1.1.1.md)：1.1.1 试验候选的修复范围、版本、构建和验证状态
- [docs/UI-WRITE-VERIFICATION-2026-12-21.md](docs/UI-WRITE-VERIFICATION-2026-12-21.md)：隔离 DSH web 的 UI 写操作验收记录
- [docs/AUTHORING-SESSION-VERIFICATION-2026-12-21.md](docs/AUTHORING-SESSION-VERIFICATION-2026-12-21.md)：真实作者学习会话与发布链路验收记录
- [docs/UPDATE-ROLLBACK-VERIFICATION-2026-12-21.md](docs/UPDATE-ROLLBACK-VERIFICATION-2026-12-21.md)：隔离本地套件更新与备份回滚验收记录
- [docs/PLUGIN-INSTALLER-SELF-UPDATE-2026-12-21.md](docs/PLUGIN-INSTALLER-SELF-UPDATE-2026-12-21.md)：插件本体与安装器自更新设计和验收（1.1.2）
- [docs/RELEASE-CANDIDATE-1.1.2.md](docs/RELEASE-CANDIDATE-1.1.2.md)：1.1.2 自更新候选的改动、版本对齐与验证状态
- [docs/RELEASE-CANDIDATE-1.1.0.md](docs/RELEASE-CANDIDATE-1.1.0.md)：1.1.0 试验候选记录（安装器依赖名错误，已被 1.1.1 取代）
- [docs/BUTTON-PURPOSE-2026-12-21.md](docs/BUTTON-PURPOSE-2026-12-21.md)：按钮用途文案审计与统一约定
- [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md)：Windows / macOS / Linux / 非 DSH / AI 模型边界
- [docs/PUBLISHING.md](docs/PUBLISHING.md)：发布流程与清单
- [docs/LIBRARY-LAYERS.md](docs/LIBRARY-LAYERS.md)：基础库 + 用户库 → 有效库；Host/安装器/用户效果发布已接入
- [docs/DETAIL.md](docs/DETAIL.md)：完整功能与界面说明
- [docs/WORKFLOW.md](docs/WORKFLOW.md)：三模式流程与门禁
- [docs/demo/PROMPT.md](docs/demo/PROMPT.md)：演示动画分镜 / 提示词
