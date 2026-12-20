# 兼容范围

## 结论

当前版本是：

```text
Windows + Microsoft PowerPoint + DeepSeek Harness 插件
```

不是独立应用，也不是跨平台工具。

## 兼容矩阵

| 环境 | 界面 | 文件级工具 | 生成/渲染/排版 | 说明 |
|---|---|---|---|---|
| Windows + DSH + PowerPoint | 完整 | 完整 | 完整 | 当前正式支持 |
| Windows + DSH，无 PowerPoint | 可开 | 部分 | 受限 | 预览/拼接/接缝不可用 |
| macOS + DSH | 可能可开 | 部分 Python 工具 | 不支持 | 无 PowerPoint COM |
| Linux + DSH | 可能可开 | 部分 Python 工具 | 不支持 | 无 PowerPoint COM |
| 非 DSH | 不可安装 | 不可用 | 不可用 | 这是 DSH 插件 |

## 为什么 Mac 不行

当前核心依赖：

```text
PowerPoint COM
PowerShell
Windows 路径
微软雅黑字体
```

macOS 没有 PowerPoint COM；Microsoft PowerPoint for Mac 的 AppleScript 能力也不等价。
Linux 只能用 LibreOffice，但：

- 不能保证和 PowerPoint 渲染一致
- morph / 切换 / 母版行为不同
- 拼接、接缝、导出预览的结果可能不可信

所以不能把“Windows 能跑”直接当成“Mac 也能跑”。

## AI 模型

插件不绑定具体大模型：在 DSH 里换用任何 DSH 支持的模型都可以，工具由模型通过 Host 的 tools 接口调用。
`ppt-effects` 由工作台 Host 运行时注册为 DSH skill，因此 DSH 的任意可用模型都能单独调用；`ppt-master` 作为独立技能安装后同样由模型调用。
但整套流程依赖模型能正确调用 Python / PowerShell 工具、遵守提示词和审批流程——能力弱的模型可能出稿质量差或不会跑工具。
**非 DSH 的其他 AI 产品**不能直接使用本插件（见下一节），需要拆出 workbench-core 另做 CLI / Web。

## 非 DSH 用户

这个仓库是 DSH 插件，不是独立程序。

非 DSH 用户即使下载代码，也缺少：

- DSH 的会话 / 提问 / 审批
- 插件加载器
- 工作台注入面板
- profile / bundle 安装

因此不能直接使用。

## 如果以后要支持 Mac / 非 DSH

不要把平台判断硬塞进当前插件，应该拆层：

```text
workbench-core          跨平台 Python 文件工具
workbench-dsh-adapter   当前 DSH 插件
workbench-desktop       可选独立桌面壳
office-windows-com      PowerPoint COM
office-mac-applescript  Mac PowerPoint（能力有限）
office-linux-libre      LibreOffice（降级）
```

推荐顺序：

1. 先抽出 `workbench-core`：槽位、模板、排版、接缝、free_kit 等纯文件能力
2. 保留 DSH adapter 作为 Windows 完整版
3. 另做独立 CLI / 本地 Web UI，给非 DSH 用户
4. Mac/Linux 只承诺文件级能力，不承诺和 PowerPoint 一致的渲染
5. 平台能力用 provider 检测，不支持的按钮直接禁用

## 对外表述

建议 README 固定写：

```text
Windows-only DSH plugin.
Requires Microsoft PowerPoint.
Not a standalone application.
macOS / Linux: file-level tools may work, PowerPoint rendering is not supported.
```

不要写：

```text
跨平台
Mac 可用
下载即用
```
