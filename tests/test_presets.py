import json
import tempfile
import unittest
from pathlib import Path

from comfy_run.api import ComfyRunError, HttpError
from comfy_run.presets import (Preset, build_specs, fetch_specs, format_describe,
                               list_presets, load_preset)
from fakes import FakeApi

FIX = Path(__file__).parent / "fixtures"


def sample_preset() -> Preset:
    data = json.loads((FIX / "preset_sample.json").read_text())
    return Preset(name="sample", description=data["description"],
                  params=data["params"], workflow=data["workflow"])


class PresetsTest(unittest.TestCase):
    def setUp(self):
        self.preset = sample_preset()
        self.object_info = json.loads((FIX / "object_info_subset.json").read_text())

    def test_build_specs_kinds(self):
        s = build_specs(self.preset, self.object_info)
        self.assertEqual((s["prompt"].kind, s["prompt"].required), ("TEXT", True))
        self.assertEqual((s["seed"].kind, s["seed"].default, s["seed"].maximum), ("INT", "random", 18446744073709551615))
        self.assertEqual((s["width"].minimum, s["width"].maximum, s["width"].default), (16, 16384, 1024))
        self.assertEqual(s["sampler"].kind, "CHOICE"); self.assertIn("euler", s["sampler"].options)
        self.assertEqual((s["image"].kind, s["image"].file_kind), ("FILE", "image"))
        self.assertEqual((s["video"].kind, s["video"].file_kind), ("FILE", "video"))

    def test_build_specs_rejects_missing_node(self):
        self.preset.params["bad"] = {"node": "999", "input": "x"}
        with self.assertRaises(ComfyRunError) as cm: build_specs(self.preset, self.object_info)
        self.assertIn("프리셋 내부 오류", cm.exception.message)

    def test_build_specs_rejects_linked_input(self):
        self.preset.params["model"] = {"node": "3", "input": "model"}
        with self.assertRaises(ComfyRunError) as cm: build_specs(self.preset, self.object_info)
        self.assertIn("프리셋 내부 오류", cm.exception.message)

    def test_format_describe(self):
        out = format_describe(self.preset, build_specs(self.preset, self.object_info))
        for part in ("--prompt", "(필수)", "16~16384", "기본 random", "--image"): self.assertIn(part, out)

    def test_format_describe_hides_default_of_required(self):
        out = format_describe(self.preset, build_specs(self.preset, self.object_info))
        self.assertNotIn("기본 placeholder", out)

    def test_min_max_override(self):
        self.preset.params["cfg"] = {"node": "3", "input": "cfg", "min": 0.01, "max": 8}
        s = build_specs(self.preset, self.object_info)
        self.assertEqual((s["cfg"].kind, s["cfg"].minimum, s["cfg"].maximum), ("FLOAT", 0.01, 8))

    def test_min_max_on_text_is_internal_error(self):
        self.preset.params["prompt"]["max"] = 5
        with self.assertRaises(ComfyRunError) as cm: build_specs(self.preset, self.object_info)
        self.assertIn("프리셋 내부 오류", cm.exception.message)

    def test_describe_shows_override_range(self):
        self.preset.params["cfg"] = {"node": "3", "input": "cfg", "min": 0.01, "max": 8}
        out = format_describe(self.preset, build_specs(self.preset, self.object_info))
        self.assertIn("범위 0.01~8", out)

    def test_list_presets_filters(self):
        api = FakeApi(get={"/api/userdata?dir=presets": ["b.json", "a.json", ".comfy-run.json", "x.txt"],
                           "/api/userdata/presets%2Fa.json": {"description": "A 설명\n둘째 줄", "params": {}, "workflow": {}},
                           "/api/userdata/presets%2Fb.json": {"description": "B", "params": {}, "workflow": {}}})
        self.assertEqual(list_presets(api), [("a", "A 설명"), ("b", "B")])

    def test_list_presets_missing_dir(self):
        self.assertEqual(list_presets(FakeApi(get={"/api/userdata?dir=presets": HttpError(404, "")})), [])

    def test_load_preset_missing(self):
        api = FakeApi(get={"/api/userdata/presets%2Fnope.json": HttpError(404, "")})
        with self.assertRaises(ComfyRunError) as cm: load_preset(api, "nope")
        self.assertIn("comfy-run list", cm.exception.hint)

    def test_load_preset_local_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "draft.json"
            p.write_text((FIX / "preset_sample.json").read_text())
            preset = load_preset(FakeApi(), str(p))
        self.assertEqual(preset.name, "draft")
        self.assertIn("6", preset.workflow)

    def test_fetch_specs_one_call_per_class(self):
        get = {f"/object_info/{c}": {c: self.object_info[c]} for c in self.object_info}
        api = FakeApi(get=get)
        specs = fetch_specs(api, self.preset)
        self.assertEqual(set(specs), set(self.preset.params))
        self.assertEqual(sorted(api.gets), sorted(set(api.gets)))
        self.assertNotIn("/object_info/KSampler", api.gets[api.gets.index("/object_info/KSampler") + 1:])


if __name__ == "__main__":
    unittest.main()
