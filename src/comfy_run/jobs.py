"""작업 제출 · 대기 · 결과 다운로드."""

from __future__ import annotations

import sys
import time
import uuid
from pathlib import Path
from typing import Callable
from urllib.parse import quote

from comfy_run.api import Api, ComfyRunError, ConnectionFailed, HttpError
from comfy_run.errors import (INTERNAL_PREFIX, execution_error_message, is_internal,
                              node_error_messages)
from comfy_run.presets import INTERNAL_HINT, ParamSpec

POLL_SECONDS = 1.0
PROGRESS_EVERY = 10.0
MAX_CONNECTION_RETRIES = 5


def submit(api: Api, workflow: dict, specs: dict[str, ParamSpec], preset: str | None = None,
           job_id: str | None = None, extra: dict | None = None) -> str:
    prompt_id = job_id or str(uuid.uuid4())
    body = {"prompt": workflow, "client_id": uuid.uuid4().hex, "prompt_id": prompt_id}
    if extra:
        body["extra_data"] = {"comfy_run": extra}
    try:
        res = api.post_json("/prompt", body)
    except ConnectionFailed as e:
        raise ComfyRunError(e.message, hint=f"요청이 서버에 들어갔을 수 있습니다. "
                                            f"연결이 돌아오면 comfy-run status {prompt_id} 로 확인하세요") from None
    except HttpError as e:
        if e.status != 400 or not isinstance(e.body, dict):
            raise
        node_errors = e.body.get("node_errors") or {}
        if node_errors:
            message = "\n".join(node_error_messages(node_errors, specs))
        else:
            err = e.body.get("error") or {}
            message = f"{INTERNAL_PREFIX}: {err.get('message', '')} {err.get('details', '')}".rstrip()
        if is_internal(message):
            raise ComfyRunError(message, hint=INTERNAL_HINT) from None
        raise ComfyRunError(message, hint=f"comfy-run describe {preset or '<프리셋>'} 으로 파라미터를 확인하세요") from None
    return res.get("prompt_id", prompt_id) if isinstance(res, dict) else prompt_id


def queue_position(api: Api, job_id: str) -> int | None:
    """앞에 있는 작업 수. 실행 중이면 0, 큐에 없으면 None."""
    queue = api.get_json("/queue")
    running = queue.get("queue_running", [])
    pending = queue.get("queue_pending", [])
    if any(item[1] == job_id for item in running):
        return 0
    for item in pending:
        if item[1] == job_id:
            return len(running) + sum(1 for other in pending if other[0] < item[0])
    return None


def collect_outputs(detail: dict) -> list[dict]:
    """저장 노드의 type=output 결과. 노드 ID · key 순."""
    found = []
    outputs = detail.get("outputs") or {}
    for node_id in sorted(outputs, key=_node_sort_key):
        node_out = outputs[node_id]
        if not isinstance(node_out, dict):
            continue
        for key in sorted(node_out):
            items = node_out[key]
            if not isinstance(items, list):
                continue
            for item in items:
                if isinstance(item, dict) and item.get("filename") and item.get("type") == "output":
                    found.append(item)
    return found


def unique_path(out_dir: Path, filename: str) -> Path:
    name = Path(filename).name
    path = out_dir / name
    stem, suffix = Path(name).stem, Path(name).suffix
    n = 1
    while path.exists():
        path = out_dir / f"{stem}_{n}{suffix}"
        n += 1
    return path


def get_job(api: Api, job_id: str) -> dict:
    try:
        return api.get_json("/api/jobs/" + quote(job_id, safe=""))
    except HttpError as e:
        if e.status == 404:
            raise ComfyRunError(f"작업 없음: {job_id}",
                                hint="comfy-run status 로 서버 상태를 확인하세요") from None
        raise


def wait(api: Api, job_id: str, timeout: float, out_dir: Path, specs: dict | None,
         progress: Callable[[str], None], clock=time.monotonic, sleep=time.sleep) -> tuple[int, dict]:
    start = clock()
    last_state, last_report, run_started = None, None, None
    failures = 0
    while True:
        try:
            job = get_job(api, job_id)
            failures = 0
        except ConnectionFailed as e:
            failures += 1
            if failures > MAX_CONNECTION_RETRIES:
                raise ComfyRunError(e.message, hint=f"작업은 서버에서 계속 실행 중일 수 있습니다. "
                                                    f"연결이 돌아오면 comfy-run wait {job_id} -o <폴더>") from None
            if clock() - start >= timeout:
                return 3, {"job": job_id, "status": "running"}
            sleep(POLL_SECONDS)
            continue
        status = job.get("status")
        if status == "completed":
            return 0, _finish(api, job_id, job, out_dir)
        if status == "failed":
            message = execution_error_message(job.get("execution_status") or {}, specs)
            raise ComfyRunError(message, hint=INTERNAL_HINT if is_internal(message) else None)
        if status == "cancelled":
            raise ComfyRunError(f"작업이 취소되었습니다: {job_id}")

        now = clock()
        if status == "in_progress":
            run_started = now if run_started is None else run_started
            state = ("in_progress",)
            message = f"실행 중 {_mmss(now - run_started)}"
        else:
            try:
                ahead = queue_position(api, job_id)
            except ConnectionFailed:
                ahead = None
            state = ("pending", ahead)
            message = f"대기 중 (앞에 {ahead if ahead is not None else '?'}개)"
        if state != last_state or now - last_report >= PROGRESS_EVERY:
            progress(message)
            last_state, last_report = state, now

        if now - start >= timeout:
            return 3, {"job": job_id, "status": "running"}
        sleep(POLL_SECONDS)


def _finish(api: Api, job_id: str, job: dict, out_dir: Path) -> dict:
    outputs = collect_outputs(job)
    try:
        return _download_all(api, job_id, job, outputs, out_dir)
    except OSError as e:
        raise ComfyRunError(f"결과 폴더에 쓸 수 없습니다: {out_dir} ({e.strerror or e})",
                            hint=f"작업은 끝났습니다. 다른 폴더로 comfy-run wait {job_id} -o <폴더>") from None
    except ConnectionFailed as e:
        raise ComfyRunError(e.message, hint=f"작업은 끝났습니다. 연결이 돌아오면 comfy-run wait {job_id} -o <폴더>") from None


def _download_all(api: Api, job_id: str, job: dict, outputs: list[dict], out_dir: Path) -> dict:
    files = []
    if outputs:
        out_dir.mkdir(parents=True, exist_ok=True)
    for item in outputs:
        dest = unique_path(out_dir, item["filename"])
        subfolder = item.get("subfolder", "")
        try:
            api.download(item["filename"], subfolder, item["type"], dest)
        except HttpError as e:
            if e.status != 404:
                raise
            where = f"{subfolder}/{item['filename']}" if subfolder else item["filename"]
            raise ComfyRunError(
                f"서버에 결과 파일이 없습니다: {where}",
                hint="3일 보관 기간이 지났을 수 있습니다. 다시 실행하세요",
            ) from None
        files.append(str(dest))
    if not files:
        sys.stderr.write("알림: 저장된 결과 파일이 없습니다 (프리셋에 Save 노드가 없을 수 있습니다)\n")
    start, end = job.get("execution_start_time"), job.get("execution_end_time")
    seconds = round((end - start) / 1000, 2) if start is not None and end is not None else None
    return {"job": job_id, "status": "success", "files": files, "seconds": seconds}


def _mmss(seconds: float) -> str:
    total = int(seconds)
    return f"{total // 60}:{total % 60:02d}"


def _node_sort_key(node_id: str):
    return (0, int(node_id), "") if str(node_id).isdigit() else (1, 0, str(node_id))
