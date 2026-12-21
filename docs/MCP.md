# MCP 只读服务

`tools/mcp-server.mjs` 是一个独立的 MCP stdio 服务，供 DSH 之外的 MCP 客户端读取当前 PPT 效果库。它不写文件、不发布效果、不联网。

## 工具

| 工具 | 作用 |
|---|---|
| `library_status` | 读取基础库/用户库/有效库版本、gitHead、效果数、生成时间和路径 |
| `list_effects` | 列出有效库效果，可按 query / group / kind / layer 过滤，limit 1–100 |
| `get_effect` | 按效果 ID 读取目录条目、`recipe.md` 和 `spec.json` |

当前没有写入工具。覆盖基础效果、入库、删除都要走 DSH 内工作台或 Host 工具。

## 启动

无参数时读取 `~/.dsh/ppt-effects-workbench.json` 的 `libraryRoot`、`baseLibraryRoot`、`userLibraryRoot`，并可用 `PPT_EFFECTS_LIB` 覆盖有效库。

```powershell
node tools\mcp-server.mjs
```

也可以显式指定路径：

```powershell
node tools\mcp-server.mjs `
  --library "D:\DSH效果库\ppt-effects-effective" `
  --base "D:\DSH效果库\ppt-effects-base" `
  --user "D:\DSH效果库\ppt-effects-user"
```

`--config` 可指定另一个工作台配置文件。启动诊断写 stderr，stdout 只走 MCP JSON-RPC。

## 外部客户端示例

通用 MCP stdio 配置示例：

```json
{
  "mcpServers": {
    "ppt-effects": {
      "command": "node",
      "args": ["D:/path/to/ppt-effects-workbench/tools/mcp-server.mjs"]
    }
  }
}
```

协议支持 `initialize`、`notifications/initialized`、`ping`、`tools/list`、`tools/call`，版本号默认回显客户端请求的 `protocolVersion`。

## 边界

- 只读；不会因为 MCP 调用改库、写预览或触发更新。
- 读取路径限制在有效库内；`recipe` / `spec` 路径越出有效库会被拒绝。
- 不从网络获取效果、Release 或 token。
- 已用独立本地 MCP 客户端进程验证协议和三个只读工具（2026-12-21）；第三方 MCP 宿主（Claude Desktop/Cursor 等）仍需单独接入验证。
