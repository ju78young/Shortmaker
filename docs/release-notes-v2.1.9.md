# 쇼츠 메이커 v2.1.9 — 정밀 분석에서 찾은 버그 13건 수정 (2026-12-18)

## 왜 바꿨나

v2.1.8 코드를 정밀 분석해 보니, 기존 검사가 스텁(가짜 함수)이나 화면 없는 환경 때문에 지나쳤던
**실제 실행 경로의 버그**가 13건 있었습니다. 이번 판은 화면·기능을 새로 더하지 않고, 그 경로들이
실패하거나 멈추거나 자원을 새는 문제만 고쳤습니다.

## 무엇이 바뀌었나

### 1) ffmpeg 자동 내려받기 복구 (치명적 · H-1)

- `bootstrap._fetch()` 가 `net_ssl` 을 쓰면서도 import 하지 않아, ffmpeg 가 없는 PC 의
  `[구성 요소 설치]`·첫 실행 준비·`python bootstrap.py` 가 매번 `NameError: name 'net_ssl' is not defined`
  로 실패하던 문제를 고쳤습니다.
- 이제 `try: import net_ssl` 로 불러오고, 없으면 `urllib.request` 로 내려받습니다(두 경로 모두 정상).

### 2) ffplay 내장 · ffplay 없을 때 비동기 클립 (높음 · H-2)

- 윈도우 설치형 `FFMPEG_TOOLS`·`bootstrap._unzip_tools`·맥 `.dmg`(`ShortsMaker-mac.spec`)에
  `ffplay(.exe)` 를 함께 넣습니다. v2.1.8 의 "칸 안 재생 소리(첫 프레임 동기)"와 "별도 창 재생"이
  새로 설치한 PC 에서도 제대로 동작합니다.
- ffplay 가 없을 때 별도 창 재생은 구간 클립 만들기(`make_clip`)를 **작업 스레드**에서 실행하고,
  `[⏹ 정지]` 로 돌고 있는 ffmpeg 를 바로 끊습니다(화면이 몇 초~수십 초 멈추던 문제).
- ffplay 가 없으면 칸 안 재생 시 "ffplay 가 없어 소리 없이 재생합니다" 안내를 남깁니다.
- ffplay 재생은 화면 스레드의 `time.sleep(0.4)` 를 없애고 짧은 확인(최대 50ms)만 합니다.

### 3) 작업 스레드의 Tk 접근 제거 (높음+보통 · H-3, M-5)

- Tk 변수·위젯은 메인 스레드에서만 만지도록 다음 6곳(+16:9 제작 경로)을 스냅숏/큐로 바꿨습니다.
  - 16:9 제작: `ensure_thumbnails`·`upload_made`·`_hold_for_review` 가 `_work_snapshot()` 값만 사용
  - 쇼츠 제작: `v_out`·`v_edit`·`v_watch`·썸네일 파일을 시작 전에 읽어 `work()` 에 전달
  - 업로드 진행 표시: `v_watch` 대신 전달받은 `watch` 사용
  - 업데이트 다운로드 기록: `self.log` 대신 `self.q.put`
  - 뉴스데스크 불러오기·사진 OCR 진행: Tk 변수는 미리 캡처, 진행 알림은 `self.app.q.put`
  - 모델 설정 창 갱신: `self.after(0, ...)` 대신 `self.app.q.put(("call", self.refresh))`
- macOS Tk 에서 작업 스레드가 화면을 건드려 생기던 산발적 크래시·무응답 위험을 없앱니다.

### 4) 미리보기 재생 정리 (보통 · M-1, M-2)

- **M-1**: 탭을 옮길 때(`set_mode`) 16:9 미리보기 재생(칸 안·별도 창)과 소리를 멈춥니다.
  원본 영상을 바꿀 때(`on_video_changed`)도 하던 재생을 정리합니다.
- **M-2**: 다른 구간을 눌러 이어 재생할 때 선행 `stop_clip` 이 정지 미리보기를 예약해
  새 재생 화면을 덮던 문제를 고쳤습니다(`restore=False` 로 되돌림 생략, 칸 안 재생 중에는
  `apply_preview` 가 덮지 않음). 최종 정지·재생 끝에서만 원래 미리보기로 돌아갑니다.

### 5) Auto 감시 안정화 (보통 · M-3, M-4)

- **M-3**: 감시 스레드를 세대별 `Event` 로 따로 정지시키고(`_stop_watchers`), 짧은 깃발 유지(0.4초) 대신
  최대 0.25초 간격으로 멈춤을 확인합니다. 감시 폴더 변경·빠른 토글 때 옛 스레드가 살아남아
  **이중 감시**가 되던 문제와 화면이 0.4초 멈추던 문제를 없앴습니다.
- **M-4**: 처리 표시(`감시기록.json`)는 작업이 실제로 **시작된 뒤에만**(`defer_seen`·`mark_handled`)
  남깁니다. 다른 작업이 오래 걸려 건너뛰거나 시작 전 예외가 나면 표시를 남기지 않아 다음에 다시 잡습니다.

### 6) 창 닫기 정리 (보통 · M-6)

- 창 닫기·업데이트 설치로 창이 사라질 때(`on_close`·`_on_root_destroy`) 돌고 있는 ffmpeg 등
  자식 프로세스를 끝내고 작업 임시폴더를 지웁니다(`cleanup_active_work`·`tracked_tempdir`).
- `preview_play` 가 띄운 ffplay·클립 ffmpeg 도 함께 정리합니다(`stop_all`).
- 자막 수정 창을 기다리는 작업 스레드는 닫을 때 풀어 줍니다.

### 7) 자막 수정 창 무한 대기 방지 (보통 · M-7)

- `edit_bridge()` 에 30분 타임아웃(`EDIT_WAIT_TIMEOUT`)을 두고, `open_editor` 가 창을 띄우지 못해도
  `ev.set()` 으로 대기 중인 제작 스레드를 반드시 풀어 줍니다(영구 "제작 중" 방지).

### 8) 설정·창설정·토큰 안전 저장 (보통 · M-8)

- `설정.ini`(유튜브·모델·음성엔진·가로영상)·`창설정.json`·유튜브/드라이브 토큰을
  임시 파일에 다 쓴 뒤 `os.replace` 로 원자적으로 바꿔 씁니다(`atomic_write_text`·`save_token`).
- 설정 저장에 잠금(`_SETTINGS_LOCK`)을 두고, 유튜브 설정 저장 뒤 설정 캐시를 바로 비웁니다.

### 9) OAuth 로그인·토큰 갱신 시간 제한 (보통 · M-9)

- 유튜브·드라이브 브라우저 로그인(`run_local_server`)에 3분 제한과 취소(`should_stop`)를 붙였습니다.
- 토큰 갱신(`creds.refresh`)은 20초 timeout 을 겁니다(응답 없는 연결에서 영구 대기 방지).

### 10) 16:9 자막이 음성 엔진 설정을 따름 (보통 · M-10)

- 16:9 제작 자막의 `sub_S` 에 `음성엔진`·`음성엔진폴백`·`Cohere창초` 를 넘기도록
  `subtitle_settings()` 를 추가했습니다. Cohere 를 고른 경우 16:9 자막도 Cohere 로 받아씁니다.

## 검사

- `tests_v219.py` **125항목** — H-1~H-3 · M-1~M-10 수정 사항을 실제 경로(StrictVar 로 작업 스레드의
  Tk 접근을 막는 검사 포함)로 확인합니다.
- 회귀 — 기존 검사 40개 모듈 전부 통과. 합계 **5,103항목 · 실패 0**
  (`tests_v122`~`tests_v219` 체인, `tests_build_check`, `tests_mac_frozen`).
  `tests_v131` 은 단독 실행 시 다른 모듈 함수를 참조하는 기존 순서 의존 문제가 있어(분석 보고서에 기록된 대로)
  묶음 실행에서 검사합니다.
- `pyflakes` — 운영 모듈 37개에서 새 경고·에러 없음(`bootstrap.py` 의 `undefined name 'net_ssl'` 해소).

## 빌드·자산 (2026-12-18)

GitHub Actions 가 태그 푸시(`v2.1.9`)로 빌드해 올렸습니다 — 둘 다 **success**.

- Windows 설치형 빌드 run `50276565165` — success
- macOS DMG 빌드 run `50276565125` — success

| 자산 | 크기 | SHA-256 |
| --- | --- | --- |
| `Shortmaker-Setup-v2.1.9.exe` | 144,264,904 B (137.6MB) | `6d3c595fd2200905da9048defc728d43d2e106a9a58b293c2b7cb34ec8729b85` |
| `Shortmaker-Setup-v2.1.9.manifest.json` | 229,349 B | `ecf829265b0be64b4bcc84b31fe3a40be32c7f040fa7666a51c90916e07d7eda` |
| `Shortmaker-2.1.9-macOS-arm64.dmg` | 391,347,987 B (373.2MB) | `0760f4c80f3a884868b5a39888d58d22bbcd83ed6f283162644635d52353c8fc` |
| `Shortmaker-2.1.9-macOS-arm64.dmg.sha256` | 99 B | `345a0040f76bf58fa29fe5dbb92feb6620f0202816ead57428941e7b3c03e335` |

- 윈도우 설치형 — 묶은 파일 **3,874개**(`payload_files`), `bin\ffmpeg.exe`·`bin\ffprobe.exe`와 함께
  **`bin\ffplay.exe` 포함**(manifest 확인). `build_installer.py --verify` 통과
  (지역 모듈 36개 · .py 37개 문법 · 시크릿 의심 문자열 없음).
  Python 3.12.16 · 2026-12-18 10:35:05 UTC 빌드.
- 맥 `.dmg` — Apple Silicon(arm64) 네이티브 · ffmpeg·ffprobe 포함 · ad-hoc 서명 · `hdiutil verify` VALID ·
  앱 자체 검사(frozen·darwin·arm64·쓰기 가능·글꼴 11) 통과.
  `eugeneware/ffmpeg-static` 정적 빌드에는 ffprobe/ffmpeg 만 있어 `.app` 에는 ffplay 가 없습니다
  (spec 은 `tools/ffmpeg/ffplay` 가 있을 때만 넣습니다) — 맥의 별도 창 재생은 ffplay 없이 작업 스레드 클립으로 돕니다.
- 릴리즈 자산 4종 모두 내려받기 주소 HTTP 200 확인.

## 확인한 것 / 확인해야 하는 것

- 확인함 — 모듈별 회귀 검사 전부 통과(합계 5,103항목 · 실패 0), `tests_build_check.py`(시크릿 검사) 52항목,
  `tests_mac_frozen.py` 25항목, `pyflakes` 정적 검사, `build_installer.FFMPEG_TOOLS`·`ShortsMaker-mac.spec` 에
  `ffplay` 포함, 원자적 저장(`os.replace`)·자식 프로세스 정리·OAuth 타임아웃 동작(검사에서 확인),
  윈도우 설치형 manifest 의 `version=2.1.9`·`bin\ffplay.exe` 포함.
- 확인해야 함 — 실제 윈도우 PC·맥미니 M4 에서 ffplay 내장 설치형의 **별도 창 재생 소리**,
  ffplay 가 빠진 환경에서 클립이 작업 스레드로 만들어지는지, Cohere 를 고른 16:9 자막 인식.

## 받는 법

- 윈도우: `Shortmaker-Setup-v2.1.9.exe` (FFmpeg·ffprobe·ffplay 내장 — 첫 실행에 따로 받지 않음)
- 맥(Apple Silicon): `Shortmaker-2.1.9-macOS-arm64.dmg`
- 앱의 `[🔄 업데이트 확인]` 으로도 받을 수 있습니다.
