from dataclasses import dataclass
from pathlib import Path
import os
import sys


def _setting(name: str, default: str) -> str:
    """Prefer the current prefix while accepting configurations from early builds."""
    return os.environ.get(f"CLOTHOSDB_{name}", os.environ.get(f"CLOTOSDB_{name}", default))


def _default_data_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "clothoSDB"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "clothosdb"


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    kairos_api_key: str | None = None
    kairos_url: str = "wss://streamingtelligence.com/v1/streamingmsa/mux?model=kairos-v2"
    qwen_api_key: str | None = None
    qwen_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    qwen_model: str = "qwen3.8-flash"
    model_provider: str = "auto"
    sample_fps: int = 1
    window_seconds: int = 30
    worker_concurrency: int = 2
    max_query_frames: int = 120
    max_upload_bytes: int = 20 * 1024 * 1024 * 1024

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            data_dir=Path(_setting("DATA_DIR", str(_default_data_dir()))).expanduser().resolve(),
            kairos_api_key=os.environ.get("STREAMINGTELLIGENCE_API_KEY") or None,
            kairos_url=_setting(
                "KAIROS_URL",
                "wss://streamingtelligence.com/v1/streamingmsa/mux?model=kairos-v2",
            ),
            qwen_api_key=os.environ.get("DASHSCOPE_API_KEY") or None,
            qwen_base_url=_setting(
                "QWEN_BASE_URL",
                "https://dashscope.aliyuncs.com/compatible-mode/v1",
            ),
            qwen_model=_setting("QWEN_MODEL", "qwen3.8-flash"),
            model_provider=_setting("MODEL_PROVIDER", "auto").lower(),
            worker_concurrency=max(1, min(4, int(_setting("WORKERS", "2")))),
        )
