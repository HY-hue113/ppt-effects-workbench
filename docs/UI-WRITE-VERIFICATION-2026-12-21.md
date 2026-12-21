# UI 写操作验收（2026-12-21，隔离 DSH web）

## 背景

- 当前 DSH Desktop 的 Host 启动于 15:25:52，而 `/ppt-workbench/authoring/delete` 路由在 16:21:34 才加入；
  客户端热更新显示新按钮，但旧 Host 对删除请求返回 **HTTP 405**。测试草稿未删除，真实库未变化。
- 按用户选择，改用 **隔离 DSH web profile + 新 Host**（已安装 1.1.1）完成写操作验收；
  未重启当前 DSH，未修改当前 DSH、真实用户库或基础库。

## 环境

- 插件：已安装的 1.1.1；
- 基础库 / 有效库 / 用户库：`D:\PPT\p0\acceptance-1.1.1-20261221\install\base|effective|user`（均为 1.1.1）；
- 工作区：隔离 `install\workspace`，复制 3 份验收作者草稿，另复制 1 份用于删除；
- 成品目录改为隔离 `install\desktop`。

## 通过的写操作

1. **删除作者草稿**：对新建测试草稿点击「删除作者草稿」→「确认删除草稿」；页面提示已删除，文件移入
   `free/authoring/.trash`，作者草稿 4 → 3。
2. **入库**：对「验收-效果19单版本-20261221」点击「查看并入库」→「入库」→「确认入库」；用户库出现
   `效果U-F30F42C7`，用户库 0 → 1，有效库 31 → 32。
3. **更新**：再次打开该草稿，点击「更新」→「确认更新」；ID 不变，用户库 `_backups` 生成 effect/preview 备份。
4. **覆盖基础效果**：对覆盖草稿在「覆盖基础效果」选择 `效果19 · 情景演绎（双版本）`，点击「覆盖」→「确认覆盖」；
   用户库新增 `效果19`、`baseOverride=true`，用户库 2 个、`baseOverrides=1`、有效库 32 个。

页面操作通过 Edge 调试协议点击实际 UI 按钮；清理测试用户效果使用 Host
`/ppt-workbench/user-effect/delete`，未绕过发布/删除路由做验收。

## 清理

- 删除隔离库中的两个测试用户效果后：用户库 0 个、`baseOverrides=0`、有效库 31 个；备份保留。
- 隔离 web 服务与测试 Edge 窗口已关闭；当前 DSH 仍在会话页。
- 当前工作区临时复制草稿（405 未删除）已移出工作区，保留在
  `D:\PPT\p0\ui-write-acceptance-1.1.1-20261221\current-test-draft-405-not-deleted`。

## 未覆盖

- 本次未启动作者学习会话（真实「学习模板」流程）。
- 用户效果删除：UI 没有单独的删除按钮，本次删除/清理使用 Host API。
- 当前 DSH Desktop 要验证删除作者草稿，需要重启以加载新 Host 路由；本次未重启。
- 全新 Windows 机器、第三方 MCP 主机、v2 迁移仍未完成。

## 证据

- 详细记录：`D:\PPT\p0\acceptance-1.1.1-20261221\UI写操作验收.md`
- 截图：`web-after-delete.png`、`web-after-publish.png`、`web-after-writes.png`
- 目录：`D:\PPT\p0\acceptance-1.1.1-20261221\`
