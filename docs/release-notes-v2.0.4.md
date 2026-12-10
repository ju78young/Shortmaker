쇼츠 메이커 v2.0.4 — 릴리즈 노트 (2026-12-10)

  · [찾기 방식] 콤보 — 구간 카드 맨 윗줄에서 ① 복합 판단(기사+얼굴+화면) / ② 얼굴·화면만(기사 없이) /
    ③ 기사 원고만 중에 고릅니다. 수동 [🔍 구간 찾기] 와 Auto 모드가 같은 방식으로 동작합니다
  · 찾기 단추 이름을 [🔍 구간 찾기] 하나로 — 예전 [🔍 기사로 찾기] · [🔍 얼굴로 구간 찾기] 는
    무엇으로 찾는지 이름만 보고는 알 수 없었습니다. 이제 무엇으로 찾을지는 위 콤보가 알려 줍니다
  · Auto 모드에서 '구간9사용' KeyError 로 멈추던 문제 수정 — 구간을 9개 이상으로 늘렸거나
    얼굴로 찾아 20개까지 늘어난 상태에서 새 파일이 들어오면
    "AUTO 오류: 시작하지 못했습니다 ('구간9사용')" 로 시작조차 하지 못했습니다
  · Cohere 음성 인식 환경 설치 실패 수정 — 윈도우 설치형의 내장 파이썬에는 venv 런처가 없어
    "Unable to copy '…\\venvwlauncher.exe'" 로 100% 실패했습니다. 이제 venv 를 만들 수 없으면
    `%USERPROFILE%\.shortmaker_cohere_site` 폴더에 `pip install --target` 으로 받고,
    Cohere 워커를 그 폴더를 sys.path 맨 앞에 넣어 내장 python 으로 돌립니다


■ 1. [찾기 방식] 콤보 — 무엇으로 찾을지 카드 맨 위에서 고릅니다

  증상: "우측 상단 파란 버튼 이름이 여전히 [🔍 기사로 찾기]로만 되어 있다.",
        "상단에 이걸 뭘로 찾기하는지 선택할 수 있게 해 달라."

  - 구간 카드(`구간 자르기`) 맨 윗줄에 **[찾기 방식]** 콤보를 넣었습니다.
      ① 복합 판단 (기사+얼굴+화면)   ← 새로 깔면 이 값으로 시작
         기사 원고 · 아나운서 얼굴 · 스튜디오(앵커) 화면 · 끝 멘트/무음 경계를 함께 보고,
         [세부 검증…] 에서 정한 '신호 N 개 이상' 이 맞으면 그 구간을 잡습니다.
         기사 원고가 없으면 얼굴·화면 신호만으로 찾습니다.
      ② 얼굴·화면만 (기사 없이)
         기사 원고 없이 등록한 아나운서 얼굴과 화면 신호만으로 리포트를 찾습니다
         (예전 [☐ 기사 없이 얼굴로만 찾기] 와 같은 동작 — 그 체크와 서로 맞춰집니다).
      ③ 기사 원고만
         기사 원고 문장으로만 찾습니다 (얼굴·화면 신호는 쓰지 않음).
  - 콤보를 고르면 **즉시** 설정.ini `복합판단` · `얼굴단독` 값이 함께 바뀌고 저장됩니다.
    반대로 [기사 없이 얼굴로만 찾기] 체크나 [🧩 복합 판단] 체크를 직접 켜고 끄면 콤보도 따라 바뀝니다.
    (예전 설정.ini 키를 그대로 읽으므로 이미 쓰던 설정은 그대로 이어집니다 — 100% 호환)
  - 찾기 단추는 **[🔍 구간 찾기]** 하나로 통일했습니다 — 카드 머리 파란 단추와 도구줄 단추 모두
    같은 이름이고, 3단(좁은 칸)에서도 잘리지 않습니다(폭 113px, 카드 안).
  - Auto 모드(폴더 감시)도 같은 방식을 씁니다. 기사가 없어도 복합 판단·얼굴·화면만이면
    얼굴·화면으로 구간을 찾은 뒤 자르기로 넘어갑니다.

■ 2. Auto 모드 '구간9사용' KeyError — 구간을 늘리면 Auto 가 멈췄습니다

  증상: AUTO 오류: … 시작하지 못했습니다 ('구간9사용')

  - 원인: 화면의 구간 칸(기본 4개, [+ 구간 추가] 로 8개, 얼굴로 찾으면 20개)은 있는 만큼만
    설정 묶음을 만드는데, `settings()` 가 1~20번을 전부 읽으면서 `segs["구간9사용"]` 처럼
    **직접 인덱싱**했습니다. 8개까지만 있으면 9번 키가 없어 KeyError 가 났고, Auto 모드는 그 오류를
    받아 "시작하지 못했습니다" 로 멈췄습니다.
  - 고친 곳
      · `mode_ui.segment_settings()` — 1~20번 키를 **항상** 만듭니다(화면에 없는 번호는 False/빈 값).
      · `mode_ui.settings()` — 첫 구간을 찾을 때 `.get()` 으로 읽고, 설정.ini 에 저장할 때는
        **화면에 있는 구간 줄만** 덮어씁니다(화면에 없는 9~20번 값은 그대로 둠).
      · `landscape_maker.land_settings()` — 설정.ini 에 없어도 `구간1사용`~`구간20사용`,
        `구간N시작`·`구간N끝` 키를 늘 만들어 둡니다.
  - 검사: 구간 9개·12개·20개를 켜고 Auto 모드와 같은 경로(`settings()` → `원본 영상 설정 저장` →
    `구간 찾기`)를 그대로 돌려 KeyError 가 없고 값이 보존되는지 확인합니다(tests_v204).

■ 3. Cohere 환경 설치 실패 — 내장 파이썬에는 venv 런처가 없습니다

  증상: Cohere 환경 설치 실패: Unable to copy
        'C:\\Users\\…\\AppData\\Local\\Shortmaker\\python\\venvwlauncher.exe'

  - 원인: 윈도우 설치형은 `%LOCALAPPDATA%\\Shortmaker\\python\\python.exe`(파이썬 3.12 내장본)로
    프로그램을 돌립니다. 이 내장본에는 venv 런처(`venvlauncher.exe`·`venvwlauncher.exe`)가 빠져 있어
    `python -m venv ~/.shortmaker_cohere_venv` 가 **항상** 실패했습니다. (설치 파일을 만들 때
    `Lib/venv/scripts/nt` 를 덜어 내던 것도 원인이라 함께 고쳤습니다)
  - 이제 이렇게 합니다
      1) venv 를 만들 수 있는 파이썬이면 **예전처럼 venv** 에 설치합니다(맥·파이썬을 따로 깐 PC).
      2) venv 만들기가 실패하거나 내장 파이썬이면 **`%USERPROFILE%\.shortmaker_cohere_site`**
         폴더에 `pip install --upgrade --target <폴더>` 로 받습니다.
         (torch 2~3GB · torchaudio · accelerate · soundfile · librosa · transformers main)
      3) pip 조차 없는 내장본이면 `get-pip.py`(bootstrap.pypa.io)로 pip 를 먼저 갖춥니다.
      4) Cohere 워커를 띄울 때 `python -c "import sys; sys.path.insert(0, '<폴더>'); runpy…"` 로
         **sys.path 맨 앞에 그 폴더를 꽂아** 내장 python.exe 로 그대로 돌립니다.
         (embeddable 파이썬은 PYTHONPATH 마저 무시하므로 환경 변수만 믿지 않습니다)
  - 환경 확인(`check_env`)도 이 폴더를 먼저 봅니다 — 한 번 받아 두면 다음 실행부터 바로 '준비됨'으로
    나오고, [환경 설치] 단추 자리에 무엇을 어디에 받는지 그대로 적힙니다.
  - 설치가 끝내 실패하면 진행 기록에 **수동 설치 명령**을 남깁니다.
      · `python.exe -m pip install --target "%USERPROFILE%\.shortmaker_cohere_site" torch …`
      · `python.exe -c "import sys; sys.path.insert(0, r'…site'); import torch, transformers"`


■ 4. 검사 · 배포

  - 새 검사 `tests_v204.py` — 찾기 방식 콤보/단추 이름(화면·사진), 9~20구간 Auto 경로(KeyError 재발
    방지), Cohere 폴더(--target) 설치·워커 sys.path, 버전·문서.
  - 기존 회귀 검사(v1.2.2~v2.0.3)도 함께 통과했습니다.
  - 배포: `Shortmaker-Setup-v2.0.4.exe` · `.manifest.json` · `ffmpeg-only.zip` · `ffprobe-only.zip` ·
    macOS `Shortmaker-2.0.4-macOS-arm64.dmg`(GitHub Actions).
