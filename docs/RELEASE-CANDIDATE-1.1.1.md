# 1.1.1 试验候选（安装器修复，2026-12-21）

## 定位

- **试验候选 / 预发布**，不是稳定正式版；
- 修复 `v1.1.0` pre-release 的安装器依赖名错误：pip 包名应为 `skia-pathops`（导入名仍是 `pathops`）；
- **`v1.1.0` pre-release 请勿使用**；本版为替代候选；
- 仓库保持公开，普通用户不需要 GitHub token；更新弹窗不显示 token 设置入口。

## 版本

- 插件：`1.1.1`
- 基础库快照 / 有效库：`1.1.1`（效果内容与 31 个效果不变）
- 套件：`1.1.1`
- `ppt-master`：`6.7.3`
- 原效果库：`1.1.1`（提交 `1e5a9e0`；catalog gitHead `c826ed3`）
- 基础库快照 gitHead：`42e2f23`
- 候选目录：`D:\PPT\p0\release-candidate-1.1.1\`

## 本版修复

- `install.ps1` 的 pip 参数 `pathops` → `skia-pathops`；
- README / License 审计中的 pip 包名同步修正；导入名保持 `pathops`；
- `tools/test_release.mjs` 增加 pip 包名回归断言；
- 插件、基础库/有效库、原效果库、套件统一到 `1.1.1`，避免在线检查用基础库版本与套件版本比较时产生重复更新提示。

## 已构建资产

```text
ppt-effects-workbench-1.1.1.zip
ppt-effects-library-core-1.1.1.zip
ppt-effects-library-full-1.1.1.zip
ppt-effects-previews-1.1.1.zip
ppt-master-6.7.3.zip
dsh-ppt-suite-1.1.1.zip
release.json
RELEASE_NOTES_v1.1.1.md
```

6 个 manifest 资产（plugin、library core/full、previews、skill、suite）的 SHA-256 与 `release.json` 一致；plugin/suite 的 `install.ps1`、`verify.ps1` 保留 UTF-8 BOM；插件包名为 `dsh-ppt-workbench`、版本 `1.1.1`；library full 为 1.1.1；suite 组件齐全。

## 验证

- 质量门自动项 23 项全过；
- **全新隔离安装（Windows PowerShell 5.1、`-UseLayers`、不跳过 Python 依赖）成功**；pip 识别 `skia-pathops 0.9.2`；
- 模拟 clean DSH desktop profile 的 `verify.ps1`：**17 PASS / 3 WARN / 0 FAIL**；
- 隔离库 suite 更新 `1.1.0 → 1.1.1` 成功，有效库 31 个效果，用户库 0 个；
- 隔离 DSH web UI 写操作通过：删除作者草稿、单版本入库、同 ID 更新（生成备份）、覆盖基础效果 19；清理后用户库 0、有效库 31。当前 DSH Desktop Host 因启动早于删除路由返回 405，隔离新 Host 通过；
- 第三方 MCP 客户端：MCP Inspector 2.20.0 CLI 通过 stdio 调用 `tools/list`、`library_status`、`list_effects`、`get_effect`（基础/有效库 1.1.1、31 个效果，只读，无写入）；
- 真实作者学习会话：效果16 模板 → 新会话（完全权限）→ 作者草稿 + 预览 → 用户确认 → `publish_user_effect` 发布 → 清理；测试效果 `效果U-E56D9644` 已删除，当前用户库 0、有效库 31。
- 隔离本地 suite 更新/回滚：1.1.1→1.1.0、1.1.0→1.1.1、再次回滚 1.1.1→1.1.0 均通过；`test_library_update` 的失败自动回滚通过；
- v1.1.1 安装日志与 verify 日志在 `D:\PPT\p0\acceptance-1.1.1-20261221\`；
- v1.1.0 pre-release 的隔离验收失败记录在 `D:\PPT\p0\acceptance-1.1.0-20261221\验收记录.md`。

## GitHub 发布状态

- 已推送 `main` 与 tag `v1.1.1`（tag 指向 `f06d258`）。
- GitHub Release：**pre-release**，标题「v1.1.1 试验候选版（安装器修复）」：
  https://github.com/HY-hue113/ppt-effects-workbench/releases/tag/v1.1.1
- 8 个资产；`release.json` 中 6 个 manifest 资产的 SHA-256 与 GitHub 实际 digest 全部一致。
- `/releases/latest` 仍返回缺少 suite 的 v1.0.0；v1.1.1 需验收后转正，在线更新才会走通。
- v1.1.0 pre-release 保留用于追溯，已在页面标注安装器问题并指向 v1.1.1；不要使用。

## 尚未完成

- 全新 Windows 机器完整安装；
- 公开 GitHub `/latest` 正式更新与回滚（待 1.1.1 转正后验证）；
- Claude Desktop / Cursor 真实 MCP 宿主接入（MCP Inspector 外部客户端已通过）；
- 迁移 v2 目标。

## 源库版本

原效果库与基础库快照均为 1.1.1；`source-sync` 不会再因原库版本较低而拒绝同步。基础库快照的 generatedAt 与 gitHead（42e2f23）保留快照时的值，原库目录的 gitHead（c826ed3）随重建更新。
