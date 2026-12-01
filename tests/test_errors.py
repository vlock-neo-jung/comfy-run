import json
import unittest
from dataclasses import replace

from comfy_run.errors import execution_error_message, node_error_messages
from comfy_run.presets import build_specs
from test_presets import FIX, sample_preset


class ErrorsTest(unittest.TestCase):
    def setUp(self):
        object_info = json.loads((FIX / "object_info_subset.json").read_text())
        self.spec = build_specs(sample_preset(), object_info)["seed"]

    def test_param_error_uses_name(self):
        ne = {"25": {"class_type": "KSampler", "errors": [{"message": "Value too big", "details": "seed", "extra_info": {"input_name": "noise_seed"}}]}}
        msgs = node_error_messages(ne, {"seed": replace(self.spec, name="seed", node="25", input="noise_seed")})
        self.assertTrue(msgs[0].startswith("--seed: Value too big"))

    def test_internal_error(self):
        ne = {"7": {"class_type": "VAELoader", "errors": [{"message": "Value not in list", "details": "vae_name", "extra_info": {"input_name": "vae_name"}}]}}
        self.assertIn("프리셋 내부 오류 (노드 7 VAELoader)", node_error_messages(ne, {})[0])

    def test_internal_error_without_specs(self):
        ne = {"7": {"class_type": "VAELoader", "errors": [{"message": "m", "details": "", "extra_info": {}}]}}
        self.assertIn("프리셋 내부 오류", node_error_messages(ne, None)[0])

    def test_execution_error(self):
        st = {"messages": [["execution_error", {"node_id": "7", "node_type": "VAEDecode", "exception_message": "CUDA out of memory"}]]}
        self.assertIn("CUDA out of memory", execution_error_message(st, {}))

    def test_execution_error_names_param(self):
        st = {"messages": [["execution_error", {"node_id": "25", "node_type": "KSampler", "exception_message": "bad"}]]}
        msg = execution_error_message(st, {"seed": replace(self.spec, node="25")})
        self.assertIn("--seed", msg)


if __name__ == "__main__":
    unittest.main()
