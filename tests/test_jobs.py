import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from comfy_run.api import ComfyRunError, ConnectionFailed, HttpError
from comfy_run.jobs import collect_outputs, queue_position, submit, unique_path, wait
from comfy_run.presets import build_specs
from fakes import FakeApi
from test_presets import FIX, sample_preset


class JobsTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = Path(self._dir.name)
        object_info = json.loads((FIX / "object_info_subset.json").read_text())
        self.spec = build_specs(sample_preset(), object_info)["seed"]
        self.now = 0.0

    def tearDown(self):
        self._dir.cleanup()

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds

    def test_collect_outputs_skips_temp(self):
        d = {"outputs": {"3": {"images": [{"filename": "a.png", "subfolder": "s", "type": "output"}, {"filename": "p.png", "subfolder": "", "type": "temp"}]}}}
        self.assertEqual([o["filename"] for o in collect_outputs(d)], ["a.png"])

    def test_collect_outputs_order(self):
        d = {"outputs": {"10": {"images": [{"filename": "b.png", "type": "output"}]},
                         "9": {"gifs": [{"filename": "a.mp4", "type": "output"}], "animated": [True]}}}
        self.assertEqual([o["filename"] for o in collect_outputs(d)], ["a.mp4", "b.png"])

    def test_unique_path(self):
        (self.tmp / "a.png").write_bytes(b"1")
        self.assertEqual(unique_path(self.tmp, "a.png").name, "a_1.png")

    def test_queue_position(self):
        api = FakeApi(get={"/queue": {"queue_running": [[5, "r", {}, {}, []]],
                                      "queue_pending": [[7, "j1", {}, {}, []], [6, "p", {}, {}, []], [8, "q", {}, {}, []]]}})
        self.assertEqual(queue_position(api, "j1"), 2)
        self.assertEqual(queue_position(api, "r"), 0)
        self.assertIsNone(queue_position(api, "zz"))

    def test_wait_success_downloads(self):
        api = FakeApi(get={"/api/jobs/j1": {"status": "completed", "execution_start_time": 1000, "execution_end_time": 3500,
            "outputs": {"3": {"images": [{"filename": "a.png", "subfolder": "s", "type": "output"}]}}}})
        code, res = wait(api, "j1", 90, self.tmp / "new", None, lambda m: None, clock=self.clock, sleep=self.sleep)
        self.assertEqual((code, res["status"], res["seconds"]), (0, "success", 2.5))
        self.assertTrue((self.tmp / "new" / "a.png").exists())

    def test_wait_missing_output_file(self):
        api = FakeApi(get={"/api/jobs/j1": {"status": "completed",
            "outputs": {"3": {"images": [{"filename": "a.png", "subfolder": "s", "type": "output"}]}}}})
        def gone(*a): raise HttpError(404, "")
        api.download = gone
        with self.assertRaises(ComfyRunError) as cm: wait(api, "j1", 90, self.tmp, None, lambda m: None, clock=self.clock, sleep=self.sleep)
        self.assertIn("s/a.png", cm.exception.message)
        self.assertIn("3일 보관 기간이 지났을 수 있습니다", cm.exception.hint)

    def test_wait_retries_connection_errors(self):
        answers = iter([ConnectionFailed("x"), ConnectionFailed("x"), {"status": "completed", "outputs": {}}])
        def job():
            a = next(answers)
            if isinstance(a, Exception): raise a
            return a
        api = FakeApi(get={"/api/jobs/j1": job})
        self.assertEqual(wait(api, "j1", 90, self.tmp, None, lambda m: None, clock=self.clock, sleep=self.sleep)[0], 0)

    def test_wait_connection_lost_keeps_job_id(self):
        api = FakeApi(get={"/api/jobs/j1": ConnectionFailed("연결할 수 없습니다")})
        with self.assertRaises(ComfyRunError) as cm: wait(api, "j1", 90, self.tmp, None, lambda m: None, clock=self.clock, sleep=self.sleep)
        self.assertIn("comfy-run wait j1", cm.exception.hint)

    def test_wait_output_dir_is_file(self):
        target = self.tmp / "fox.png"; target.write_bytes(b"1")
        api = FakeApi(get={"/api/jobs/j1": {"status": "completed",
            "outputs": {"3": {"images": [{"filename": "a.png", "subfolder": "", "type": "output"}]}}}})
        with self.assertRaises(ComfyRunError) as cm: wait(api, "j1", 90, target, None, lambda m: None, clock=self.clock, sleep=self.sleep)
        self.assertIn(str(target), cm.exception.message)
        self.assertIn("comfy-run wait j1", cm.exception.hint)

    def test_wait_polls_and_reports_progress(self):
        states = iter([{"status": "pending"}, {"status": "in_progress"}, {"status": "in_progress"},
                       {"status": "completed", "outputs": {}}])
        api = FakeApi(get={"/api/jobs/j1": lambda: next(states),
                           "/queue": {"queue_running": [[1, "x", {}, {}, []]], "queue_pending": [[2, "j1", {}, {}, []]]}})
        msgs = []
        code, res = wait(api, "j1", 90, self.tmp, None, msgs.append, clock=self.clock, sleep=self.sleep)
        self.assertEqual((code, res["files"]), (0, []))
        self.assertEqual(msgs[:2], ["대기 중 (앞에 1개)", "실행 중 0:00"])

    def test_wait_timeout_returns_3(self):
        api = FakeApi(get={"/api/jobs/j1": {"status": "pending"}, "/queue": {"queue_running": [], "queue_pending": []}})
        self.assertEqual(wait(api, "j1", 0, self.tmp, None, lambda m: None, clock=self.clock, sleep=self.sleep), (3, {"job": "j1", "status": "running"}))

    def test_wait_failed_raises(self):
        api = FakeApi(get={"/api/jobs/j1": {"status": "failed", "execution_status": {"messages": [["execution_error", {"node_id": "7", "node_type": "X", "exception_message": "boom"}]]}}})
        with self.assertRaises(ComfyRunError) as cm: wait(api, "j1", 90, self.tmp, None, lambda m: None, clock=self.clock, sleep=self.sleep)
        self.assertIn("boom", cm.exception.message)

    def test_wait_cancelled_raises(self):
        api = FakeApi(get={"/api/jobs/j1": {"status": "cancelled"}})
        with self.assertRaises(ComfyRunError) as cm: wait(api, "j1", 90, self.tmp, None, lambda m: None, clock=self.clock, sleep=self.sleep)
        self.assertIn("취소", cm.exception.message)

    def test_wait_unknown_job(self):
        api = FakeApi(get={"/api/jobs/typo": HttpError(404, {})})
        with self.assertRaises(ComfyRunError) as cm: wait(api, "typo", 90, self.tmp, None, lambda m: None, clock=self.clock, sleep=self.sleep)
        self.assertIn("작업 없음", cm.exception.message)

    def test_submit_sends_job_id_and_extra(self):
        api = FakeApi(post={"/prompt": {"prompt_id": "J", "number": 1, "node_errors": {}}})
        submit(api, {"1": {}}, {}, job_id="J", extra={"params": {"a": 1}})
        body = api.posts[0][1]
        self.assertEqual(body["prompt_id"], "J")
        self.assertEqual(body["extra_data"], {"comfy_run": {"params": {"a": 1}}})

    def test_submit_returns_id(self):
        api = FakeApi(post={"/prompt": {"prompt_id": "abc", "number": 1, "node_errors": {}}})
        self.assertEqual(submit(api, {"1": {}}, {}), "abc")
        self.assertEqual(api.posts[0][1]["prompt"], {"1": {}})

    def test_submit_sends_own_id_and_keeps_it_on_connection_failure(self):
        api = FakeApi(post={"/prompt": ConnectionFailed("연결할 수 없습니다")})
        with self.assertRaises(ComfyRunError) as cm: submit(api, {"1": {}}, {})
        sent = api.posts[0][1]["prompt_id"]
        self.assertRegex(sent, r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
        self.assertIn(f"comfy-run status {sent}", cm.exception.hint)

    def test_submit_maps_node_errors(self):
        api = FakeApi(post={"/prompt": HttpError(400, {"error": {"message": "x"}, "node_errors": {"25": {"class_type": "KSampler", "errors": [{"message": "Value too big", "details": "", "extra_info": {"input_name": "noise_seed"}}]}}})})
        with self.assertRaises(ComfyRunError) as cm: submit(api, {}, {"seed": replace(self.spec, name="seed", node="25", input="noise_seed")})
        self.assertIn("--seed", cm.exception.message)

    def test_submit_error_without_node_errors(self):
        api = FakeApi(post={"/prompt": HttpError(400, {"error": {"type": "missing_node_type", "message": "Node 'X' not found.", "details": ""}, "node_errors": {}})})
        with self.assertRaises(ComfyRunError) as cm: submit(api, {}, {})
        self.assertIn("프리셋 내부 오류", cm.exception.message)
        self.assertIn("Node 'X' not found.", cm.exception.message)


if __name__ == "__main__":
    unittest.main()
