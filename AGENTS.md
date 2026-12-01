# comfy-run

ComfyUI 프리셋 실행 CLI(`src/comfy_run/`)와 에이전트 스킬(`skills/comfy-run/SKILL.md`)을 담은 공개 레포다.

## 규칙

- 공개 레포라 내부 주소 · 장비 이름 · 개인정보를 코드, 문서, 테스트, 커밋 메시지에 넣지 않는다. 예시 주소는 `http://<호스트>:7005` 처럼 자리표시자로 쓴다. 운영자는 "ComfyUI 운영자"라고 부른다. `tests/test_public_text.py` 가 이를 검사한다.
- 런타임 의존성을 추가하지 않는다(표준 라이브러리만 사용, Python 3.10 이상).
- 버전을 올릴 때는 `src/comfy_run/__init__.py` 의 `__version__` 하나만 고친다.

## 테스트

```bash
uv run python -m unittest discover -s tests -v
```

통합 테스트(`tests/test_integration.py`)는 `COMFYUI_URL` 이 없으면 건너뛴다.
