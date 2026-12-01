# comfy-run

ComfyUI 서버에서 검증된 프리셋을 명령줄로 실행하는 CLI 와, 코딩 에이전트가 이를 쓰게 하는 스킬이다. 런타임 의존성이 없다(Python 3.10 이상, 표준 라이브러리만 사용).

## 설치

```bash
uv tool install git+https://github.com/vlock-neo-jung/comfy-run
DISABLE_TELEMETRY=1 npx skills add vlock-neo-jung/comfy-run -g --skill comfy-run
```

## 접속 설정

ComfyUI 운영자에게 받은 주소를 저장한다.

```bash
comfy-run setup --url http://<호스트>:7005
```

게이트웨이 주소와 Access 값을 받았다면 함께 저장한다.

```bash
comfy-run setup --url https://<게이트웨이 주소> --access-client-id <ID> --access-client-secret <Secret>
```

## 사용

```bash
comfy-run list
comfy-run describe <프리셋>
comfy-run run <프리셋> --<파라미터> <값> ... -o <폴더>
```

| 명령 | 하는 일 |
|---|---|
| `list` | 프리셋 이름과 설명 첫 줄 |
| `describe <프리셋>` | 프리셋 파라미터 설명 |
| `run <프리셋> [--<파라미터> <값> ...] [-o 폴더] [--no-wait] [--timeout 초]` | 업로드 · 실행 · 대기 · 다운로드 (`-o` 기본 `.`, `--timeout` 기본 90초) |
| `wait <작업ID> [-o 폴더] [--timeout 초]` | 작업 대기 · 결과 다운로드 |
| `status [작업ID]` | 서버 상태(큐 길이 · GPU 메모리) 또는 작업 상태 |
| `cancel <작업ID>` | 작업 취소 |
| `setup --url <주소> [--access-client-id <ID> --access-client-secret <Secret>]` | 접속 주소(와 Access 서비스 토큰) 저장 |
| `update` | CLI 와 comfy-run 스킬 업데이트 |

결과는 stdout 에 JSON 한 줄로 나온다. 종료 코드는 0 성공, 1 에러, 3 시간 제한 안에 끝나지 않음(작업은 계속 실행 중)이다. 3 이면 `comfy-run wait <작업ID> -o <폴더>` 를 다시 부른다.
