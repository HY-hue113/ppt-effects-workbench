# PPT 效果库工作台

DeepSeek Harness（DSH）的 PPT 工作台插件：把 ppt-master 脚本层和 `ppt-effects` 效果库封装成可视化工作台。

> 当前定位：**Windows + Microsoft PowerPoint 的 DSH 桌面插件**。不是独立 Web 应用，不支持 macOS / Linux 的生成与预览。

兼容范围见 [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md)：macOS / Linux 只能考虑文件级工具，不能承诺 PowerPoint 渲染；非 DSH 用户不能直接安装本插件。

![效果预览](preview/motion-022.jpg)

## 能力

- 动效 / 学术 / 自由创作三种模式
- 效果、配色、版式浏览
- 搭建页与版式槽位分配
- 自建版式编辑器：基于已有版式或空白画布，保存草稿/导出为可添加版式
- 搭建文本素材：docx/txt/md 按页数自动拆分正文
- 模板占位符读取、改名、填内容、生成 JSON、填充
- 自动排版、接缝检查、前后对照、直接导出预览
- free_kit 素材工具：新建工作区、加入参考件、取景形状、改色、批改字、放图、拼接、填充
- 队列：预检、自动修复、暂停/继续、拖拽排序、失败重试、任务报告存档

## 环境要求

- Windows 10/11
- DeepSeek Harness 桌面版
- Microsoft PowerPoint（生成、渲染、拼接、接缝检查依赖 COM）
- Python 3.10+（`python-pptx`、`lxml`、`Pillow`、`numpy`、`PyYAML`、`xlsxwriter`、`pathops`、`uharfbuzz`）
- 微软雅黑 / Noto Sans SC / Noto Serif SC 字体（缺字体会被替换）
- 本地 `ppt-effects` 效果库（不含在本仓库，需单独放置并配置 `libraryRoot`）
- 可选：`pillow-heif`（手机 HEIC 图片直接导入；不装则需先转 JPG/PNG）

> PowerPoint COM 通过 Windows PowerShell 内联命令调用，不需要 `pywin32`。

## 配置

不要把本机路径写死在代码里。可参考根目录的 `cordis.patch.example.yml`，
复制为 `cordis.patch.yml` 后填写本机路径；`cordis.patch.yml` 已在 `.gitignore` 中，不会进公开仓库。
插件支持以下配置（插件 config 或环境变量）：

| 配置 | 环境变量 | 说明 |
|---|---|---|
| `workspaceRoot` | `DSH_WORKSPACE` | DSH 工作区 |
| `desktopDir` | `DSH_DESKTOP` | 成品保存目录 |
| `libraryRoot` | `PPT_EFFECTS_LIB` | 效果库根目录 |
| `pythonPath` | `DSH_PYTHON` | Python 可执行文件 |
| `powerPointExe` | `POWERPNT_EXE` | PowerPoint 可执行文件 |
| `skillDir` | — | ppt-master 技能目录 |

默认值使用当前用户目录推导，但**效果库仍需显式安装或配置**。

示例：

```json
{
  "workspaceRoot": "C:\\Users\\me\\Documents\\deepseek-harness\\default-workspace",
  "desktopDir": "C:\\Users\\me\\Desktop\\Deepseek的ppt",
  "libraryRoot": "D:\\DSH效果库\\ppt-effects",
  "pythonPath": "C:\\...\\python.exe",
  "powerPointExe": "C:\\Program Files\\Microsoft Office\\root\\Office16\\POWERPNT.EXE"
}
```

## 一键安装（测试版）

发布页下载两个 zip：

```
ppt-effects-workbench-<ver>.zip        插件（必需）
ppt-effects-library-core-<ver>.zip     素材/工具（必需，不含参考件与预览）
ppt-effects-previews-<ver>.zip         预览图/视频（建议，约 72 MB）
ppt-effects-library-full-<ver>.zip     含参考件（动效模式需要；约 370 MB）

```

然后交给 AI 按 [AI_INSTALL.md](AI_INSTALL.md) 安装，或手动：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1
```

安装后跑 `verify.ps1` 验收。仅支持 Windows + DSH + PowerPoint。

## 安装（从 GitHub）

```bash
git clone https://github.com/HY-hue113/ppt-effects-workbench.git
cd ppt-effects-workbench
```

1. 把仓库放到 DSH 工作区（或你惯用的插件源码目录）。
2. 在 DSH profile 里注册/链接该插件（参考 `cordis.patch.example.yml`）。
3. 准备 `ppt-effects` 效果库并放到本地任意目录，配置 `libraryRoot`。
4. 启动 DSH，打开「PPT 工作台」。
5. 首次使用向导填路径 → 保存配置；再点「高级工具 → 环境兼容性 → 检查环境」。
6. 跑一次 `tools\workbench_healthcheck.cmd --offline`，全绿再开始用。

## 数据位置

- 草稿：`<workspaceRoot>/drafts`
- 队列报告：`<workspaceRoot>/reports`
- free 工作区：`<workspaceRoot>/free`
- 队列预设：浏览器 localStorage（不跨设备同步）

## 安全说明

工作台会执行本地 Python、PowerShell 和 PowerPoint COM，并读写工作区 / 桌面成品目录 / drafts。
请只在可信的本地 DSH 环境使用；不要把 Web 端口暴露到公网。

## 授权与素材

插件代码采用 **PolyForm Noncommercial License 1.0.0**：

```text
源码公开，但不是 OSI 开源软件。
允许个人、研究、教育、非营利机构等非商业用途。
禁止商业用途；商业使用需要单独的书面授权。
```

完整条款见 [LICENSE](LICENSE)，SPDX 标识：

```text
PolyForm-Noncommercial-1.0.0
```

`ppt-effects` 效果库、模板、参考 PPT、图片、字体与插件代码分开授权。
不要重新分发微软雅黑或没有授权的商业素材/模板。

## 相关文档

- [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md)：Windows / macOS / Linux / 非 DSH 边界
- [docs/MIGRATION.md](docs/MIGRATION.md)：插件 id 迁移
- [docs/PUBLISHING.md](docs/PUBLISHING.md)：发布清单
- [packages/workbench-core](packages/workbench-core)：跨平台文件级 CLI 骨架

## 开发

```bash
# 语法检查
node --check client.js

# 环境检查
tools\\workbench_healthcheck.cmd
```

发布前请确认 `package.json` 的 `files` 包含 `tools/`、`preview/`、`data/`，并且没有把本机绝对路径写进配置。
