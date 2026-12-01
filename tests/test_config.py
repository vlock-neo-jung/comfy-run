import json
import tempfile
import unittest
from pathlib import Path

from comfy_run.config import access_headers, resolve_access, resolve_url, save_config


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
        p = self.tmp / "sub" / "c.json"; save_config(p, "http://h:7005/", None)
        self.assertEqual(json.loads(p.read_text()), {"url": "http://h:7005"})

    def test_access_env_pair_wins(self):
        p = self.tmp / "c.json"; p.write_text('{"access_client_id":"f","access_client_secret":"fs"}')
        env = {"COMFY_RUN_ACCESS_CLIENT_ID": "e", "COMFY_RUN_ACCESS_CLIENT_SECRET": "es"}
        self.assertEqual(resolve_access(env, p), ("e", "es"))
        self.assertEqual(resolve_access({"COMFY_RUN_ACCESS_CLIENT_ID": "e"}, p), ("f", "fs"))

    def test_access_none(self):
        self.assertIsNone(resolve_access({}, self.tmp / "none.json"))

    def test_save_config_secret_is_0600(self):
        p = self.tmp / "s" / "c.json"; save_config(p, "https://g/", ("i", "s"))
        self.assertEqual(json.loads(p.read_text()),
                         {"url": "https://g", "access_client_id": "i", "access_client_secret": "s"})
        self.assertEqual(p.stat().st_mode & 0o777, 0o600)

    def test_save_config_tightens_existing_file_mode(self):
        p = self.tmp / "c.json"; p.write_text("{}"); p.chmod(0o644)
        save_config(p, "https://g", ("i", "s"))
        self.assertEqual(p.stat().st_mode & 0o777, 0o600)

    def test_save_config_without_access_drops_old_secret(self):
        p = self.tmp / "c.json"; save_config(p, "https://g", ("i", "s"))
        save_config(p, "http://h:7005", None)
        self.assertEqual(json.loads(p.read_text()), {"url": "http://h:7005"})

    def test_access_headers(self):
        self.assertEqual(access_headers(("i", "s")),
                         {"CF-Access-Client-Id": "i", "CF-Access-Client-Secret": "s"})
        self.assertEqual(access_headers(None), {})


if __name__ == "__main__":
    unittest.main()
