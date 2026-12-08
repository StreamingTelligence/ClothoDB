<h1 align="left"><img src="docs/assets/clothodb-lockup.svg" width="380" alt="ClothoDB"></h1>

<p><strong>A video database you can search while the footage is still coming in.</strong></p>
<p><strong>English</strong> · <a href="README.zh-CN.md">简体中文</a> · <a href="https://streamingtelligence.com/products/clothodb">Product page</a> · <a href="https://github.com/StreamingTelligence/ClothoDB/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/StreamingTelligence/ClothoDB/actions/workflows/ci.yml/badge.svg" align="middle"></a></p>

<p><img src="docs/assets/clotho-cover.jpg" width="900" alt="Clotho spins a blue thread that becomes a strip of film."></p>

The name comes from [Clotho](https://www.getty.edu/cona/CONAIconographyRecord.aspx?iconid=901002186), who spins the thread of life in Greek mythology. In ClothoDB the thread is the Session timeline.

<p>
  <a href="https://streamingtelligence.com"><img alt="Website" src="https://img.shields.io/badge/Website-streamingtelligence.com-111111?style=flat-square&amp;logo=googlechrome&amp;logoColor=white"></a>
  <a href="https://discord.gg/MpjcJE54dc"><img alt="Discord" src="https://img.shields.io/badge/Discord-Community-5865F2?style=flat-square&amp;logo=discord&amp;logoColor=white"></a>
  <a href="https://x.com/StreamingTLab"><img alt="X" src="https://img.shields.io/badge/X-%40StreamingTLab-000000?style=flat-square&amp;logo=x&amp;logoColor=white"></a>
</p>

## Demo

[![Play the ClothoDB product film on the website](https://streamingtelligence.com/assets/videos/clothodb/v1/poster.jpg)](https://streamingtelligence.com/products/clothodb#clothodb-demo)

[▶ Watch the film · 1:51](https://streamingtelligence.com/products/clothodb#clothodb-demo) — Follow a downhill rider’s helmet camera, then see how a highlight on the timeline leads back to the landing.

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

## Try a five-second Session

Append two clips to one **Session**: two seconds of test footage, then three seconds of color bars. Add the note `Signal check: SMPTE color bars appear.` to the second clip and search for `SMPTE`.

**The match spans 00:02–00:05. Open it and `bars.mp4` plays from its first frame.** The search result gives you the time in the whole recording and the source file for that interval.

Leave the server running. In a second terminal at the repository root, run the [five-second example](examples/first_session.py). It generates both clips, appends them to a new Session, adds the note and runs the search. No model key is needed.

```sh
.venv/bin/python examples/first_session.py
```

Look for these three lines in the output:

```text
test-pattern.mp4: [0, 2000) ms
bars.mp4: [2000, 5000) ms
Found: Signal check: SMPTE color bars appear. [2000, 5000) ms
```

Open the Session link printed by the script and select the SMPTE note under the timeline. The player selects the color bars and the Session clock reads 00:02 / 00:05.

![Workspace showing the original color bars, both timeline segments and the note at 00:02–00:05](docs/assets/session-workspace.png)

## Work with recordings

### Review a live feed while it records

Connect an RTSP, RTMP, HLS or HTTP video source to an open Session. FFmpeg commits roughly ten seconds at a time. Once a segment is saved, select it on the timeline to replay it while the next segment records. Stop capture to append a file from another camera, then seal the Session when all footage is in. Reconnect the live source after a server restart.

The Session shows separate progress for saved media and indexed scenes. You can play a new clip while its scene description is still processing. Human notes are searchable as soon as you save them. Search one Session, a Workspace or the whole library.

### Check the time range in a visual answer

Configure Kairos v2 or an image-capable Qwen model in the workspace toolbar. Ask a question about the current Session, such as “When did the rider land?” The model receives sampled frames. The evidence card beside the answer and its marker on the timeline open the same source clip, where you can check the exact landing time.

When search finds a match, the evidence identifies a candidate interval. Otherwise it identifies the clips that supplied the sampled frames. If a missing key left an analysis job `blocked`, add the key and retry the job from the Session page. [Model settings and evidence fields](docs/http.md)

### Retrieve the source clip from an editor

An MCP editor can connect over stdio or local Streamable HTTP and call `get_timeline` for a time range. In the five-second example, request `[2000, 5000)` milliseconds to find the color bars, then fetch the source file from the returned `download_url`. The same editor can append local files or start and stop a live capture. [MCP tools and setup](docs/mcp.md)

Start a **Session** with a recording. Append another clip or connect a live feed, and each segment gets a time range on the same timeline. Search a note or ask about a scene, then jump from the result to the original footage.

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
