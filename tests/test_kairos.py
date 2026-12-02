import json
from pathlib import Path
import pytest

from clothosdb.config import Settings
from clothosdb.kairos import KairosError, KairosModel


class FakeSocket:
    def __init__(self):
        self.events = []
        self.requests = []
        self.closed = False

    def send(self, text):
        request = json.loads(text)
        self.requests.append(request)
        if request["endpoint"] == "query":
            self.events.append({
                "type": "chat.delta", "id": request["id"], "text": "A person enters at 1s."
            })
        self.events.append({
            "type": "result", "id": request["id"], "status": 200, "result": {"ok": True}
        })

    def recv(self):
        return json.dumps(self.events.pop(0))

    def close(self):
        self.closed = True


def test_kairos_wire_protocol(monkeypatch, tmp_path):
    socket = FakeSocket()
    monkeypatch.setattr("clothosdb.kairos.create_connection", lambda *a, **kw: socket)
    image = tmp_path / "frame.jpg"
    image.write_bytes(b"fake jpeg bytes")
    model = KairosModel(Settings(data_dir=tmp_path, kairos_api_key="test-key"))
    answer = model.answer([(1000, image)], "Who enters?")
    assert answer == "A person enters at 1s."
    assert [r["endpoint"] for r in socket.requests] == ["reset", "ingest", "query", "release"]
    assert socket.requests[1]["payload"]["frame_times_s"] == [1.0]
    assert socket.requests[2]["payload"]["response_max_new_tokens"] == 384
    assert socket.closed


def test_streamingtelligence_adapter_pins_kairos_v2(tmp_path):
    model = KairosModel(Settings(data_dir=tmp_path, kairos_api_key="test-key",
                                 kairos_url="wss://streamingtelligence.com/mux"))
    assert model.url.endswith("?model=kairos-v2")
    with pytest.raises(KairosError, match="only kairos-v2"):
        KairosModel(Settings(data_dir=tmp_path, kairos_api_key="test-key",
                             kairos_url="wss://streamingtelligence.com/mux?model=other"))
