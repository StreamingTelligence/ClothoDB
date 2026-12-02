# MCP 接入

[English](mcp.md) · [返回首页](../README.zh-CN.md) · [架构说明](architecture.zh-CN.md)

clothoSDB 使用 [MCP 官方 Python SDK](https://github.com/modelcontextprotocol/python-sdk) 提供独立的 MCP 服务。它通过本机 HTTP API 读写同一份 Workspace、Session、时间线与分析结果，供 AI 剪辑软件和其他 MCP 客户端调用。**先运行 clothoSDB API，再启动 MCP 服务。**

## 本机编辑器：stdio

在项目目录安装并启动 API：

```sh
.venv/bin/python -m pip install -e .
.venv/bin/uvicorn clothosdb.api:app --host 127.0.0.1 --port 8765
```

在支持 MCP 的编辑器中配置本机服务进程。下面的路径改成你机器上的项目绝对路径：

```json
{
  "mcpServers": {
    "clothosdb": {
      "command": "/absolute/path/to/clothoSDB/.venv/bin/python",
      "args": ["-m", "clothosdb.mcp_server"],
      "env": {"CLOTHOSDB_API_URL": "http://127.0.0.1:8765"}
    }
  }
}
```

也可直接运行 `.venv/bin/clothosdb-mcp`。stdio 进程通过标准输入输出与编辑器通信，不单独占用端口。

## 本机网络客户端：Streamable HTTP

另开终端运行：

```sh
.venv/bin/clothosdb-mcp --transport http --port 8776
```

MCP 地址为 `http://127.0.0.1:8776/mcp`；底层 API 默认仍为 `http://127.0.0.1:8765`。当前 API 没有账号鉴权，MCP HTTP 因此只绑定本机回环地址。

## 工具与资源

| MCP 工具 | 用途 |
| --- | --- |
| `list_workspaces`, `create_workspace` | 列出或创建项目空间 |
| `list_sessions`, `create_session`, `get_session` | 浏览、创建 Session，读取媒体和检索水位 |
| `get_timeline` | 按 `[start_ms, end_ms)` 读取片段和场景；片段提供 `download_url` |
| `search_media` | 在指定 Workspace、Session 或全部数据中搜索场景与人工标注 |
| `query_session` | 随时向一个 Session 提问，返回回答与候选时间证据 |
| `append_video_file`, `append_frame_file` | 从 MCP 进程所在机器读取文件并追加到 Session |
| `start_live_source`, `get_live_source`, `stop_live_source` | 控制网络直播源持续采集并写入开放的 Session |
| `retry_analysis`, `seal_session` | 重试分析任务或停止追加 |

资源模板 `clothosdb://session/{session_id}` 提供 Session 元数据。所有时间值均为 Session 起点之后的毫秒；`get_timeline` 返回的 `download_url` 指向本机 API，编辑器可据此取得原片。MCP 的工具返回结构化 JSON；媒体二进制数据仍通过 HTTP 内容接口获取。

模型密钥在网页顶部「模型设置」里配置，MCP 不接收或返回密钥。未配置模型时，Session 和时间线工具仍能工作；`query_session` 需要可用模型。MCP 目前是本机接入层，尚未提供远程鉴权、跨机器媒体 URL 或帧精确剪辑导出。
