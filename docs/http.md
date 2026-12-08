# HTTP guide

[简体中文](http.zh-CN.md) · [Repository home](../README.md) · [MCP integration](mcp.md)

Start the server as described in the README. Run the shell examples in one terminal from the repository root. Supply your own `initial.mp4`, `next.mp4` and `frame.jpg` for the upload examples, or try the [self-contained example](../examples/first_session.py). The server exposes the request and response schemas at [/docs](http://127.0.0.1:8765/docs).

## Create and extend a Session

Create a Session in the default Workspace, then upload the first video. The upload returns the chunk’s ID, start, end and `media_url`. All times are milliseconds from the start of the Session.

```sh
API=http://127.0.0.1:8765
SID=$(curl -fsS "$API/v1/sessions" -H 'Content-Type: application/json' \
  -d '{"title":"Review session"}' | .venv/bin/python -c 'import json,sys; print(json.load(sys.stdin)["id"])')
SESSION="$API/v1/sessions/$SID"
curl -fsS "$SESSION/media?expected_start_ms=0" \
  -H 'Idempotency-Key: initial-video' -F 'file=@initial.mp4'
```

Both `/media` and `/chunks` append videos. Take the next start time from the last chunk’s `end_ms`, or read the current committed position from the Session. If another writer has moved it, the server responds with HTTP 409. A repeat upload with the same key and bytes returns the original chunk within that Session.

```sh
committed_end() {
  curl -fsS "$SESSION" | .venv/bin/python -c 'import json,sys; print(json.load(sys.stdin)["media_committed_until_ms"])'
}
curl -fsS "$SESSION/chunks?expected_start_ms=$(committed_end)" \
  -H 'Idempotency-Key: second-video' -F 'file=@next.mp4'
curl -fsS "$SESSION/frames?expected_start_ms=$(committed_end)" \
  -H 'Idempotency-Key: first-frame' -F 'file=@frame.jpg'
```

An appended image occupies one second and requires `expected_start_ms`. Seal the Session with `POST /v1/sessions/{id}/seal` when all media has arrived.

## Connect a live source

From the same machine, replace the sample address with a reachable source. The task starts in the background. Check the state and number of committed chunks, then request a stop when you have the footage you need.

```sh
curl -fsS "$SESSION/live" -H 'Content-Type: application/json' \
  -d '{"url":"rtsp://camera.example/live"}'
curl -fsS "$SESSION/live"
curl -fsS -X POST "$SESSION/live/stop"
```

Wait for capture to finish before appending files or sealing. Stopping capture leaves the Session open. Capture state lives in the server process. Reconnect the source after a restart.

## Search and ask questions

`GET /v1/search` searches scene text and human annotations. Supply `session_id` or `workspace_id` to narrow the results. A hit includes its Session, chunk, source-time interval and media URL. To index an editorial or transcript note, post `chunk_id`, `start_ms`, `end_ms` and `text` to `$SESSION/annotations`. The interval must fall inside that chunk.

```sh
curl -fsS -G "$API/v1/search" --data-urlencode 'query=red car' --data-urlencode "session_id=$SID"
curl -fsS "$SESSION/jobs"
curl -fsS "$API/v1/query" -H 'Content-Type: application/json' \
  -d "{\"session_id\":\"$SID\",\"question\":\"When does the red car appear?\"}"
```

Visual questions require a configured model. The answer includes intervals drawn from indexed candidates (`indexed_candidate`) or, if search finds none, the chunks that supplied frames (`sampled_context`). A question uses up to 120 frames by default. `sampling_capped` indicates downsampling. Use the source links to check the answer.

## Configure analysis and storage

| Setting | Effect |
| --- | --- |
| `CLOTHOSDB_MODEL_PROVIDER` | Choose `qwen` or `streamingtelligence`. On a fresh installation with both keys in the environment, Qwen is selected first. |
| `DASHSCOPE_API_KEY` | Enables the Qwen adapter. The default model is `qwen3.8-flash` at the Beijing endpoint. Set `CLOTHOSDB_QWEN_MODEL` and `CLOTHOSDB_QWEN_BASE_URL` for a different image-capable model or region. |
| `STREAMINGTELLIGENCE_API_KEY` | Enables the StreamingTelligence adapter, which uses `kairos-v2`. |
| `CLOTHOSDB_WORKERS` | Concurrent analysis workers, from 1 to 4. The default is 2. |
| `CLOTHOSDB_DATA_DIR` | Overrides the runtime directory for SQLite, media, cached frames and private settings. See [storage format](storage-format.md) for platform defaults and backups. |

Settings saved in the web workspace take effect immediately across Workspaces. Keys are stored in the private runtime directory’s `model-settings.json`. The settings API returns configuration status and omits key values. The workspace displays “Kairos v2” when an adapter is configured. Check `/healthz` for the active provider and model, and each artifact for the model that produced it. Qwen model availability depends on region and account. [Model Studio vision guide](https://help.aliyun.com/en/model-studio/qwen-vl-compatible-with-openai)

If a job was blocked before a key was configured, call `POST /v1/sessions/{id}/index/retry` or use the Session’s retry button. Reloading the workspace hides previously completed Sessions from the library view. Saved Session links and the API still open them.
