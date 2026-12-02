from __future__ import annotations

import shutil
import signal
import subprocess
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic, sleep
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from .db import ConflictError
from .media import MediaError


ACTIVE = {"starting", "running", "stopping"}


class LiveIngest:
    """Capture one network video source per open Session into appendable chunks."""

    def __init__(self, service, segment_seconds: int = 10):
        self.service = service
        self.segment_seconds = segment_seconds
        self._lock = Lock()
        self._sources: dict[str, dict] = {}

    def status(self, session_id: str) -> dict:
        self.service.db.get_session(session_id)
        with self._lock:
            source = self._sources.get(session_id)
            return self._public(source) if source else {"state": "idle", "chunks_committed": 0}

    def start(self, session_id: str, url: str) -> dict:
        session = self.service.db.get_session(session_id)
        if session["status"] != "open":
            raise ConflictError("sealed Session cannot receive a live source")
        url = url.strip()
        parsed = urlsplit(url)
        if parsed.scheme.lower() not in {"rtsp", "rtmp", "http", "https"} or not parsed.hostname:
            raise ValueError("live source must be an RTSP, RTMP, HTTP, or HTTPS video URL")
        if parsed.scheme.lower() in {"http", "https"} and not (
            parsed.path.lower().endswith((".m3u8", ".mp4", ".ts", ".m4v")) or
            "m3u8" in parsed.query.lower()
        ):
            raise ValueError("HTTP live source must be an HLS playlist or video URL")
        host = parsed.hostname
        if ":" in host:
            host = f"[{host}]"
        visible_url = urlunsplit((parsed.scheme, host +
                                (f":{parsed.port}" if parsed.port else ""),
                                parsed.path, "", ""))
        with self._lock:
            previous = self._sources.get(session_id)
            if previous and previous["state"] in ACTIVE:
                raise ConflictError("Session already has an active live source")
            source = {
                "id": uuid4().hex, "session_id": session_id, "url": url,
                "visible_url": visible_url, "state": "starting",
                "chunks_committed": 0, "error": None, "stop": Event(),
                "process": None, "thread": None,
            }
            self._sources[session_id] = source
            source["thread"] = Thread(target=self._run, args=(source,), daemon=True)
            source["thread"].start()
            return self._public(source)

    def stop(self, session_id: str) -> dict:
        self.service.db.get_session(session_id)
        with self._lock:
            source = self._sources.get(session_id)
            if not source or source["state"] not in ACTIVE:
                raise ConflictError("Session has no active live source")
            source["stop"].set()
            source["state"] = "stopping"
            return self._public(source)

    def is_active(self, session_id: str) -> bool:
        with self._lock:
            source = self._sources.get(session_id)
            return bool(source and source["state"] in ACTIVE)

    def close_all(self) -> None:
        with self._lock:
            sources = list(self._sources.values())
            for source in sources:
                if source["state"] in ACTIVE:
                    source["stop"].set()
        for source in sources:
            thread = source["thread"]
            if thread:
                thread.join(timeout=6)
            process = source["process"]
            if process and process.poll() is None:
                process.kill()
            if thread:
                thread.join(timeout=2)

    @staticmethod
    def _public(source: dict) -> dict:
        return {
            "id": source["id"], "state": source["state"],
            "source_url": source["visible_url"],
            "chunks_committed": source["chunks_committed"],
            "error": source["error"],
        }

    def _run(self, source: dict) -> None:
        directory = self.service.settings.data_dir / "live" / source["session_id"] / source["id"]
        directory.mkdir(parents=True, exist_ok=True)
        log_path = directory / "ffmpeg.log"
        process = None
        try:
            scheme = urlsplit(source["url"]).scheme.lower()
            command = ["ffmpeg", "-hide_banner", "-nostats", "-loglevel", "error", "-y"]
            if scheme == "rtsp":
                command += ["-rtsp_transport", "tcp"]
            command += [
                "-i", source["url"], "-map", "0:v:0", "-an",
                "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
                "-pix_fmt", "yuv420p", "-force_key_frames",
                f"expr:gte(t,n_forced*{self.segment_seconds})",
                "-f", "segment", "-segment_time", str(self.segment_seconds),
                "-reset_timestamps", "1", "-segment_format", "mp4",
                "-segment_format_options", "movflags=+faststart",
                str(directory / "chunk-%06d.mp4"),
            ]
            with log_path.open("wb") as log:
                process = subprocess.Popen(
                    command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log
                )
                with self._lock:
                    source["process"] = process
                    if not source["stop"].is_set():
                        source["state"] = "running"
                stop_sent_at = None
                ingested: set[Path] = set()
                while True:
                    if source["stop"].is_set() and stop_sent_at is None:
                        try:
                            process.send_signal(signal.SIGINT)
                        except OSError:
                            pass
                        stop_sent_at = monotonic()
                    if stop_sent_at is not None and monotonic() - stop_sent_at > 5 and process.poll() is None:
                        process.kill()
                    exited = process.poll() is not None
                    segments = sorted(directory.glob("chunk-*.mp4"))
                    ready = segments if exited else segments[:-1]
                    for path in ready:
                        if path in ingested:
                            continue
                        expected = self.service.db.get_session(source["session_id"])["media_committed_until_ms"]
                        try:
                            with path.open("rb") as stream:
                                self.service.ingest(
                                    source["session_id"], stream, path.name, "video",
                                    expected, f'live-{source["id"]}-{path.stem}',
                                )
                        except MediaError:
                            if source["stop"].is_set() and exited and path == segments[-1]:
                                path.unlink()
                                continue
                            raise
                        ingested.add(path)
                        path.unlink()
                        with self._lock:
                            source["chunks_committed"] += 1
                    if exited:
                        break
                    sleep(0.5)
                if process.returncode != 0 and not source["stop"].is_set():
                    message = log_path.read_text(errors="replace")[-1000:].strip()
                    raise RuntimeError(message or f"FFmpeg exited with code {process.returncode}")
                with self._lock:
                    source["state"] = "stopped"
        except Exception as exc:
            with self._lock:
                source["state"] = "failed"
                source["error"] = str(exc).replace(source["url"], source["visible_url"])[:1000]
        finally:
            if process and process.poll() is None:
                process.kill()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
            shutil.rmtree(directory, ignore_errors=True)
