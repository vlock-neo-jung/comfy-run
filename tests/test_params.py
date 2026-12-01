import json
import random
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from comfy_run.api import ComfyRunError
from comfy_run.params import apply_values, coerce, parse_param_args, resolve_values
from comfy_run.presets import build_specs
from test_presets import FIX, sample_preset


class PrefixOutputsTest(unittest.TestCase):
    def test_prefix_outputs(self):
        from comfy_run.params import prefix_outputs
        wf = {"9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "txt2img"}}, "1": {"inputs": {"text": "a"}}}
        out = prefix_outputs(wf, "comfy-run/J")
        self.assertEqual(out["9"]["inputs"]["filename_prefix"], "comfy-run/J/txt2img")
        self.assertEqual(wf["9"]["inputs"]["filename_prefix"], "txt2img")
        self.assertNotIn("filename_prefix", out["1"]["inputs"])


class ParamsTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = Path(self._dir.name)
        self.preset = sample_preset()
        object_info = json.loads((FIX / "object_info_subset.json").read_text())
        self.specs = build_specs(self.preset, object_info)

    def tearDown(self):
        self._dir.cleanup()

    def test_parse_both_forms(self):
        self.assertEqual(parse_param_args(["--prompt", "a cat", "--width=512"], self.specs), {"prompt": "a cat", "width": "512"})

    def test_parse_value_may_start_with_dash(self):
        self.assertEqual(parse_param_args(["--prompt", "-blurry"], self.specs), {"prompt": "-blurry"})

    def test_parse_missing_value(self):
        with self.assertRaises(ComfyRunError) as cm: parse_param_args(["--prompt"], self.specs)
        self.assertIn("--prompt", cm.exception.message)

    def test_parse_stray_token(self):
        with self.assertRaises(ComfyRunError) as cm: parse_param_args(["cat"], self.specs)
        self.assertIn("cat", cm.exception.message)

    def test_unknown_param_lists_available(self):
        with self.assertRaises(ComfyRunError) as cm: parse_param_args(["--nope", "1"], self.specs)
        self.assertIn("--prompt", cm.exception.hint)

    def test_text_value_preserved(self):
        v = 'a "fox", red\nline2'
        self.assertEqual(resolve_values(self.specs, {"prompt": v}, random.Random(0))["prompt"], v)

    def test_range_error(self):
        with self.assertRaises(ComfyRunError) as cm: coerce(self.specs["width"], "20000")
        self.assertEqual(cm.exception.message, "--width: 최대 16384")

    def test_int_type_error(self):
        with self.assertRaises(ComfyRunError) as cm: coerce(self.specs["width"], "abc")
        self.assertEqual(cm.exception.message, "--width: 정수가 필요합니다 ('abc')")

    def test_float_value(self):
        spec = replace(self.specs["width"], kind="FLOAT", minimum=0.0, maximum=100.0)
        self.assertEqual(coerce(spec, "7.5"), 7.5)

    def test_choice_error(self):
        with self.assertRaises(ComfyRunError) as cm: coerce(self.specs["sampler"], "nope")
        self.assertIn("euler", cm.exception.hint)

    def test_bool_values(self):
        spec = replace(self.specs["width"], kind="BOOL", minimum=None, maximum=None)
        self.assertEqual([coerce(spec, x) for x in ("true", "0", "Yes")], [True, False, True])

    def test_file_must_exist(self):
        with self.assertRaises(ComfyRunError) as cm: coerce(self.specs["image"], "/no/such.png")
        self.assertIn("/no/such.png", cm.exception.message)
        with self.assertRaises(ComfyRunError): coerce(self.specs["image"], str(self.tmp))  # 폴더

    def test_file_returns_path(self):
        f = self.tmp / "a b.png"; f.write_bytes(b"x")
        self.assertEqual(coerce(self.specs["image"], str(f)), f)

    def test_required_missing(self):
        with self.assertRaises(ComfyRunError) as cm: resolve_values(self.specs, {}, random.Random(0))
        self.assertIn("--prompt", cm.exception.message)

    def test_random_seed_in_range(self):
        v = resolve_values(self.specs, {"prompt": "x"}, random.Random(0))
        self.assertTrue(0 <= v["seed"] <= 18446744073709551615); self.assertNotIn("width", v)

    def test_random_seed_non_negative_when_min_negative(self):
        # PrimitiveInt 처럼 범위가 음수까지 열린 INT 도 무작위 값은 0 이상이어야 한다(샘플러 seed 는 0 이상만 받음)
        specs = dict(self.specs)
        specs["seed"] = replace(specs["seed"], minimum=-9223372036854775807, maximum=9223372036854775807)
        for i in range(50):
            v = resolve_values(specs, {"prompt": "x"}, random.Random(i))
            self.assertGreaterEqual(v["seed"], 0)

    def test_explicit_random_seed(self):
        v = resolve_values(self.specs, {"prompt": "x", "seed": "random"}, random.Random(0))
        self.assertIsInstance(v["seed"], int)

    def test_apply_does_not_mutate(self):
        wf = self.preset.workflow
        out = apply_values(wf, self.specs, {"width": 512})
        self.assertEqual(out[self.specs["width"].node]["inputs"]["width"], 512)
        self.assertEqual(wf[self.specs["width"].node]["inputs"]["width"], 1024)


if __name__ == "__main__":
    unittest.main()
