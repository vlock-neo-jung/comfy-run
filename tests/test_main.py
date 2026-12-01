import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from comfy_run.main import main


class SetupTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.home = Path(self._dir.name)
        self._env = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self._dir.cleanup()

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_setup_saves_url(self):
        code, out, _ = self.run_main("setup", "--url", "http://h:7005/")
        self.assertEqual(code, 0)
        saved = json.loads((self.home / ".config/comfy-run/config.json").read_text())
        self.assertEqual(saved, {"url": "http://h:7005"})
        self.assertEqual(json.loads(out)["url"], "http://h:7005")

    def test_setup_rejects_missing_scheme(self):
        code, _, err = self.run_main("setup", "--url", "h:7005")
        self.assertEqual(code, 1)
        self.assertIn("오류: 주소는 http://", err)
        self.assertFalse((self.home / ".config/comfy-run/config.json").exists())

    def test_setup_requires_both_access_values(self):
        code, _, err = self.run_main("setup", "--url", "https://g", "--access-client-id", "i")
        self.assertEqual(code, 1)
        self.assertIn("둘 다", err)
        self.assertFalse((self.home / ".config/comfy-run/config.json").exists())

    def test_setup_accepts_https_with_access(self):
        code, out, _ = self.run_main("setup", "--url", "https://g", "--access-client-id", "i",
                                     "--access-client-secret", "SECRET")
        self.assertEqual(code, 0)
        self.assertNotIn("SECRET", out)
        self.assertIs(json.loads(out)["access"], True)
        saved = json.loads((self.home / ".config/comfy-run/config.json").read_text())
        self.assertEqual(saved["access_client_secret"], "SECRET")

    def test_setup_accepts_https(self):
        code, out, _ = self.run_main("setup", "--url", "https://g")
        self.assertEqual(code, 0)
        self.assertIs(json.loads(out)["access"], False)


class RunArgsTest(unittest.TestCase):
    def test_split_run_args(self):
        from comfy_run.main import split_run_args
        r = split_run_args(["--prompt", "-o", "-o", "out", "--no-wait", "--timeout=5", "--width", "512"])
        self.assertEqual(r, (["--prompt", "-o", "--width", "512"], "out", True, 5.0))

    def test_split_run_args_defaults(self):
        from comfy_run.main import split_run_args
        self.assertEqual(split_run_args([]), ([], ".", False, 90.0))

    def test_split_run_args_bad_timeout(self):
        from comfy_run.api import ComfyRunError
        from comfy_run.main import split_run_args
        with self.assertRaises(ComfyRunError): split_run_args(["--timeout", "abc"])


class RunCommandTest(unittest.TestCase):
    """서버 없이 run 전체 흐름: 업로드 → 값 적용 → 제출 → 대기 → 다운로드."""

    def setUp(self):
        import argparse
        from fakes import FakeApi
        from test_presets import FIX
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = Path(self._dir.name)
        self.photo = self.tmp / "테스트 사진.png"; self.photo.write_bytes(b"png")
        object_info = json.loads((FIX / "object_info_subset.json").read_text())
        get = {f"/object_info/{c}": {c: v} for c, v in object_info.items()}
        get["/api/jobs/j1"] = {"status": "completed", "outputs": {"9": {"images": [{"filename": "o.png", "subfolder": "", "type": "output"}]}}}
        self.api = FakeApi(get=get, post={"/prompt": {"prompt_id": "j1", "number": 1, "node_errors": {}}})
        self.args = argparse.Namespace(preset=str(FIX / "preset_sample.json"), args=[
            "--prompt", 'a "fox", red', "--image", str(self.photo), "-o", str(self.tmp / "out")])

    def tearDown(self):
        self._dir.cleanup()

    def test_run_uploads_and_submits(self):
        from comfy_run.main import cmd_run
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cmd_run(self.api, self.args)
        self.assertEqual(code, 0)
        body = self.api.posts[0][1]
        job = body["prompt_id"]
        self.assertEqual(self.api.uploads, [(self.photo, "comfy-run", f"{job}-테스트 사진.png")])
        wf = body["prompt"]
        self.assertEqual(wf["10"]["inputs"]["image"], f"comfy-run/{job}-테스트 사진.png")
        self.assertEqual(wf["6"]["inputs"]["text"], 'a "fox", red')
        self.assertIsInstance(wf["3"]["inputs"]["seed"], int)
        res = json.loads(out.getvalue())
        self.assertEqual((res["status"], res["files"]), ("success", [str(self.tmp / "out" / "o.png")]))

    def test_run_uses_job_id_everywhere(self):
        from comfy_run.main import cmd_run
        from test_presets import FIX
        data = json.loads((FIX / "preset_sample.json").read_text())
        data["workflow"]["99"] = {"class_type": "SaveImage", "inputs": {"filename_prefix": "rmbg"}}
        self.api.get["/api/userdata/presets%2Fpreset_sample.json"] = data
        self.args.preset = "preset_sample"
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            cmd_run(self.api, self.args)
        body = self.api.posts[0][1]
        job = body["prompt_id"]
        self.assertEqual(self.api.uploads[0][1:], ("comfy-run", f"{job}-테스트 사진.png"))
        saves = [n for n in body["prompt"].values() if "filename_prefix" in n.get("inputs", {})]
        self.assertEqual([n["inputs"]["filename_prefix"] for n in saves], [f"comfy-run/{job}/rmbg"])
        comfy_run = body["extra_data"]["comfy_run"]
        self.assertEqual(comfy_run["preset"], "preset_sample")
        self.assertEqual(comfy_run["params"]["image"], f"comfy-run/{job}-테스트 사진.png")

    def test_local_preset_runs_without_preset_name(self):
        from comfy_run.main import cmd_run
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = cmd_run(self.api, self.args)
        self.assertEqual(code, 0)
        self.assertNotIn("preset", self.api.posts[0][1]["extra_data"]["comfy_run"])

    def test_run_prints_job_id_to_stderr(self):
        from comfy_run.main import cmd_run
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            cmd_run(self.api, self.args)
        self.assertIn("작업 ID: j1", err.getvalue())

    def test_run_no_wait(self):
        from comfy_run.main import cmd_run
        self.api.get["/queue"] = {"queue_running": [], "queue_pending": [[1, "j1", {}, {}, []]]}
        self.args.args.append("--no-wait")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cmd_run(self.api, self.args), 0)
        self.assertEqual(json.loads(out.getvalue()), {"job": "j1", "status": "queued", "queue_position": 0})


class UnexpectedErrorTest(unittest.TestCase):
    def test_unexpected_exception_is_reported(self):
        from comfy_run import main as main_mod
        from fakes import FakeApi
        api = FakeApi(get={"/api/userdata/presets%2F.comfy-run.json": {"min_version": "0.1.0"}})
        def boom(api, args): raise RuntimeError("boom")
        err = io.StringIO()
        with mock.patch.object(main_mod, "Api", lambda url, **kw: api), \
             mock.patch.dict(main_mod.HANDLERS, {"list": boom}), \
             contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = main_mod.main(["list"])
        self.assertEqual(code, 1)
        self.assertTrue(err.getvalue().startswith("오류:"), err.getvalue())
        self.assertIn("boom", err.getvalue())


if __name__ == "__main__":
    unittest.main()
