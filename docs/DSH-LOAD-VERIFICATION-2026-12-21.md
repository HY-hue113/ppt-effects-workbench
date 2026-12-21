# 真实 DSH 加载验证（2026-12-21）

## 环境

- DSH CLI：`0.3.0-rc.2`（Desktop 自带）
- 隔离 `DSH_HOME`：`D:\PPT\p0\dsh-web-e2e-20261221\dsh-home`
- 隔离 `USERPROFILE`：`D:\PPT\p0\dsh-web-e2e-20261221\clean-user`
- 独立 profile：`web`（基础包 `@deepseek-ai/dsh-base`、`@deepseek-ai/dsh-web-app` + 发布包 `dsh-ppt-workbench`）
- 插件：从最终冒烟包 `D:\PPT\p0\release-smoke-20261221e\ppt-effects-workbench-1.0.0.zip` 解压
- 服务：DSH web，`127.0.0.1:18660`，`--no-open`

没有改动当前运行中的 DSH profile；测试服务在验证后已停止，端口已确认释放。

## 结果

- 根页面：HTTP 200；页面 HTML 中出现 `dsh-ppt-workbench`，说明 DSH client 模块清单包含该插件。
- Host 路由 `GET /ppt-workbench/library/status`：HTTP 200，`ok=true`
  - 基础库 31 个效果
  - 用户库 0 个效果
  - 有效库 31 个效果
  - 基础/用户库路径指向本次临时三层库，而不是当前正式库
- `verify.ps1`（模拟 clean profile）：17 PASS / 3 WARN / 0 FAIL。
- 最终冒烟包重跑同样通过：HTTP 200、Host 路由 200、基础/有效库 31 个、HTML 包含插件 id。
- 权威摘要：`D:\PPT\p0\dsh-web-e2e-20261221\evidence-finale.json`（不含 token）。
- 1.1.0 试验候选复跑：隔离 DSH_HOME/USERPROFILE + web profile 加载 `release-candidate-1.1.0` 的插件，Host 路由 200，基础库 1.1.0、有效库 31 个，HTML 含插件 id；摘要 `evidence-candidate.json`。测试服务已停止。

## 这次端到端测试发现并修复的问题

### 1. Windows PowerShell 5.1 BOM

- 修复前：`install.ps1` 无 UTF-8 BOM 时 PowerShell 5.1 无法解析中文脚本；
- 修复前：安装器写出的 `ppt-effects-workbench.json` 带 BOM，Host/healthcheck 读不到路径和 Python 配置。
- 已修复：`install.ps1` 保留 BOM；配置无 BOM；Host/healthcheck 兼容旧 BOM。

### 2. 新装用户库为空目录

- 修复前：`install.ps1 -UseLayers` 只创建空的用户库目录，没有 `effect-catalog.json`；
- DSH 真实加载后 `/ppt-workbench/library/status` 返回 HTTP 400：
  `用户库目录不存在：...\user\effect-catalog.json`；
- 已修复：安装器初始化空用户目录 `effect-catalog.json`（`catalogVersion`、`generatedAt`、`effects: []`），再重建有效库；
- 重跑安装后同一路由返回 200，31 个基础效果正常。

## 尚未验证

- DSH Desktop 桌面壳、插件 UI 的真实渲染与点击（目前只验证了 Host、HTTP 路由和 HTML 中的插件 id）；
- 全新 Windows 机器；
- GitHub Release 更新、私有 token、正式 suite 联网更新；
- 外部 MCP 客户端；
- catalogVersion/previewRoot v2 迁移目标与执行界面。
