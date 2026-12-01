import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from comfy_run.api import (Api, AuthFailed, ComfyRunError, ConnectionFailed,
                           GatewayError, HttpError)


class HtmlHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"<html><body>login</body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class StatusHandler(BaseHTTPRequestHandler):
    status = 200
    body = b"{}"
    seen: dict = {}

    def do_GET(self):
        type(self).seen = {k.lower(): v for k, v in self.headers.items()}
        self.send_response(self.status)
        self.send_header("Content-Length", str(len(self.body)))
        self.end_headers()
        self.wfile.write(self.body)

    do_POST = do_GET

    def log_message(self, *args):
        pass


def serve(status, body, **kw):
    handler = type("H", (StatusHandler,), {"status": status, "body": body if isinstance(body, bytes) else body.encode(), "seen": {}})
    server = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, handler, Api(f"http://127.0.0.1:{server.server_port}", **kw)


class GatewayTest(unittest.TestCase):
    def call(self, status, body, **kw):
        server, handler, api = serve(status, body, **kw)
        try:
            return handler, api.post_json("/prompt", {})
        finally:
            server.shutdown(); server.server_close()

    def fail(self, status, body):
        server, handler, api = serve(status, body)
        try:
            with self.assertRaises(ComfyRunError) as cm:
                api.post_json("/prompt", {})
        finally:
            server.shutdown(); server.server_close()
        return cm.exception

    def test_headers_sent(self):
        handler, _ = self.call(200, "{}", headers={"CF-Access-Client-Id": "i"})
        self.assertEqual(handler.seen.get("cf-access-client-id"), "i")

    def test_user_agent_on_json_request(self):
        from comfy_run import __version__
        handler, _ = self.call(200, "{}", headers={"CF-Access-Client-Id": "i"})
        self.assertEqual(handler.seen.get("user-agent"), f"comfy-run/{__version__}")
        self.assertEqual(handler.seen.get("cf-access-client-id"), "i")

    def test_user_agent_on_upload(self):
        import tempfile
        from pathlib import Path
        from comfy_run import __version__
        server, handler, api = serve(200, "{}", headers={"CF-Access-Client-Id": "i"})
        try:
            with tempfile.TemporaryDirectory() as d:
                f = Path(d) / "a.png"
                f.write_bytes(b"x")
                api.upload(f, "sub")
        finally:
            server.shutdown(); server.server_close()
        self.assertEqual(handler.seen.get("user-agent"), f"comfy-run/{__version__}")
        self.assertEqual(handler.seen.get("cf-access-client-id"), "i")

    def test_gateway_error_shows_message(self):
        e = self.fail(429, '{"error":{"code":"active_job_limit","message":"M","hint":"H"}}')
        self.assertIsInstance(e, GatewayError)
        self.assertEqual((e.code, e.message, e.hint, e.status), ("active_job_limit", "M", "H", 429))

    def test_gateway_unavailable_is_connection_failed(self):
        e = self.fail(502, '{"error":{"code":"comfyui_unavailable","message":"M","hint":"H"}}')
        self.assertIsInstance(e, ConnectionFailed)
        self.assertEqual((e.message, e.hint), ("M", "H"))

    def test_403_html_is_auth_failed(self):
        e = self.fail(403, "<html>denied</html>")
        self.assertIsInstance(e, AuthFailed)
        self.assertEqual(e.message, "서버가 인증을 거부했습니다 (HTTP 403)")
        self.assertIn("--access-client-id", e.hint)

    def test_401_gateway_body_is_gateway_error(self):
        e = self.fail(401, '{"error":{"code":"unauthorized","message":"M","hint":"H"}}')
        self.assertIsInstance(e, GatewayError)
        self.assertEqual((e.code, e.message, e.hint, e.status), ("unauthorized", "M", "H", 401))

    def test_530_is_connection_failed(self):
        e = self.fail(530, "<html>x</html>")
        self.assertIsInstance(e, ConnectionFailed)
        self.assertEqual(e.message, "서버가 잠시 응답하지 않습니다 (HTTP 530)")

    def test_other_status_is_http_error(self):
        self.assertIsInstance(self.fail(500, "boom"), HttpError)


class ApiTest(unittest.TestCase):
    def test_connection_refused(self):
        with self.assertRaises(ComfyRunError) as cm:
            Api("http://127.0.0.1:9", timeout=2).get_json("/queue")
        self.assertIn("http://127.0.0.1:9", cm.exception.message)
        self.assertIn("comfy-run setup", cm.exception.hint)

    def test_invalid_url(self):
        with self.assertRaises(ComfyRunError) as cm:
            Api("localhost").get_json("/queue")
        self.assertIn("localhost", cm.exception.message)

    def test_non_json_success_body(self):
        server = HTTPServer(("127.0.0.1", 0), HtmlHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with self.assertRaises(ComfyRunError) as cm:
                Api(f"http://127.0.0.1:{server.server_port}").get_json("/queue")
        finally:
            server.shutdown(); server.server_close()
        self.assertIn("/queue", cm.exception.message)
        self.assertIn("ComfyUI", cm.exception.hint)


if __name__ == "__main__":
    unittest.main()
