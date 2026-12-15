# 쇼츠 메이커 v2.1.7 — 속도 최적화 4가지 (2026-12-15)

## 왜 바꿨나

"쇼츠메이커는 최적화 할꺼 없을까" 로 시작했습니다. 구간 5~20개를 한 번에 자를 때
**같은 영상을 몇 번씩 다시 읽고, 얼굴 인식은 GPU 가 있어도 CPU 로만 돌고, 구간은 하나씩 차례로**
만들고 있었습니다. 화면·결과는 그대로 두고 **걸리는 시간만** 줄이는 네 가지를 넣었습니다.

## 무엇이 바뀌었나

### 1) 얼굴 인식(SCRFD+ArcFace) — GPU·NPU 실행기 우선 (`face_insight.py`)

- v2.1.6 까지는 `CPUExecutionProvider` **하나로 고정**이라, NVIDIA·Apple GPU·NPU 가 있는 PC 에서도
  얼굴 인식이 CPU 로만 돌았습니다.
- 이제 `onnxruntime.get_available_providers()` 를 읽어 **가속 실행기를 먼저** 씁니다.
  - macOS: `CoreMLExecutionProvider` (Apple GPU · Neural Engine)
  - Windows: `DmlExecutionProvider`(GPU·NPU) → `CUDAExecutionProvider` → `QNNExecutionProvider`(NPU)
  - 그 밖: CUDA · ROCm · OpenVINO
  - 마지막은 언제나 `CPUExecutionProvider`
- **안전장치 3단**
  1. 여러 실행기를 함께 넘긴 시도 → **하나씩** 넘긴 시도 → **CPU** → onnxruntime 기본값 순서로 모두 시도합니다.
  2. 가속 실행기로 **추론 중** 오류가 나면 그 모델만 **CPU 로 다시 열어** 한 번 더 합니다(다음 추론부터도 CPU).
  3. CPU 로도 안 되면 예전처럼 '얼굴 없음'으로 넘어가 인식 자체를 멈추지 않습니다.
- 엔진 상태 줄에 **어느 실행기로 도는지**가 나옵니다 — `InsightFace: onnxruntime ✓ · NVIDIA GPU(CUDA) · 탐지(SCRFD) ✓ …`
  (`engine_state()` 에 `실행기` · `가속` · `실행기후보` · `가능실행기` 키 추가)
- 가속을 끄고 확인할 때: `SHORTS_ORT_PROVIDER=cpu`, 특정 실행기만: `SHORTS_ORT_PROVIDER=CUDAExecutionProvider`

### 2) 구간 경계 스냅 — 같은 영상을 두 번 훑지 않음 (`landscape_maker.py`)

- `_snap_found_rows` 가 구간마다 `detect_scene_cuts`(화면 전환) + `detect_silences`(무음)를 **새로** 돌려,
  구간 10개면 ffmpeg 스캔을 **20번** 했습니다.
- 새 함수 `prepare_boundaries()` 가 필요한 대역을 **한 번에** 훑습니다.
  - 사이가 45초 이내인 구간은 **한 창으로 묶고**(`boundary_windows`), 한 창이 290초를 넘지 않게 나눕니다
    (TransNetV2 는 300초까지만 쓰므로 이 안에서 그대로 씁니다).
  - 어떤 구간이든 창 **하나에 통째로** 들어가게 만들어, 스냅 대상 구간이 창 경계에 걸치지 않습니다.
  - 훑은 결과는 `detect_boundaries` 가 **꺼내 쓰기**만 합니다(`_covered_span`) — 같은 대역을 다시 보지 않습니다.
- 스냅은 시작·끝 **±4초** 안의 경계만 보므로, 넓게 훑어도 **결과는 예전과 같습니다**(검사에서 대조).
- 진행 기록에 `경계 훑기: 구간 10개 → 3번만 (가까운 구간은 함께 봄)` 이 남습니다.

### 3) 프레임 추출 — 하드웨어 디코딩 (`studio_detect.py`)

- `grab_frames` 가 Mac(`videotoolbox`)·Windows(`d3d11va` · `cuda` · `dxva2`)에서 **`-hwaccel`** 을 씁니다.
  - 영상마다 **0.4초만 실제로 디코딩해 보고**(프로브) 성공한 것만 적용, 결과를 영상별로 기억합니다.
  - 프로브가 실패하면 **아예 시도하지 않고** 소프트웨어 디코딩으로 갑니다.
  - 쓰다가 실패하면 그 영상은 가속을 끄고 **즉시 다시** 받습니다(프레임 결과는 예전과 같음).
- 끄기: `SHORTS_HWACCEL=0`

### 4) 16:9 다중 구간 — 동시 인코딩 (`landscape_maker.py`)

- `make_landscape_segments` 가 구간을 **하나씩** 만들던 것을 `ThreadPoolExecutor` 로 **2~3개씩** 만듭니다.
  - 기본 3워커, 구간이 적으면 그 수만큼(`land_workers`). `SHORTS_LAND_WORKERS` 로 바꿀 수 있습니다.
  - 진행률 콜백은 **잠금**으로 한 줄씩 차례로 나갑니다(여러 구간이 섞여 찍히지 않음).
  - 중지(`should_stop`)를 누르면 아직 시작하지 않은 구간은 만들지 않습니다.
  - **안전 폴백** — 동시에 돌다 실패한 구간(가속 인코더 동시 세션 제한·메모리)은 **한 번 더 차례로** 만들고,
    그래도 실패하면 예전처럼 오류로 알립니다.
  - 음성 인식(자막)은 모델 하나를 함께 쓰므로 **한 번에 하나만** 돕니다(`_TRANSCRIBE_LOCK`).

### 5) 버전

- `2.1.7` — `APP_VERSION` · 설치형 `VERSION` · README · 사용법 · 버전 이력

## 검사

- 새 검사 `tests_v217.py` — 실행기 우선순위·CPU 폴백(가짜 onnxruntime 으로 GPU 없는 PC 상황 재현),
  경계 한 번 훑기(호출 횟수 4회+4회 → 3회+3회, 스냅 결과 예전과 동일), 프로빙·폴백·환경 변수,
  동시 인코딩(4구간을 순차 0.72초보다 빠르게)·중지·실패 재시도 — **87항목 통과**.
- 이전 판 검사(v1.2.2~v2.1.6) 회귀 — 저장소의 모든 판 검사 함수를 돌려 **실패 0건**
  (앞 묶음 v122~v151 2,044 · 중간 v152~v204 1,484 · 끝 v204~v217 977).
- `tests_build_check.py`(인증키·토큰 유출 검사) **54항목 통과** — 설치형 검증에서도
  “시크릿·개인정보 의심 문자열 없음 · license_config 비어 있음”.

## 빌드

| 파일 | 크기 | HTTP | SHA-256 |
| --- | --- | --- | --- |
| `Shortmaker-Setup-v2.1.7.exe` (FFmpeg 제외 경량판) | 55,563,156B (53.0MB) | 200 | `f3b8109d7a2043e51b48cf1c5c9aeb590e62845eea28619c4e1beec71cbe1add` |
| `Shortmaker-Setup-v2.1.7.manifest.json` | 207KB | 200 | — |
| `Shortmaker-2.1.7-macOS-arm64.dmg` | 391,200,030B (373MB) | 200 | `c9cd8ddea3d8d9a60b4dd6798dd2b1fe0b27c58a461165eb3c1099fc3cde4729` |
| `Shortmaker-2.1.7-macOS-arm64.dmg.sha256` | 99B | 200 | — |
| `ffmpeg-only.zip` | 40,313,602B | 200 | `6c97996cc6487ec47bee61428b3543ce9c758dbfe88c3cde24c50a342a840b4e` |
| `ffprobe-only.zip` | 40,204,184B | 200 | `b98667b26787e6a8197081c40409097af1d71d484beacccabc2e95e0032103ed` |

- **맥 `.dmg`** — GitHub Actions(`macOS DMG 빌드`, macos-15 arm64) 태그 푸시로 자동 빌드·업로드(성공).
  묶기 전 `tests_mac_frozen.py` 통과, ffmpeg·ffprobe(arm64 정적) 동봉, 임시 서명(ad-hoc).
- **윈도우 설치형** — `build_installer.py --no-ffmpeg` 로 이 환경에서 직접 빌드(109MB FFmpeg 포함판은
  업로드 한도(HTTP 413)에 걸려 v2.1.3 이후와 같이 FFmpeg 제외 경량판으로 올렸고, 처음 실행 때
  릴리즈의 `ffmpeg-only.zip`·`ffprobe-only.zip` 을 받습니다).
  검증(`--verify --no-ffmpeg`) — 설치 파일 안 항목 3,874개, 묶은 파일 3,870개 모두 들어 있음,
  지역 모듈 36개·시작 모듈 18개·프로그램 .py 37개 문법 오류 0.
- **GitHub Actions 윈도우 잡은 실패** — 워크플로의 “버전 확인” 단계가 윈도우 러너의 Git Bash 에서
  `$(python -c "…")` 안의 괄호를 풀지 못해(`syntax error near unexpected token '('`) 2초에 멈춥니다.
  v2.1.5·v2.1.6 과 같은 기존 문제이고, `.github/workflows/*` 는 손대지 않았습니다(권한 없음).
  고치려면 그 단계를 `run: |` 한 줄씩 풀어 쓰거나 `shell: pwsh` 로 바꾸면 됩니다 — 다음 판 과제입니다.

## 확인하지 못한 것

- 이 작업 환경에는 **GPU·NPU 가 없고 윈도우·맥 실기기도 없습니다.** 실제 CUDA·DirectML·CoreML·videotoolbox 로
  빨라지는 정도는 주영 님 PC(윈도우)와 맥미니 M4 에서 확인해야 합니다.
  - 확인 방법: 얼굴 인식 준비 뒤 `[⚙ 모델 · 세부 설정]` 의 엔진 줄에 `NVIDIA GPU(CUDA)` 처럼 찍히는지,
    같은 영상에서 `🔍 구간 찾기` 시간이 줄었는지.
- 동시 인코딩은 GPU 인코더 동시 세션 수(보통 3~5)에 따라 이득이 달라집니다. 실패하면 자동으로 차례로 다시 만듭니다.
