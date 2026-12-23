"""깃허브의 윈도우에서 검사 → 화면 캡처 → exe 만들기 → 켜 보기 → 배포 묶음 → 실제 삭제 검증. 하나라도 실패하면 멈춘다."""
import ctypes
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

here = Path(__file__).resolve().parent.parent / "desktop"


def step(name, *args):
    print(f"::group::{name}", flush=True)
    code = subprocess.run([sys.executable, *args], cwd=here).returncode
    print("::endgroup::", flush=True)
    if code:
        sys.exit(f"::error::{name}에서 멈췄어요. 배포하지 않아요.")


def window_shown(title):
    user = ctypes.WinDLL("user32")
    user.FindWindowW.argtypes, user.FindWindowW.restype = [wintypes.LPCWSTR, wintypes.LPCWSTR], wintypes.HWND
    return bool(user.FindWindowW(None, title))


step("자동 검사", "-m", "unittest")
step("화면 캡처", "ci_screens.py", "screens")
step("exe 만들기", "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN", "--onefile", "--windowed",
     "--icon", "checkout.ico", "--version-file", "version.txt", "--name", "Checkout", "app.py")
app = subprocess.Popen([here / "dist/Checkout.exe"])
shown = False
for _ in range(60):
    shown = window_shown("체크아웃")
    if shown or app.poll() is not None:
        break
    time.sleep(1)
time.sleep(2)
alive = app.poll() is None
subprocess.run(["taskkill", "/F", "/T", "/PID", str(app.pid)], capture_output=True)
if not (shown and alive):
    sys.exit("::error::만든 exe에서 앱 창이 뜨지 않았어요. 배포하지 않아요.")
print("exe가 켜지고 창이 떴어요")
step("배포 묶음", "make_upload.py")
step("진짜 윈도우에서 실제 삭제 검증", str(here.parent / "ci/real_windows.py"))
