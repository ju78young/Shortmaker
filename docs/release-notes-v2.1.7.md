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
  동시 인코딩(4구간을 순차 0.72초보다 빠르게)·중지·실패 재시도.
- 이전 판 검사(v1.2.2~v2.1.6) 회귀도 함께 돕니다.

## 확인하지 못한 것

- 이 작업 환경에는 **GPU·NPU 가 없고 윈도우·맥 실기기도 없습니다.** 실제 CUDA·DirectML·CoreML·videotoolbox 로
  빨라지는 정도는 주영 님 PC(윈도우)와 맥미니 M4 에서 확인해야 합니다.
  - 확인 방법: 얼굴 인식 준비 뒤 `[⚙ 모델 · 세부 설정]` 의 엔진 줄에 `NVIDIA GPU(CUDA)` 처럼 찍히는지,
    같은 영상에서 `🔍 구간 찾기` 시간이 줄었는지.
- 동시 인코딩은 GPU 인코더 동시 세션 수(보통 3~5)에 따라 이득이 달라집니다. 실패하면 자동으로 차례로 다시 만듭니다.
