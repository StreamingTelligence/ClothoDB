import asyncio

from mcp import Client

from clothosdb import mcp_server


def test_mcp_tools_expose_timeline_and_time_linked_media(monkeypatch):
    calls = []

    def fake_api(method, path, **kwargs):
        calls.append((method, path, kwargs))
        if path == "/v1/workspaces":
            return {"workspaces": [{"id": "default", "name": "默认 Workspace"}]}
        if path == "/v1/sessions/s1":
            return {"id": "s1", "workspace_id": "default", "media_committed_until_ms": 3000,
                    "searchable_until_ms": 3000}
        if path == "/v1/sessions/s1/chunks":
            return {"chunks": [{"id": "c1", "start_ms": 0, "end_ms": 3000,
                                "media_url": "/v1/chunks/c1/content"}]}
        if path == "/v1/sessions/s1/artifacts":
            return {"artifacts": [{"id": "a1", "start_ms": 0, "end_ms": 3000,
                                   "text": "red car"}]}
        if path == "/v1/search":
            return {"query": "red car", "hits": [{"id": "a1", "media_url": "/v1/chunks/c1/content"}]}
        if path in {"/v1/sessions/s1/live", "/v1/sessions/s1/live/stop"}:
            return {"state": "running" if method == "GET" else "stopping"}
        raise AssertionError((method, path))

    monkeypatch.setattr(mcp_server, "_api", fake_api)

    async def exercise():
        async with Client(mcp_server.mcp) as client:
            names = {tool.name for tool in (await client.list_tools()).tools}
            assert {"list_workspaces", "get_timeline", "search_media", "append_video_file",
                    "start_live_source", "get_live_source", "stop_live_source"} <= names
            workspaces = await client.call_tool("list_workspaces", {})
            assert workspaces.structured_content["workspaces"][0]["id"] == "default"
            timeline = await client.call_tool("get_timeline", {"session_id": "s1", "start_ms": 1000})
            assert timeline.structured_content["chunks"][0]["download_url"] == "http://127.0.0.1:8765/v1/chunks/c1/content"
            assert timeline.structured_content["artifacts"][0]["start_ms"] == 0
            search = await client.call_tool("search_media", {"query": "red car"})
            assert search.structured_content["hits"][0]["download_url"].endswith("/v1/chunks/c1/content")
            await client.call_tool("start_live_source", {"session_id": "s1", "url": "rtsp://camera/live"})
            live = await client.call_tool("get_live_source", {"session_id": "s1"})
            assert live.structured_content["state"] == "running"
            await client.call_tool("stop_live_source", {"session_id": "s1"})

    asyncio.run(exercise())
    assert any(path == "/v1/sessions/s1/chunks" and kwargs["params"]["start_ms"] == 1000
               for _, path, kwargs in calls)
    assert ("POST", "/v1/sessions/s1/live", {"json": {"url": "rtsp://camera/live"}}) in calls
    assert ("POST", "/v1/sessions/s1/live/stop", {}) in calls
