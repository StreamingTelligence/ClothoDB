from __future__ import annotations

import base64
import json
from pathlib import Path
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

from websocket import create_connection

from .config import Settings


class KairosError(RuntimeError):
    pass


class KairosModel:
    """Adapter for the current public StreamingTelligence frame/WebSocket API.

    The rest of clothoSDB uses this interface; a future native whole-video API
    can replace this implementation without changing session storage or search.
    """

    name = "kairos-v2"
    version = "public-wss-v1"

    def __init__(self, settings: Settings):
        if not settings.kairos_api_key:
            raise KairosError("STREAMINGTELLIGENCE_API_KEY is not configured")
        models = parse_qs(urlsplit(settings.kairos_url).query, keep_blank_values=True).get("model", [])
        if models and models != ["kairos-v2"]:
            raise KairosError("StreamingTelligence currently supports only kairos-v2")
        self.settings = settings
        parts = urlsplit(settings.kairos_url)
        query = parse_qsl(parts.query, keep_blank_values=True)
        if not models:
            query.append(("model", "kairos-v2"))
        self.url = urlunsplit(parts._replace(query=urlencode(query)))

    def _request(self, ws, endpoint: str, payload: dict) -> str:
        request_id = uuid4().hex
        ws.send(json.dumps({"id": request_id, "endpoint": endpoint, "payload": payload}))
        output = []
        while True:
            event = json.loads(ws.recv())
            if event.get("id") != request_id:
                continue
            if event.get("type") == "chat.delta":
                output.append(event.get("text", ""))
            if event.get("type") == "result":
                result = event.get("result") or {}
                if event.get("status") != 200 or not result.get("ok"):
                    raise KairosError(f"{endpoint} failed: {result.get('code') or result.get('error') or event.get('status')}")
                if not output:
                    output.append(result.get("text") or result.get("output") or "")
                return "".join(output).strip()

    def _run(self, frames: list[tuple[int, Path]], question: str, max_tokens: int) -> str:
        try:
            ws = create_connection(
                self.url,
                header=[f"Authorization: Bearer {self.settings.kairos_api_key}"],
                timeout=120,
            )
        except Exception as exc:
            raise KairosError(f"Kairos connection failed: {exc}") from exc
        session_id = f"clothosdb-{uuid4().hex}"
        created = False
        try:
            self._request(ws, "reset", {"session_id": session_id})
            created = True
            for offset in range(0, len(frames), 8):
                batch = frames[offset:offset + 8]
                self._request(ws, "ingest", {
                    "session_id": session_id,
                    "frames": ["data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
                               for _, path in batch],
                    "frame_times_s": [round(ms / 1000, 3) for ms, _ in batch],
                })
            return self._request(ws, "query", {
                "session_id": session_id,
                "question": question,
                "response_max_new_tokens": max_tokens,
                "return_deltas": True,
            })
        except KairosError:
            raise
        except Exception as exc:
            raise KairosError(f"Kairos request failed: {exc}") from exc
        finally:
            if created:
                try:
                    self._request(ws, "release", {"session_id": session_id})
                except Exception:
                    pass
            ws.close()

    def describe_window(self, frames: list[tuple[int, Path]], start_ms: int, end_ms: int) -> str:
        prompt = (
            "Describe only visible evidence in this video interval. Return one JSON object with "
            "keys summary (string), people (string array), objects (string array), "
            "actions (string array), and on_screen_text (string array). "
            "Use empty arrays when uncertain. Do not infer audio or events not visible in the frames. "
            f"The source interval is {start_ms / 1000:.3f}s to {end_ms / 1000:.3f}s."
        )
        return self._run(frames, prompt, 256)

    def answer(self, frames: list[tuple[int, Path]], question: str) -> str:
        prompt = (
            "Answer only from the supplied timestamped frames. If the evidence is insufficient, "
            "say so. Mention approximate source timestamps for relevant events. Question: " + question
        )
        return self._run(frames, prompt, 384)
