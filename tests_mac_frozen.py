# -*- coding: utf-8 -*-
"""맥(macOS) .app 경로·꾸러미 검사 — 맥이 없어도 돌아갑니다 (sys 를 흉내 냄)

  쓰는 법:  python3 tests_mac_frozen.py

  확인하는 것
    1) 맥 .app 으로 묶였을 때 쓰는 폴더는 ~/Documents/Shortmaker 이고,
       꾸러미(읽기 전용) 안에는 쓰지 않는지
    2) 꾸러미 안의 ffmpeg·ffprobe(bin/)를 가장 먼저 찾는지
    3) 첫 실행 때 글꼴·배경·안내문을 쓰는 폴더로 복사하는지
    4) Apple Silicon 음성 인식 — mlx-whisper 가 있으면 MLX 로, 없으면 faster-whisper CPU 로
    5) SDXL-Turbo 장치 고르기 — CUDA → MPS(Apple GPU) → CPU 순서인지
    6) 윈도우 exe 로 묶였을 때는 exe 옆 폴더를 그대로 쓰는지 (예전 동작 유지)
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
OK, FAIL = [], []


def check(name, cond, detail=""):
    (OK if cond else FAIL).append(name if cond else (name, detail))
    print(("  OK  " if cond else "  NG  ") + name + ("" if cond else f"   [{detail}]"))


DRIVER = r'''
import json, os, sys, types
from pathlib import Path

sys.frozen = True
sys.platform = os.environ["FAKE_PLATFORM"]
sys._MEIPASS = os.environ.get("FAKE_RES", "")
sys.executable = os.environ["FAKE_EXE"]
sys.path.insert(0, os.environ["SRC"])

import shorts_maker as sm

out = {"BASE": str(sm.BASE), "RES": str(sm.RES),
       "ffmpeg": sm.find_tool("ffmpeg") or "", "ffprobe": sm.find_tool("ffprobe") or ""}
sm.ensure_dirs()
sm.load_settings()
out["settings"] = sm.설정파일.exists()
out["fonts"] = sorted(p.name for p in sm.글꼴폴더.iterdir()) if sm.글꼴폴더.is_dir() else []
out["usage"] = str(sm.res_path("사용법.txt"))
try:
    probe = sm.BASE / ".쓰기확인"
    probe.write_text("ok", encoding="utf-8")
    probe.unlink()
    out["writable"] = True
except Exception as e:
    out["writable"] = False
    out["write_error"] = str(e)

if out["RES"]:
    # --- 맥 MLX 음성 인식 (가짜 mlx_whisper)
    fake = types.ModuleType("mlx_whisper")
    def _tr(path, **kw):
        return {"segments": [{"start": 0.0, "end": 1.5, "text": "안녕",
                              "words": [{"word": "안녕", "start": 0.1, "end": 0.9}]}]}
    fake.transcribe = _tr
    sys.modules["mlx_whisper"] = fake
    sm._mlx_state.clear()
    out["mlx_avail"] = sm.mlx_available()
    out["mlx_model"] = sm.mlx_model_name("small")
    wav = sm.BASE / "a.wav"
    wav.write_bytes(b"")
    words = sm.transcribe_mlx(wav, {"모델": "small", "언어": "ko"})
    out["mlx_words"] = [[round(float(a), 2), round(float(b), 2), c] for a, b, c in (words or [])]
    # MLX 가 깨졌을 때 None 을 돌려 faster-whisper 로 넘어가는지
    def _boom(path, **kw):
        raise RuntimeError("MLX 실패")
    fake.transcribe = _boom
    out["mlx_broken"] = sm.transcribe_mlx(wav, {"모델": "small"})

    # --- SDXL-Turbo 장치 고르기
    import thumbnail_maker as tm
    class _Cuda:
        @staticmethod
        def is_available():
            return False
    class _Mps:
        @staticmethod
        def is_available():
            return True
    class _Backends:
        mps = _Mps()
    class FakeTorch:
        float16, float32 = "f16", "f32"
        cuda = _Cuda()
        backends = _Backends()
    out["dev_mps"] = [str(x) for x in tm.torch_device(FakeTorch())]

    class _CudaOn(_Cuda):
        @staticmethod
        def is_available():
            return True
    class _TorchCuda(FakeTorch):
        cuda = _CudaOn()
    out["dev_cuda"] = [str(x) for x in tm.torch_device(_TorchCuda())]

    class _MpsOff(_Mps):
        @staticmethod
        def is_available():
            return False
    class _BackendsOff:
        mps = _MpsOff()
    class _TorchCpu(FakeTorch):
        backends = _BackendsOff()
    out["dev_cpu"] = [str(x) for x in tm.torch_device(_TorchCpu())]

print(json.dumps(out, ensure_ascii=False))
'''


def run_driver(home, res, exe, platform):
    env = dict(os.environ, HOME=str(home), FAKE_RES=str(res or ""),
               FAKE_EXE=str(exe), SRC=str(HERE), FAKE_PLATFORM=platform)
    env.pop("PYTHONPATH", None)
    r = subprocess.run([sys.executable, "-c", DRIVER], capture_output=True, text=True, env=env)
    if r.returncode != 0:
        return {"_error": (r.stderr or r.stdout).strip()[-2000:]}
    line = [l for l in r.stdout.strip().splitlines() if l.strip().startswith("{")][-1]
    return json.loads(line)


def check_face_bundle_inputs():
    """v2.1.4 — 맥 .app 에 OpenCV 가 들어갈 조건을 빌드 전에 확인합니다.

    requirements.txt 에 opencv-python-headless 가 없거나 이 환경(`pip install -r
    requirements.txt` 를 마친 러너)에 cv2 가 없으면 PyInstaller 번들에 cv2 가 빠져
    묶인 .app 에서 [⚙ 얼굴 인식 준비] 가 'OpenCV 내려받기'에서 실패합니다.
    """
    req = (HERE / "requirements.txt").read_text(encoding="utf-8").lower()
    check("requirements 에 opencv-python-headless", "opencv-python-headless" in req)
    spec = (HERE / "ShortsMaker-mac.spec").read_text(encoding="utf-8")
    # v2.1.4 — cv2 는 패키지로 넣지 않고 확장(.so)만 cv2_ext 로 넣습니다
    #   (패키지째 넣으면 .app 에서 cv2 로더가 확장을 못 찾아 recursion 으로 죽습니다)
    check("맥 spec 이 cv2 패키지를 제외", '"diffusers", "cv2"]' in spec)
    check("맥 spec 이 cv2 확장을 cv2_ext 로", 'binaries.append((str(_ext), "cv2_ext"))' in spec)
    check("맥 spec 에 cv2 런타임 훅", "runtime_cv2.py" in spec)
    try:
        import cv2
        v = str(cv2.__version__)
    except Exception as e:
        v = f"없음: {e}"
    check("이 환경에 cv2 (맥 .app 에 묶일 수 있는가)", v[:1].isdigit(), v)
    try:
        import onnxruntime
        o = str(onnxruntime.__version__)
    except Exception as e:
        o = f"없음: {e}"
    check("이 환경에 onnxruntime", o[:1].isdigit(), o)


def main():
    check_face_bundle_inputs()
    with tempfile.TemporaryDirectory(prefix="mac_test_") as tmp:
        tmp = Path(tmp)
        home = tmp / "home"
        home.mkdir()

        # 꾸러미(Contents/Frameworks) 흉내
        res = tmp / "Shortmaker.app" / "Contents" / "Frameworks"
        (res / "글꼴").mkdir(parents=True)
        (res / "글꼴" / "BMJUA_ttf.ttf").write_bytes(b"\x00\x01")
        (res / "글꼴" / "LICENSE_글꼴.txt").write_text("라이선스", encoding="utf-8")
        (res / "배경").mkdir()
        (res / "배경" / "가이드_1080x1920.png").write_bytes(b"\x89PNG")
        (res / "사용법.txt").write_text("사용법", encoding="utf-8")
        (res / "bin").mkdir()
        for tool in ("ffmpeg", "ffprobe"):
            f = res / "bin" / tool
            f.write_text("#!/bin/sh\necho test\n", encoding="utf-8")
            f.chmod(0o755)
        exe = tmp / "Shortmaker.app" / "Contents" / "MacOS" / "Shortmaker"
        exe.parent.mkdir(parents=True)
        exe.write_text("", encoding="utf-8")

        d = run_driver(home, res, exe, "darwin")
        if "_error" in d:
            check("맥 .app 검사 실행", False, d["_error"])
        else:
            want_base = home / "Documents" / "Shortmaker"
            check("쓰는 폴더 = ~/Documents/Shortmaker", d["BASE"] == str(want_base), d["BASE"])
            check("꾸러미 안에 쓰지 않음", str(res) not in d["BASE"], d["BASE"])
            check("자원 폴더 = 꾸러미", d["RES"] == str(res), d["RES"])
            check("꾸러미 ffmpeg 를 먼저 찾음", d["ffmpeg"] == str(res / "bin" / "ffmpeg"), d["ffmpeg"])
            check("꾸러미 ffprobe 를 먼저 찾음", d["ffprobe"] == str(res / "bin" / "ffprobe"), d["ffprobe"])
            check("쓰는 폴더에 쓸 수 있음", d.get("writable") is True, d.get("write_error", ""))
            check("설정.ini 자동 생성", d.get("settings") is True)
            check("글꼴 복사", "BMJUA_ttf.ttf" in d.get("fonts", []), d.get("fonts"))
            check("글꼴 라이선스도 복사", "LICENSE_글꼴.txt" in d.get("fonts", []), d.get("fonts"))
            check("사용법은 쓰는 폴더 사본", d.get("usage") == str(want_base / "사용법.txt"), d.get("usage"))
            check("mlx_whisper 인식", d.get("mlx_avail") is True, d.get("mlx_avail"))
            check("MLX 모델 이름", d.get("mlx_model") == "mlx-community/whisper-small-mlx", d.get("mlx_model"))
            check("MLX 단어 추출", d.get("mlx_words") == [[0.1, 0.9, "안녕"]], d.get("mlx_words"))
            check("MLX 실패 → None(CPU 로 넘어감)", d.get("mlx_broken", "?") is None, d.get("mlx_broken"))
            check("SDXL 장치 MPS(Apple GPU)", d.get("dev_mps") == ["mps", "f16"], d.get("dev_mps"))
            check("SDXL 장치 CUDA 우선", d.get("dev_cuda") == ["cuda", "f16"], d.get("dev_cuda"))
            check("SDXL 장치 CPU 대체", d.get("dev_cpu") == ["cpu", "f32"], d.get("dev_cpu"))

        # 윈도우 exe — 예전처럼 exe 옆 폴더를 써야 한다 (회귀 검사)
        #  (윈도우에서는 sys.platform 만 다르고 '묶인 exe 옆 폴더' 규칙은 같아서
        #   리눅스에서 sys.frozen 만 켜도 같은 길을 검사할 수 있습니다)
        win = tmp / "winapp"
        win.mkdir()
        win_exe = win / "ShortsMaker.exe"
        win_exe.write_text("", encoding="utf-8")
        d2 = run_driver(home, None, win_exe, "linux")
        if "_error" in d2:
            check("묶인 exe(윈도우식) 검사 실행", False, d2["_error"])
        else:
            # 맥의 임시 폴더는 /var → /private/var 심볼릭 링크라, 프로그램이 resolve() 한
            # 실제 경로(/private/var/...)와 검사 쪽 경로(/var/...)가 글자로는 달라집니다.
            # 같은 폴더인지만 보도록 양쪽을 resolve 해서 견줍니다.
            check("윈도우 exe 는 exe 옆 폴더 그대로",
                  Path(d2["BASE"]).resolve() == win.resolve(),
                  f'{d2["BASE"]} vs {win}')
            check("윈도우 exe 도 그대로 쓸 수 있음", d2.get("writable") is True, d2.get("write_error", ""))

    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
