"""접속 주소 결정과 저장."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

DEFAULT_URL = "http://127.0.0.1:7005"
ENV_VAR = "COMFYUI_URL"


def default_config_path() -> Path:
    return Path.home() / ".config" / "comfy-run" / "config.json"


def resolve_url(env: Mapping[str, str], path: Path) -> str:
    """환경변수 > 설정 파일 > 기본값 순서로 주소를 고른다."""
    url = env.get(ENV_VAR)
    if not url:
        url = _read_file_url(path)
    return (url or DEFAULT_URL).rstrip("/")


def save_url(url: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"url": url.rstrip("/")}) + "\n", encoding="utf-8")


def _read_file_url(path: Path) -> str | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    url = data.get("url") if isinstance(data, dict) else None
    return url if isinstance(url, str) and url else None
