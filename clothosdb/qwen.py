from __future__ import annotations

import base64
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .config import Settings
from .kairos import KairosError


class QwenModel:
    """Qwen visual model adapter using Model Studio's OpenAI-compatible API."""

    def __init__(self, settings: Settings):
        if not settings.qwen_api_key:
            raise KairosError("DASHSCOPE_API_KEY is not configured")
        self.settings = settings
        self.name = settings.qwen_model
        self.version = "openai-compatible-v3-stream"

    @staticmethod
    def _text(value) -> str:
        if isinstance(value, str):
            return value
        if isinstance(value, list):
            return "".join(part.get("text", "") for part in value if isinstance(part, dict))
        return ""

    def _run(self, frames: list[tuple[int, Path]], prompt: str, max_tokens: int) -> str:
        content: list[dict] = [{"type": "text", "text": prompt}]
        for ms, path in frames:
            content.append({"type": "text", "text": f"Source timestamp: {ms / 1000:.3f}s"})
            encoded = base64.b64encode(path.read_bytes()).decode("ascii")
            content.append({
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
            })
        body = json.dumps({
            "model": self.settings.qwen_model,
            "messages": [{"role": "user", "content": content}],
            "max_tokens": max_tokens,
            "stream": True,
        }).encode("utf-8")
        endpoint = self.settings.qwen_base_url.rstrip("/") + "/chat/completions"
        request = Request(endpoint, data=body, headers={
            "Authorization": f"Bearer {self.settings.qwen_api_key}",
            "Content-Type": "application/json",
        }, method="POST")
        try:
            with urlopen(request, timeout=180) as response:
                content_type = getattr(response, "headers", {}).get("Content-Type", "")
                if "text/event-stream" in content_type:
                    parts = []
                    for line in response:
                        if not line.startswith(b"data:"):
                            continue
                        data = line[5:].strip()
                        if data == b"[DONE]":
                            break
                        event = json.loads(data)
                        choices = event.get("choices") or []
                        if choices:
                            parts.append(self._text((choices[0].get("delta") or {}).get("content")))
                    answer = "".join(parts)
                else:
                    payload = json.load(response)
                    answer = self._text(payload["choices"][0]["message"]["content"])
        except HTTPError as exc:
            detail = exc.read(2048).decode("utf-8", "replace")
            try:
                error = json.loads(detail).get("error", {})
                detail = error.get("message", detail) if isinstance(error, dict) else detail
            except json.JSONDecodeError:
                pass
            raise KairosError(f"Qwen API returned HTTP {exc.code}: {detail[:500]}") from exc
        except (URLError, TimeoutError) as exc:
            raise KairosError(f"Qwen connection failed: {exc}") from exc
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise KairosError("Qwen API returned an invalid response") from exc
        try:
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("empty model answer")
            return answer.strip()
        except ValueError as exc:
            raise KairosError("Qwen API returned an invalid response") from exc

    def describe_window(self, frames: list[tuple[int, Path]], start_ms: int, end_ms: int) -> str:
        prompt = (
            "请仅根据带时间戳的视频画面描述可见内容，使用中文。"
            "只返回一个 JSON 对象，字段为 summary（字符串）、people、objects、actions、"
            "on_screen_text（字符串数组）。不确定时使用空数组，不要推断音频。"
            f"源时间范围：{start_ms / 1000:.3f}s 到 {end_ms / 1000:.3f}s。"
        )
        return self._run(frames, prompt, 512)

    def answer(self, frames: list[tuple[int, Path]], question: str) -> str:
        prompt = (
            "仅根据带时间戳的画面回答，证据不足时明确说明。"
            "指出相关事件的大致源时间戳，并使用提问者的语言。问题：" + question
        )
        return self._run(frames, prompt, 512)
