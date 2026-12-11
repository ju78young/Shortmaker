# -*- coding: utf-8 -*-
"""PyInstaller 런타임 훅 — macOS .app 에서 OpenCV 를 제대로 불러오게 합니다 (v2.1.4)

왜 필요한가
    opencv-python-headless 는 `cv2/` 패키지 안의 `__init__.py`(로더)가 같은 폴더의
    확장(`cv2.abi3.so`)을 sys.path 에 넣고 다시 `import cv2` 하는 방식으로 동작합니다.
    그런데 PyInstaller 로 만든 macOS `.app` 꾸러미는 .py 파일을
    `Contents/Resources/cv2` 로 옮기고 확장(.so)은 `Contents/Frameworks/cv2` 에 두어,
    로더가 같은 폴더에서 확장을 찾지 못하고 패키지를 다시 불러와
    `ImportError: ERROR: recursion is detected during loading of "cv2" binary extensions`
    로 실패합니다(실제 v2.1.4 첫 빌드에서 확인).

무엇을 하나
    빌드할 때 확장(`cv2.abi3.so`)을 `Contents/Frameworks/cv2_ext` 에 한 번 더 넣어 두고,
    앱이 뜨기 전에 그 폴더를 sys.path 맨 앞에 넣습니다. 그러면 `import cv2` 가 패키지
    로더 대신 확장을 바로 불러옵니다. (cv2 패키지 폴더를 넣으면 cv2/typing 이 표준
    typing 모듈을 가려 numpy 등이 깨지므로, 확장만 있는 cv2_ext 를 씁니다.
    윈도우 .exe 처럼 이 폴더가 없는 경우에는 아무것도 하지 않습니다)
"""
import os
import sys

try:
    _base = getattr(sys, "_MEIPASS", "") or ""
    _pkg = os.path.join(_base, "cv2_ext") if _base else ""
    if _pkg and os.path.isdir(_pkg):
        _has_ext = any(n.startswith("cv2") and n.endswith((".so", ".pyd", ".dylib"))
                       for n in os.listdir(_pkg))
        if _has_ext and _pkg not in sys.path:
            sys.path.insert(0, _pkg)
except Exception:
    pass        # 여기서 실패해도 앱은 그대로 떠야 합니다
