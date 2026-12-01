"""comfy-run 명령 진입점."""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import uuid
from pathlib import Path
from urllib.parse import quote

from comfy_run import __version__
from comfy_run.api import Api, ComfyRunError
from comfy_run.config import access_headers, default_config_path, resolve_access, resolve_url, save_config
from comfy_run.jobs import get_job, queue_position, submit, wait
from comfy_run.params import apply_values, parse_param_args, prefix_outputs, resolve_values
from comfy_run.presets import fetch_specs, format_describe, list_presets, load_preset
from comfy_run.update import min_version_notice, run_update

MIB = 1024 * 1024
UPLOAD_SUBFOLDER = "comfy-run"
DEFAULT_TIMEOUT = 90.0

EPILOG = """\
사용 순서:
  comfy-run list                      프리셋 찾기
  comfy-run describe <프리셋>          파라미터 확인 (이름을 추측하지 말 것)
  comfy-run run <프리셋> --<파라미터> <값> ... -o <폴더>
  종료 코드 3 이면 comfy-run wait <작업ID> -o <폴더> 를 다시 부른다.

종료 코드: 0 성공, 1 에러, 3 시간 제한 안에 끝나지 않음(작업은 계속 실행 중)
"""


class Parser(argparse.ArgumentParser):
    """인자 오류도 한국어 형식과 종료 코드 1 로 끝낸다."""

    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write(f"오류: {message}\n")
        raise SystemExit(1)


def emit_json(obj) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def print_error(err: ComfyRunError) -> None:
    sys.stderr.write(f"오류: {err.message}\n")
    if err.hint:
        sys.stderr.write(f"힌트: {err.hint}\n")
    sys.stderr.flush()


def progress(message: str) -> None:
    sys.stderr.write(message + "\n")
    sys.stderr.flush()


def build_parser() -> argparse.ArgumentParser:
    parser = Parser(
        prog="comfy-run",
        description="ComfyUI 서버의 검증된 프리셋을 실행한다. 결과는 stdout 에 JSON 한 줄로 쓴다.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"comfy-run {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="<명령>")

    sub.add_parser("list", help="프리셋 이름과 설명 첫 줄")

    p = sub.add_parser("describe", help="프리셋 파라미터 설명")
    p.add_argument("preset", help="프리셋 이름 또는 로컬 프리셋 파일 경로")

    p = sub.add_parser(
        "run", help="프리셋 실행: 업로드 · 실행 · 대기 · 다운로드",
        description="프리셋을 실행하고 결과 파일을 받는다. 파일 파라미터에는 로컬 파일 경로를 넣는다.",
        usage="comfy-run run <프리셋|파일> [--<파라미터> <값> ...] [-o 폴더] [--no-wait] [--timeout 초]",
    )
    p.add_argument("preset", help="프리셋 이름 또는 로컬 프리셋 파일 경로")
    p.add_argument("args", nargs=argparse.REMAINDER,
                   help="--<파라미터> <값> ..., -o 폴더(기본 .), --no-wait, --timeout 초(기본 90)")

    p = sub.add_parser("wait", help="작업 대기 · 결과 다운로드")
    p.add_argument("job", help="작업 ID")
    p.add_argument("-o", "--output", default=".", help="결과 폴더 (기본 .)")
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="최대 대기 초 (기본 90)")

    p = sub.add_parser("status", help="서버 상태(큐 길이 · GPU 메모리) 또는 작업 상태")
    p.add_argument("job", nargs="?", help="작업 ID (없으면 서버 상태)")

    p = sub.add_parser("cancel", help="작업 취소")
    p.add_argument("job", help="작업 ID")

    p = sub.add_parser("setup", help="접속 주소 저장")
    p.add_argument("--url", required=True, help="예: http://<호스트>:7005 또는 https://<게이트웨이 주소>")
    p.add_argument("--access-client-id", help="Cloudflare Access 서비스 토큰 ID")
    p.add_argument("--access-client-secret", help="Cloudflare Access 서비스 토큰 Secret")

    sub.add_parser("update", help="CLI 와 comfy-run 스킬 업데이트")
    return parser


def split_run_args(tokens: list[str]) -> tuple[list[str], str, bool, float]:
    """run 의 나머지 인자를 (파라미터 토큰, -o 폴더, --no-wait, --timeout) 으로 나눈다.

    `--<파라미터>` 다음 토큰은 값으로 보고 건드리지 않는다.
    """
    params: list[str] = []
    out_dir, no_wait, timeout = ".", False, DEFAULT_TIMEOUT
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        name, sep, inline = tok.partition("=")
        if name in ("-o", "--output", "--timeout"):
            if sep:
                value = inline
            elif i + 1 < len(tokens):
                i += 1
                value = tokens[i]
            else:
                raise ComfyRunError(f"{name}: 값이 없습니다")
            if name == "--timeout":
                timeout = _parse_timeout(value)
            else:
                out_dir = value
        elif tok == "--no-wait":
            no_wait = True
        elif tok.startswith("--") and not sep:
            params.append(tok)
            if i + 1 < len(tokens):
                i += 1
                params.append(tokens[i])
        else:
            params.append(tok)
        i += 1
    return params, out_dir, no_wait, timeout


def cmd_setup(args) -> int:
    url = args.url.strip()
    if not url.startswith(("http://", "https://")):
        raise ComfyRunError(f"주소는 http:// 또는 https:// 로 시작해야 합니다: {url}",
                            hint="예: comfy-run setup --url http://<호스트>:7005")
    client_id, secret = args.access_client_id, args.access_client_secret
    if bool(client_id) != bool(secret):
        raise ComfyRunError("--access-client-id 와 --access-client-secret 은 둘 다 줘야 합니다")
    access = (client_id, secret) if client_id else None
    path = default_config_path()
    save_config(path, url, access)
    emit_json({"url": url.rstrip("/"), "access": access is not None, "config": str(path)})
    return 0


def cmd_list(api: Api, args) -> int:
    items = list_presets(api)
    if not items:
        sys.stderr.write("등록된 프리셋이 없습니다\n")
    for name, first_line in items:
        print(f"{name}  {first_line}".rstrip())
    return 0


def cmd_describe(api: Api, args) -> int:
    preset = load_preset(api, args.preset)
    print(format_describe(preset, fetch_specs(api, preset)))
    return 0


def cmd_run(api: Api, args) -> int:
    tokens, out_dir, no_wait, timeout = split_run_args(args.args)
    preset = load_preset(api, args.preset)
    specs = fetch_specs(api, preset)
    raw = parse_param_args(tokens, specs)
    values = resolve_values(specs, raw, random.SystemRandom())
    job_id = str(uuid.uuid4())
    for name, value in values.items():
        if isinstance(value, Path):
            uploaded = api.upload(value, UPLOAD_SUBFOLDER, name=f"{job_id}-{value.name}")
            sub = uploaded.get("subfolder") or ""
            values[name] = f"{sub}/{uploaded['name']}" if sub else uploaded["name"]
    workflow = prefix_outputs(apply_values(preset.workflow, specs, values),
                              f"{UPLOAD_SUBFOLDER}/{job_id}")
    extra: dict = {"params": values}
    if not preset.local:
        extra["preset"] = preset.name
    job_id = submit(api, workflow, specs, preset=preset.name, job_id=job_id, extra=extra)
    progress(f"작업 ID: {job_id}")
    if no_wait:
        emit_json({"job": job_id, "status": "queued", "queue_position": queue_position(api, job_id)})
        return 0
    code, result = wait(api, job_id, timeout, Path(out_dir), specs, progress)
    emit_json(result)
    return code


def cmd_wait(api: Api, args) -> int:
    code, result = wait(api, args.job, args.timeout, Path(args.output), None, progress)
    emit_json(result)
    return code


def cmd_status(api: Api, args) -> int:
    if args.job:
        job = get_job(api, args.job)
        status = job.get("status")
        position = queue_position(api, args.job) if status in ("pending", "in_progress") else None
        emit_json({"job": args.job, "status": status, "queue_position": position})
        return 0
    queue = api.get_json("/queue")
    stats = api.get_json("/system_stats")
    dev = (stats.get("devices") or [{}])[0]
    emit_json({
        "server": api.base_url,
        "running": len(queue.get("queue_running", [])),
        "pending": len(queue.get("queue_pending", [])),
        "vram_free_mb": _mb(dev.get("vram_free")),
        "vram_total_mb": _mb(dev.get("vram_total")),
    })
    return 0


def cmd_cancel(api: Api, args) -> int:
    res = api.post_json(f"/api/jobs/{quote(args.job, safe='')}/cancel", {})
    emit_json({"job": args.job, "cancelled": bool((res or {}).get("cancelled"))})
    return 0


HANDLERS = {"list": cmd_list, "describe": cmd_describe, "run": cmd_run, "wait": cmd_wait,
            "status": cmd_status, "cancel": cmd_cancel}
NOTICE_COMMANDS = {"list", "describe", "run", "wait", "status"}


def _parse_timeout(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError:
        seconds = -1.0
    if not seconds >= 0:
        raise ComfyRunError(f"--timeout: 0 이상의 초가 필요합니다 ({value!r})")
    return seconds


def _mb(value) -> int | None:
    return int(value) // MIB if isinstance(value, (int, float)) else None


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help(sys.stderr)
        return 1
    try:
        if args.command == "setup":
            return cmd_setup(args)
        if args.command == "update":
            return run_update()
        config_path = default_config_path()
        api = Api(resolve_url(os.environ, config_path),
                  headers=access_headers(resolve_access(os.environ, config_path)))
        if args.command in NOTICE_COMMANDS:
            notice = min_version_notice(api, __version__)
            if notice:
                sys.stderr.write(f"알림: {notice}\n")
        return HANDLERS[args.command](api, args)
    except ComfyRunError as err:
        print_error(err)
        return err.exit_code
    except KeyboardInterrupt:
        return 130
    except Exception as err:  # 마지막 안전망: traceback 대신 정해진 에러 형식으로 끝낸다
        print_error(ComfyRunError(f"예상하지 못한 오류: {type(err).__name__}: {err}",
                                  hint="ComfyUI 운영자에게 이 메시지를 알려 주세요"))
        return 1
