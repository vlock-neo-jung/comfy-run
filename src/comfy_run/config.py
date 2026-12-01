"""접속 주소 결정과 저장."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Mapping

DEFAULT_URL = "http://127.0.0.1:7005"
ENV_VAR = "COMFYUI_URL"
ACCESS_ID_ENV = "COMFY_RUN_ACCESS_CLIENT_ID"
ACCESS_SECRET_ENV = "COMFY_RUN_ACCESS_CLIENT_SECRET"


def default_config_path() -> Path:
    return Path.home() / ".config" / "comfy-run" / "config.json"


def resolve_url(env: Mapping[str, str], path: Path) -> str:
    """환경변수 > 설정 파일 > 기본값 순서로 주소를 고른다."""
    url = env.get(ENV_VAR)
    if not url:
        url = _read_file_url(path)
    return (url or DEFAULT_URL).rstrip("/")


def resolve_access(env: Mapping[str, str], path: Path) -> tuple[str, str] | None:
    """Access 서비스 토큰. 환경변수 둘이 모두 있으면 그 쌍, 아니면 설정 파일 값."""
    client_id, secret = env.get(ACCESS_ID_ENV), env.get(ACCESS_SECRET_ENV)
    if client_id and secret:
        return client_id, secret
    data = _read_file(path)
    client_id, secret = data.get("access_client_id"), data.get("access_client_secret")
    if isinstance(client_id, str) and client_id and isinstance(secret, str) and secret:
        return client_id, secret
    return None


def access_headers(access: tuple[str, str] | None) -> dict[str, str]:
    if not access:
        return {}
    return {"CF-Access-Client-Id": access[0], "CF-Access-Client-Secret": access[1]}


def save_config(path: Path, url: str, access: tuple[str, str] | None) -> None:
    data: dict[str, str] = {"url": url.rstrip("/")}
    if access:
        data["access_client_id"], data["access_client_secret"] = access
    path.parent.mkdir(parents=True, exist_ok=True)
    # Secret 이 있으면 처음부터 600 으로 만든다(만든 뒤 chmod 하면 잠깐 열려 있다)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600 if access else 0o666)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        if access:
            os.fchmod(fd, 0o600)  # 이미 있던 파일의 권한도 쓰기 전에 맞춘다
        f.write(json.dumps(data) + "\n")


def _read_file(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _read_file_url(path: Path) -> str | None:
    url = _read_file(path).get("url")
    return url if isinstance(url, str) and url else None
