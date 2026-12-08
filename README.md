# ClothoDB

[StreamingTelligence Lab](https://streamingtelligence.com) · **English** / [简体中文](README.zh-CN.md) · [![CI](https://github.com/StreamingTelligence/ClothoDB/actions/workflows/ci.yml/badge.svg)](https://github.com/StreamingTelligence/ClothoDB/actions/workflows/ci.yml)

![Clotho spinning a blue thread that unfolds into a strip of film](docs/assets/clotho-cover.jpg)

**A video database for footage that keeps arriving.** Start a Session with a recording, append the next clip or connect a live feed. Each piece takes its place on one timeline. Search a note or ask about a scene, then use the returned time range and source media to review what happened.

The name comes from [Clotho](https://www.getty.edu/cona/CONAIconographyRecord.aspx?iconid=901002186), who spins the thread of life in Greek mythology. Here the thread is the Session. It stays open until you seal it. The 0.3.0 API uses the name `clothoSDB`, and the Python package is `clothosdb`.

[Watch the product demo (1:51)](https://streamingtelligence.com/products/clothodb#clothodb-demo) · [Run locally](#run-locally) · [Try a five-second Session](#try-a-five-second-session) · [HTTP guide](docs/http.md) · [Connect an MCP editor](docs/mcp.md)

## Run locally

Use Python 3.11 or newer and put `ffmpeg` and `ffprobe` on your PATH. The following commands start a single-user server on your machine.

```sh
git clone https://github.com/StreamingTelligence/ClothoDB.git
cd ClothoDB
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/uvicorn clothosdb.api:app --host 127.0.0.1 --port 8765
```

Open the [web workspace](http://127.0.0.1:8765/). Drop a video into the library to create a Session, then drop another into its detail view to extend it. The sidebar groups Sessions by Workspace. Interactive [API docs](http://127.0.0.1:8765/docs) run on the same server.

## Try a five-second Session

In a second terminal, run the example from the repository root. It generates its own footage with FFmpeg and works without a model key.

```sh
.venv/bin/python examples/first_session.py
```

The script writes two seconds of test footage followed by three seconds of color bars. It attaches a human note to the second clip and searches for `SMPTE`. The result covers **2–5 seconds on the Session timeline** and links to the original `bars.mp4` chunk. Open the printed Session link to see both clips and the note. Each run creates a new Session. [Read the example](examples/first_session.py)

![Local workspace showing the five-second Session, original media, timeline and timestamped annotation](docs/assets/session-workspace.png)

## Work with a growing timeline

| Task | How it works |
| --- | --- |
| Capture a live source | Connect RTSP, RTMP, HLS or an HTTP video URL. FFmpeg commits roughly ten seconds of video at a time. Stop capture to append a file or seal the Session. Reconnect the source after a server restart. |
| Follow indexing progress | `media_committed_until_ms` tracks stored media. `searchable_until_ms` tracks consecutive completed analysis windows from the start. A human annotation is searchable as soon as it is saved. |
| Find a moment | Text search spans scene descriptions and human annotations across Sessions, with optional Workspace and Session filters. Questions target one Session and return candidate intervals and playable source links. |
| Use an AI editor | The MCP bridge reads the same timeline, retrieves media links, appends local files and controls live capture over stdio or local Streamable HTTP. |

For automatic scene descriptions and visual questions, open **模型设置** (the settings button in the top bar) and choose StreamingTelligence `kairos-v2` or an image-capable Qwen model. Sampled frames go to the selected provider. By default a worker takes one frame per second in windows of up to 30 seconds within each chunk. Use the returned intervals to review the original footage when precise timing matters. With no key, analysis jobs show `blocked`. After adding a key, retry them from the Session page.

## Developer guide

| Read | Covers |
| --- | --- |
| [HTTP and model settings](docs/http.md) | Append preconditions, idempotency, live capture, search, questions and provider configuration |
| [Architecture](docs/architecture.md) | API, workers, scene cache, model adapters and current limits |
| [Storage and time](docs/storage-format.md) | Source-time intervals, SQLite records, media files and backups |
| [MCP integration](docs/mcp.md) | Editor configuration, tools and the Session resource |

This release uses SQLite and local files on one machine. Workspaces group media on that server and share model settings. The server has no account authentication. To run the repository tests, install the test dependencies and run pytest.

```sh
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python -m pytest -q
```

## License

The source code is available under the [Apache License 2.0](LICENSE). Access to hosted models and services is separate. Use of the StreamingTelligence name and mark as trademarks requires separate permission.
