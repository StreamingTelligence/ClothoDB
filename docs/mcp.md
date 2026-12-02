# MCP integration

[简体中文](mcp.zh-CN.md) · [Home](../README.md) · [Architecture](architecture.md)

clothoSDB uses the [official MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) to expose its Workspaces, Sessions, timeline, search, and query to AI editors. The MCP process calls the same local HTTP API as the web workspace. **Run the clothoSDB API first.**

## Local editor: stdio

Install and start the API in the project directory:

```sh
.venv/bin/python -m pip install -e .
.venv/bin/uvicorn clothosdb.api:app --host 127.0.0.1 --port 8765
```

Configure your MCP host with an absolute Python path appropriate for your machine:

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

The `.venv/bin/clothosdb-mcp` script is equivalent. Stdio is launched by the editor and does not listen on a port.

## Local network clients: Streamable HTTP

In another terminal:

```sh
.venv/bin/clothosdb-mcp --transport http --port 8776
```

Connect to `http://127.0.0.1:8776/mcp`. The backing API defaults to `http://127.0.0.1:8765`. Both are local-only in this version because the API has no account authentication.

## Tools and resource

| MCP tool | Purpose |
| --- | --- |
| `list_workspaces`, `create_workspace` | Browse or create project groupings |
| `list_sessions`, `create_session`, `get_session` | Browse and create Sessions; read commit/search watermarks |
| `get_timeline` | Read chunks and scenes in a half-open `[start_ms, end_ms)` range; chunks include `download_url` |
| `search_media` | Search indexed scenes and annotations across all or selected scopes |
| `query_session` | Ask about a Session at any time; receive an answer and candidate time evidence |
| `append_video_file`, `append_frame_file` | Append a file from the MCP process's own machine |
| `start_live_source`, `get_live_source`, `stop_live_source` | Control continuous capture of a network video source into an open Session |
| `retry_analysis`, `seal_session` | Requeue analysis or stop appends |

The `clothosdb://session/{session_id}` resource returns Session metadata. Times are milliseconds relative to Session start. Structured JSON is returned by tools; source media is downloaded separately from the HTTP `download_url`.

Configure model keys in the web workspace's model settings. MCP never receives or returns them. Without a model, timeline tools still work but `query_session` cannot answer. Remote authentication, cross-machine media URLs, and frame-accurate export are not yet implemented.
