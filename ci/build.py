"""깃허브의 윈도우에서 검사 → 화면 캡처 → exe 만들기 → 켜 보기 → 배포 묶음 → 실제 삭제 검증. 하나라도 실패하면 멈춘다."""
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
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
number = os.environ.get("GITHUB_RUN_NUMBER", "0")          # 배포할 때마다 커지는 번호. 앱이 새 버전인지 아는 기준이다
info, props = here / "build_number.py", here / "version.txt"
info.write_text(info.read_text("utf-8").replace("BUILD = 0", f"BUILD = {int(number)}"), "utf-8")
props.write_text(props.read_text("utf-8").replace("(1, 0, 0, 0)", f"(1, 0, {int(number)}, 0)").replace("1.0.0.0", f"1.0.{int(number)}.0"), "utf-8")
step("exe 만들기", "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN", "--onefile", "--windowed",
     "--icon", "checkout.ico", "--version-file", "version.txt", "--name", "Checkout", "app.py")


def opens(app):
    shown = False
    for _ in range(60):
        shown = window_shown("체크아웃")
        if shown or app.poll() is not None:
            break
        time.sleep(1)
    time.sleep(2)
    return shown and app.poll() is None


def close(app):
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(app.pid)], capture_output=True)
    for _ in range(20):
        if not window_shown("체크아웃"):
            return
        time.sleep(.5)


# 켜져 있는 채로 새 파일로 바꾸고 다시 켜 본다 (업데이트가 하는 일과 같은 코드)
sys.path.insert(0, str(here))
import update  # noqa: E402

exe = Path(tempfile.mkdtemp()) / "Checkout.exe"
shutil.copy2(here / "dist/Checkout.exe", exe)
app = subprocess.Popen([exe])
fine = opens(app)
if fine:
    print("exe가 켜지고 창이 떴어요")
    new = exe.with_name("Checkout.exe.new")
    shutil.copy2(here / "dist/Checkout.exe", new)
    update.swap(exe, new)
close(app)
if not fine:
    sys.exit("::error::만든 exe에서 앱 창이 뜨지 않았어요. 배포하지 않아요.")
app = update.start_again(exe)
fine = opens(app)
close(app)
if not fine:
    sys.exit("::error::업데이트로 바꾼 exe가 켜지지 않았어요. 배포하지 않아요.")
print("켜진 채로 바꾼 뒤에도 다시 켜졌어요")
step("배포 묶음", "make_upload.py")
step("진짜 윈도우에서 실제 삭제 검증", str(here.parent / "ci/real_windows.py"))
