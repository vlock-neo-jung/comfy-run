"""CLI · 스킬 업데이트와 최소 버전 알림."""

from __future__ import annotations

import os
import subprocess
import sys

from comfy_run.api import Api, HttpError
from comfy_run.presets import preset_path

MIN_VERSION_FILE = ".comfy-run.json"


def version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(part) for part in v.strip().split("."))


def min_version_notice(api: Api, current: str) -> str | None:
    try:
        data = api.get_json(preset_path(MIN_VERSION_FILE))
    except HttpError:
        return None
    minimum = data.get("min_version") if isinstance(data, dict) else None
    try:
        if not minimum or version_tuple(current) >= version_tuple(str(minimum)):
            return None
    except ValueError:
        return None
    return (f"comfy-run {current} 보다 새 버전({minimum} 이상)이 필요합니다. "
            "comfy-run update 를 실행하세요")


def run_update(runner=subprocess.run) -> int:
    try:
        cli = runner(["uv", "tool", "upgrade", "comfy-run"])
    except FileNotFoundError:
        _say("오류: uv 가 없어 CLI 를 업데이트할 수 없습니다")
        return 1
    if cli.returncode != 0:
        _say("오류: CLI 업데이트(uv tool upgrade comfy-run)가 실패했습니다")
        return 1
    env = dict(os.environ, DISABLE_TELEMETRY="1")
    try:
        skill = runner(["npx", "-y", "skills", "update", "comfy-run", "-g"], env=env)
    except FileNotFoundError:
        _say("Node 가 없어 스킬 업데이트를 건너뜁니다")
        return 0
    if skill.returncode != 0:
        _say("오류: 스킬 업데이트(npx skills update comfy-run -g)가 실패했습니다")
        return 1
    return 0


def _say(message: str) -> None:
    sys.stderr.write(message + "\n")
    sys.stderr.flush()
