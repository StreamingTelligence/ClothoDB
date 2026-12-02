# Storage format and time semantics

[简体中文](storage-format.zh-CN.md) · [Home](../README.md) · [Architecture](architecture.md)

**Status: internal disk format v3.** This document records what the current implementation writes. SQLite `PRAGMA user_version` is `3`. This is not yet a portable interchange format, and there is no export/import tool. A future physical layout may change while retaining the logical Session time semantics below.

## On-disk layout

The runtime directory defaults to `~/Library/Application Support/clothoSDB` on macOS and `$XDG_DATA_HOME/clothosdb` (or `~/.local/share/clothosdb`) on other Unix systems. `CLOTHOSDB_DATA_DIR` overrides it:

```text
<data_dir>/
  clothosdb.sqlite3                 # metadata, jobs, indexes, scene cache; SQLite WAL
  model-settings.json                # local model preferences and keys; mode 0600
  media/<session_id>/<sha256>.<extension>   # original uploaded bytes
  samples/<sha256>/00000001.jpg ...         # default 1 fps decoded frames
  samples/<sha256>/fps-<fps>/...            # non-default sampling rates
  previews/<chunk_id>-<second>.jpg          # thumbnail cache
  tmp/                              # temporary uploads
```

If the new SQLite file is absent, the service still opens an early `clotosdb.sqlite3` file. New `chunks.path` values are relative to the runtime directory. Early absolute paths are rebased when the expected hashed file exists under the current `media/` directory, so the whole runtime directory can be moved. Original files are stored per Session; uploading the same video into another Session stores another original copy. Samples and scene descriptions are shared by content hash and sampling configuration. The SQLite file **and** original media bytes are needed for a playable backup. Samples and previews can be regenerated.

## Logical records

| Record | Key fields | Meaning |
| --- | --- | --- |
| `workspaces` | ID, name, creation time | Project grouping; `default` receives earlier Sessions |
| `sessions` | ID, Workspace ID, status, committed/searchable watermarks, metadata | One persistent timeline; status is `open` or `sealed` |
| `chunks` | Session ID, sequence, half-open interval, media type, path, SHA-256, idempotency key | One committed upload; `path` is relative to the runtime directory |
| `jobs` | Chunk ID, interval, state, attempts | An analysis window; states are `queued`, `processing`, `blocked`, `failed`, `done` |
| `artifacts` | Session/chunk IDs, interval, kind, text, JSON payload, actual model/version | Scene or human annotation |
| `artifact_fts` | Artifact ID and text | Derived SQLite FTS5 index |
| `scene_cache` | File hash, chunk-local interval, model/version, FPS, prompt version | Reusable model description |

A scene payload has a string `summary`, string arrays `people`, `objects`, `actions`, and `on_screen_text`, and `raw_model_output`. An invalid model JSON result falls back to raw text as the summary and empty arrays. Human annotations have model `human`.

## Time and commit rules

- Every `*_ms` value is **source time relative to the Session start**, in milliseconds. Intervals are half-open: `[start_ms, end_ms)`. They are not UTC or camera capture times.
- The first chunk starts at zero; each later chunk starts at the previous end. `expected_start_ms` is an optimistic concurrency precondition. Gaps, overlapping tracks, and original file PTS are not represented.
- Video duration comes from the first video stream in FFprobe when available, otherwise the container duration. An image occupies exactly `1000 ms`. These intervals do not promise frame-accurate clipping.
- After media bytes are saved, one SQLite transaction commits the chunk, its jobs, and `media_committed_until_ms`. `searchable_until_ms` spans consecutive completed jobs from zero and can lag behind. A `done` job can have no scene artifact.
- Within one Session, the same `Idempotency-Key` plus the same SHA-256 returns the original chunk; a different hash conflicts. Without a key, each request is a new append.
- Scene cache keys include source SHA-256, **chunk-local** window start/end, actual model/version, sampling FPS, and prompt version. A cache entry is not persistent model memory.

## Compatibility boundary

`user_version=3` identifies the current SQLite schema, Workspace grouping, and relative media paths. Earlier unversioned databases run the existing migration and become version 3; a newer version is rejected. Tables and cache directory names are implementation details. The supported integration surface is the `/v1` API.

A future portable `clothoSDB.session.v1` export would need a format version, chunk order and source intervals, media hashes and relative blob paths, derived artifacts with model provenance, and explicit representation of capture time and stream gaps. That export format is **not implemented**; do not treat the runtime directory as a published interchange format.
