from __future__ import annotations

import asyncio
import hashlib
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import Settings
from .db import ConflictError, NotFoundError
from .kairos import KairosError
from .live_ingest import LiveIngest
from .media import MediaError
from .service import Service


class SessionCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    workspace_id: str = "default"
    metadata: dict = Field(default_factory=dict)


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class ModelSettingsUpdate(BaseModel):
    provider: Literal["qwen", "streamingtelligence"] | None = None
    qwen_model: str | None = Field(default=None, min_length=1, max_length=100)
    qwen_base_url: str | None = Field(default=None, min_length=1, max_length=500)
    kairos_url: str | None = Field(default=None, min_length=1, max_length=500)
    qwen_api_key: str | None = Field(default=None, max_length=4096)
    kairos_api_key: str | None = Field(default=None, max_length=4096)
    clear_qwen_key: bool = False
    clear_kairos_key: bool = False


class AnnotationCreate(BaseModel):
    chunk_id: str
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    text: str = Field(min_length=1)


class QueryRequest(BaseModel):
    session_id: str
    question: str = Field(min_length=1)
    limit: int = Field(default=8, ge=1, le=50)


class LiveStartRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2048)


def create_app(settings: Settings | None = None, model=None, start_worker: bool = True) -> FastAPI:
    settings = settings or Settings.from_env()
    service = Service(settings, model=model)
    live_ingest = LiveIngest(service)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        service.db.recover_jobs()
        tasks = []
        if start_worker:
            async def work_loop():
                while True:
                    processed = await asyncio.to_thread(service.process_next_job)
                    if not processed:
                        await asyncio.sleep(0.5)
            tasks = [asyncio.create_task(work_loop()) for _ in range(settings.worker_concurrency)]
        try:
            yield
        finally:
            await asyncio.to_thread(live_ingest.close_all)
            for task in tasks:
                task.cancel()
            for task in tasks:
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    app = FastAPI(title="clothoSDB", version="0.3.0", lifespan=lifespan)
    app.state.service = service
    app.state.live_ingest = live_ingest
    web_dir = Path(__file__).parent / "web"
    app.mount("/assets", StaticFiles(directory=web_dir), name="assets")

    @app.get("/", include_in_schema=False)
    def console():
        html = (web_dir / "index.html").read_text(encoding="utf-8")
        for filename in ("style.css", "app.js", "streamingtelligence-mark-clean.png"):
            digest = hashlib.sha256((web_dir / filename).read_bytes()).hexdigest()[:12]
            html = html.replace(f"/assets/{filename}\"", f"/assets/{filename}?v={digest}\"")
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    @app.exception_handler(NotFoundError)
    async def not_found(_, exc: NotFoundError):
        return _error(404, str(exc))

    @app.exception_handler(ConflictError)
    async def conflict(_, exc: ConflictError):
        return _error(409, str(exc))

    @app.exception_handler(MediaError)
    async def bad_media(_, exc: MediaError):
        return _error(400, str(exc))

    @app.exception_handler(KairosError)
    async def model_error(_, exc: KairosError):
        return _error(503, str(exc))

    @app.get("/healthz")
    def health():
        return {
            "status": "ok",
            "model_configured": service.model is not None,
            "display_model": "Kairos v2",
            "model": service.model.name if service.model else None,
            "provider": service.selected_provider(service.settings),
        }

    @app.get("/v1/model-settings")
    def get_model_settings():
        return service.public_model_settings()

    @app.put("/v1/model-settings")
    def update_model_settings(body: ModelSettingsUpdate, request: Request):
        if not request.client or request.client.host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
            raise HTTPException(status_code=403, detail="model settings can only be changed locally")
        if body.qwen_base_url is not None and not body.qwen_base_url.startswith(("https://", "http://")):
            raise HTTPException(status_code=422, detail="Qwen base URL must use HTTP or HTTPS")
        if body.kairos_url is not None and not body.kairos_url.startswith(("wss://", "ws://")):
            raise HTTPException(status_code=422, detail="Kairos URL must use WS or WSS")
        if body.kairos_url is not None:
            models = parse_qs(urlsplit(body.kairos_url).query, keep_blank_values=True).get("model", [])
            if models and models != ["kairos-v2"]:
                raise HTTPException(status_code=422, detail="StreamingTelligence currently supports only kairos-v2")
        changes = {}
        if body.provider is not None:
            changes["model_provider"] = body.provider
        for key in ("qwen_model", "qwen_base_url", "kairos_url"):
            value = getattr(body, key)
            if value is not None:
                changes[key] = value
        for key in ("qwen_api_key", "kairos_api_key"):
            value = getattr(body, key)
            if value:
                changes[key] = value
            elif getattr(body, "clear_" + key.removesuffix("_api_key") + "_key"):
                changes[key] = ""
        return service.update_model_settings(changes)

    @app.get("/v1/workspaces")
    def list_workspaces():
        return {"workspaces": service.db.list_workspaces()}

    @app.post("/v1/workspaces", status_code=201)
    def create_workspace(body: WorkspaceCreate):
        name = body.name.strip()
        if not name:
            raise HTTPException(status_code=422, detail="workspace name cannot be empty")
        return service.db.create_workspace(name)

    @app.get("/v1/workspaces/{wid}")
    def get_workspace(wid: str):
        return service.db.get_workspace(wid)

    @app.post("/v1/sessions", status_code=201)
    def create_session(body: SessionCreate):
        return service.db.create_session(body.title, body.metadata, body.workspace_id)

    @app.get("/v1/sessions")
    def list_sessions(limit: int = Query(default=100, ge=1, le=500), workspace_id: str | None = None):
        return {"sessions": service.db.list_sessions(limit, workspace_id)}

    @app.get("/v1/sessions/{sid}")
    def get_session(sid: str):
        return service.db.get_session(sid)

    @app.get("/v1/sessions/{sid}/chunks")
    def list_chunks(sid: str, start_ms: int | None = Query(default=None, ge=0),
                    end_ms: int | None = Query(default=None, gt=0),
                    limit: int | None = Query(default=None, ge=1, le=5000)):
        chunks = service.db.list_chunks(sid, start_ms, end_ms, limit)
        for chunk in chunks:
            chunk.pop("path", None)
            chunk["media_url"] = f"/v1/chunks/{chunk['id']}/content"
        return {"chunks": chunks}

    @app.get("/v1/sessions/{sid}/artifacts")
    def list_artifacts(sid: str, limit: int = Query(default=500, ge=1, le=5000),
                       start_ms: int | None = Query(default=None, ge=0),
                       end_ms: int | None = Query(default=None, gt=0)):
        return {"artifacts": service.db.list_artifacts(sid, limit, start_ms, end_ms)}

    @app.get("/v1/sessions/{sid}/jobs")
    def list_jobs(sid: str):
        return {"jobs": service.db.list_jobs(sid)}

    @app.get("/v1/sessions/{sid}/live")
    def live_status(sid: str):
        return live_ingest.status(sid)

    @app.post("/v1/sessions/{sid}/live", status_code=202)
    def start_live(sid: str, body: LiveStartRequest, request: Request):
        if not request.client or request.client.host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
            raise HTTPException(status_code=403, detail="live source can only be controlled locally")
        try:
            return live_ingest.start(sid, body.url)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/v1/sessions/{sid}/live/stop")
    def stop_live(sid: str, request: Request):
        if not request.client or request.client.host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
            raise HTTPException(status_code=403, detail="live source can only be controlled locally")
        return live_ingest.stop(sid)

    @app.post("/v1/sessions/{sid}/media", status_code=201)
    @app.post("/v1/sessions/{sid}/chunks", status_code=201)
    async def append_video(sid: str, file: UploadFile = File(...),
                           expected_start_ms: int | None = Query(default=None, ge=0),
                           idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
        if live_ingest.is_active(sid):
            raise HTTPException(status_code=409, detail="stop the live source before appending a file")
        chunk = await asyncio.to_thread(
            service.ingest, sid, file.file, file.filename or "media.mp4", "video",
            expected_start_ms, idempotency_key,
        )
        return _public_chunk(chunk)

    @app.post("/v1/sessions/{sid}/frames", status_code=201)
    async def append_frame(sid: str, file: UploadFile = File(...),
                           expected_start_ms: int = Query(ge=0),
                           idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
        if live_ingest.is_active(sid):
            raise HTTPException(status_code=409, detail="stop the live source before appending a frame")
        chunk = await asyncio.to_thread(
            service.ingest, sid, file.file, file.filename or "frame.jpg", "image",
            expected_start_ms, idempotency_key,
        )
        return _public_chunk(chunk)

    @app.post("/v1/sessions/{sid}/seal")
    def seal_session(sid: str):
        if live_ingest.is_active(sid):
            raise ConflictError("stop the live source before sealing the Session")
        return service.db.seal_session(sid)

    @app.post("/v1/sessions/{sid}/index/retry")
    def retry_index(sid: str):
        return {"queued": service.db.retry_jobs(sid)}

    @app.post("/v1/sessions/{sid}/annotations", status_code=201)
    def add_annotation(sid: str, body: AnnotationCreate):
        return service.db.add_annotation(sid, body.chunk_id, body.start_ms, body.end_ms, body.text)

    @app.get("/v1/chunks/{chunk_id}/content")
    def get_content(chunk_id: str):
        chunk = service.db.get_chunk(chunk_id)
        path = Path(chunk["path"])
        if not path.is_file():
            raise NotFoundError("media file not found")
        return FileResponse(path, filename=chunk["original_name"], content_disposition_type="inline")

    @app.get("/v1/chunks/{chunk_id}/thumbnail")
    async def get_thumbnail(chunk_id: str, at_ms: int = Query(default=0, ge=0)):
        chunk = service.db.get_chunk(chunk_id)
        path = await asyncio.to_thread(service.media.thumbnail, chunk, at_ms)
        return FileResponse(path, media_type="image/jpeg")

    @app.get("/v1/search")
    def search(query: str = Query(min_length=1), session_id: str | None = None,
               workspace_id: str | None = None,
               limit: int = Query(default=20, ge=1, le=100)):
        return service.search(query, session_id, limit, workspace_id)

    @app.post("/v1/query")
    async def query(body: QueryRequest):
        return await asyncio.to_thread(service.query, body.question, body.session_id, body.limit)

    return app


def _public_chunk(chunk: dict) -> dict:
    result = dict(chunk)
    result.pop("path", None)
    result["media_url"] = f"/v1/chunks/{chunk['id']}/content"
    return result


def _error(status: int, message: str):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=status, content={"detail": message})


app = create_app()
