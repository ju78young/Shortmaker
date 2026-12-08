# v1.5.5 — 음성 엔진 선택: Whisper 유지 + Cohere Transcribe 2.0 / 2.0 Nano

지금까지 쓰던 **Whisper(faster-whisper · 맥 MLX)는 그대로 기본값**으로 두고,
말자막 카드에서 **음성 엔진**을 골라 Cohere 의 새 모델로도 받아쓸 수 있게 했습니다.

```
음성 엔진  [ Whisper (기본 — faster-whisper / mlx) ▾ ]
           · Whisper (기본 — faster-whisper / mlx)
           · Cohere Transcribe 2.0 (2B · 고정밀)
           · Cohere Transcribe 2.0 Nano (450M · 경량)
```

## 1) 무엇이 달라지나
| 엔진 | 모델 | 쓰는 곳 | 준비 |
| --- | --- | --- | --- |
| **Whisper** (기본) | large-v3-turbo / small / medium … | 지금까지와 같습니다. 처음 실행 때 모델을 한 번 받습니다(0.5~1.6GB) | 프로그램에 들어 있음(바로 사용) |
| **Cohere Transcribe 2.0** | `CohereLabs/cohere-transcribe-2.0` (2.15B) | 정확도가 가장 높습니다. NVIDIA GPU(VRAM 4~5GB) 권장 | [Cohere 환경 설치] 한 번 (torch 2~3GB) + 첫 인식 때 모델 약 4.3GB |
| **Cohere Transcribe 2.0 Nano** | `CohereLabs/cohere-transcribe-2.0-nano` (0.45B) | 저사양 GPU·CPU 에서도 돌아갑니다 | 위와 같음 + 모델 약 1GB |

- Cohere 2.0 은 **단어 타임스탬프**(10ms)를 스스로 내놓아 말자막·기사 매칭에 그대로 씁니다.
  공식 호출은 `apply_transcription_request(...)` → `generate(return_alignment_logits=True)` →
  `align_word_timestamps(...)` 이고, 그 결과(`chunks[].timestamp`)를 Whisper 와 같은
  `[(시작, 끝, 글자)]` 로 바꿔 넣습니다.
- **기사 힌트 프롬프트(initial_prompt)와 beam 조절은 Cohere 에 없습니다.**
  엔진을 Cohere 로 고르면 모델 칸이 잠기고, 안내 줄에 그 사실과 GPU 권장이 함께 나옵니다.
- Cohere 에는 '빠른 모델'이 없어 **2단계 인식**을 하지 않습니다(진행 기록에 이유를 남깁니다).
- Cohere 가 실패하면(메모리 부족·환경 문제) **Whisper 로 이어서** 받아씁니다.
  원하지 않으면 설정.ini `[자막] 음성엔진폴백 = 아니오` 로 끄면 자막 없이 계속합니다.

## 2) 설치 파일이 커지지 않는 이유 (중요)
`torch` + `transformers` 를 `.exe` / `.dmg` 안에 넣으면 설치 파일이 **몇 GB** 가 됩니다.
그래서 **묶지 않았습니다.**
- 프로그램은 지금처럼 가볍고(설치 파일 약 27MB), Whisper 는 예전 그대로 바로 됩니다.
- Cohere 를 고르면 **워커**(별도 Python)를 띄워 그 안에서만 torch 를 씁니다.
  화면이 멈추지 않고, 메모리도 프로그램과 따로 놉니다.
- 설치 위치: `~/.shortmaker_cohere_venv` (사용자 홈 폴더) — 프로그램을 지워도 남으므로
  다시 설치할 필요가 없습니다.

### [Cohere 환경 설치] — 한 번만
1. 말자막 카드에서 **음성 엔진 → Cohere Transcribe 2.0 / Nano** 를 고릅니다.
2. 안내 줄 아래 **[Cohere 환경 설치]** 를 누릅니다. (무엇을 얼마나 받는지 먼저 묻습니다)
3. `torch` · `torchaudio` · `accelerate` · `soundfile` · `librosa` · `transformers`(GitHub main) 를
   차례로 받습니다 — **약 2~3GB, 몇 분~십여 분**. 진행 상황은 진행 기록에 한 줄씩 나옵니다.
4. 끝나면 안내 줄이 `Cohere 2.0 Nano · 준비됨 (GPU · RTX …)` 로 바뀝니다.
   처음 인식할 때 모델 무게(2B 약 4.3GB / Nano 약 1GB)를 한 번 더 받습니다.

화면 대신 명령으로 하려면 (Python 3.11+ 필요):
```bash
python bootstrap.py --check        # 무엇이 없는지 확인 (Whisper·Cohere 둘 다)
python bootstrap.py --cohere-env   # Cohere 환경만 설치
```

## 3) 긴 영상도 안전하게
- Cohere 는 한 번에 **120초 창**으로 나눠 넣고, 창마다 시각을 더해 이어 붙입니다
  (설정 `[자막] Cohere창초`, 30~600초).
- 35초가 넘는 소리는 모델이 무음 지점에서 자동으로 나눠 이어 붙입니다(공식 동작).
- 한 창에서 실패해도 **그때까지 알아들은 내용**으로 자막을 만들고 이유를 기록합니다.

## 4) 화면
- **쇼츠 탭 · 16:9 탭 모두** 말자막 카드 맨 위에 `음성 엔진` 콤보가 생겼습니다.
  한쪽에서 바꾸면 다른 쪽도 같은 엔진으로 맞춰집니다(설정.ini `[자막] 음성엔진` 한 곳).
- Cohere 를 고르면 안내 줄: `Cohere 2.0 Nano · 환경 설치 필요` / `… · 준비됨 (CPU)`,
  아래에 `단어 타임스탬프 · 모델 약 1.0GB · 기사 힌트 프롬프트는 지원하지 않습니다 · CUDA GPU 권장`.
- v1.5.4 의 2차 검증·옵션 한 줄·1열/3단 배치 스타일은 그대로입니다(줄 하나만 늘었습니다).

## 5) 설정.ini
```ini
[자막]
음성엔진 = whisper          ; whisper / cohere / cohere-nano
음성엔진폴백 = 예           ; Cohere 실패 시 Whisper 로 이어서 (아니오 = 자막 없이 계속)
Cohere창초 = 120            ; 한 번에 넣는 소리 길이(30~600)
```

## 점검
`tests_v155.py` — 엔진 이름 정리 · 공식 응답 파싱(끝 시각 없음 +0.2 · 구간 offset · 빈 글자 ·
일본어/중국어 띄어쓰기 없이) · 워커 JSON 통신(정상·오류 코드·워커 종료) · 120초 창 나누기 ·
`transcribe()` 분기와 폴백 · 2단계 인식 끄기 · 분석 캐시가 엔진별로 갈림 · 기사 매칭·말자막 호환 ·
설정 저장/읽기 · 두 탭의 실제 화면(모델 칸 잠김·[환경 설치]·사진) 전수.

## 남은 확인 (실기기)
- NVIDIA GPU PC 에서 2B 모델 VRAM 사용량과 실시간 속도(RTF).
- 맥(Apple Silicon) 에서 CPU(float32)로 Nano 를 돌릴 때의 속도 — 맥은 Python 3.11+ 가
  따로 필요합니다(`/opt/homebrew/bin/python3` 등).
- 긴 방송 녹화(30분~1시간)에서 120초 창 이어 붙이기 품질.
