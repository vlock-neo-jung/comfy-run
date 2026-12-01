"""파라미터 인자 파싱, 값 변환, 워크플로우 적용."""

from __future__ import annotations

import copy
import math
import random
from pathlib import Path
from typing import Any

from comfy_run.api import ComfyRunError
from comfy_run.presets import ParamSpec

class ParamError(ComfyRunError):
    """파라미터 값이 잘못되었다. code: "param_out_of_range" | "invalid_param"."""

    def __init__(self, message: str, code: str, hint: str | None = None):
        super().__init__(message, hint=hint)
        self.code = code


BOOL_VALUES = {"true": True, "1": True, "yes": True, "false": False, "0": False, "no": False}
MAX_HINT_OPTIONS = 20
RANDOM_FALLBACK_MAX = 2**32 - 1


def available_hint(specs: dict[str, ParamSpec]) -> str:
    return "사용 가능: " + ", ".join(f"--{n}" for n in specs)


def parse_param_args(tokens: list[str], specs: dict[str, ParamSpec]) -> dict[str, str]:
    """`--name value` 와 `--name=value` 를 {name: value} 로 바꾼다. 값은 다음 토큰을 그대로 쓴다."""
    result: dict[str, str] = {}
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if not tok.startswith("--") or tok == "--":
            raise ComfyRunError(f"알 수 없는 인자: {tok}",
                                hint="파라미터는 --이름 값 형식으로 줍니다. " + available_hint(specs))
        name, sep, value = tok[2:].partition("=")
        if name not in specs:
            raise ComfyRunError(f"알 수 없는 파라미터: --{name}", hint=available_hint(specs))
        if not sep:
            if i + 1 >= len(tokens):
                raise ComfyRunError(f"--{name}: 값이 없습니다")
            i += 1
            value = tokens[i]
        result[name] = value
        i += 1
    return result


def coerce(spec: ParamSpec, raw: str) -> Any:
    """문자열 인자를 파라미터 종류에 맞는 값으로 바꾼다. FILE 은 Path."""
    flag = f"--{spec.name}"
    if spec.kind == "TEXT":
        return raw
    if spec.kind == "INT":
        try:
            value = int(raw.strip())
        except ValueError:
            raise ComfyRunError(f"{flag}: 정수가 필요합니다 ({raw!r})") from None
        return _check_range(spec, value)
    if spec.kind == "FLOAT":
        try:
            value = float(raw.strip())
        except ValueError:
            value = math.nan
        if not math.isfinite(value):
            raise ComfyRunError(f"{flag}: 숫자가 필요합니다 ({raw!r})")
        return _check_range(spec, value)
    if spec.kind == "BOOL":
        key = raw.strip().lower()
        if key not in BOOL_VALUES:
            raise ComfyRunError(f"{flag}: true 또는 false 가 필요합니다 ({raw!r})")
        return BOOL_VALUES[key]
    if spec.kind == "CHOICE":
        options = spec.options or []
        for option in options:
            if str(option) == raw:
                return option
        if not options:
            return raw
        shown = ", ".join(str(o) for o in options[:MAX_HINT_OPTIONS])
        more = f" … (총 {len(options)}개)" if len(options) > MAX_HINT_OPTIONS else ""
        raise ComfyRunError(f"{flag}: 허용되지 않는 값 {raw!r}", hint=f"선택지: {shown}{more}")
    if spec.kind == "FILE":
        path = Path(raw).expanduser()
        if not path.is_file():
            raise ComfyRunError(f"{flag}: 파일을 찾을 수 없습니다: {raw}")
        return path
    raise ComfyRunError(f"{flag}: 알 수 없는 파라미터 종류 {spec.kind}")


def resolve_values(specs: dict[str, ParamSpec], raw: dict[str, str],
                   rng: random.Random) -> dict[str, Any]:
    """지정한 값과 "random" 기본값만 담는다. 나머지는 워크플로우 값을 그대로 쓴다."""
    missing = [f"--{n}" for n, s in specs.items() if s.required and n not in raw]
    if missing:
        raise ComfyRunError("필수 파라미터가 없습니다: " + ", ".join(missing))
    values: dict[str, Any] = {}
    for name, text in raw.items():
        spec = specs[name]
        if spec.kind == "INT" and text.strip().lower() == "random":
            values[name] = _random_int(spec, rng)
        else:
            values[name] = coerce(spec, text)
    for name, spec in specs.items():
        if name not in values and spec.default == "random":
            values[name] = _random_int(spec, rng)
    return values


def apply_values(workflow: dict, specs: dict[str, ParamSpec], values: dict[str, Any]) -> dict:
    out = copy.deepcopy(workflow)
    for name, value in values.items():
        spec = specs[name]
        out[spec.node].setdefault("inputs", {})[spec.input] = value
    return out


def prefix_outputs(workflow: dict, prefix: str) -> dict:
    """모든 노드의 문자열 filename_prefix 앞에 `<prefix>/` 를 붙인 복사본."""
    out = copy.deepcopy(workflow)
    for node in out.values():
        inputs = node.get("inputs") if isinstance(node, dict) else None
        if isinstance(inputs, dict) and isinstance(inputs.get("filename_prefix"), str):
            inputs["filename_prefix"] = f"{prefix}/{inputs['filename_prefix']}"
    return out


def validate_values(specs: dict[str, ParamSpec], values: dict[str, Any]) -> dict[str, Any]:
    """JSON 으로 받은 값을 검사해 그대로 돌려준다. FILE 은 문자열이면 통과한다(소유 확인은 호출자 몫)."""
    for name in values:
        if name not in specs:
            raise ParamError(f"알 수 없는 파라미터: {name}", "invalid_param", hint=available_hint(specs))
    missing = [n for n, s in specs.items() if s.required and n not in values]
    if missing:
        raise ParamError("필수 파라미터가 없습니다: " + ", ".join(missing), "invalid_param")
    for name, value in values.items():
        spec = specs[name]
        shown = f"{name}: 받은 값 {value!r}"
        if spec.kind == "INT":
            if isinstance(value, bool) or not isinstance(value, int):
                raise ParamError(f"{shown} - 정수가 필요합니다", "invalid_param")
            _check_range(spec, value, name)
        elif spec.kind == "FLOAT":
            if isinstance(value, bool) or not isinstance(value, (int, float)) \
                    or (isinstance(value, float) and not math.isfinite(value)):
                raise ParamError(f"{shown} - 유한한 숫자가 필요합니다", "invalid_param")
            _check_range(spec, value, name)
        elif spec.kind == "BOOL":
            if not isinstance(value, bool):
                raise ParamError(f"{shown} - true 또는 false 가 필요합니다", "invalid_param")
        elif spec.kind in ("TEXT", "FILE"):
            if not isinstance(value, str):
                raise ParamError(f"{shown} - 문자열이 필요합니다", "invalid_param")
        elif spec.kind == "CHOICE":
            options = spec.options or []
            if options:
                ok = any(type(value) is type(o) and value == o for o in options)
            else:
                ok = isinstance(value, str)
            if not ok:
                shown_opts = ", ".join(str(o) for o in options[:MAX_HINT_OPTIONS])
                raise ParamError(f"{shown} - 허용되지 않는 값입니다", "invalid_param",
                                 hint=f"선택지: {shown_opts}" if options else None)
        else:
            raise ParamError(f"{name}: 알 수 없는 파라미터 종류 {spec.kind}", "invalid_param")
    return values


def _check_range(spec: ParamSpec, value, label: str | None = None):
    name = label or f"--{spec.name}"
    if (spec.minimum is not None and value < spec.minimum) or \
            (spec.maximum is not None and value > spec.maximum):
        lo = "-∞" if spec.minimum is None else spec.minimum
        hi = "∞" if spec.maximum is None else spec.maximum
        raise ParamError(f"{name}: 받은 값 {value} 이(가) 허용 범위 {lo}~{hi} 밖입니다",
                         "param_out_of_range")
    return value


def _random_int(spec: ParamSpec, rng: random.Random) -> int:
    # 무작위 값은 seed 용이라 0 이상으로 뽑는다. PrimitiveInt 처럼 음수까지 열린 범위도 같다.
    low = max(0, int(spec.minimum)) if spec.minimum is not None else 0
    high = int(spec.maximum) if spec.maximum is not None else RANDOM_FALLBACK_MAX
    return rng.randint(low, high)
