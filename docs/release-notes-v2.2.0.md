# 쇼츠 메이커 v2.2.0 — 속도·인식 엔진 개선 · 새 아이콘 (2026-12-18)

## 왜 바꿨나

v2.1.9 코드를 정밀 점검해 보니, 구간 찾기와 인코딩 시간의 대부분이
① 같은 영상을 얼굴·경계로 **여러 번 훑는 것**, ② onnxruntime 세션 두 개의 스핀 경합,
③ 9:16 흐린 배경을 1080×1920 에서 통째로 흐리게 하는 것에서 나왔습니다.
이번 판은 기능을 새로 더하지 않고 **같은 결과를 더 적은 연산으로** 얻는 개선과,
사용자 선택에 따라 확정된 **새 아이콘(2안)** 을 반영했습니다.
(근거·실측 수치는 `쇼츠메이커_속도_엔진_점검_보고서.md` 참고)

## 무엇이 바뀌었나

### 1) 새 아이콘 (2안)

- 흰 배경 위 빨간 스퀘어클 + 재생 표시 + 글자 로고가 든 새 아이콘(2안)에서
  바깥 흰색 배경과 회색 그림자를 **투명 처리**해 `아이콘.png`(1024×1024 RGBA)로 교체했습니다.
  - 스퀘어클 바깥선 기준으로 바깥 영역만 골라(테두리에 닿은 흰·회색 픽셀 연결) 남기고,
    가장자리 1~2px 은 부드러운 알파 + 흰 배경 성분 제거(halo 방지)로 안티앨리어싱했습니다.
- `아이콘.ico` 는 16·24·32·48·64·128·256 px 다중 해상도로 새로 만들었습니다.
- 맥 `.dmg` 빌드는 `.github/workflows/build-mac-dmg.yml` 이 `아이콘.png` 로부터
  `아이콘.icns` 를 자동 생성합니다(워크플로는 수정하지 않음).
- 검수용 미리보기: `downloads/shortmaker_v220_icon_preview.png` (흰 배경·어두운 배경·체크무늬·여러 크기).

### 2) 얼굴 인식 엔진 최적화 (P0-1 · P0-2 · P0-3)

- **세션 스핀 대기 끄기** — `face_insight._open_session` 과 `transnet._session`·`_cpu_session` 에
  `session.intra_op.allow_spinning = 0` 을 넣었습니다. SCRFD(탐지)·ArcFace(특징) 세션을
  번갈아 부를 때 스레드 풀이 서로 코어를 뺏지 않아 **224.6 → 141.4 ms/장(1.59×)**.
  스레드 수도 `max(1, cpu_count - 1)` 로 맞춰 화면(Tk)용 코어를 하나 남깁니다.
- **비정사각 캔버스** — `face_insight.Engine.detect` 가 16:9 프레임을 640×640 정사각으로 패딩하지 않고
  입력 비율에 맞춘 **640×384** 캔버스로 추론합니다(**94.0 → 55.4 ms, 1.70×**).
  스트라이드별 앵커 격자는 캔버스 크기(32의 배수)로, 좌표 역산은 리사이즈된 실제 영상 높이(`new_h`)로
  나눠 기존 좌표와 정확히 같게 유지했습니다.
- **얼굴 두 번 스캔 제거** — `landscape_maker.find_articles` 가 복합 판단을 켜면 영상 전체 2fps
  얼굴·화면 rows 를 **한 번만** 먼저 만들고(`combo_context`), `apply_face_anchor(..., rows=...)` 와
  `studio_detect.refine_segments(..., studio_rows=...)`·복합 판단(3f)이 그 rows 를 나눠 씁니다.
  구간마다 다시 훑던 스캔이 사라집니다(10분·5구간 기준 2,580 → 1,200장).

### 3) 경계 스냅 · 스튜디오 보정 (P0-4 · P0-5)

- **경계 띠만 훑기** — `boundary_windows` 가 구간 전체를 묶어 훑지 않고, ±4초 스냅에 필요한
  `[start-12, start+4]` · `[end-4, end+12]` 띠만 만듭니다(가까우면 예전처럼 병합·290초 상한 유지).
  `_snap_boundaries` 는 저장된 띠에서 시작·끝 ±4초 경계만 꺼내 씁니다. 결과는 기존과 같습니다.
- **하드웨어 디코딩 확대** — `transnet.read_frames` · `landscape_maker.detect_scene_cuts` ·
  `studio_detect.scene_cuts` 에도 `studio_detect.hwaccel_args()` 를 적용하고, 실패하면 바로
  소프트웨어로 되돌아갑니다.
- **스튜디오 경계 보정 띠만** — `studio_detect.refine_segments` 가 구간 전체를 4fps 로 보지 않고
  시작 `[a-13, a+2]` · 끝 `[b-3, b+11]` 띠만 스캔합니다(미리 훑어 둔 2fps rows 가 있으면 그걸 사용).

### 4) 인코딩 · 미리보기 & 노트북 내장 GPU (P1-3 · P1-4 · U-4)

- **흐린 배경 저해상도화** — 9:16 `blur` 배경을 1080×1920 `boxblur=25:5` 대신
  **270×480 에서 `boxblur=6:2` → `scale=1080:1920:flags=bilinear`** 로 바꿨습니다
  (10초 클립 12.08 → 5.58초, **2.17×**). 미리보기 필터와 Pillow 대체 미리보기도 같은 방식을 씁니다.
- **인텔·AMD 내장 GPU 인코더** — `h264_nvenc`(NVIDIA)·`h264_videotoolbox`(Mac) 외에
  **`h264_qsv`(인텔)**·**`h264_amf`(AMD)** 를 실제 인코딩 프로브로 확인해 고릅니다.
  우선순위 `nvenc → qsv → amf → libx264`, 인코딩 인자(`-global_quality`, `-qp_i/-qp_p`)와
  실패 시 `libx264` 폴백·실패 인코더 기억(`_GPU_BROKEN`)까지 넣었습니다.

### 5) UI 반응속도 & 메모리 (U-1~U-3 · U-6 · U-8 · P1-2)

- **정지가 바로** — `preview_player.stop()`·`preview_play.stop()` 이 `wait(2~3초)` 대신
  `terminate → wait(0.2) → kill`, 스레드 `join(0.3)` 으로 바뀌어 재생 정지·구간 이동·탭 전환 때
  화면이 멈추지 않습니다.
- **길이 읽기 비동기** — `mode_ui.show_duration` · `ShortsMaker.show_duration` 의 ffprobe 호출을
  백그라운드 스레드 + 큐 반영으로 바꿨습니다(영상 고를 때 0.1~0.5초 멈칫 없음).
- **낮은 우선순위 자식 프로세스** — 오래 걸리는 ffmpeg 작업(`run_tracked`·분석·인코딩)에
  윈도우 `BELOW_NORMAL_PRIORITY_CLASS`, 맥·리눅스 `nice(5)` 를 붙여 분석/인코딩 중에도
  화면이 먼저 반응합니다.
- **배치·기록 정리** — `FlowRow._on_configure` reflow 를 40ms 디바운스, `ShortsMaker.log()` 가
  `_log_lines` 에 같은 줄을 두 번 쌓던 것을 `_log_add` 한 곳으로 정리했습니다.
- **대용량 영상 RAM** — `fa.scan` 이 240초가 넘으면 240초씩 나눠 프레임을 뽑습니다
  (한 번에 통째로 받아 수백 MB~1GB 쌓이던 것을 완화).

## 검사

- 신규 `tests_v220.py` — 위 항목별 회귀 검사(세션 옵션·비정사각 앵커 격자·rows 공유·경계 띠·
  blur 필터 문자열·qsv/amf 프로브·정지 대기 축소·비동기 길이·우선순위 인자·로그 중복·아이콘 RGBA/ICO).
- 기존 검사(버전 단언은 v2.2.0 허용으로 갱신) + `tests_v220.py` 전부 실패 0, `pyflakes` 운영 모듈 경고 없음.
- 이번 환경에서는 실제 GPU(qsv/amf/nvenc)·Tk 화면 실기기 동작은 확인할 수 없었습니다 —
  인텔·AMD 내장 GPU 노트북과 윈도우/맥 실기기에서 최종 확인이 필요합니다.

## 빌드 · 릴리즈 결과 (2026-12-18)

- **CI**: Windows 설치형 빌드 run `50307166599` **success** (첫 시도는 외부 FFmpeg 내려받기 503으로 실패해 재실행), macOS DMG 빌드 run `50307166667` **success**
- **릴리즈**: https://github.com/ju78young/Shortmaker/releases/tag/v2.2.0
- **첨부 자산 4종** (모두 HTTP 200 확인):

| 파일명 | 용량 | SHA-256 |
| --- | --- | --- |
| `Shortmaker-Setup-v2.2.0.exe` | 144,818,118 B (138.1MB) | `3f970c05b11180ec0eb36689e4792c8dc3990fe377aec478f7c0190108cc5161` |
| `Shortmaker-Setup-v2.2.0.manifest.json` | 229,385 B | `ecfacd75a8234dfff32bd31ed837529988931297450954c0fc8ab5790540034f` |
| `Shortmaker-2.2.0-macOS-arm64.dmg` | 403,387,545 B (384.7MB) | `5c4d7043fed0ffe4528b3818f32af958ea8d058e7a17d751da56ce567b85485b` |
| `Shortmaker-2.2.0-macOS-arm64.dmg.sha256` | 99 B | `943d3c9301e44354d169ef4bc73b19233e836d6572dcd019d6a147664e81cf19` |

- **윈도우 설치형**: manifest `version=2.2.0` · `payload_files=3,875` · `bin\ffmpeg.exe`·`bin\ffplay.exe`·`아이콘.ico`·`아이콘.png` 포함.
  `build_installer.py --verify` 통과 — 설치 파일 안 항목 3,880개(NSIS 가 넣은 `Uninstall.exe` 제외 대조), 묶은 파일 3,875개가 이름 그대로 모두 들어 있음,
  지역 모듈 36개·프로젝트 `.py` 37개 문법 오류 없음, 시크릿·개인정보 의심 문자열 없음, 2026-12-18 13:46:01 UTC 빌드.
- **맥 `.dmg`**: `아이콘.png`(1024×1024 RGBA)로부터 `아이콘.icns`(963,678 B) 생성 확인(`sips`·`iconutil`), PyInstaller arm64 네이티브 빌드,
  앱 자체 검사(frozen·darwin·arm64·`~/Documents/Shortmaker`·쓰기·글꼴·ffmpeg/ffprobe) 통과, ad-hoc 서명, `hdiutil verify` **VALID**.
  `eugeneware/ffmpeg-static`에는 ffplay 가 없어 `.app` 에는 ffplay 가 빠집니다(별도 창 재생은 작업 스레드 클립으로 동작 — v2.1.9와 같음).
- **검사**: Xvfb(1440×900)에서 기존 40개 모듈 + `tests_v219.py`(125항목) + `tests_v220.py`(112항목) — **합계 5,180항목 · 실패 0**.
  `pyflakes` 운영 모듈 새 경고 없음. `tests_v131`은 이전부터 있던 순서 의존 예외(기존 기록과 동일).
- **실기기 확인 필요**: 실제 인텔·AMD 내장 GPU(qsv/amf)·NVIDIA(nvenc)·Apple VideoToolbox 인코딩, 맥·윈도우 화면의 체감 반응속도,
  얼굴·화면 rows 공유 결과의 실방송 영상 동등성.
