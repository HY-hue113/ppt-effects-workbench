# 工作台功能与结构总览（2026-12-21）

## 1. 它是什么

| 项 | 内容 |
|---|---|
| 名称 | **PPT 效果库工作台**（DSH 插件） |
| 插件 ID | `@local/ppt-effects-workbench` |
| 仓库 | `ppt-effects-workbench`（界面里简称「工作台」） |
| 类型 | **DeepSeek Harness 插件**：Host 路由/工具 + Web 面板 |
| 运行环境 | Windows + Microsoft PowerPoint + DSH 桌面版 |
| 定位 | 把 `ppt-master` 脚本和效果库封装成可视化工作台 |
| 版本 / 授权 | 1.0.0；private；PolyForm-Noncommercial-1.0.0 |

它不是独立应用，也不是 `ppt-master` 技能本身。三者的关系是：

```text
DeepSeek Harness
├─ 工作台插件 @local/ppt-effects-workbench
│  ├─ 面板 client.js：新建 / 效果库 / 模板学习与更新 / 我的草稿 / 最近成品 / 帮助
│  ├─ Host lib/index.js：路由、工具、库配置、skill 运行时注册
│  └─ tools/*：生成、转换、渲染、质检、模板、发布、同步
├─ ppt-master 技能：通用 PPT 解析、改版、构建、导出
├─ 运行时 skill：ppt-effects（按效果制作）、ppt-effects-author（学习模板）
└─ 三层效果库：基础库 + 用户库 → 有效库（预览包另存于工作区 free/previews）
```

> 上图是为了说明职责边界，**不是“尚未整合”**。运行依赖在工作台内通过 Host 注册、配置文件和安装器衔接；发布时由 suite 总包统一安装，见下方「发布时如何打包」。

一句话：**工作台是 DSH 里的插件；`ppt-master` 是它调用的制作技能；效果库是它读取和更新的数据。**

## 2. 界面入口

| 左侧入口 | 主要用途 |
|---|---|
| 新建 | 动效 / 学术 / 自由创作三模式；收集参数，生成/预览提示词，确认完全权限后发起会话 |
| 效果库 | 浏览有效效果目录；按分类/关键词找效果；查看版本、预览并带入新建 |
| 模板学习与更新 | 「学习模板」创建作者会话；「更新工作台」检查/更新基础库、预览和插件本体 |
| 我的草稿 | 演示稿草稿、作者草稿两个来源；预览、入库/更新、继续修改、删除 |
| 最近成品 | 最近产出的 PPT 文件，可打开或定位 |
| 帮助 | 小鲸娘引导、流程/工具说明、设置 |
| 工作台设置 | 路径、默认模式/版式/配色、预览页数、动态效果目录等 |

顶部：`? 引导` 菜单、`工作台设置`、`? 帮助` 相关入口按当前版本显示。

## 3. 三层效果库

```text
维护源：原效果库仓库
        │ 发布 / 更新 / 显式同步
        ▼
基础库（只读快照）     用户层（新增 / 覆盖 / 隐藏 / 多版本）
        │                      │
        └──────────┬───────────┘
                   ▼
              有效库（供工作台、skill、MCP 读取）
                   │
                   └─ 预览包：工作区 free/previews
```

- **基础库**：来自套件发行/更新；工作台按当前快照读取。更新弹窗展示版本、gitHead、效果数。
- **用户层**：独立存放用户效果；基础库更新不覆盖它。
- **有效库**：由叠加构建器生成，带 `layer: user`、`baseOverride`、`baseDeletions`、`versions` 等元数据。
- **原库**：维护源；有显式「从原效果库同步」入口，先检查差异再确认；不做后台自动同步。
- **预览包**：工作台实际图片从 `workspace/free/previews` 读取；用户版本预览也写入这里。

## 4. 功能模块

### 4.1 新建与制作

- 动效模式：选效果库效果，填图片/素材，确认后交给后台会话。
- 学术模式：配色、版式、校徽/校名等。
- 自由创作：修改/创制、页面编辑、拼接、槽位/版式等。
- 生成前可查看并复制**提示词**；发起前必须确认完全权限。
- 普通生成仍受文本四要素确认、预览确认、保存确认等规则约束。

### 4.2 模板学习（效果学习）

「学习模板」不是直接生成普通 PPT，而是把一个模板/演示文稿整理为可复用效果模块。

- 打开「学习模板」弹窗，确认完全权限后创建 `ppt-effects-author` 会话。
- 你需要提供：参考文件（.pptx 或图片/模板目录）、效果名、一句话说明、分组/类型、预览页、保留/可替换元素；多版本时给版本名。
- 弹窗内有**输入清单**和**可复制示例提示词**；示例采用“现在制作效果x，参考模板PPT第x到x页，读取切换/背景/图片/形状/文本框等参数”的形式，并明确复杂形状、创赛风格图片修饰等复刻边界。
- 作者会话先在工作区生成 `spec.json` / `recipe.md` / `reference/` / `preview/`，**发布前用实际 PPT 渲染预览帧**并展示；
- 预览帧是页面级 JPG，不是占位图；作者流程保留参考 PPTX 与预览帧，不自动另存一份新的成品 PPTX；
- 只有你明确确认后才调用发布工具写入用户效果库；不改基础库。
- 作者草稿在「我的草稿 → 作者草稿」审核；支持新用户效果、覆盖基础效果、更新；删除作者草稿只把工作区草稿移到 `.trash`，不删除已入库的用户效果。

### 4.3 更新与维护

- **GitHub Releases**：点击「联网检查最新版」后下载更新；确认后才写入基础库。
- **本地套件**：zip / 解压目录，检查后确认。
- **从原效果库同步**：原库 + 预览打成临时 suite，复用更新引擎，检查差异后再确认。
- 公开仓库不需要 GitHub token，更新弹窗不显示 token 设置入口。
- **基础效果可见性**：在用户层隐藏/恢复基础效果；不改基础文件。
- 更新默认操作基础库和预览，用户层/用户预览保留；旧基础库与预览先备份。

### 4.4 用户效果与多版本

- 发布 `publish_user_effect`：新用户效果或更新原有效果；更新保持稳定 ID。
- `delete_user_effect`：带备份删除。
- 覆盖：发布时带 `baseEffectId`，用户条目用 `baseOverride` 替换基础条目。
- 多版本：作者 `spec.versions` 显式声明，第一项指向主预览；发布后支持版本切换。
- 覆盖基础效果不会自动沿用旧版本；需要显式提供版本清单。

### 4.5 草稿与成品

- 我的草稿：演示稿草稿（继续编辑/修改）与作者草稿（审核后入库）。
- 最近成品：显示工作台产出的 PPT，可打开或定位。
- 质量门、交付检查、OPC 校验、预览渲染等由工作台规则统一约束。

## 5. Host / 工具 / skill

### 5.1 工具

- **13 个 `pm_*` 工具**：PPTX/SVG 转换、模板导入/应用、OPC/交付检查、SVG 质检、文本测量、预设形状、动画注册表等（参数与日志由工具返回）。
- `ppt_split_text`：文档按目标页数拆正文。
- 发布/删除用户效果：`publish_user_effect` / `delete_user_effect`。
- 基础效果可见性：`set_base_effect_visibility`。
- 基础库更新：`update_effect_library`。
- 其他工作台专用工具/路由：效果目录、作者草稿、库状态、源库同步、预览、文件、任务、提问/授权等。

### 5.2 运行时 skill

- `ppt-effects`：读取当前有效库 `SKILL.md`、效果 spec/recipe 与预览，指导按效果制作。
- `ppt-effects-author`：学习模板/效果，产出作者草稿并走发布流程。
- 这两个 skill 由 Workbench Host 注册，不依赖 `~/.dsh/skills` 安装。

### 5.3 MCP

- `tools/mcp-server.mjs` 提供只读 stdio MCP：`library_status`、`list_effects`、`get_effect`。
- 供外部客户端读取有效库；不提供写入、发布、更新。

## 6. 主要工作流程

### A. 普通制作

1. 新建中选模式/效果/版式/素材；
2. 工作台拼出提示词，可预览/复制；
3. 确认完全权限，创建后台会话；
4. 会话按 `ppt-master` 与 `ppt-effects` 规则制作；
5. 预览/确认/保存到桌面或我的草稿。

### B. 学习模板

1. 「模板学习与更新 → 学习模板」；
2. 确认完全权限；（可选）参考弹窗里的输入清单和示例提示词；
3. 作者会话收集参考文件、名称、说明、分组、类型、预览页、保留/替换元素、版本；
4. 工作区生成 spec/recipe/预览；
5. 用户确认后在「我的草稿 → 作者草稿」入库/覆盖/更新；
6. 有效库重建，工作台刷新后可用。

### C. 更新工作台

1. 「模板学习与更新 → 更新工作台」；
2. 选择 GitHub Releases / 本地套件 / 原库同步；
3. 先检查差异或检查版本；
4. 用户确认后才写入；
5. 备份旧基础库和预览，替换基础快照，重建有效库；用户层保留。

### D. 用户层维护

1. 用作者草稿覆盖基础效果，或隐藏/恢复基础条目；
2. 通过 `baseOverride` / `baseDeletions` 只影响有效视图；
3. 更新到新基础库后，用户层继续保留。

## 7. 确认与安全

- 任何新会话（普通制作、作者学习、自由创作等）必须先确认**完全权限**。
- 写正文前仍按文本四要素确认。
- 任何入库/发布/删除先给预览并确认；效果库写入走工具，不直接改基础库。
- 更新/同步先计划、确认、备份，再写入，并检查失败回滚。
- GitHub 检查只在点击后联网。
- 不后台轮询源库，不自动更新。

### 7.1 发布时如何打包

**插件、技能、效果库不是三套需要手工拼装的半成品**；发布用统一的 suite 脚本打包，安装器一起安装。

| 公开 Release 资产 | 内容 | 用途 |
|---|---|---|
| `dsh-ppt-suite-<ver>.zip` | 插件、完整效果库、预览、`ppt-master` 四个组成 zip + `install.ps1` + `suite.json` + 许可证 | 普通用户安装；安装器自更新/基础库更新 |
| 插件 zip（正式包名 `dsh-ppt-workbench`） | Host、client、tools、docs 和运行时 skill 注册代码 | 插件本体在线自更新；普通安装不必单独下载 |
| `release.json` | 公开的 suite 与插件包 sha256 | 校验 |
| `RELEASE_NOTES_v<ver>.md` | 版本说明 | 发布页备注/留档 |

四个组成 zip 只保留在 suite 内（本地构建目录也保留作中间产物），公开 Release 不再单独上架。

发布命令（维护者）：

```text
node tools/prepare_release.mjs
python tools/make_release.py --with-full --with-previews --with-skill --suite
```

- `prepare_release.mjs` 产出正式包名、脱敏后的 `dist/dsh-ppt-workbench`。
- `make_release.py` 产出插件、完整效果库、预览、`ppt-master` 技能和 suite 总包；组件 zip 只留在本地用于组装 suite，公开 Release 只上传 suite、插件包、`release.json` 和发布备注。
- `install.ps1 -UseLayers` 在安装时建立/沿用基础库、用户库、有效库，并写入配置；不会把用户层或用户草稿打进发行包。
- suite 根目录还带 `安装工作台.cmd` / `验收工作台.cmd` 双击入口；安装入口默认加 `-UseLayers`。它们仍不会自动安装 DSH/PowerPoint/Python，也不会自动把插件注册进 DSH profile。
- `ppt-effects` 和 `ppt-effects-author` 是插件 Host 运行时注册的 skill，不需要另外安装 zip。
- 弹窗内的 GitHub Releases 在线更新可分别更新基础库/预览和**插件本体**；插件更新后需重启 DSH。插件包内安装/验证脚本随包更新；`install.ps1` 运行时默认检查并切换到最新正式套件（`-NoSelfUpdate` 可跳过）；`ppt-master` 技能不在弹窗内更新。
- 用户学习并发布的效果只进**用户层**，不会自动发给所有人。要成为所有用户的正式基础效果，需要维护者把它并入效果库并发布新的 suite。

完整发布步骤与检查清单见 [PUBLISHING.md](PUBLISHING.md)。

## 8. 当前边界

- 迁移执行/界面尚未实现：目前没有 `catalogVersion` 或 `previewRoot` 的 v2 目标。
- 真实套件更新、push/tag/Release 仍需人工授权/验收。
- 详细验收证据见 `docs/VERIFICATION-CHECKLIST.md`、`docs/SELF-CHECK-2026-12-20.md` 和桌面验收材料。

## 9. 关键文件

- `lib/index.js`：Host 路由、工具注册、配置、库和 skill 接入
- `client.js`：工作台界面
- `lib/library-overlay.js`：基础库/用户库叠加
- `lib/user-publish.js`：用户效果发布/更新/删除、覆盖、多版本
- `lib/library-update.js`：套件更新与备份
- `lib/source-sync.js`、`tools/source-sync.mjs`：原库显式同步
- `lib/authoring-drafts.js`：作者草稿扫描
- `docs/skills/ppt-effects-author.md`：作者学习规则
- `docs/WORKFLOW.md`：制作流程
- `docs/QUALITY-GATE.md`、`docs/VERIFICATION-CHECKLIST.md`：质量门与验收
