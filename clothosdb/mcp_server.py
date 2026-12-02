"""MCP bridge for editors and AI clients, backed by the clothoSDB HTTP API."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import httpx
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from .media import IMAGE_EXTENSIONS, VIDEO_EXTENSIONS


mcp = MCPServer("clothoSDB")


def _base_url() -> str:
    return os.environ.get("CLOTHOSDB_API_URL", "http://127.0.0.1:8765").rstrip("/")


def _api(method: str, path: str, **kwargs) -> dict[str, Any]:
    try:
        with httpx.Client(base_url=_base_url(), timeout=180, trust_env=False) as client:
            response = client.request(method, path, **kwargs)
    except httpx.RequestError as exc:
        raise ToolError(f"clothoSDB API is unavailable: {exc}") from exc
    if response.is_error:
        try:
            detail = response.json().get("detail")
        except (ValueError, AttributeError):
            detail = None
        raise ToolError(f"clothoSDB API returned {response.status_code}: {detail or response.text[:300]}")
    try:
        return response.json()
    except ValueError as exc:
        raise ToolError("clothoSDB API returned invalid JSON") from exc


def _media_urls(items: list[dict]) -> list[dict]:
    result = []
    for item in items:
        enriched = dict(item)
        if item.get("media_url"):
            enriched["download_url"] = _base_url() + item["media_url"]
        result.append(enriched)
    return result


@mcp.tool()
def list_workspaces() -> dict[str, Any]:
    """List clothoSDB Workspaces for organizing video Sessions."""
    return _api("GET", "/v1/workspaces")


@mcp.tool()
def create_workspace(name: str) -> dict[str, Any]:
    """Create a Workspace and return its ID for future Session writes."""
    return _api("POST", "/v1/workspaces", json={"name": name})


@mcp.tool()
def list_sessions(workspace_id: str | None = None, limit: int = 100) -> dict[str, Any]:
    """List video Sessions, optionally restricted to one Workspace."""
    params: dict = {"limit": limit}
    if workspace_id:
        params["workspace_id"] = workspace_id
    return _api("GET", "/v1/sessions", params=params)


@mcp.tool()
def create_session(title: str, workspace_id: str = "default") -> dict[str, Any]:
    """Create an empty, appendable video Session in a Workspace."""
    return _api("POST", "/v1/sessions", json={"title": title, "workspace_id": workspace_id})


@mcp.tool()
def get_session(session_id: str) -> dict[str, Any]:
    """Get Session state and its committed/searchable time watermarks."""
    return _api("GET", f"/v1/sessions/{session_id}")


@mcp.resource("clothosdb://session/{session_id}")
def session_resource(session_id: str) -> str:
    """Read one Session's metadata as an MCP resource."""
    return json.dumps(get_session(session_id), ensure_ascii=False)


@mcp.tool()
def get_timeline(session_id: str, start_ms: int | None = None,
                 end_ms: int | None = None, chunk_limit: int = 200,
                 artifact_limit: int = 500) -> dict[str, Any]:
    """Get source chunks and time-linked scenes for an editing interval.

    Times are Session-relative milliseconds and use half-open [start_ms,end_ms)
    intervals. Each chunk has a download_url usable by local editing software.
    """
    if start_ms is not None and end_ms is not None and end_ms <= start_ms:
        raise ToolError("end_ms must be greater than start_ms")
    params: dict = {}
    if start_ms is not None:
        params["start_ms"] = start_ms
    if end_ms is not None:
        params["end_ms"] = end_ms
    session = get_session(session_id)
    chunks = _api("GET", f"/v1/sessions/{session_id}/chunks",
                  params={**params, "limit": chunk_limit})["chunks"]
    artifacts = _api("GET", f"/v1/sessions/{session_id}/artifacts",
                     params={**params, "limit": artifact_limit})["artifacts"]
    return {
        "session": session,
        "chunks": _media_urls(chunks),
        "artifacts": artifacts,
        "chunks_may_be_truncated": len(chunks) >= chunk_limit,
        "artifacts_may_be_truncated": len(artifacts) >= artifact_limit,
    }


@mcp.tool()
def search_media(query: str, workspace_id: str | None = None,
                 session_id: str | None = None, limit: int = 20) -> dict[str, Any]:
    """Search indexed scenes and annotations across Sessions or within a scope."""
    params: dict = {"query": query, "limit": limit}
    if workspace_id:
        params["workspace_id"] = workspace_id
    if session_id:
        params["session_id"] = session_id
    result = _api("GET", "/v1/search", params=params)
    result["hits"] = _media_urls(result["hits"])
    return result


@mcp.tool()
def query_session(session_id: str, question: str, limit: int = 8) -> dict[str, Any]:
    """Ask about a Session now and receive an answer with candidate time evidence."""
    result = _api("POST", "/v1/query", json={
        "session_id": session_id, "question": question, "limit": limit,
    })
    result["evidence"] = _media_urls(result["evidence"])
    return result


def _append_file(session_id: str, file_path: str, expected_start_ms: int | None,
                 idempotency_key: str | None, media_kind: str) -> dict[str, Any]:
    path = Path(file_path).expanduser().resolve()
    extensions = VIDEO_EXTENSIONS if media_kind == "video" else IMAGE_EXTENSIONS
    if not path.is_file() or path.suffix.lower() not in extensions:
        raise ToolError(f"file does not exist or is not a supported {media_kind}: {file_path}")
    params = {"expected_start_ms": expected_start_ms} if expected_start_ms is not None else {}
    headers = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
    route = "media" if media_kind == "video" else "frames"
    with path.open("rb") as stream:
        return _api("POST", f"/v1/sessions/{session_id}/{route}", params=params,
                    headers=headers, files={"file": (path.name, stream, "application/octet-stream")})


@mcp.tool()
def append_video_file(session_id: str, file_path: str,
                      expected_start_ms: int | None = None,
                      idempotency_key: str | None = None) -> dict[str, Any]:
    """Append a local video file to an open Session and schedule analysis.

    Use the Session's media_committed_until_ms as expected_start_ms to guard
    producer ordering. The path is read on the same machine as this MCP server.
    """
    return _append_file(session_id, file_path, expected_start_ms, idempotency_key, "video")


@mcp.tool()
def append_frame_file(session_id: str, file_path: str, expected_start_ms: int,
                      idempotency_key: str | None = None) -> dict[str, Any]:
    """Append one local JPEG/PNG frame as one second of Session source time."""
    return _append_file(session_id, file_path, expected_start_ms, idempotency_key, "image")


@mcp.tool()
def start_live_source(session_id: str, url: str) -> dict[str, Any]:
    """Continuously capture an RTSP, RTMP, HLS, or HTTP video URL into an open Session."""
    return _api("POST", f"/v1/sessions/{session_id}/live", json={"url": url})


@mcp.tool()
def get_live_source(session_id: str) -> dict[str, Any]:
    """Read the live source state and number of committed media chunks."""
    return _api("GET", f"/v1/sessions/{session_id}/live")


@mcp.tool()
def stop_live_source(session_id: str) -> dict[str, Any]:
    """Stop capture and commit the last complete chunk; keep the Session open."""
    return _api("POST", f"/v1/sessions/{session_id}/live/stop")


@mcp.tool()
def retry_analysis(session_id: str) -> dict[str, Any]:
    """Requeue failed or blocked analysis jobs for one Session."""
    return _api("POST", f"/v1/sessions/{session_id}/index/retry")


@mcp.tool()
def seal_session(session_id: str) -> dict[str, Any]:
    """Explicitly stop further appends to a Session."""
    return _api("POST", f"/v1/sessions/{session_id}/seal")


def main() -> None:
    parser = argparse.ArgumentParser(description="clothoSDB MCP bridge")
    parser.add_argument("--transport", choices=("stdio", "http"), default="stdio")
    parser.add_argument("--port", type=int, default=8776, help="local Streamable HTTP port")
    args = parser.parse_args()
    if args.transport == "http":
        mcp.run(transport="streamable-http", host="127.0.0.1", port=args.port,
                streamable_http_path="/mcp")
    else:
        mcp.run()


if __name__ == "__main__":
    main()
