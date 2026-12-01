import contextlib
import io
import unittest
from types import SimpleNamespace
from unittest import mock

from comfy_run.api import HttpError
from comfy_run.update import min_version_notice, run_update, version_tuple
from fakes import FakeApi

NOTICE_PATH = "/api/userdata/presets%2F.comfy-run.json"


class UpdateTest(unittest.TestCase):
    def test_version_tuple(self): self.assertLess(version_tuple("0.1.9"), version_tuple("0.1.10"))

    def test_notice_when_lower(self):
        api = FakeApi(get={NOTICE_PATH: {"min_version": "0.2.0"}})
        self.assertIn("comfy-run update", min_version_notice(api, "0.1.0"))

    def test_no_notice_when_ok_or_missing(self):
        self.assertIsNone(min_version_notice(FakeApi(get={NOTICE_PATH: {"min_version": "0.1.0"}}), "0.1.0"))
        self.assertIsNone(min_version_notice(FakeApi(get={NOTICE_PATH: HttpError(404, "")}), "0.1.0"))

    def test_no_notice_when_malformed(self):
        self.assertIsNone(min_version_notice(FakeApi(get={NOTICE_PATH: {"min_version": "abc"}}), "0.1.0"))
        self.assertIsNone(min_version_notice(FakeApi(get={NOTICE_PATH: "not json"}), "0.1.0"))

    def test_run_update_order_and_env(self):
        calls = []
        def runner(cmd, **kw): calls.append((cmd, kw.get("env", {}).get("DISABLE_TELEMETRY"))); return SimpleNamespace(returncode=0)
        self.assertEqual(run_update(runner), 0)
        self.assertEqual([c[0][0] for c in calls], ["uv", "npx"]); self.assertEqual(calls[1][1], "1")

    def test_run_update_without_npx(self):
        def runner(cmd, **kw):
            if cmd[0] == "npx": raise FileNotFoundError
            return SimpleNamespace(returncode=0)
        self.assertEqual(run_update(runner), 0)

    def test_run_update_stops_when_uv_fails(self):
        calls = []
        def runner(cmd, **kw): calls.append(cmd[0]); return SimpleNamespace(returncode=2)
        self.assertEqual(run_update(runner), 1)
        self.assertEqual(calls, ["uv"])


class NoticeInMainTest(unittest.TestCase):
    def test_list_prints_notice_once(self):
        from comfy_run import main as main_mod
        api = FakeApi(get={NOTICE_PATH: {"min_version": "9.0.0"}, "/api/userdata?dir=presets": []})
        err = io.StringIO()
        with mock.patch.object(main_mod, "Api", lambda url, **kw: api), \
             contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main_mod.main(["list"]), 0)
        self.assertEqual(err.getvalue().count("comfy-run update"), 1)


if __name__ == "__main__":
    unittest.main()
