<h1 align="center"><img src="docs/assets/clothodb-logo.png" width="56" height="56" align="middle" alt=""> ClothoDB</h1>

<p align="center"><strong>A video database you can search while the footage is still coming in.</strong></p>
<p align="center"><strong>English</strong> · <a href="README.zh-CN.md">简体中文</a> · <a href="https://streamingtelligence.com/products/clothodb">Product page</a> · <a href="https://github.com/StreamingTelligence/ClothoDB/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/StreamingTelligence/ClothoDB/actions/workflows/ci.yml/badge.svg" align="middle"></a></p>

<p align="center"><img src="docs/assets/clotho-cover.jpg" width="900" alt="Clotho spins a blue thread that becomes a strip of film."></p>

Start a **Session** with a recording. Append another clip or connect a live feed, and each segment gets a time range on the same timeline. Search a note or ask about a scene, then jump from the result to the original footage.

[Demo](#demo) · [Quick start](#run-locally) · [Five-second example](#try-a-five-second-session) · [Developer guides](#developer-guide)

## Demo

[![Play the ClothoDB product film on the website](https://streamingtelligence.com/assets/videos/clothodb/v1/poster.jpg)](https://streamingtelligence.com/products/clothodb#clothodb-demo)

[▶ Watch the film · 1:51](https://streamingtelligence.com/products/clothodb#clothodb-demo) — Follow a downhill rider’s helmet camera, then see how a highlight on the timeline leads back to the landing.

## What you can do

| Task | In ClothoDB |
| --- | --- |
| Record a live feed | Connect RTSP, RTMP, HLS or HTTP. FFmpeg writes roughly ten seconds at a time, so you can review earlier clips while capture continues. |
| Find a moment across recordings | Search scene descriptions and timestamped human notes across the library, or narrow the search to a Workspace or Session. Notes are searchable as soon as you save them. |
| Check a visual answer | Ask about one Session. Select a cited interval in the answer or on the timeline to play the same source clip. |
| Work from an AI editor | Use MCP to read the timeline, retrieve media links, append a local file or control live capture over stdio or local Streamable HTTP. |

## Run locally

Install **Python 3.11+** and put **ffmpeg** and **ffprobe** on your PATH. Capture, playback and note search work without a model key.

```sh
git clone https://github.com/StreamingTelligence/ClothoDB.git
cd ClothoDB
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/uvicorn clothosdb.api:app --host 127.0.0.1 --port 8765
```

Open the [local workspace](http://127.0.0.1:8765/). Drop a video into the library to start a Session, then drop a second one into its detail view to extend it. The same server provides [interactive API docs](http://127.0.0.1:8765/docs).

### Try a five-second Session

Keep the server running. From the repository root, open a second terminal and run the [example](examples/first_session.py). It generates its own footage.

```sh
.venv/bin/python examples/first_session.py
```

The script appends two seconds of test footage followed by three seconds of color bars, adds a note to the second clip, and searches for `SMPTE`. **The match is 00:02–00:05 on the Session timeline.** Open the printed Session link and select the note to play `bars.mp4` from its first frame.

![Workspace showing the original color bars, both timeline segments and the note at 00:02–00:05](docs/assets/session-workspace.png)

## How a Session works

- **Append and seal.** A Workspace groups related Sessions. Each Session stays open for new clips until you seal it. Stop live capture before appending a file or sealing the Session. Reconnect the live source after a server restart.
- **Store and index.** SQLite holds metadata and notes. Media files stay on the host. `media_committed_until_ms` marks the end of saved footage. `searchable_until_ms` marks how far indexing has advanced continuously from the start.
- **Analyze with a model.** For automatic scene descriptions and visual questions, open model settings in the workspace toolbar and choose Kairos v2 or an image-capable Qwen model. By default, the worker sends one frame per second in windows of up to 30 seconds per clip. Jobs waiting for a key show `blocked` and can be retried after configuration.

The name comes from [Clotho](https://www.getty.edu/cona/CONAIconographyRecord.aspx?iconid=901002186), who spins the thread of life in Greek mythology. In ClothoDB the thread is the Session timeline.

## Developer guide

| Guide | What you’ll find |
| --- | --- |
| [HTTP API and model settings](docs/http.md) | Append offsets, idempotency, live ingest, search, questions and provider configuration |
| [MCP integration](docs/mcp.md) | Editor setup, tools and Session resources |
| [Architecture](docs/architecture.md) | Workers, scene caching and model adapters |
| [Storage and time](docs/storage-format.md) | Source intervals, local files and backups |

The 0.3.0 API uses the name `clothoSDB`. The Python package is `clothosdb`. This release is a single-user local service. Workspaces share model settings and the server has no account authentication.

To run the tests, install the test dependencies in the same environment:

```sh
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python -m pytest -q
```

## License

ClothoDB is a [StreamingTelligence Lab](https://streamingtelligence.com) project licensed under [Apache 2.0](LICENSE). Hosted model access and use of the StreamingTelligence trademarks require separate permission.

## Star history

<p align="center">
  <a href="https://www.star-history.com/#StreamingTelligence/ClothoDB&amp;Date">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=StreamingTelligence/ClothoDB&amp;type=Date&amp;theme=dark">
      <img alt="ClothoDB GitHub stars over time" src="https://api.star-history.com/svg?repos=StreamingTelligence/ClothoDB&amp;type=Date">
    </picture>
  </a>
</p>
