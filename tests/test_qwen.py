import json

from clothosdb.config import Settings
from clothosdb.qwen import QwenModel


def test_qwen_sends_timestamped_frames_via_compatible_chat_api(monkeypatch, tmp_path):
    frame = tmp_path / "sample.jpg"
    frame.write_bytes(b"jpeg-sample")
    captured = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def read(self, *_):
            return b'{"choices":[{"message":{"content":"A red screen"}}]}'

    def fake_open(request, timeout):
        captured["url"] = request.full_url
        captured["authorization"] = request.get_header("Authorization")
        captured["body"] = json.loads(request.data)
        captured["timeout"] = timeout
        return Response()

    monkeypatch.setattr("clothosdb.qwen.urlopen", fake_open)
    model = QwenModel(Settings(data_dir=tmp_path, qwen_api_key="test-key"))
    assert model.describe_window([(1250, frame)], 1000, 2000) == "A red screen"
    assert captured["url"].endswith("/chat/completions")
    assert captured["authorization"] == "Bearer test-key"
    assert captured["body"]["model"] == "qwen3.8-flash"
    assert captured["body"]["stream"] is True
    assert "enable_thinking" not in captured["body"]
    content = captured["body"]["messages"][0]["content"]
    assert any("1.250s" in item.get("text", "") for item in content)
    assert content[-1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_qwen_accepts_another_visual_model_and_streamed_answer(monkeypatch, tmp_path):
    frame = tmp_path / "sample.jpg"
    frame.write_bytes(b"jpeg-sample")
    captured = {}

    class Response:
        headers = {"Content-Type": "text/event-stream; charset=utf-8"}

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def __iter__(self):
            return iter([
                b'data: {"choices":[{"delta":{"reasoning_content":"thinking"}}]}\n',
                b'data: {"choices":[{"delta":{"content":"A red "}}]}\n',
                b'data: {"choices":[{"delta":{"content":"screen"}}]}\n',
                b'data: [DONE]\n',
            ])

    def fake_open(request, timeout):
        captured["body"] = json.loads(request.data)
        return Response()

    monkeypatch.setattr("clothosdb.qwen.urlopen", fake_open)
    model = QwenModel(Settings(data_dir=tmp_path, qwen_api_key="test-key", qwen_model="qwen3-vl-plus"))
    assert model.describe_window([(0, frame)], 0, 1000) == "A red screen"
    assert model.name == "qwen3-vl-plus"
    assert captured["body"]["model"] == "qwen3-vl-plus"
