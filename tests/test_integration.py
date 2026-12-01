"""실제 ComfyUI 서버로 하는 통합 테스트. COMFYUI_URL 이 없으면 건너뛴다.

실행: COMFYUI_URL=http://127.0.0.1:7005 COMFYUI_DIR=<ComfyUI 경로> uv run python -m unittest tests.test_integration -v
COMFYUI_DIR 이 있으면 끝에 서버의 테스트 결과물과 업로드 파일을 지운다.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

FIX = Path(__file__).parent / "fixtures"
PHOTO = FIX / "테스트 사진.png"


@unittest.skipUnless(os.environ.get("COMFYUI_URL"), "COMFYUI_URL 이 없어 통합 테스트를 건너뜀")
class IntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._dir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._dir.name)
        cls.preset = str(FIX / "invert.json")
        # 실행마다 이름이 다른 입력을 쓴다. 같은 입력이면 서버가 이전 실행을 캐시에서 재사용하는데,
        # 그 결과 파일은 지난 실행의 tearDownClass 가 지웠기 때문이다. 한글과 공백은 그대로 둔다.
        cls.photo = cls.tmp / f"테스트 사진 {uuid.uuid4().hex[:8]}.png"
        shutil.copy(PHOTO, cls.photo)

    @classmethod
    def tearDownClass(cls):
        cls._dir.cleanup()
        comfy_dir = os.environ.get("COMFYUI_DIR")
        if not comfy_dir:
            return
        root = Path(comfy_dir)
        shutil.rmtree(root / "output" / "_test" / "comfy-run", ignore_errors=True)
        for f in (root / "input" / "comfy-run").glob("테스트 사진*.png"):
            f.unlink()
        for d in (root / "output" / "_test", root / "input" / "comfy-run"):
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()

    def cli(self, *args):
        return subprocess.run([sys.executable, "-m", "comfy_run", *args],
                              capture_output=True, text=True, env=dict(os.environ))

    def test_run_end_to_end(self):
        r = self.cli("run", self.preset, "--image", str(self.photo), "-o", str(self.tmp))
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout); self.assertEqual(out["status"], "success")
        self.assertTrue(Path(out["files"][0]).read_bytes().startswith(b"\x89PNG"))

    def test_timeout_then_wait(self):
        r = self.cli("run", self.preset, "--image", str(self.photo), "--timeout", "0")
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr); job = json.loads(r.stdout)["job"]
        w = self.cli("wait", job, "-o", str(self.tmp)); self.assertEqual(w.returncode, 0, w.stderr)

    def test_bad_params(self):
        r = self.cli("run", self.preset, "--image", "/no/such.png"); self.assertEqual(r.returncode, 1); self.assertIn("/no/such.png", r.stderr)
        r = self.cli("run", self.preset, "--nope", "1"); self.assertEqual(r.returncode, 1); self.assertIn("--image", r.stderr)

    def test_cancel(self):
        r = self.cli("run", self.preset, "--image", str(self.photo), "--no-wait")
        self.assertEqual(r.returncode, 0, r.stderr)
        c = self.cli("cancel", json.loads(r.stdout)["job"]); self.assertEqual(c.returncode, 0)
        self.assertIn("cancelled", json.loads(c.stdout))

    def test_wait_unknown_job(self):
        r = self.cli("wait", "00000000-0000-0000-0000-000000000000"); self.assertEqual(r.returncode, 1); self.assertIn("작업 없음", r.stderr)


if __name__ == "__main__":
    unittest.main()
