import os
import sys

# `python -m unittest tests.test_x` 로 실행해도 `from fakes import FakeApi` 가 되게 한다.
sys.path.insert(0, os.path.dirname(__file__))
