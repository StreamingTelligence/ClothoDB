from __future__ import annotations

import json
import hashlib
from pathlib import Path

from .config import Settings
from .db import ConflictError, Database
from .kairos import KairosError, KairosModel
from .media import MediaError, MediaStore, probe_video
from .model_settings import ModelSettingsStore
from .qwen import QwenModel


class Service:
    SCENE_PROMPT_VERSION = "scene-json-v2"

    def __init__(self, settings: Settings, model=None):
        self.model_settings_store = ModelSettingsStore(settings)
        self.settings = self.model_settings_store.effective()
        db_path = settings.data_dir / "clothosdb.sqlite3"
        legacy_db_path = settings.data_dir / "clotosdb.sqlite3"
        if not db_path.exists() and legacy_db_path.exists():
            db_path = legacy_db_path
        self.db = Database(db_path)
        self.media = MediaStore(self.settings)
        self.model = model if model is not None else self._build_model(self.settings)

    @staticmethod
    def selected_provider(settings: Settings) -> str:
        if settings.model_provider == "auto":
            return "qwen" if settings.qwen_api_key or not settings.kairos_api_key else "streamingtelligence"
        if settings.model_provider == "kairos":  # existing local settings and env values
            return "streamingtelligence"
        if settings.model_provider in ("qwen", "streamingtelligence"):
            return settings.model_provider
        raise ValueError("CLOTHOSDB_MODEL_PROVIDER must be qwen or streamingtelligence")

    @classmethod
    def _build_model(cls, settings: Settings):
        if cls.selected_provider(settings) == "qwen":
            return QwenModel(settings) if settings.qwen_api_key else None
        return KairosModel(settings) if settings.kairos_api_key else None

    def public_model_settings(self) -> dict:
        settings = self.settings
        return {
            "provider": self.selected_provider(settings),
            "streamingtelligence_model": "kairos-v2",
            "qwen_model": settings.qwen_model,
            "qwen_base_url": settings.qwen_base_url,
            "kairos_url": settings.kairos_url,
            "qwen_key_configured": bool(settings.qwen_api_key),
            "kairos_key_configured": bool(settings.kairos_api_key),
            "model_configured": self.model is not None,
        }

    def update_model_settings(self, changes: dict) -> dict:
        updated = self.model_settings_store.update(changes)
        self.settings = updated
        self.model = self._build_model(updated)
        return self.public_model_settings()

    def ingest(self, sid: str, stream, filename: str, media_type: str,
               expected_start_ms: int | None, idempotency_key: str | None) -> dict:
        self.db.get_session(sid)
        path, sha256, duration_ms = self.media.save(sid, stream, filename, media_type)
        if idempotency_key:
            previous = self.db.find_idempotent_chunk(sid, idempotency_key)
            if previous:
                if previous["sha256"] != sha256:
                    raise ConflictError("idempotency key was used with different content")
                return previous
        return self.db.add_chunk(
            sid, path.relative_to(self.settings.data_dir).as_posix(),
            Path(filename or "upload").name, sha256, media_type,
            duration_ms, expected_start_ms, idempotency_key,
            self.settings.window_seconds * 1000,
        )

    def process_next_job(self) -> bool:
        job = self.db.claim_job()
        if job is None:
            return False
        model = self.model
        if model is None:
            self.db.finish_job(job["id"], "blocked", "Model API key is not configured")
            return True
        try:
            chunk = self.db.get_chunk(job["chunk_id"])
            artifacts = []
            start_ms, end_ms = job["start_ms"], job["end_ms"]
            cache_key = self._scene_cache_key(chunk, start_ms, end_ms, model)
            description = self.db.get_scene_cache(cache_key)
            if description is None:
                frames = self.media.extract_frames(chunk)
                batch = [(ms - chunk["start_ms"], path) for ms, path in frames
                         if start_ms <= ms < end_ms]
                if batch:
                    description = model.describe_window(
                        batch, start_ms - chunk["start_ms"], end_ms - chunk["start_ms"]
                    )
                    if description:
                        self.db.put_scene_cache(cache_key, description)
            if description:
                payload = _parse_scene(description)
                indexed_text = " ".join(
                    [payload["summary"]] +
                    [item for key in ("people", "objects", "actions", "on_screen_text")
                     for item in payload[key]]
                ).strip()
                artifacts.append({
                    "start_ms": start_ms,
                    "end_ms": end_ms,
                    "kind": "scene",
                    "text": indexed_text or description,
                    "payload": {**payload, "raw_model_output": description},
                })
            self.db.complete_job(
                job["id"], artifacts, model.name, model.version
            )
        except Exception as exc:
            self.db.finish_job(job["id"], "failed", str(exc)[:1000])
        return True

    def _scene_cache_key(self, chunk: dict, start_ms: int, end_ms: int, model) -> tuple:
        return (
            chunk["sha256"], start_ms - chunk["start_ms"],
            end_ms - chunk["start_ms"], model.name, model.version,
            self.settings.sample_fps, self.SCENE_PROMPT_VERSION,
        )

    def warm_file(self, path: Path) -> dict:
        """Index a local video into the private cache without creating a session."""
        model = self.model
        if model is None:
            raise KairosError("Model API key is not configured")
        path = path.resolve()
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        sha256 = digest.hexdigest()
        duration_ms = probe_video(path)
        chunk = {
            "id": "warm-" + sha256, "sha256": sha256, "path": str(path),
            "media_type": "video", "start_ms": 0, "end_ms": duration_ms,
        }
        windows = [(start, min(start + self.settings.window_seconds * 1000, duration_ms))
                   for start in range(0, duration_ms, self.settings.window_seconds * 1000)]
        missing = [(start, end) for start, end in windows
                   if self.db.get_scene_cache(self._scene_cache_key(chunk, start, end, model)) is None]
        frames = self.media.extract_frames(chunk) if missing else []
        for start, end in missing:
            batch = [(ms, image) for ms, image in frames if start <= ms < end]
            description = model.describe_window(batch, start, end) if batch else ""
            self.db.put_scene_cache(self._scene_cache_key(chunk, start, end, model), description)
        return {"file": path.name, "windows": len(windows), "newly_cached": len(missing)}

    def search(self, query: str, sid: str | None, limit: int,
               workspace_id: str | None = None) -> dict:
        if sid:
            self.db.get_session(sid)
        hits = self.db.search(query, sid, limit, workspace_id)
        for hit in hits:
            hit["media_url"] = f"/v1/chunks/{hit['chunk_id']}/content"
        return {"query": query, "hits": hits}

    def query(self, question: str, sid: str, limit: int = 8) -> dict:
        model = self.model
        if model is None:
            raise KairosError("Model API key is not configured")
        session = self.db.get_session(sid)
        snapshot_end_ms = session["media_committed_until_ms"]
        hits = [h for h in self.search(question, sid, limit)["hits"]
                if h["end_ms"] <= snapshot_end_ms]
        chunks = [c for c in self.db.list_chunks(sid) if c["end_ms"] <= snapshot_end_ms]
        if not chunks:
            raise ConflictError("session has no media")
        # For a short session, send all sampled frames. For a longer session,
        # prioritize source chunks that contain indexed candidate evidence.
        relevant_ids = {h["chunk_id"] for h in hits}
        selected = chunks if not relevant_ids else [c for c in chunks if c["id"] in relevant_ids]
        frames = []
        for chunk in selected:
            chunk_frames = self.media.extract_frames(chunk)
            if hits:
                chunk_frames = [
                    (ms, path) for ms, path in chunk_frames
                    if any(h["chunk_id"] == chunk["id"] and
                           h["start_ms"] - 2000 <= ms < h["end_ms"] + 2000 for h in hits)
                ]
            frames.extend(chunk_frames)
        frames.sort(key=lambda item: item[0])
        capped = len(frames) > self.settings.max_query_frames
        if capped:
            step = len(frames) / self.settings.max_query_frames
            frames = [frames[int((i + 0.5) * step)] for i in range(self.settings.max_query_frames)]
        if not frames:
            raise MediaError("no queryable frames could be extracted")
        answer = model.answer(frames, question)
        evidence = [{
            "artifact_id": h["id"],
            "chunk_id": h["chunk_id"],
            "start_ms": h["start_ms"],
            "end_ms": h["end_ms"],
            "media_url": h["media_url"],
            "basis": "indexed_candidate",
        } for h in hits]
        if not evidence:
            evidence = [{
                "artifact_id": None,
                "chunk_id": chunk["id"],
                "start_ms": chunk["start_ms"],
                "end_ms": chunk["end_ms"],
                "media_url": f"/v1/chunks/{chunk['id']}/content",
                "basis": "sampled_context",
            } for chunk in selected if any(chunk["start_ms"] <= ms < chunk["end_ms"] for ms, _ in frames)]
        return {
            "session_id": sid,
            "question": question,
            "answer": answer,
            "evidence": evidence,
            "media_committed_until_ms": session["media_committed_until_ms"],
            "searchable_until_ms": session["searchable_until_ms"],
            "sampled_frames": len(frames),
            "sampling_capped": capped,
        }


def _parse_scene(output: str) -> dict:
    clean = output.strip()
    if clean.startswith("```"):
        lines = clean.splitlines()
        clean = "\n".join(lines[1:-1]).strip() if len(lines) >= 3 else clean
    try:
        parsed = json.loads(clean)
    except (json.JSONDecodeError, TypeError):
        parsed = {}
    if not isinstance(parsed, dict):
        parsed = {}
    result = {"summary": parsed.get("summary") if isinstance(parsed.get("summary"), str) else output}
    for key in ("people", "objects", "actions", "on_screen_text"):
        value = parsed.get(key)
        result[key] = [item for item in value if isinstance(item, str)] if isinstance(value, list) else []
    return result
