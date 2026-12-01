import json
import tempfile
import unittest
from pathlib import Path

from comfy_run.config import resolve_url, save_url


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = Path(self._dir.name)

    def tearDown(self):
        self._dir.cleanup()

    def test_env_wins(self):
        p = self.tmp / "c.json"; p.write_text('{"url": "http://file:7005"}')
        self.assertEqual(resolve_url({"COMFYUI_URL": "http://env:7005/"}, p), "http://env:7005")

    def test_file_used(self):
        p = self.tmp / "c.json"; p.write_text('{"url": "http://file:7005"}')
        self.assertEqual(resolve_url({}, p), "http://file:7005")

    def test_default(self):
        self.assertEqual(resolve_url({}, self.tmp / "none.json"), "http://127.0.0.1:7005")

    def test_save_url_strips_slash(self):
        p = self.tmp / "sub" / "c.json"; save_url("http://h:7005/", p)
        self.assertEqual(json.loads(p.read_text()), {"url": "http://h:7005"})


if __name__ == "__main__":
    unittest.main()
