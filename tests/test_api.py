import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from comfy_run.api import Api, ComfyRunError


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
