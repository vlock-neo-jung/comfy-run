"""ComfyUI HTTP 클라이언트와 예외."""

from __future__ import annotations

import http.client
import json
import mimetypes
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from comfy_run import __version__

# Cloudflare 가 기본 Python-urllib User-Agent 를 막으므로 자체 User-Agent 를 보낸다.
USER_AGENT = f"comfy-run/{__version__}"


class ComfyRunError(Exception):
    """사용자에게 보여 줄 에러. main 이 잡아 stderr 에 출력하고 exit_code 로 끝낸다."""

    def __init__(self, message: str, hint: str | None = None, exit_code: int = 1):
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.exit_code = exit_code


class HttpError(ComfyRunError):
    """서버가 2xx 가 아닌 상태로 답했다. body 는 JSON 이면 파싱한 값, 아니면 문자열."""

    def __init__(self, status: int, body: Any, path: str | None = None):
        where = f" {path}" if path else ""
        summary = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
        super().__init__(f"ComfyUI 요청 실패 (HTTP {status}{where}): {summary[:500]}")
        self.status = status
        self.body = body


class ConnectionFailed(ComfyRunError):
    """서버에 닿지 못했다. 잠시 뒤 다시 시도하면 될 수 있다."""


class GatewayError(ComfyRunError):
    """게이트웨이가 {"error": {"code", "message", "hint"}} 본문으로 답했다."""

    def __init__(self, status: int, code: str, message: str, hint: str | None = None):
        super().__init__(message, hint)
        self.status = status
        self.code = code


class AuthFailed(ComfyRunError):
    """서비스 토큰이 없거나 거부되었다."""


class Api:
    def __init__(self, base_url: str, timeout: float = 30.0, headers: dict[str, str] | None = None):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.headers = {"User-Agent": USER_AGENT, **(headers or {})}

    # 공개 메서드

    def get_json(self, path: str, params: dict | None = None) -> Any:
        return _parse_json(self._request("GET", _with_query(path, params)), path)

    def post_json(self, path: str, body: dict) -> Any:
        data = json.dumps(body).encode("utf-8")
        raw = self._request("POST", path, data, {"Content-Type": "application/json"})
        return _parse_json(raw, path)

    def upload(self, local_path: Path, subfolder: str, name: str | None = None) -> dict:
        boundary = uuid.uuid4().hex
        content_type = mimetypes.guess_type(local_path.name)[0] or "application/octet-stream"
        filename = (name or local_path.name).replace('"', "%22").replace("\r", "").replace("\n", "")
        parts = [
            _form_field(boundary, "subfolder", subfolder),
            _form_field(boundary, "type", "input"),
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="image"; filename="{filename}"\r\n'
                f"Content-Type: {content_type}\r\n\r\n"
            ).encode("utf-8")
            + local_path.read_bytes()
            + b"\r\n",
            f"--{boundary}--\r\n".encode("utf-8"),
        ]
        headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
        return _parse_json(self._request("POST", "/upload/image", b"".join(parts), headers), "/upload/image")

    def download(self, filename: str, subfolder: str, type_: str, dest: Path) -> None:
        path = _with_query("/view", {"filename": filename, "subfolder": subfolder, "type": type_})
        data = self._request("GET", path)
        dest.write_bytes(data)

    # 내부

    def _request(self, method: str, path: str, data: bytes | None = None,
                 headers: dict | None = None) -> bytes:
        url = self.base_url + path
        try:
            req = urllib.request.Request(url, data=data, headers={**self.headers, **(headers or {})},
                                         method=method)
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            raw = e.read()
            raise _classify(e.code, _parse_body(raw), path.split("?")[0]) from None
        except ValueError:
            raise ComfyRunError(
                f"ComfyUI 주소 형식이 잘못되었습니다: {self.base_url}",
                hint="COMFYUI_URL 이나 comfy-run setup --url http://<호스트>:7005 로 주소를 고치세요",
            ) from None
        except (urllib.error.URLError, http.client.HTTPException, OSError):
            raise self._connection_error() from None

    def _connection_error(self) -> ComfyRunError:
        return ConnectionFailed(
            f"ComfyUI 서버({self.base_url})에 연결할 수 없습니다",
            hint="comfy-run setup --url http://<호스트>:7005 로 주소를 확인하세요",
        )


def _classify(status: int, body: Any, path: str) -> ComfyRunError:
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict) and isinstance(err.get("code"), str) and isinstance(err.get("message"), str):
        hint = err.get("hint") if isinstance(err.get("hint"), str) else None
        if err["code"] == "comfyui_unavailable":
            return ConnectionFailed(err["message"], hint)
        return GatewayError(status, err["code"], err["message"], hint)
    if status in (401, 403):
        return AuthFailed(
            f"서버가 인증을 거부했습니다 (HTTP {status})",
            hint="서비스 토큰을 확인하세요: comfy-run setup --url <주소> "
                 "--access-client-id <ID> --access-client-secret <Secret>",
        )
    if status in (502, 503, 504, 530):
        return ConnectionFailed(f"서버가 잠시 응답하지 않습니다 (HTTP {status})")
    return HttpError(status, body, path)


def _with_query(path: str, params: dict | None) -> str:
    return f"{path}?{urlencode(params)}" if params else path


def _form_field(boundary: str, name: str, value: str) -> bytes:
    return (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
        f"{value}\r\n"
    ).encode("utf-8")


def _parse_body(raw: bytes) -> Any:
    text = raw.decode("utf-8", errors="replace")
    try:
        return json.loads(text)
    except ValueError:
        return text


def _parse_json(raw: bytes, path: str) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8", errors="replace"))
    except ValueError:
        raise ComfyRunError(
            f"ComfyUI 가 아닌 응답을 받았습니다 ({path.split('?')[0]})",
            hint="주소가 ComfyUI 서버(포트 7005)를 가리키는지 comfy-run status 로 확인하세요",
        ) from None
