"""ComfyUI 검증 · 실행 에러를 파라미터 이름이 든 메시지로 바꾼다."""

from __future__ import annotations

from comfy_run.presets import ParamSpec

INTERNAL_PREFIX = "프리셋 내부 오류"


def node_error_messages(node_errors: dict, specs: dict[str, ParamSpec] | None) -> list[str]:
    messages = []
    for node_id, info in node_errors.items():
        class_type = info.get("class_type", "")
        for err in info.get("errors", []):
            message = err.get("message", "")
            details = err.get("details", "")
            input_name = (err.get("extra_info") or {}).get("input_name")
            param = _param_for(specs, str(node_id), input_name)
            if param:
                messages.append(f"--{param}: {message}: {details}" if details else f"--{param}: {message}")
            else:
                messages.append(f"{INTERNAL_PREFIX} (노드 {node_id} {class_type}): {message} {details}".rstrip())
    return messages


def execution_error_message(execution_status: dict, specs: dict[str, ParamSpec] | None) -> str:
    data = None
    for entry in execution_status.get("messages", []):
        if isinstance(entry, (list, tuple)) and len(entry) >= 2 and entry[0] == "execution_error":
            data = entry[1]
    if not isinstance(data, dict):
        return "작업이 실패했습니다 (서버가 원인을 알려 주지 않았습니다)"
    node_id = str(data.get("node_id", "?"))
    node_type = data.get("node_type", "")
    reason = str(data.get("exception_message", "")).strip()
    params = [f"--{n}" for n, s in (specs or {}).items() if s.node == node_id]
    if params:
        return f"실행 실패 (노드 {node_id} {node_type}, 관련 파라미터 {', '.join(params)}): {reason}"
    return f"{INTERNAL_PREFIX} (노드 {node_id} {node_type}): {reason}"


def is_internal(message: str) -> bool:
    return INTERNAL_PREFIX in message


def _param_for(specs: dict[str, ParamSpec] | None, node_id: str, input_name: str | None) -> str | None:
    for name, spec in (specs or {}).items():
        if spec.node == node_id and spec.input == input_name:
            return name
    return None
