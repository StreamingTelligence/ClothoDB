from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
from threading import Lock
from pathlib import Path

from .config import Settings


VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".ts", ".m4v"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}


class MediaError(ValueError):
    pass


def _run(args: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, capture_output=True, text=True, check=True, timeout=3600)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise MediaError(str(exc.stderr if isinstance(exc, subprocess.CalledProcessError) else exc)) from exc


def probe_video(path: Path) -> int:
    result = _run([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=codec_type,duration:format=duration", "-of", "json", str(path),
    ])
    try:
        info = json.loads(result.stdout)
        if not info.get("streams"):
            raise MediaError("file has no video stream")
        video_duration = info["streams"][0].get("duration")
        duration = float(video_duration if video_duration not in (None, "N/A")
                         else info["format"]["duration"])
    except (KeyError, ValueError, TypeError) as exc:
        raise MediaError("could not determine video duration") from exc
    if duration <= 0:
        raise MediaError("video duration must be positive")
    return max(1, round(duration * 1000))


class MediaStore:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.root = settings.data_dir
        self._samples_lock = Lock()
        for sub in ("media", "samples", "tmp"):
            (self.root / sub).mkdir(parents=True, exist_ok=True)

    def save(self, sid: str, stream, filename: str, expected_type: str) -> tuple[Path, str, int]:
        name = Path(filename or "upload").name
        suffix = Path(name).suffix.lower()
        allowed = VIDEO_EXTENSIONS if expected_type == "video" else IMAGE_EXTENSIONS
        if suffix not in allowed:
            raise MediaError(f"unsupported {expected_type} extension: {suffix or '(none)'}")
        fd, tmp_name = tempfile.mkstemp(dir=self.root / "tmp", suffix=suffix)
        tmp = Path(tmp_name)
        digest = hashlib.sha256()
        total = 0
        try:
            with os.fdopen(fd, "wb") as output:
                while data := stream.read(1024 * 1024):
                    total += len(data)
                    if total > self.settings.max_upload_bytes:
                        raise MediaError("upload exceeds configured limit")
                    digest.update(data)
                    output.write(data)
            if total == 0:
                raise MediaError("empty upload")
            if expected_type == "video":
                duration_ms = probe_video(tmp)
            else:
                _run(["ffmpeg", "-v", "error", "-i", str(tmp), "-frames:v", "1", "-f", "null", "-"])
                duration_ms = 1000
            final_dir = self.root / "media" / sid
            final_dir.mkdir(parents=True, exist_ok=True)
            final = final_dir / f"{digest.hexdigest()}{suffix}"
            if final.exists():
                tmp.unlink()
            else:
                os.replace(tmp, final)
            return final, digest.hexdigest(), duration_ms
        finally:
            tmp.unlink(missing_ok=True)

    def extract_frames(self, chunk: dict) -> list[tuple[int, Path]]:
        # A content-addressed directory lets a warm-up and later sessions share
        # the same decoded frames. The lock prevents parallel workers from
        # observing a half-written extraction.
        with self._samples_lock:
            sample_dir = self.root / "samples" / chunk.get("sha256", chunk["id"])
            if self.settings.sample_fps != 1:
                sample_dir /= f"fps-{self.settings.sample_fps}"
            sample_dir.mkdir(parents=True, exist_ok=True)
            path = Path(chunk["path"])
            if chunk["media_type"] == "image":
                target = sample_dir / "00000001.jpg"
                if not target.exists():
                    _run(["ffmpeg", "-y", "-v", "error", "-i", str(path),
                          "-frames:v", "1", "-vf", "scale=640:-2", str(target)])
                return [(chunk["start_ms"], target)]
            files = sorted(sample_dir.glob("*.jpg"))
            if not files:
                _run(["ffmpeg", "-y", "-v", "error", "-i", str(path),
                      "-vf", f"fps={self.settings.sample_fps},scale=640:-2",
                      "-q:v", "5", str(sample_dir / "%08d.jpg")])
                files = sorted(sample_dir.glob("*.jpg"))
        if not files:
            raise MediaError("no frames could be extracted")
        step_ms = 1000 / self.settings.sample_fps
        return [(chunk["start_ms"] + round(i * step_ms), file) for i, file in enumerate(files)]

    def thumbnail(self, chunk: dict, at_ms: int) -> Path:
        """Create a small cached still near a source-timeline position."""
        offset = max(0, min(at_ms - chunk["start_ms"], chunk["end_ms"] - chunk["start_ms"] - 100))
        bucket = offset // 1000
        target_dir = self.root / "previews"
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{chunk['id']}-{bucket}.jpg"
        if not target.exists():
            args = ["ffmpeg", "-y", "-v", "error"]
            if chunk["media_type"] == "video":
                args += ["-ss", f"{offset / 1000:.3f}"]
            args += ["-i", chunk["path"], "-frames:v", "1", "-vf", "scale=480:-2", str(target)]
            _run(args)
        return target
