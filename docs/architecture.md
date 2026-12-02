# Architecture

[简体中文](architecture.zh-CN.md) · [Home](../README.md) · [Storage format](storage-format.md)

clothoSDB treats a continuous video as a **durable, appendable, queryable Session**. A Workspace groups Sessions for one project. A file is one way to write to a Session; a live source can continue appending without declaring its end in advance. The current implementation is a single-machine prototype for media management, live clipping, long-video review, and AI editing foundations. See [MCP integration](mcp.md) for downstream AI clients.

## Design principles

1. **Time is the organizing axis.** Each committed chunk receives a continuous source-time interval. Scenes, questions, and annotations refer to that same timeline.
2. **Keep media separate from interpretation.** Original bytes remain playable evidence. Model outputs carry actual model/version provenance and can be recomputed; human annotations are retained separately.
3. **Expose two progress boundaries.** Media can be committed before asynchronous analysis finishes. `media_committed_until_ms` and `searchable_until_ms` make this visible.
4. **Keep the model behind an adapter.** Storage owns identity, ordering, jobs, and evidence. A model describes windows and answers questions. Future native Kairos long-video support can replace its adapter without changing Session IDs.
5. **State the evidence resolution.** Current evidence is an indexed candidate window and sampled frames, not a frame-accurate verification of every answer.

## Components

```text
Browser workspace / HTTP client / MCP editor
             │
             ▼
       FastAPI API ◄── MCP bridge
             │
             └────────► Service ──► SQLite
                         │          sessions, chunks, jobs,
                         │          artifacts, FTS, scene cache
                         ├───────► MediaStore (originals, samples, previews)
                         └───────► Qwen or StreamingTelligence adapter
             ▲               ▲
             └── result ◄── integrated worker loop
```

| Component | Responsibility | Source |
| --- | --- | --- |
| API and workspace | Workspaces, Sessions, model settings, search, query, playback, progress | [`api.py`](../clothosdb/api.py), [`web/`](../clothosdb/web/) |
| MCP bridge | Expose timeline, evidence, query, and writes to AI editors | [`mcp_server.py`](../clothosdb/mcp_server.py) |
| Service | Coordinate writes, jobs, cache, model calls, and evidence | [`service.py`](../clothosdb/service.py) |
| Database | SQLite transactions, job claiming, watermarks, FTS5 | [`db.py`](../clothosdb/db.py) |
| MediaStore | Validate and hash uploads; sample and thumbnail with FFmpeg | [`media.py`](../clothosdb/media.py) |
| LiveIngest | Pull RTSP/RTMP/HLS/HTTP video, segment it, and append to an open Session | [`live_ingest.py`](../clothosdb/live_ingest.py) |
| Model adapters | Qwen supports vision-language model IDs; StreamingTelligence currently uses `kairos-v2` | [`qwen.py`](../clothosdb/qwen.py), [`kairos.py`](../clothosdb/kairos.py) |

## Data paths

**Append:** The client uploads a video chunk or image, optionally with `Idempotency-Key` and `expected_start_ms`, or starts a server-side live source. LiveIngest uses FFmpeg to transcode the source into roughly 10-second H.264 MP4 chunks and submits each completed chunk through the same append path. The service validates and saves the bytes, then atomically records chunk order, interval, media watermark, and analysis jobs in SQLite. An image currently occupies one second; video duration comes from FFprobe. A Session remains open until explicitly sealed.

**Analyze:** Workers claim durable jobs. Each video chunk is split into 30-second windows by default and sampled at 1 fps. A model returns a scene description. The service stores structured fields, raw output, and actual model provenance. Finishing consecutive jobs advances the searchable watermark. Matching bytes and analysis parameters can reuse a cached scene result.

**Read:** `/v1/search` uses FTS5 and substring fallback over artifacts and human annotations, optionally across Sessions. `/v1/query` selects candidate chunks within one Session, samples timestamped frames, asks the selected model, and returns candidate evidence. It does not yet send a durable whole-Session model memory to Kairos.

## Current limits

An image stream produces one job per appended second today. Live capture state is in memory and is not resumed after a server restart. There is no automatic source reconnect. Long-running live sources need batching across chunks, durable model state/checkpoints, retry policy, and backpressure. The current Kairos adapter creates a temporary model session per request. Audio, semantic/hybrid retrieval, frame-accurate export, accounts, and distributed storage are future work.

Source time is distinct from capture wall time. The current format records a continuous timeline from zero, without capture timestamps, stream gaps, or synchronized tracks. See the [storage format](storage-format.md).
