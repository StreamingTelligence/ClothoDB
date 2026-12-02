<p align="center">
  <img src="clothosdb/web/streamingtelligence-mark-clean.png" alt="" width="64" align="middle">
  <strong>StreamingTelligence Lab</strong>
</p>

# clothoSDB

[简体中文](README.zh-CN.md) · [Architecture](docs/architecture.md) · [Storage format](docs/storage-format.md) · [MCP integration](docs/mcp.md)

clothoSDB is a first working version of a session-oriented video store. Every session is one durable, appendable timeline. It can be initialized with an existing video, a short chunk, or a frame, then continue growing through video chunks or timestamped frames. The service stores the original media, indexes time windows through a model adapter, and returns searchable, playable evidence. A session closes only when the client explicitly seals it.

The name comes from [Clotho](https://www.getty.edu/cona/CONAIconographyRecord.aspx?iconid=901002186), the spinner of the thread of life in Greek mythology. A Session is a media timeline that can keep growing through live append operations.

## Design principles

- **Workspace groups projects; Session carries time:** a file upload or live frame extends one durable timeline until explicitly sealed.
- **Media is the source of truth:** model analysis is a versioned, replaceable derivative with original bytes and time-linked evidence retained.
- **Write and search progress are distinct:** committed media and continuously indexed media have separate watermarks.
- **Model adapters are replaceable:** storage and query APIs do not depend on one VLM provider.
- **Evidence has a resolution:** current answers point to candidate windows sampled at 1 fps, not frame-accurate verification.

See the [architecture](docs/architecture.md) for component boundaries and [storage format](docs/storage-format.md) for the current internal disk layout and time semantics.

## Run locally

Requirements: Python 3.11+, FFmpeg/FFprobe on `PATH`.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/uvicorn clothosdb.api:app --host 127.0.0.1 --port 8765
```

Runtime data is stored outside the source directory by default: `~/Library/Application Support/clothoSDB` on macOS and `${XDG_DATA_HOME:-~/.local/share}/clothosdb` on other Unix systems. Set `CLOTHOSDB_DATA_DIR` to override this location.

Open the visual workspace at `http://127.0.0.1:8765/`. Drag a video into the library to create a session. Open a session and drag another video into the detail page, or use **追加视频**, to extend its timeline. Use **接入直播源** to enter an RTSP, RTMP, HLS, or HTTP video URL. The server captures it continuously into the same Session; the detail page shows capture state and committed chunks, and lets you stop capture. Upload progress, analysis jobs, searchable watermark, scene cards, video playback, and time-linked answers are shown in the workspace. The API documentation is at `http://127.0.0.1:8765/docs`.

Create and switch Workspaces in the sidebar. The model settings button offers two adapters: Qwen, with a freely entered model ID that must support image input, and StreamingTelligence, currently fixed to `kairos-v2`. Settings take effect immediately and are shared by all Workspaces on this local server. API keys are stored in `model-settings.json` inside the private runtime data directory and are never returned by the settings API. Previously blocked jobs can be retried from their Session page. Connect an AI editor through the [MCP server](docs/mcp.md).

After a page refresh, sessions that had already finished analysis before the refresh are hidden from the workspace list. In-progress sessions remain visible. This is a view preference only; session records and results remain available through the API.

The cache matches file SHA-256, chunk-relative window, model/version, sample FPS, and prompt version. Reuploading the same bytes into any session reuses scene analysis; source intervals are rebased to the new session timeline. Extracted frames are also shared by content hash. A different model or prompt uses a separate cache entry.

For existing environment-only setups, the initial choice is Qwen when `DASHSCOPE_API_KEY` is set, then StreamingTelligence when `STREAMINGTELLIGENCE_API_KEY` is set. Select explicitly with `CLOTHOSDB_MODEL_PROVIDER=qwen` or `CLOTHOSDB_MODEL_PROVIDER=streamingtelligence`; old `auto` and `kairos` values remain readable for local compatibility. Qwen defaults to `qwen3.8-flash` and the Beijing OpenAI-compatible endpoint; set `CLOTHOSDB_QWEN_MODEL` and `CLOTHOSDB_QWEN_BASE_URL` for another vision-language model or region. The Qwen adapter sends image frames and requests streamed output without forcing a thinking mode. [Model Studio's vision documentation](https://help.aliyun.com/en/model-studio/qwen-vl-compatible-with-openai) describes the compatible models and endpoint. These environment variables provide initial settings; changes saved through the web workspace take effect immediately. Two analysis workers run concurrently by default; use `CLOTHOSDB_WORKERS` (1–4) to adjust this. The workspace displays **Kairos v2** as the product's analysis engine; the actual backend model remains in artifact provenance and `/healthz`. Keys are read from environment variables or the private server-side settings file and are never returned to the browser. Without a model key, media storage and human annotations work; indexing jobs show `blocked`, and `/v1/query` returns 503. After configuring a key, use the workspace retry button or call `/v1/sessions/{id}/index/retry`.

### Create, initialize, and query a session

```bash
curl -s -X POST http://127.0.0.1:8765/v1/sessions \
  -H 'Content-Type: application/json' \
  -d '{"title":"Demo session"}'

# Copy the returned id into SESSION_ID.
curl -s -X POST "http://127.0.0.1:8765/v1/sessions/$SESSION_ID/media?expected_start_ms=0" \
  -H 'Idempotency-Key: initial-video' -F 'file=@initial.mp4'

curl -s "http://127.0.0.1:8765/v1/sessions/$SESSION_ID/jobs"
curl -s "http://127.0.0.1:8765/v1/search?query=red%20car&session_id=$SESSION_ID"
curl -s -X POST http://127.0.0.1:8765/v1/query \
  -H 'Content-Type: application/json' \
  -d "{\"session_id\":\"$SESSION_ID\",\"question\":\"When does the red car appear?\"}"
```

### Continue the same session

The `/media` and `/chunks` routes both append a video file. Use either route after initialization; `/frames` appends one image representing one second of source time in this version. `expected_start_ms` is a precondition that prevents a retry or delayed producer from silently changing the timeline. Read `media_committed_until_ms` from the session before choosing the next start time.

```bash
curl -s -X POST "http://127.0.0.1:8765/v1/sessions/$SESSION_ID/chunks?expected_start_ms=100000" \
  -H 'Idempotency-Key: next-video' -F 'file=@next-segment.mp4'

curl -s -X POST "http://127.0.0.1:8765/v1/sessions/$SESSION_ID/frames?expected_start_ms=105000" \
  -H 'Idempotency-Key: next-frame' -F 'file=@next-frame.jpg'
```

The example start times assume the initial file is exactly 100 seconds and the next segment exactly 5 seconds. In real use, take the committed end time from the preceding response. To end the session, call `POST /v1/sessions/{id}/seal`.

To have the server pull a continuous source into this same open Session, use the local live source API. Stop the source before manually appending another file or sealing the Session. The source may also finish by itself; the Session stays open.

```bash
curl -s -X POST "http://127.0.0.1:8765/v1/sessions/$SESSION_ID/live" \
  -H 'Content-Type: application/json' \
  -d '{"url":"rtsp://camera.example/live"}'
curl -s "http://127.0.0.1:8765/v1/sessions/$SESSION_ID/live"
curl -s -X POST "http://127.0.0.1:8765/v1/sessions/$SESSION_ID/live/stop"
```

The session reports:

- `media_committed_until_ms`: latest source time safely stored;
- `searchable_until_ms`: latest continuous source time successfully indexed by the selected analysis adapter.

For external ASR, review, or editorial notes, use `POST /v1/sessions/{id}/annotations` with `chunk_id`, `start_ms`, `end_ms`, and `text`. Search includes these annotations.

## How the first version works

1. Uploads are validated with FFprobe, stored by content hash, and appended to a SQLite session timeline.
2. A durable job is created for each 30-second analysis window. The integrated worker resumes unfinished jobs after restart; failed jobs can be retried explicitly.
3. FFmpeg extracts one JPEG per second. The selected visual model receives timestamped frames and returns a scene description for each window. clothoSDB requests a JSON scene record with a summary, people, objects, actions, and on-screen text; it retains the raw response if the model returns plain text.
4. Structured records and human annotations are stored with source intervals and model versions. SQLite FTS5 plus a Unicode substring fallback supplies candidate retrieval. `/v1/query` sends relevant sampled frames to the selected model for an answer and returns the indexed candidate intervals as evidence.

The model calls are isolated in `clothosdb/kairos.py` and `clothosdb/qwen.py`. The Qwen adapter uses the official OpenAI-compatible chat completion interface and local timestamped JPEG samples. When the native Kairos long-video upload and durable model-memory API become available, its adapter can ingest the whole asset once and reuse its memory for subsequent queries. The session, media, job, and search APIs can stay stable.

## Current boundaries

This version runs on one machine and binds locally by default. It has no account authentication or tenant isolation. It accepts whole video files, pushed video/image chunks, and server-pulled RTSP/RTMP/HLS/HTTP video sources. FFmpeg transcodes live sources into H.264 MP4 chunks roughly every 10 seconds. Capture state is held in the server process; after a restart, reconnect the source. There is no automatic reconnect or backpressure yet. The current Kairos adapter sends sampled frames, so native audio analysis, persistent Kairos memory, cross-session model reasoning, and frame-accurate clip export are not implemented yet. Indexed evidence is a candidate time window, and `sampling_capped` tells callers when a long query was downsampled.

Run the integration tests with `.venv/bin/pytest -q`.

## License

clothoSDB source code is licensed under the [Apache License 2.0](LICENSE). This license covers the code in this repository; it does not grant access to the Kairos model or hosted service. The StreamingTelligence name and mark are not licensed for trademark use.
