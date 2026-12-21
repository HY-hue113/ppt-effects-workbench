# 外部 MCP 客户端验证（2026-12-21）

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
