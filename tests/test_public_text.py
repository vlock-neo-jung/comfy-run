"""공개 레포에 내부 주소 · 장비 이름이 들어가지 않았는지 확인한다."""

import re
import unittest
from pathlib import Path

FORBIDDEN = re.compile(r"100\.\d+\.\d+\.\d+|ts\.net|neocompany|관리용 Claude Code|neo-ubuntu|mac-m3|macbook-pro")


class PublicTextTest(unittest.TestCase):
    def test_no_internal_text(self):
        root = Path(__file__).resolve().parents[1]
        files = [*root.glob("src/**/*.py"), *root.glob("skills/**/*.md"), *root.glob("tests/**/*.py"),
                 root / "README.md", root / "AGENTS.md"]
        hits = [f"{p}:{i}" for p in files if p.exists() and p != Path(__file__).resolve()
                for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
                if FORBIDDEN.search(line)]
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
