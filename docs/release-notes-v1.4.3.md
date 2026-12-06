쇼츠 메이커 v1.4.3 — 맥 자동 업데이트

맥에서 새 판으로 올릴 때마다 "손상되었기 때문에 열 수 없습니다"가 뜨고, 터미널에 `xattr -cr … && codesign …`을 쳐야 했습니다. 이제 업데이트는 앱이 스스로 마칩니다.

## 이번에 달라진 것

- **맥 인앱 자동 업데이트** — `[🔄 업데이트 확인]` → `[예]` 한 번이면
  `.dmg`를 내려받아 지문(`.dmg.sha256`)을 대조한 뒤,
  `hdiutil attach -nobrowse -readonly` → `ditto`로 앱 교체 → `xattr -cr` → `codesign --force --deep --sign -` → `hdiutil detach` → `open`까지 앱이 알아서 합니다.
  앱은 잠시 닫혔다가 10~30초 뒤 새 버전으로 다시 열립니다.
- **안전장치** — 앱이 끝나기를 기다렸다가(최대 90초) 바꿔 넣고, 복사가 실패하면 예전 앱을 되돌립니다.
  `/Applications`에 쓸 수 없으면 `~/Applications`로 물러납니다. `.dmg` 안에서 바로 열었거나 맥이 임시로 풀어 둔 자리에서 돌고 있으면 `/Applications` 자리에 넣습니다.
  하는 일은 `~/Documents/Shortmaker/업데이트기록.txt`에 시간과 함께 남습니다.
- **첫 설치 안내** — 맥에서는 `[? 도움말]`이 `맥_사용법.txt`를 엽니다. 그 안에 아래 한 줄이 그대로 적혀 있습니다.
- 윈도우 업데이트는 그대로입니다 — `Shortmaker-Setup-v1.4.3.exe`를 받아 설치 창이 열립니다.

## 맥에서 처음 설치할 때 (한 번만)

받은 `.dmg`를 열어 `Shortmaker`를 `응용 프로그램` 폴더로 끌어다 놓고, "손상되었기 때문에 열 수 없습니다"가 뜨면 터미널에 한 줄:

```
xattr -cr /Applications/Shortmaker.app && codesign --force --deep --sign - /Applications/Shortmaker.app
```

그다음부터는 앱 안의 `[🔄 업데이트 확인]`만 누르면 됩니다 (v1.4.3부터 자동).

## 내려받기

| 쓰는 곳 | 파일 |
| --- | --- |
| 윈도우 (설치형) | `Shortmaker-Setup-v1.4.3.exe` |
| 윈도우 (폴더째 쓰기) | `shorts-maker-v2.zip` |
| 맥 (Apple Silicon) | `Shortmaker-1.4.3-macOS-arm64.dmg` (+ `.sha256`) |

- 맥 앱은 Apple Silicon(arm64) 네이티브이고 ffmpeg·ffprobe가 안에 들어 있습니다.
- 설정·프리셋·완성 영상은 맥 `~/Documents/Shortmaker`, 윈도우 `%LOCALAPPDATA%\Shortmaker`에 그대로 남습니다 (판을 바꿔도 유지).
- 검사: `tests_v143` 921항목 통과 (맥 업데이트 스크립트를 가짜 도구로 실제 실행해 교체·되돌림·앱 없음까지 확인)

무료 배포입니다. 도움이 되셨다면 앱 안의 `[☕ 제작자 후원하기]`로 응원해 주세요.
