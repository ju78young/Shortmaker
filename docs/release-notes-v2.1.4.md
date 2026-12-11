# 쇼츠 메이커 v2.1.4 — 맥 .dmg 에 OpenCV 내장 (얼굴 인식 준비 실패 수정) (2026-12-11)

맥(macOS Apple Silicon) `.dmg` 판에서 **[⚙ 얼굴 인식 준비]** 를 누르면
`얼굴 인식 라이브러리(OpenCV)를 받는 중... (약 50MB)` 에서 멈추던 문제를 고쳤습니다.
윈도우 판은 동작이 그대로이고 버전 번호만 맞췄습니다.

---

## 1) 맥 .app 에서 OpenCV 를 받지 못하던 문제

**증상** — v2.1.3 `.dmg` 로 설치한 `Shortmaker.app` 에서 [⚙ 얼굴 인식 준비] 를 누르면
OpenCV 내려받기 단계에서 실패하고 얼굴 인식을 시작할 수 없었습니다(윈도우 판은 정상).

**원인** — `requirements.txt` 에 정밀 얼굴 엔진용 `onnxruntime` 은 있었지만
`opencv-python-headless` 가 없었습니다. 그래서 맥 빌드 워크플로의
`pip install -r requirements.txt` 와 PyInstaller 번들에 `cv2` 가 아예 들어가지 않았고,
앱 안에서 `bootstrap.install_face()` 가 `_pip(["opencv-python-headless"])` 로
그때 받으려 했습니다. 그런데 PyInstaller 로 묶인 `.app` 은 `_pip` 가 막혀 있어
(실행 중 pip 설치 불가) 받을 수 없었습니다.

**고친 것**
- `requirements.txt` 에 **`opencv-python-headless`** 를 추가했습니다. 이제 맥 빌드가
  라이브러리 설치 단계에서 cv2 를 함께 받습니다.
- `ShortsMaker-mac.spec` 의 `collect_all` 목록과 `hiddenimports` 에 **`cv2`** 를 넣어
  OpenCV 본체(`cv2*.so`)와 데이터가 `.app` 안에 빠짐없이 들어가게 했습니다.
  빌드 로그에 `[spec] cv2: <버전>` 이 찍히고, 없으면 경고를 남깁니다.
- 맥 빌드가 **빌드 전에** `tests_mac_frozen.py` 로 확인합니다 — `requirements.txt` 에
  `opencv-python-headless` 가 있는지, 맥 spec 이 cv2 를 묶는지, 러너에서
  `import cv2`·`import onnxruntime` 이 되는지. 하나라도 빠지면 빌드가 그 자리에서
  실패하므로, cv2 가 빠진 `.dmg` 가 다시 올라가지 않습니다.
- `runtime_cv2.py` — macOS `.app` 에서 OpenCV 로더가 확장(`cv2.abi3.so`)을 같은 폴더에서
  찾지 못해 `recursion is detected ...` 로 죽는 문제를 막는 런타임 훅입니다. 빌드할 때 확장을
  `Contents/Frameworks/cv2_ext` 에 한 번 더 넣고, 앱이 뜨기 전에 그 폴더를 `sys.path` 맨 앞에
  넣어 `import cv2` 가 패키지 로더 대신 확장을 바로 불러오게 합니다. (PyInstaller 는 `.py` 를
  `Contents/Resources/cv2` 로 옮기면서 확장은 `Contents/Frameworks/cv2` 에 두기 때문에
  생기는 문제로, 첫 v2.1.4 빌드의 자체 검사에서 확인했습니다.)
- `ShortsMaker.pyw` 의 자체 검사 결과(JSON)에 `cv2` · `onnx` · `cv2_ok` 항목을 더했습니다.
  앱이 뜰 때 OpenCV·onnxruntime 을 실제로 불러오는지 로그로 남겨, 나중에 같은 문제가
  생기면 바로 확인할 수 있습니다.

**그대로 두는 것**
- 얼굴 **모델**은 예전처럼 [⚙ 얼굴 인식 준비] 때 한 번 내려받습니다
  (YuNet 0.2MB + SFace 37MB, 정밀 엔진은 SCRFD 16MB + ArcFace 166MB).
  모델은 용량이 커서 설치 파일에 넣지 않습니다. 사내망처럼 github·huggingface 가
  막히는 곳에서는 예전처럼 실패 이유와 직접 넣을 폴더가 화면에 안내됩니다.
- 윈도우 설치형(`Shortmaker-Setup-v2.1.4.exe`)은 v2.1.3 과 같은 구성입니다
  (FFmpeg 미포함 경량, 첫 실행 때 내려받음). 윈도우는 앱 안에 pip 가 있어
  OpenCV 를 그때 설치할 수 있으므로 동작 변화가 없습니다.

## 검사

`tests_v214.py` (52항목 통과) — `requirements.txt` 에 `opencv-python-headless` 가 있는지,
맥 spec 이 `cv2` 를 `collect_all`·`hiddenimports` 에 넣었는지, 빌드 전 검사
(`tests_mac_frozen.py`)가 cv2·onnxruntime 을 확인하는지, 자체 검사 코드가
`cv2`·`onnx`·`cv2_ok` 를 적는지, 묶인 앱(FROZEN)에서 cv2 가 있으면 pip 를 부르지
않고 끝나는지, 그리고 이 환경에서 `face_anchor.has_cv2()` 가 참인지.
`tests_mac_frozen.py` — 맥 경로 19항목에 빌드 전 OpenCV 검사 5항목을 더했습니다.

## 빌드 확인 (2026-12-11, macOS 15 arm64 Actions)

- GitHub Actions `macOS DMG 빌드` 실행 48763565781 — **성공** (5분 7초)
- 빌드 전 검사 `tests_mac_frozen.py` — **25항목 통과 · 실패 0**
  (`requirements`·맥 spec 의 cv2 구성, `import cv2` 5.1.0 · `import onnxruntime` 1.32.0)
- 묶인 앱 자체 검사(`SHORTSMAKER_SELFTEST`) —
  `"cv2": "5.1.0"`, `"onnx": "1.32.0"`, `"cv2_ok": true`, `ok: true`
  (앱 안에서 OpenCV·onnxruntime 이 실제로 불러와짐)
- `.dmg` 안 `Contents/Frameworks/cv2_ext/cv2.abi3.so` (41MB) 포함 확인,
  `Contents/Info.plist` 버전 `2.1.4`

## 한계

- 실제 맥에서 `.dmg` 를 열어 [⚙ 얼굴 인식 준비] 를 끝까지 눌러 보는 확인은
  이 환경(Linux)에서 할 수 없습니다. 대신 빌드가 도는 macOS 러너에서
  `import cv2`·`import onnxruntime` 이 되는지(빌드 전 검사)와 `.dmg` 안에
  `cv2*.so` 가 들어갔는지(빌드 뒤 확인)로 확인했습니다.
