# 外部 MCP 客户端验证（2026-12-21）

> 注：上半部分的本地独立 Node 客户端结果来自 1.0.0 时期；1.1.1 的 MCP Inspector 复测见文末。

## 方法

使用一个独立 Node 进程作为 MCP 客户端，通过 stdio 启动并连接：

```text
tools/mcp-server.mjs --stdio
```

这不是内部函数单测，而是独立的客户端进程与独立的 MCP 服务进程通信。

## 结果

- `initialize` 成功，服务名 `ppt-effects-workbench-mcp`，协议版本 `2024-11-05`
- `tools/list` 返回三个只读工具：
  - `library_status`
  - `list_effects`
  - `get_effect`
- `library_status` 成功：基础库 1.0.0 / 31 个效果、有效库 31 个、用户库 0 个
- `list_effects` 按关键词筛选成功
- `get_effect` 返回 recipe 与 spec
- 未配置网络 token，未调用写入工具

客户端输出在 `D:\PPT\p0\ui-acceptance-20261221\mcp-external-result.json`。

## 限制

- 这是本地独立客户端，不是 Claude Desktop / Cursor 等第三方 MCP 宿主。
- 服务按设计只读；写入类操作不在 MCP 工具内。
- 若要验证第三方客户端，需要安装对应客户端并给它配置 stdio 命令。

## MCP Inspector 第三方 CLI 复测（1.1.1）

- 客户端：`@modelcontextprotocol/inspector` **2.20.0**，使用 `--cli` 模式，通过 stdio 直接启动
  `node tools/mcp-server.mjs --stdio`；由 `npx` 下载运行，非本地自写客户端。
- `tools/list` 返回 3 个工具：`library_status`、`list_effects`、`get_effect`。
- `library_status`：基础库/有效库均为 **1.1.1**，基础库 31 个、用户库 0 个、有效库 31 个；
  base gitHead 为 `42e2f23`。
- `list_effects`（`query=19`, `limit=5`）：total 31、matched 4、returned 4（效果2/9/18/19），过滤生效。
- `get_effect`（`id=效果19`）：返回 effect 目录、recipe.md、spec.json 和两个版本；只读。
- 三次命令退出码均为 0；调用后当前用户库仍为 0、有效库仍为 31，没有写入。
- 日志：`D:\PPT\p0\mcp-inspector-tools-list-1.1.1.log`、
  `mcp-inspector-library-status-1.1.1.log`、`mcp-inspector-list-effects-1.1.1.log`、
  `mcp-inspector-get-effect-1.1.1.log`。
- 这仍是 MCP Inspector 外部客户端，**不是 Claude Desktop / Cursor 真实宿主**；真实宿主接入需要安装并登录对应客户端。
