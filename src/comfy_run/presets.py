"""프리셋 읽기, 파라미터 스펙 해석, describe 출력."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

from comfy_run.api import Api, ComfyRunError, HttpError

PRESET_DIR = "presets"
INTERNAL_HINT = "ComfyUI 운영자에게 프리셋 수정을 요청하세요"
FILE_KINDS = ("image", "video", "audio")
SIMPLE_KINDS = {"INT": "INT", "FLOAT": "FLOAT", "STRING": "TEXT", "BOOLEAN": "BOOL"}
MAX_SHOWN_OPTIONS = 10


@dataclass
class Preset:
    name: str
    description: str
    params: dict[str, dict]
    workflow: dict
    local: bool = False


@dataclass
class ParamSpec:
    name: str
    node: str
    input: str
    kind: str  # TEXT | INT | FLOAT | BOOL | CHOICE | FILE
    file_kind: str | None
    minimum: float | None
    maximum: float | None
    options: list | None
    default: Any  # 워크플로우의 현재 값 또는 "random"
    required: bool
    description: str


def internal_error(reason: str) -> ComfyRunError:
    return ComfyRunError(f"프리셋 내부 오류: {reason}", hint=INTERNAL_HINT)


def preset_path(name: str) -> str:
    return "/api/userdata/" + quote(f"{PRESET_DIR}/{name}", safe="")


def load_preset(api: Api, source: str) -> Preset:
    """source 가 로컬 파일이면 그 파일을, 아니면 서버의 presets/<source>.json 을 읽는다."""
    local = Path(source)
    if local.is_file():
        try:
            data = json.loads(local.read_text(encoding="utf-8"))
        except ValueError as e:
            raise ComfyRunError(f"프리셋 파일이 올바른 JSON 이 아닙니다: {source} ({e})") from None
        preset = parse_preset(local.stem, data)
        preset.local = True
        return preset
    if "/" in source or source.endswith(".json"):
        raise ComfyRunError(f"프리셋 파일을 찾을 수 없습니다: {source}",
                            hint="프리셋 이름은 comfy-run list 로 확인하세요")
    try:
        data = api.get_json(preset_path(f"{source}.json"))
    except HttpError as e:
        if e.status == 404:
            raise ComfyRunError(f"프리셋이 없습니다: {source}",
                                hint="comfy-run list 로 사용 가능한 프리셋을 확인하세요") from None
        raise
    return parse_preset(source, data)


def list_presets(api: Api) -> list[tuple[str, str]]:
    """(이름, description 첫 줄) 목록, 이름순. presets 폴더가 없으면 빈 목록."""
    try:
        files = api.get_json("/api/userdata", {"dir": PRESET_DIR})
    except HttpError as e:
        if e.status == 404:
            return []
        raise
    names = sorted(f[: -len(".json")] for f in files or []
                   if isinstance(f, str) and f.endswith(".json") and not f.startswith("."))
    result = []
    for name in names:
        try:
            first = load_preset(api, name).description.strip().splitlines()[:1]
            result.append((name, first[0] if first else ""))
        except ComfyRunError:
            result.append((name, "(프리셋 파일을 읽을 수 없음)"))
    return result


def fetch_specs(api: Api, preset: Preset) -> dict[str, ParamSpec]:
    """파라미터가 가리키는 노드 종류마다 /object_info/<종류> 를 한 번씩 읽는다."""
    object_info: dict[str, dict] = {}
    for cfg in preset.params.values():
        node = preset.workflow.get(str(cfg.get("node")))
        class_type = node.get("class_type") if isinstance(node, dict) else None
        if isinstance(class_type, str) and class_type not in object_info:
            info = api.get_json("/object_info/" + quote(class_type, safe=""))
            object_info[class_type] = (info or {}).get(class_type)
    return build_specs(preset, {k: v for k, v in object_info.items() if v})


def build_specs(preset: Preset, object_info: dict[str, dict]) -> dict[str, ParamSpec]:
    return {name: _build_spec(preset, name, cfg, object_info)
            for name, cfg in preset.params.items()}


def format_describe(preset: Preset, specs: dict[str, ParamSpec]) -> str:
    lines = [f"{preset.name} — {preset.description.strip()}", "", "파라미터:"]
    for spec in specs.values():
        lines.append("  " + "  ".join(_describe_parts(spec)))
    example = [f"comfy-run run {preset.name}"]
    for spec in specs.values():
        if spec.required:
            example.append(f"--{spec.name} {'<파일 경로>' if spec.kind == 'FILE' else '<값>'}")
    lines += ["", "예: " + " ".join(example) + " -o <폴더>"]
    if any(s.kind == "FILE" for s in specs.values()):
        lines.append("파일 파라미터에는 로컬 파일 경로를 넣는다. comfy-run 이 ComfyUI 서버로 올린다.")
    return "\n".join(lines)


def parse_preset(name: str, data: Any) -> Preset:
    if not isinstance(data, dict) or not isinstance(data.get("workflow"), dict):
        raise internal_error(f"{name}: workflow 가 없습니다")
    params = data.get("params") or {}
    if not isinstance(params, dict):
        raise internal_error(f"{name}: params 형식이 잘못되었습니다")
    return Preset(name=name, description=str(data.get("description", "")),
                  params=params, workflow=data["workflow"])


# 내부


def _build_spec(preset: Preset, name: str, cfg: dict, object_info: dict[str, dict]) -> ParamSpec:
    node_id, input_name = str(cfg.get("node")), cfg.get("input")
    node = preset.workflow.get(node_id)
    if not isinstance(node, dict):
        raise internal_error(f"--{name} 이 가리키는 노드 {node_id} 가 워크플로우에 없습니다")
    class_type = node.get("class_type")
    info = object_info.get(class_type)
    if not info:
        raise internal_error(f"노드 종류 {class_type} 를 서버에서 찾을 수 없습니다 (--{name})")
    inputs = info.get("input", {})
    spec = inputs.get("required", {}).get(input_name) or inputs.get("optional", {}).get(input_name)
    if not spec:
        raise internal_error(f"{class_type} 에 입력 {input_name} 이 없습니다 (--{name})")
    current = node.get("inputs", {}).get(input_name)
    if isinstance(current, list):
        raise internal_error(f"--{name} 이 가리키는 {class_type}.{input_name} 은 다른 노드에 연결되어 있습니다")

    type_, opts = spec[0], (spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {})
    kind, file_kind, options = _kind_of(type_, opts)
    if kind is None:
        raise internal_error(f"--{name}: 입력 타입 {type_} 은 파라미터로 쓸 수 없습니다")

    default = current
    if "default" in cfg:
        if cfg["default"] != "random" or kind != "INT":
            raise internal_error(f"--{name}: default 는 INT 파라미터의 \"random\" 만 쓸 수 있습니다")
        default = "random"

    numeric = kind in ("INT", "FLOAT")
    for key in ("min", "max"):
        if key in cfg and not numeric:
            raise internal_error(f"--{name}: {key} 는 INT · FLOAT 파라미터에만 쓸 수 있습니다")
        if key in cfg and (isinstance(cfg[key], bool) or not isinstance(cfg[key], (int, float))):
            raise internal_error(f"--{name}: {key} 는 숫자여야 합니다")
    return ParamSpec(
        name=name, node=node_id, input=input_name, kind=kind, file_kind=file_kind,
        minimum=cfg.get("min", opts.get("min")) if numeric else None,
        maximum=cfg.get("max", opts.get("max")) if numeric else None,
        options=options, default=default, required=bool(cfg.get("required", False)),
        description=str(cfg.get("description", "")),
    )


def _kind_of(type_: Any, opts: dict) -> tuple[str | None, str | None, list | None]:
    for fk in FILE_KINDS:
        if opts.get(f"{fk}_upload"):
            return "FILE", fk, None
    if isinstance(type_, list):
        return "CHOICE", None, type_
    if type_ == "COMBO":
        return "CHOICE", None, list(opts.get("options", []))
    return SIMPLE_KINDS.get(type_), None, None


def _describe_parts(spec: ParamSpec) -> list[str]:
    parts = [f"--{spec.name}", spec.kind]
    if spec.required:
        parts.append("(필수)")
    if spec.minimum is not None and spec.maximum is not None:
        parts.append(f"범위 {spec.minimum}~{spec.maximum}")
    elif spec.minimum is not None:
        parts.append(f"최소 {spec.minimum}")
    elif spec.maximum is not None:
        parts.append(f"최대 {spec.maximum}")
    if not spec.required and spec.kind != "FILE" and spec.default not in (None, ""):
        parts.append(f"기본 {_short(spec.default)}")
    if spec.options:
        shown = ", ".join(str(o) for o in spec.options[:MAX_SHOWN_OPTIONS])
        more = f" … (총 {len(spec.options)}개)" if len(spec.options) > MAX_SHOWN_OPTIONS else ""
        parts.append(f"선택지 {shown}{more}")
    if spec.file_kind:
        parts.append(f"파일: {spec.file_kind}")
    if spec.description:
        parts.append(spec.description)
    return parts


def _short(value: Any, limit: int = 60) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"
