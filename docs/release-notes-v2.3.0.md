# 쇼츠 메이커 v2.3.0 — MKV 실시간 화면·얼굴 분석 · 기사 없이 자동 구간 · 구간만 찾기 (2026-12-19)

## 왜 바꿨나

지금까지 Auto(폴더 감시)는 OBS 가 MKV 로 녹화하는 동안 **음성 받아쓰기만** 미리 해 두고,
화면·얼굴 분석(2fps 스캔)은 녹화가 끝난 뒤에 처음부터 훑었습니다. 그래서 녹화가 끝나도
비디오 분석에 몇 분이 걸렸고, 기사가 없으면 기사별 구간을 나누지도 못했습니다
(뉴스데스크 서버·기사 원고를 따로 넣어야 했습니다).

이번 판은 녹화 중에 **화면·얼굴 분석도 음성 받아쓰기와 나란히** 미리 돌려 두고,
녹화가 끝나면 남은 끝부분만 마무리해 **구간 목록을 바로** 띄워 줍니다.
기사 원고가 없어도 받아쓴 말과 화면(스튜디오·앵커·파란 단신)만으로 구간을 나누고
제목·설명을 채우며, AUTO 바에서 **「끝까지 자동」** 과 **「구간만 찾기 (확인 후 제작)」** 을
고를 수 있습니다.

## 무엇이 바뀌었나

### 1) MKV 실시간 화면·얼굴 분석 (`live_video.py` 신규)

- **`LiveVideoAnalyzer(threading.Thread)`** — 녹화 중인 MKV·TS·분할 MP4 를 `live_stt.Growth` 와 같은
  방식(2초 poll · 4초 settle)으로 지켜보며, 아직 쓰이는 끝 **2.5초(LAG)** 를 남기고
  **30초(CHUNK)** 씩 미리 훑습니다.
  - **화면 rows** — `studio_detect.classify_frame`(320×180, 2fps) 결과
    `(시각, {'studio','단신','비율','리포트앵커','score',…})` 를 누적합니다.
  - **얼굴 rows** — 아나운서 얼굴·엔진이 준비돼 있으면 `face_anchor.scan_frames` 로
    `(시각, 있음, 유사도)` 를 누적합니다. 등록하지 않았으면 화면만 분석하고 기록에 남깁니다.
  - `_grab` 은 `-ss/-t` 로 rawvideo 를 받되, **쓰이는 중인 파일의 잘린 끝부분 프레임은 버리고**
    완성된 프레임만 씁니다(returncode≠0 이어도 stdout 이 있으면 부분 수용, `-hwaccel` 실패 시
    소프트웨어 재시도, `studio_detect.child_kwargs()` 로 낮은 우선순위).
  - 녹화 중 일시적 읽기 실패는 포기하지 않고 다음 poll 에 다시 시도합니다.
    끝까지 못 훑었거나 얼굴 스캔이 실패하면 `result()['ok']=False` → 부른 쪽이 **일반 스캔으로 폴백**합니다.
  - `wait_result()/result()` — `{'ok','얼굴rows','스튜디오rows','커버리지','영상','chunks',…}`.
- **`ShortsMaker.pyw`** — `_start_live` 에서 받아쓰기(`live_stt.LiveTranscriber`)와
  화면 분석(`LiveVideoAnalyzer`)을 **따로 스레드로 병행 시작**하고, AUTO 바 상태 줄에
  `실시간 받아적기 (…) · 화면·얼굴 (04:30까지 · 화면 540줄 · 얼굴 N줄)` 를 함께 보여 줍니다.
  녹화가 끝나면 둘 다 끝날 때까지 기다렸다가 미리 받아쓴 말(`prewords`)과 미리 훑은
  rows(`precomputed`)를 구간 찾기에 그대로 넘깁니다.

### 2) 미리 훑은 rows 재사용 — 녹화 뒤 비디오 재스캔 0

- **`face_anchor.face_only_find(..., rows=None, studio_rows=None)`** — 미리 훑은 얼굴 rows 를
  그대로 쓰고(재스캔 0), `classify_runs(..., studio_rows=None)` 는 파란 배경 단신 판정도
  프레임을 다시 뽑지 않고 화면 rows 의 `비율`·`score` 를 사용합니다.
- **`landscape_maker.find_articles(..., precomputed_rows=None)`** — `{'얼굴rows','스튜디오rows'}` 를
  `combo_context(face_rows=, studio_rows=)` 에 넘겨 스튜디오 경계 보정(`refine_segments`)·
  얼굴 앵커(`apply_face_anchor`)·복합 판단이 같은 rows 를 함께 씁니다(v2.2.0 의 rows 공유 식 유지).
- **`landscape_maker.find_face_reports(..., precomputed_rows=None)`** — 얼굴 단독/화면 단독 경로에도 rows 전달.

### 3) 기사 없이 자동으로 구간 나누기 (`find_auto_segments`)

- **`find_auto_segments(...)`** — 기사 원고·뉴스데스크 서버 없이 **화면(스튜디오·앵커·파란 단신)
  rows + 받아쓴 말**만으로 기사별 구간을 나누고, 구간마다 **`제목`·`설명`·`기사`(제목+설명)** 를
  받아쓴 내용으로 채웁니다.
  - 순서: **얼굴** → **화면**(`studio_detect.anchor_reports`) → **발화**(`speech_segments`) 폴백.
  - `prewords`(녹화 중 받아쓴 낱말)·`precomputed_rows`(녹화 중 rows)를 주면 음성·화면을 다시 읽지 않고,
    못 주면 이 함수가 직접 받아쓰고 스캔합니다.
- **`auto_segment_title`** — 받아쓴 첫 절을 짧은 제목(38자 안)으로. `…다/요/까/죠` 에서 끊습니다.
- **`auto_segment_summary`** — 유튜브 설명·기사 칸에 미리 넣을 한두 줄(180자 안).
- **`speech_segments`** — `…기자입니다` 같은 마무리 말이나 3초 이상의 침묵 뒤를 경계로 보고,
  최소 길이보다 짧으면 합치고 최대 길이를 넘으면 말이 끊긴 자리에서 나눕니다.
- AUTO(폴더 감시)에서 기사가 없는 녹화는 예전의 '구간 그대로 16:9 제작' 대신 이 경로로
  구간 카드를 채웁니다. 기사가 있는 Auto 흐름은 기존과 같습니다.

### 4) AUTO 동작 선택 · 실시간 화면 분석 켜기/끄기

- AUTO 바에 **`[☑ 녹화 중 실시간 화면·얼굴 분석]`** 체크박스(기본 켜짐)를 추가했습니다.
  받아쓰기와 함께 OBS·CPU 부담을 줄이고 싶으면 끌 수 있고, 설정은 `설정.ini` 의
  `실시간화면분석`(기본 `True`)·`창설정.json` 의 `live_video` 에 저장됩니다.
- AUTO 바에 **`Auto 동작`** 콤보를 추가했습니다.
  - **`끝까지 자동 (자르기+유튜브)`** — 기본값, 기존 동작 그대로(구간 찾기 → 자르기 → 업로드).
  - **`구간만 찾기 (확인 후 제작)`** — 녹화가 끝나면 **구간 카드만 채우고** 자르기·업로드는 하지 않습니다.
    상태 줄에 `🔴 AUTO ✅ 구간 찾기 완료 — 확인 후 제작하세요 · 파일명`, AUTO 바에 `✅ 구간 찾기 완료` 가
    뜨고, 사용자가 확인한 뒤 [제작 시작] 을 누릅니다. 선택은 `설정.ini` 의 `Auto동작`·`창설정.json` 의
    `auto_mode` 에 저장됩니다.
- **`mode_ui.LandscapePanel`** — `find_by_articles`/`find_by_face(..., prewords, precomputed, auto_split,
  confirm_only)` 로 위 경로를 연결하고, `apply_face_reports` 가 받아쓴 제목을 `ytN_title` 에,
  설명은 `_seg_desc` 에 담아 업로드 설명이 비었을 때 씁니다.
- **자동 기사 정리(`clear_auto_articles`)** — 받아쓴 내용으로 **자동으로 채운** 기사·제목·설명은
  다음 새 녹화가 들어올 때 비웁니다. 사용자가 **직접 쓰거나 고친** 기사·제목은 그대로 남습니다.

### 5) 조립 · 포장

- 새 파일 `live_video.py` 를 `ShortsMaker.spec`(윈도우)·`ShortsMaker-mac.spec`(맥)의 hiddenimports 와
  `build_installer.py` 의 `APP_FILES`·설치형 대조 목록에 넣었습니다.
- 새 설정 기본값 `실시간화면분석 = True` · `Auto동작 = full` 을 `landscape_maker.DEFAULT`·
  `load_land_settings`·`설정.ini` 에 추가했습니다.

## 실측 결과 (60초 720p MKV 48.7MB, 20단계 append 성장 시뮬레이션)

- 전체 화면 스캔(2fps) 기준 1.6~2.2초, 화면 스캔+구간 도출(기존 경로) **2.306초**.
- 성장 중 최종 쓰기 직전까지 **48.5/60초(80.8%) · 97줄**을 미리 분석했고, 마지막 11.5초분을
  **0.395초**에 마쳐 총 120줄 · `ok=True` · 커버리지 60.0초.
- 녹화 종료 뒤 마무리: `find_auto_segments(precomputed+prewords)` 0.035초 + 남은 스캔 0.395초
  = **합계 0.43초 vs 기존 2.31초 (약 81% 단축)**. 녹화 종료 감지(SETTLE 4초)는 watcher 의
  기존 대기와 같은 값이라 수치에서 뺐습니다.
- 30분 녹화 선형 환산: 기존 화면 스캔+구간 ≈ 69초 → 실시간 병행 시 녹화 후 마무리 ≈ 0.43초.
- 이 환경에는 얼굴·음성 모델이 없어 **화면(2fps) 파트만 실측**했습니다. 얼굴·음성은 같은 구조로
  병행 처리되지만 실측 수치는 아닙니다.

## 검사

- 신규 `tests_v230.py` — **114검사 전부 통과**: 배선(live_video·스펙/설치 목록·새 인자·Auto 동작 UI),
  성장하는 MKV 를 미리 훑어 rows 누적, 실패 시 `ok=False` 폴백, `precomputed_rows` 재스캔 0,
  기사 없는 자동 구간·제목·설명·발화 폴백, Auto 동작 설정 저장·구간만 찾기(제작 미실행·완료 안내)·
  자동 기사/제목 정리·직접 기사 보존.
- 기존 검사(버전 단언은 v2.3.0 허용으로 갱신) 전부 실패 0, `pyflakes` 신규 경고 0 — 위 「검사」 항목 참고.
- 이 환경에서는 얼굴·음성 모델과 실제 OBS 녹화를 쓸 수 없어 화면 파트만 실측했습니다 —
  얼굴 등록 PC·실제 OBS 녹화 파일에서 최종 확인이 필요합니다.

## 빌드 · 릴리즈 결과 (2026-12-19)

- **CI**: Windows 설치형 빌드 run `50409573905` **success**, macOS DMG 빌드 run `50409573908` **success**
- **릴리즈**: https://github.com/ju78young/Shortmaker/releases/tag/v2.3.0
- **첨부 자산 4종** (모두 HTTP 200 확인):

| 파일명 | 용량 | SHA-256 |
| --- | --- | --- |
| `Shortmaker-Setup-v2.3.0.exe` | 144,836,786 B (138.1MB) | `5d857994446eb0faaa4acfec46bf5ffb44e3fdf4d81b7eb1746e0f666fe0f7a1` |
| `Shortmaker-Setup-v2.3.0.manifest.json` | 229,441 B | `ef3863499842df13e0ed2ad4d58ad6d3a3b8144612b07457aeb2a81da40c464b` |
| `Shortmaker-2.3.0-macOS-arm64.dmg` | 402,675,321 B (384.0MB) | `5f99f0d3d519ac23c6eac1356b253bdbce4d120f7e64ae2bb9e512afb202c5d8` |
| `Shortmaker-2.3.0-macOS-arm64.dmg.sha256` | 99 B | `65f620a2e1941f0b5643ca572893925d0a1bebf43a3bbe0f743a6a101bac6640` |

- **윈도우 설치형**: manifest `version=2.3.0` · `payload_files=3,877` · `built_at=2026-12-18 23:26:26`(UTC) · `build_seconds=226.9`.
  `bin\ffmpeg.exe`·`bin\ffplay.exe`·`아이콘.ico`·`아이콘.png`·`live_video.py` 포함.
  `build_installer.py --verify` 통과 — 설치 파일 안 항목 3,882개(NSIS 가 넣은 `Uninstall.exe` 제외 대조),
  묶은 파일 3,877개가 이름 그대로 모두 들어 있음, 지역 모듈 37개(`live_video` 포함)·시작 모듈 19개,
  프로그램 `.py` 38개 문법 오류 없음, 시크릿·개인정보 의심 문자열 없음.
- **맥 `.dmg`**: `아이콘.png`(1024×1024 RGBA)로부터 `아이콘.icns`(963,678 B) 생성 확인, PyInstaller arm64 네이티브 빌드,
  앱 자체 검사 결과 `frozen=True · platform=darwin · machine=arm64 · BASE=~/Documents/Shortmaker · 쓰기 가능 · ffmpeg/ffprobe 동봉`,
  ad-hoc 서명, `hdiutil verify` **VALID**. `eugeneware/ffmpeg-static`에는 ffplay 가 없어 `.app` 에는 ffplay 가 빠집니다(v2.2.0과 같음).
- **검사**: Xvfb(1440×900)에서 `build_check`·`mac_frozen`·`tests_v122~v220`·`tests_v230` — **합계 5,256항목 · 실패 0**
  (`tests_v230.py` 114항목 포함). `pyflakes` 는 기존 경고 17건 그대로, 새 파일·수정 파일 신규 경고 0.
  `tests_v131` 은 이전 v2.1.9·v2.2.0 기록과 같은 순서 의존 예외(`tests_v123 has no attribute 'test_blue_roi'`)로 이번 변경과 무관합니다.
- **실기기 확인 필요**: 실제 OBS 녹화 파일(MKV)에서의 실시간 화면·얼굴 rows, 얼굴 등록 PC 에서의 실시간 얼굴 스캔,
  인텔·AMD 내장 GPU(qsv/amf)·NVIDIA(nvenc)·Apple VideoToolbox 인코딩은 CI/컨테이너에서 실측할 수 없었습니다.
