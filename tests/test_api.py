import subprocess
import sqlite3
import hashlib
from io import BytesIO
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from time import monotonic, sleep

from fastapi.testclient import TestClient

from clothosdb.api import create_app
from clothosdb.config import Settings
from clothosdb.db import Database


class FakeModel:
    name = "fake-kairos"
    version = "test-v1"

    def __init__(self):
        self.windows = []

    def describe_window(self, frames, start_ms, end_ms):
        self.windows.append((len(frames), start_ms, end_ms))
        return '{"summary":"A red screen appears in the video.","people":[],"objects":["screen"],"actions":[],"on_screen_text":[]}'

    def answer(self, frames, question):
        return f"The red screen appears at 0 seconds. ({len(frames)} frames observed)"


def video_bytes(tmp_path):
    target = tmp_path / "red.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
        "color=c=red:s=64x64:r=2:d=2", "-c:v", "mpeg4", str(target),
    ], check=True)
    return target.read_bytes()


def image_bytes(tmp_path):
    target = tmp_path / "red.png"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
        "color=c=red:s=64x64:d=1", "-frames:v", "1", str(target),
    ], check=True)
    return target.read_bytes()


def test_whole_video_index_search_and_query(tmp_path):
    model = FakeModel()
    app = create_app(Settings(data_dir=tmp_path / "db"), model=model, start_worker=False)
    with TestClient(app) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert page.headers["cache-control"] == "no-store"
        assert "clothoSDB" in page.text
        assert "/assets/style.css?v=" in page.text
        assert "/assets/app.js?v=" in page.text
        assert client.get("/assets/app.js").status_code == 200
        session = client.post("/v1/sessions", json={"title": "Demo"}).json()
        sid = session["id"]
        upload = client.post(
            f"/v1/sessions/{sid}/media",
            files={"file": ("red.mp4", BytesIO(video_bytes(tmp_path)), "video/mp4")},
        )
        assert upload.status_code == 201, upload.text
        chunk = upload.json()
        assert chunk["start_ms"] == 0
        assert 1900 <= chunk["end_ms"] <= 2100
        assert client.get(f"/v1/sessions/{sid}").json()["status"] == "open"
        assert client.get(chunk["media_url"]).status_code == 200
        assert client.get(f"/v1/chunks/{chunk['id']}/thumbnail?at_ms=0").headers["content-type"] == "image/jpeg"
        assert app.state.service.process_next_job()
        assert model.windows
        state = client.get(f"/v1/sessions/{sid}").json()
        assert state["searchable_until_ms"] == state["media_committed_until_ms"]
        hits = client.get("/v1/search", params={"query": "red", "session_id": sid}).json()["hits"]
        assert len(hits) == 1
        assert hits[0]["chunk_id"] == chunk["id"]
        assert hits[0]["payload"]["objects"] == ["screen"]
        result = client.post("/v1/query", json={"session_id": sid, "question": "red screen"})
        assert result.status_code == 200, result.text
        assert "red screen" in result.json()["answer"]
        assert result.json()["evidence"][0]["start_ms"] == 0
        assert client.get(f"/v1/sessions/{sid}/jobs").json()["jobs"][0]["state"] == "done"
        # An initialized session keeps growing, regardless of how its first media arrived.
        appended = client.post(
            f"/v1/sessions/{sid}/frames?expected_start_ms={chunk['end_ms']}",
            files={"file": ("next.png", BytesIO(image_bytes(tmp_path)), "image/png")},
        )
        assert appended.status_code == 201, appended.text
        assert appended.json()["start_ms"] == chunk["end_ms"]
        assert client.get(f"/v1/sessions/{sid}").json()["status"] == "open"
        assert app.state.service.process_next_job()
        state = client.get(f"/v1/sessions/{sid}").json()
        assert state["media_committed_until_ms"] == chunk["end_ms"] + 1000
        assert state["searchable_until_ms"] == state["media_committed_until_ms"]


def test_stream_append_idempotency_and_watermark(tmp_path):
    model = FakeModel()
    app = create_app(Settings(data_dir=tmp_path / "db"), model=model, start_worker=False)
    frame = image_bytes(tmp_path)
    with TestClient(app) as client:
        sid = client.post("/v1/sessions", json={"title": "Camera"}).json()["id"]
        first = client.post(
            f"/v1/sessions/{sid}/frames?expected_start_ms=0",
            headers={"Idempotency-Key": "frame-0"},
            files={"file": ("red.png", BytesIO(frame), "image/png")},
        )
        assert first.status_code == 201, first.text
        repeated = client.post(
            f"/v1/sessions/{sid}/frames?expected_start_ms=0",
            headers={"Idempotency-Key": "frame-0"},
            files={"file": ("red.png", BytesIO(frame), "image/png")},
        )
        assert repeated.json()["id"] == first.json()["id"]
        wrong = client.post(
            f"/v1/sessions/{sid}/frames?expected_start_ms=500",
            files={"file": ("red.png", BytesIO(frame), "image/png")},
        )
        assert wrong.status_code == 409
        second = client.post(
            f"/v1/sessions/{sid}/frames?expected_start_ms=1000",
            files={"file": ("red.png", BytesIO(frame), "image/png")},
        )
        assert second.status_code == 201, second.text
        assert client.get(f"/v1/sessions/{sid}").json()["searchable_until_ms"] == 0
        assert app.state.service.process_next_job()
        assert client.get(f"/v1/sessions/{sid}").json()["searchable_until_ms"] == 1000
        assert app.state.service.process_next_job()
        assert client.get(f"/v1/sessions/{sid}").json()["searchable_until_ms"] == 2000
        assert len(client.get(f"/v1/sessions/{sid}/chunks").json()["chunks"]) == 2
        assert client.post(f"/v1/sessions/{sid}/seal").json()["status"] == "sealed"
        assert client.post(
            f"/v1/sessions/{sid}/frames?expected_start_ms=2000",
            files={"file": ("red.png", BytesIO(frame), "image/png")},
        ).status_code == 409


def test_live_url_ingest_appends_to_existing_session(tmp_path):
    source = tmp_path / "red.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
        "color=c=red:s=64x64:r=2:d=12", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        str(source),
    ], check=True)
    handler = partial(SimpleHTTPRequestHandler, directory=str(tmp_path))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    app = create_app(Settings(data_dir=tmp_path / "db"), model=FakeModel(), start_worker=False)
    try:
        with TestClient(app) as client:
            sid = client.post("/v1/sessions", json={"title": "Live source"}).json()["id"]
            assert client.get(f"/v1/sessions/{sid}/live").json()["state"] == "idle"
            assert client.post(f"/v1/sessions/{sid}/live", json={"url": "file:///tmp/a.mp4"}).status_code == 422
            started = client.post(f"/v1/sessions/{sid}/live", json={
                "url": f"http://127.0.0.1:{server.server_port}/{source.name}"
            })
            assert started.status_code == 202, started.text
            deadline = monotonic() + 15
            while monotonic() < deadline:
                status = client.get(f"/v1/sessions/{sid}/live").json()
                if status["state"] in {"stopped", "failed"}:
                    break
                sleep(0.1)
            assert status["state"] == "stopped", status
            assert status["chunks_committed"] >= 2
            chunks = client.get(f"/v1/sessions/{sid}/chunks").json()["chunks"]
            assert len(chunks) == status["chunks_committed"]
            assert chunks[0]["start_ms"] == 0
            assert all(left["end_ms"] == right["start_ms"] for left, right in zip(chunks, chunks[1:]))
            assert client.get(chunks[0]["media_url"]).headers["content-type"].startswith("video/mp4")
            assert client.get(f"/v1/sessions/{sid}").json()["media_committed_until_ms"] > 0
            while app.state.service.process_next_job():
                pass
            assert client.get(f"/v1/sessions/{sid}").json()["searchable_until_ms"] > 0, repr(client.get(f"/v1/sessions/{sid}/jobs").json())
            assert client.post(f"/v1/sessions/{sid}/live/stop").status_code == 409
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_live_hls_source_can_be_stopped_without_sealing_session(tmp_path):
    playlist = tmp_path / "live.m3u8"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
        "color=c=red:s=64x64:r=2:d=30", "-c:v", "libx264", "-g", "20",
        "-sc_threshold", "0", "-f", "hls", "-hls_time", "10",
        "-hls_list_size", "0", str(playlist),
    ], check=True)
    playlist.write_text(playlist.read_text().replace("#EXT-X-ENDLIST", ""))
    handler = partial(SimpleHTTPRequestHandler, directory=str(tmp_path))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    app = create_app(Settings(data_dir=tmp_path / "db"), model=FakeModel(), start_worker=False)
    app.state.live_ingest.segment_seconds = 2
    try:
        with TestClient(app) as client:
            sid = client.post("/v1/sessions", json={"title": "HLS"}).json()["id"]
            assert client.post(f"/v1/sessions/{sid}/live", json={
                "url": f"http://127.0.0.1:{server.server_port}/{playlist.name}"
            }).status_code == 202
            deadline = monotonic() + 15
            while monotonic() < deadline:
                status = client.get(f"/v1/sessions/{sid}/live").json()
                if status["chunks_committed"] > 0 or status["state"] == "failed":
                    break
                sleep(0.1)
            assert status["state"] == "running" and status["chunks_committed"] > 0, status
            assert client.post(f"/v1/sessions/{sid}/media", files={
                "file": ("red.mp4", BytesIO(video_bytes(tmp_path)), "video/mp4")
            }).status_code == 409
            assert client.post(f"/v1/sessions/{sid}/seal").status_code == 409
            assert client.post(f"/v1/sessions/{sid}/live/stop").status_code == 200
            deadline = monotonic() + 10
            while monotonic() < deadline:
                status = client.get(f"/v1/sessions/{sid}/live").json()
                if status["state"] in {"stopped", "failed"}:
                    break
                sleep(0.1)
            assert status["state"] == "stopped", status
            assert client.get(f"/v1/sessions/{sid}").json()["status"] == "open"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_manual_annotation_without_model(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "db"), start_worker=False)
    with TestClient(app) as client:
        sid = client.post("/v1/sessions", json={"title": "Review"}).json()["id"]
        chunk = client.post(
            f"/v1/sessions/{sid}/frames?expected_start_ms=0",
            files={"file": ("red.png", BytesIO(image_bytes(tmp_path)), "image/png")},
        ).json()
        assert app.state.service.process_next_job()
        assert client.get(f"/v1/sessions/{sid}/jobs").json()["jobs"][0]["state"] == "blocked"
        annotation = client.post(f"/v1/sessions/{sid}/annotations", json={
            "chunk_id": chunk["id"], "start_ms": 0, "end_ms": 1000,
            "text": "红色画面",
        })
        assert annotation.status_code == 201
        assert len(client.get("/v1/search", params={"query": "红色"}).json()["hits"]) == 1
        assert client.post("/v1/query", json={"session_id": sid, "question": "什么颜色"}).status_code == 503


def test_long_upload_indexes_window_by_window(tmp_path):
    model = FakeModel()
    app = create_app(
        Settings(data_dir=tmp_path / "db", window_seconds=1), model=model, start_worker=False
    )
    with TestClient(app) as client:
        sid = client.post("/v1/sessions", json={"title": "Longer"}).json()["id"]
        upload = client.post(
            f"/v1/sessions/{sid}/media",
            files={"file": ("red.mp4", BytesIO(video_bytes(tmp_path)), "video/mp4")},
        )
        assert upload.status_code == 201
        assert len(client.get(f"/v1/sessions/{sid}/jobs").json()["jobs"]) == 2
        assert app.state.service.process_next_job()
        assert client.get(f"/v1/sessions/{sid}").json()["searchable_until_ms"] == 1000
        assert app.state.service.process_next_job()
        assert client.get(f"/v1/sessions/{sid}").json()["searchable_until_ms"] == 2000


def test_warmed_scene_cache_reused_after_session_append(tmp_path):
    model = FakeModel()
    source = tmp_path / "red.mp4"
    video = video_bytes(tmp_path)
    app = create_app(Settings(data_dir=tmp_path / "db"), model=model, start_worker=False)
    warmed = app.state.service.warm_file(source)
    assert warmed["windows"] == 1
    assert warmed["newly_cached"] == 1
    assert app.state.service.warm_file(source)["newly_cached"] == 0
    assert len(model.windows) == 1

    with TestClient(app) as client:
        assert client.get("/healthz").json()["display_model"] == "Kairos v2"
        sid = client.post("/v1/sessions", json={"title": "Append"}).json()["id"]
        frame = client.post(
            f"/v1/sessions/{sid}/frames?expected_start_ms=0",
            files={"file": ("red.png", BytesIO(image_bytes(tmp_path)), "image/png")},
        )
        assert frame.status_code == 201
        assert app.state.service.process_next_job()
        upload = client.post(
            f"/v1/sessions/{sid}/media?expected_start_ms=1000",
            files={"file": ("red.mp4", BytesIO(video), "video/mp4")},
        )
        assert upload.status_code == 201
        assert app.state.service.process_next_job()
        assert len(model.windows) == 2  # the appended video used the warm cache
        scenes = client.get(f"/v1/sessions/{sid}/artifacts").json()["artifacts"]
        assert scenes[-1]["start_ms"] == 1000
        assert scenes[-1]["end_ms"] == 3000
        assert scenes[-1]["model"] == "fake-kairos"  # real backend provenance stays intact


def test_storage_schema_version_and_legacy_database_name(tmp_path):
    old_data_dir = tmp_path / "old-db"
    data_dir = tmp_path / "db"
    legacy_path = old_data_dir / "clotosdb.sqlite3"
    legacy_db = Database(legacy_path)
    session = legacy_db.create_session("Before rename", {})
    content = video_bytes(tmp_path)
    digest = hashlib.sha256(content).hexdigest()
    old_media = old_data_dir / "media" / session["id"] / f"{digest}.mp4"
    old_media.parent.mkdir(parents=True)
    old_media.write_bytes(content)
    chunk = legacy_db.add_chunk(session["id"], str(old_media), "red.mp4", digest,
                                "video", 2000, 0, None)
    with sqlite3.connect(legacy_path) as con:
        con.execute("PRAGMA user_version=0")
    old_data_dir.rename(data_dir)
    legacy_path = data_dir / "clotosdb.sqlite3"

    app = create_app(Settings(data_dir=data_dir), start_worker=False)
    assert app.state.service.db.path == legacy_path
    assert app.state.service.db.get_session(session["id"])["title"] == "Before rename"
    assert app.state.service.db.get_chunk(chunk["id"])["path"] == str(data_dir / "media" / session["id"] / f"{digest}.mp4")
    with sqlite3.connect(legacy_path) as con:
        assert con.execute("PRAGMA user_version").fetchone()[0] == 3
        assert con.execute("SELECT path FROM chunks WHERE id=?", (chunk["id"],)).fetchone()[0] == f"media/{session['id']}/{digest}.mp4"


def test_workspaces_group_sessions_and_migrate_default(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "db"), start_worker=False)
    with TestClient(app) as client:
        workspaces = client.get("/v1/workspaces").json()["workspaces"]
        assert [item["id"] for item in workspaces] == ["default"]
        first = client.post("/v1/workspaces", json={"name": "Editorial"})
        second = client.post("/v1/workspaces", json={"name": "Review"})
        assert first.status_code == second.status_code == 201
        assert client.post("/v1/workspaces", json={"name": "editorial"}).status_code == 409
        a = client.post("/v1/sessions", json={"title": "Cut", "workspace_id": first.json()["id"]})
        b = client.post("/v1/sessions", json={"title": "Audit", "workspace_id": second.json()["id"]})
        assert a.status_code == b.status_code == 201
        assert client.post("/v1/sessions", json={"title": "Unknown", "workspace_id": "missing"}).status_code == 404
        listed = client.get("/v1/sessions", params={"workspace_id": first.json()["id"]}).json()["sessions"]
        assert [item["id"] for item in listed] == [a.json()["id"]]
        assert len(client.get("/v1/sessions").json()["sessions"]) == 2


def test_model_settings_saved_locally_without_returning_key(tmp_path):
    settings = Settings(data_dir=tmp_path / "db")
    app = create_app(settings, start_worker=False)
    with TestClient(app) as client:
        assert client.get("/v1/model-settings").json()["model_configured"] is False
        saved = client.put("/v1/model-settings", json={
            "provider": "qwen", "qwen_model": "qwen3.8-flash",
            "qwen_api_key": "test-secret-value",
        })
        assert saved.status_code == 200
        assert saved.json()["qwen_key_configured"] is True
        assert "test-secret-value" not in saved.text
        assert "test-secret-value" not in client.get("/v1/model-settings").text
        assert client.get("/healthz").json()["provider"] == "qwen"
    config_path = settings.data_dir / "model-settings.json"
    assert config_path.exists()
    assert config_path.stat().st_mode & 0o077 == 0
    restarted = create_app(settings, start_worker=False)
    assert restarted.state.service.model.name == "qwen3.8-flash"
    with TestClient(restarted) as client:
        cleared = client.put("/v1/model-settings", json={"clear_qwen_key": True})
        assert cleared.json()["qwen_key_configured"] is False
        assert cleared.json()["model_configured"] is False


def test_only_two_public_model_providers_and_fixed_kairos_v2(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "db"), start_worker=False)
    with TestClient(app) as client:
        assert client.get("/v1/model-settings").json()["provider"] == "qwen"
        assert client.put("/v1/model-settings", json={"provider": "auto"}).status_code == 422
        assert client.put("/v1/model-settings", json={"provider": "kairos"}).status_code == 422
        assert client.put("/v1/model-settings", json={
            "provider": "streamingtelligence",
            "kairos_url": "wss://streamingtelligence.com/mux?model=other",
        }).status_code == 422
        saved = client.put("/v1/model-settings", json={
            "provider": "streamingtelligence", "kairos_api_key": "test-secret-value",
        })
        assert saved.status_code == 200, saved.text
        assert saved.json()["provider"] == "streamingtelligence"
        assert saved.json()["streamingtelligence_model"] == "kairos-v2"
        assert client.get("/healthz").json()["provider"] == "streamingtelligence"
        assert client.get("/healthz").json()["model"] == "kairos-v2"
        assert "test-secret-value" not in saved.text

    legacy = create_app(Settings(data_dir=tmp_path / "legacy", model_provider="kairos",
                                 kairos_api_key="test-key"), start_worker=False)
    assert legacy.state.service.public_model_settings()["provider"] == "streamingtelligence"
    initial = create_app(Settings(data_dir=tmp_path / "legacy-auto", model_provider="auto",
                                  kairos_api_key="test-key"), start_worker=False)
    assert initial.state.service.public_model_settings()["provider"] == "streamingtelligence"
