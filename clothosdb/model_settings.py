"""Local, private model credentials and adapter preferences."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import replace
from pathlib import Path
from threading import Lock

from .config import Settings


class ModelSettingsStore:
    FIELDS = (
        "model_provider", "qwen_model", "qwen_base_url", "kairos_url",
        "qwen_api_key", "kairos_api_key",
    )

    def __init__(self, base: Settings):
        self.base = base
        self.path = base.data_dir / "model-settings.json"
        self._lock = Lock()
        self._overrides = self._load()

    def _load(self) -> dict:
        if not self.path.exists():
            return {}
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"could not read model settings at {self.path}") from exc
        if not isinstance(value, dict):
            raise RuntimeError("model settings must be a JSON object")
        return {key: value[key] for key in self.FIELDS if key in value}

    def effective(self) -> Settings:
        values = dict(self._overrides)
        for key in ("qwen_api_key", "kairos_api_key"):
            if key in values:
                values[key] = values[key] or None
        return replace(self.base, **values)

    def update(self, changes: dict) -> Settings:
        with self._lock:
            updated = dict(self._overrides)
            for key, value in changes.items():
                if key in self.FIELDS:
                    updated[key] = value
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(prefix=".model-settings-", dir=self.path.parent)
            temp = Path(temp_name)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    json.dump(updated, stream, ensure_ascii=False, indent=2)
                    stream.write("\n")
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temp, self.path)
            finally:
                temp.unlink(missing_ok=True)
            self._overrides = updated
            return self.effective()
