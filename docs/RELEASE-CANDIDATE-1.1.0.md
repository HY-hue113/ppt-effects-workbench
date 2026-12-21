# 1.1.0 试验候选（2026-12-21）

> ⚠️ 已废弃：本版本 pre-release 的安装器把 pip 包名写成了 `pathops`（实际应为 `skia-pathops`），真实全新安装会中断。请使用 1.1.1 pre-release。

## 定位

- **试验候选 / 预发布**，不是稳定正式版；
- 仓库保持公开，普通用户不需要 GitHub token；
- 更新弹窗的 GitHub token 设置入口已移除；底层凭据/环境变量支持仍保留，但不作为公开流程；
- 基础库快照 `library.version` 已同步到 `1.1.0`（效果内容和 31 个效果不变），避免在线更新版本判断在更新后反复提示。

## 版本

- 插件：`1.1.0`
- 基础库 / 有效库：`1.1.0`
- 套件：`1.1.0`
- `ppt-master`：`6.7.3`
- 候选目录：`D:\PPT\p0\release-candidate-1.1.0\`

## 已构建资产

```text
ppt-effects-workbench-1.1.0.zip
ppt-effects-library-core-1.1.0.zip
ppt-effects-library-full-1.1.0.zip
ppt-effects-previews-1.1.0.zip
ppt-master-6.7.3.zip
dsh-ppt-suite-1.1.0.zip
release.json
RELEASE_NOTES_v1.1.0.md
```

6 个资产 SHA-256 均与 `release.json` 一致；plugin/suite 内的 `install.ps1`、`verify.ps1` 保留 UTF-8 BOM；package 名称为 `dsh-ppt-workbench`、版本 `1.1.0`；library full 为 1.1.0；suite 组件齐全。

## GitHub 发布状态

- 已推送到 `HY-hue113/ppt-effects-workbench`：Release 源码点 tag `v1.1.0` = `a02c27e`；后续发布记录文档会让 `main` 继续前进。
- GitHub Release：**pre-release**，标题「v1.1.0 试验候选版」
  - https://github.com/HY-hue113/ppt-effects-workbench/releases/tag/v1.1.0
  - 8 个资产，`release.json` 中 6 个资产的 SHA-256 与 GitHub 上实际 digest 全部一致。
- 因为是 pre-release，`/releases/latest` 仍返回 v1.0.0；旧稳定版缺 suite，在线检查仍会失败。测试者需手动下载 v1.1.0；验收通过后再把 v1.1.0 转为正式 Release。

## 已做验证

- 质量门 23 项通过；
- 本地 suite 更新测试：隔离的基础库从 `1.0.0` 更新到 `1.1.0`，base/effective 均到 1.1.0，有效库 31 个；
- 安装器 BOM、空用户库初始化已在前面验证；
- 真实 DSH web profile 加载、Desktop 目标 UI 流程、本地外部 MCP 客户端均已验证（见对应记录）。
- 1.1.0 候选用隔离 DSH web profile 复跑：Host 路由 200，基础/有效库 1.1.0、31 个效果。

## 尚未完成 / 注意

- 1.1.0 尚未提升为 `/releases/latest`，因此公开在线检查暂不会看到它；
- 尚未在全新 Windows 机器完整安装；
- 尚未验收 UI 写操作（入库/覆盖/删除/更新/作者会话）和正式更新回滚；
- 第三方 MCP 主机（Claude Desktop/Cursor 等）未接入；
- 迁移 v2 目标未定。

## 源库版本

原效果库仓库 `D:\DSH效果库\ppt-effects` 已对齐到 1.1.0（提交 `c826ed3`；effect-catalog 的 gitHead 为 `1e9069d`）。基础库快照也是 1.1.0（gitHead `42e2f23`）；两边 effects 和 notes 一致，只有 generatedAt / gitHead 差异，`source-sync` 不会再因原库版本较低而拒绝同步。
