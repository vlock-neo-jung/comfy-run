---
name: comfy-run
description: Generate, edit or convert images, videos, music and 3D models (text-to-image, image editing, background removal, image-to-video, frame interpolation, upscaling, character animation, music, image-to-3D, …) on the user's ComfyUI server with the comfy-run CLI. Use whenever the user asks for image, video, music or 3D generation or editing with ComfyUI or local models.
---

# comfy-run

사용자의 ComfyUI 서버에 등록된 프리셋을 `comfy-run` CLI 로 실행한다. 프리셋은 검증된 워크플로우에 이름 붙은 파라미터를 붙인 것이고, 목록과 파라미터는 실행할 때마다 CLI 로 확인한다.

## 1. 확인

```bash
comfy-run status
```

- JSON 한 줄이 나오면 쓸 수 있다.
- `command not found` 이면 직접 설치하지 말고 아래 설치 명령을 사용자에게 안내한다.
- `오류: ComfyUI 서버(...)에 연결할 수 없습니다` 이면 서버 상태와 주소 확인을 사용자에게 요청한다.

설치 (장비마다 1회, 사용자가 실행)

```bash
uv tool install git+https://github.com/vlock-neo-jung/comfy-run
DISABLE_TELEMETRY=1 npx skills add vlock-neo-jung/comfy-run -g --skill comfy-run
comfy-run setup --url <받은 주소>
```

ComfyUI 운영자에게 Access 값(Client ID · Client Secret)도 받았다면 `--access-client-id <ID> --access-client-secret <Secret>` 를 `setup` 에 더한다.

ComfyUI 와 같은 장비에서는 `setup` 이 필요 없다(기본 `http://127.0.0.1:7005`).

## 2. 프리셋 찾기

```bash
comfy-run list
comfy-run describe <프리셋>
```

- `list` 의 설명 첫 줄로 할 일에 맞는 프리셋을 고른다.
- 실행 전에 반드시 `describe` 를 본다. 파라미터 이름 · 종류 · 범위 · 선택지 · 필수 여부, 모델별 사용 요령이 나온다.
- 파라미터 이름을 추측하지 않는다. `describe` 에 없는 파라미터는 없다.

## 3. 실행

```bash
comfy-run run rmbg --image ./photo.jpg -o ./out
```

- 파라미터: `--<이름> <값>` 또는 `--<이름>=<값>`
- FILE 파라미터: 로컬 파일 경로. comfy-run 이 서버로 올린다.
- `-o`: 결과 폴더(기본: 현재 폴더). 없으면 만든다.
- 작업 ID: 요청 직후 stderr 에 `작업 ID: <id>` 를 쓴다. `run` 이 중간에 끊기면(연결 오류, 중단) 다시 실행하지 말고 이 ID 로 `comfy-run wait <id>` 를 부른다.
- 진행 상황: stderr 의 `대기 중 (앞에 N개)` · `실행 중 M:SS`
- 성공 출력(stdout JSON 한 줄): `{"job": "...", "status": "success", "files": ["out/rmbg_00001_.png"], "seconds": 3.2}`

## 4. 오래 걸리는 작업

`run` 과 `wait` 는 `--timeout`(기본 90초)까지만 기다린다. 그 안에 끝나지 않으면 `{"job": "...", "status": "running"}` 을 출력하고 종료 코드 3 으로 끝나며, 작업은 서버에서 계속 실행된다.

```bash
comfy-run wait <job> -o ./out
```

종료 코드가 3 인 동안 같은 `wait` 를 반복한다. 이미 끝난 작업이면 바로 결과를 받는다. 영상처럼 몇 분 걸리는 프리셋은 `describe` 설명에 소요 시간이 적혀 있다.

## 5. 결과 확인

- `files` 의 파일을 직접 열어 요청과 맞는지 본다. 영상은 프레임 몇 장을 뽑아 본다.
- 오디오는 `ffprobe` 로 길이를 확인한다. 소리는 직접 들을 수 없으므로 사용자에게 들어 보라고 알린다.
- 3D 는 GLB 와 함께 저장된 미리보기 PNG 를 본다.
- 결과 파일 경로를 사용자에게 알린다.

## 6. 여러 개 실행

`--no-wait` 로 요청만 넣는다. 출력의 `job` 이 작업 ID 다.

```bash
comfy-run run txt2img --prompt "a red fox in snow" --no-wait
comfy-run run txt2img --prompt "a blue whale at dawn" --no-wait
```

출력: `{"job": "...", "status": "queued", "queue_position": N}`

그다음 작업마다 `comfy-run wait <job> -o ./out` 을 따로 부르고, 종료 코드 3 이면 같은 명령을 다시 부른다. 모든 작업을 셸 호출 하나 안의 반복문으로 기다리지 않는다. 도구 실행 시간 제한에 걸려 셸이 끝나면 작업 ID 를 잃는다.

## 7. 에러 대응

| 종료 코드 | 의미 | 할 일 |
|---|---|---|
| 0 | 성공 | 결과 확인 |
| 1 | 에러 | stderr 의 `오류:` · `힌트:` 에 따라 대응 |
| 3 | 시간 제한 안에 끝나지 않음 | `wait <job>` 반복 |

| 에러 메시지 | 할 일 |
|---|---|
| `--<파라미터>: ...`, `알 수 없는 파라미터`, `필수 파라미터가 없습니다` | `describe` 를 다시 보고 값을 고쳐 재실행 |
| `프리셋이 없습니다` | `comfy-run list` 로 이름 확인 |
| `프리셋 내부 오류` | 고치려 하지 않는다. ComfyUI 운영자에게 프리셋 수정을 요청하라고 사용자에게 안내 |
| 할 일에 맞는 프리셋이 없음 | ComfyUI 운영자에게 프리셋 추가를 요청하라고 사용자에게 안내 |
| `서버에 결과 파일이 없습니다` | 입력을 조금 바꿔 재실행 |
| `알림: ... comfy-run update 를 실행하세요` | `comfy-run update` 실행 후 재시도 |

## 8. 금지

- ComfyUI API 직접 호출(`curl`, `/prompt` 등)
- 워크플로우 JSON 작성 · 수정
- comfy-cli(`comfy`) 사용

## 그 밖의 명령

| 명령 | 동작 |
|---|---|
| `comfy-run status <job>` | 작업 상태: `pending` · `in_progress` · `completed` · `failed` · `cancelled` |
| `comfy-run cancel <job>` | 작업 취소 |
| `comfy-run update` | CLI 와 이 스킬 업데이트 |
| `comfy-run --help` | 명령 목록과 사용 순서 |
