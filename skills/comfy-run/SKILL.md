---
name: comfy-run
description: Generate, edit or convert images, videos, music, sound effects and 3D models (text-to-image, image editing, background removal, image-to-video, frame interpolation, upscaling, character animation, music, sound effects and ambience, image-to-3D, …) on the user's ComfyUI server with the comfy-run CLI. Use whenever the user asks for image, video, music, sound effect or 3D generation or editing with ComfyUI or local models.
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

ComfyUI 운영자에게 Access 값(Client ID · Client Secret)도 받았다면 `--access-client-id <ID> --access-client-secret <Secret>` 를 `setup` 에 더한다. 환경변수 `COMFY_RUN_ACCESS_CLIENT_ID` · `COMFY_RUN_ACCESS_CLIENT_SECRET` 로도 줄 수 있다.

```bash
comfy-run setup --url https://<게이트웨이 주소> --access-client-id <ID> --access-client-secret <Secret>
```

Secret 은 사용자가 자기 터미널에서 직접 넣게 하고, 에이전트는 그 값을 명령 출력 · 대화 · 파일 · 커밋에 옮겨 적지 않는다. 환경변수(`COMFY_RUN_ACCESS_CLIENT_ID` · `COMFY_RUN_ACCESS_CLIENT_SECRET`)로 줘도 된다.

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
- 원격 서버의 결과 파일은 3일 뒤 서버에서 지워진다. 필요한 결과는 `run` · `wait` 로 바로 받아 두고, 3일이 지난 작업은 다시 실행한다.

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

### 원격 서버(게이트웨이) 오류

원격 서버가 요청을 거절하면 stderr 에 서버의 메시지와 `힌트:` 가 나온다. 오류 코드별로 이렇게 한다.

| 코드 | 의미 | 할 일 |
|---|---|---|
| `active_job_limit` | 대기 · 실행 중 작업이 한도에 찼다(외부 사용자 기본 20개) | 앞 작업을 `wait <job>` 로 끝까지 기다린 뒤 다시 실행 |
| `upload_rate_limit` | 1분 업로드 횟수 초과 | 잠시 뒤 다시 실행 |
| `upload_quota` | 최근 3일 업로드 용량 · 개수 초과 | 3일이 지나 정리되길 기다리거나 파일 수를 줄인다. 급하면 ComfyUI 운영자에게 문의 |
| `upload_too_large` | 파일 하나가 크기 한도 초과 | 파일을 줄여 다시 올린다 |
| `media_too_large` | 이미지 크기 · 영상 길이 초과 | 해상도를 줄이거나 영상을 잘라 다시 실행 |
| `param_out_of_range` | 파라미터 값이 허용 범위 밖 | `describe` 에 적힌 범위 안의 값으로 다시 실행 |
| `invalid_param` | 파라미터 값이 잘못됨 | `describe` 를 다시 보고 값을 고친다 |
| `unknown_preset` | 이 서버에 없는 프리셋(로컬 프리셋 파일은 쓸 수 없다) | `comfy-run list` 로 등록된 이름 확인 |
| `invalid_file` | 파일 파라미터 값이 잘못됨 | 서버에서 받은 값을 넣지 말고 로컬 파일 경로를 주어 직접 올린다 |
| `server_disk_full` | 서버 저장 공간 부족 | 재시도하지 않는다. 사용자에게 ComfyUI 운영자에게 알리라고 안내 |
| `unauthorized` | 인증 실패 | 에이전트가 Secret 을 입력하지 않는다. 사용자에게 위 설치 절의 `setup` 을 Access 값으로 다시 실행하라고 안내 |
| `not_found` | 작업 · 결과가 없다 | 작업 ID 를 확인. 3일이 지났다면 다시 실행 |
| `comfyui_unavailable` | 게이트웨이 뒤의 ComfyUI 가 응답하지 않는다 | 잠시 뒤 한 번 다시 시도하고, 계속되면 사용자에게 ComfyUI 운영자 문의를 안내 |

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
