"""윈도우에 남기는 앱 설정 두 가지: 로그인할 때 자동 실행, AI 판단 켬/끔.
둘 다 지금 로그인한 계정에만 적용되고, 사용자가 화면에서 직접 켜고 끈다."""
import sys
from pathlib import Path

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"   # 작업 관리자에서 끈 표시
OURS = r"Software\Checkout"
NAME = "Checkout"


def command():
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}" --startup'
    here = Path(__file__).resolve().with_name("app.py")
    return f'"{Path(sys.executable).with_name("pythonw.exe")}" "{here}" --startup'


def _read(key, name):
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def _write(key, name, value):
    """value가 None이면 지운다."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
        if value is None:
            try:
                winreg.DeleteValue(k, name)
            except FileNotFoundError:
                pass
        else:
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD if isinstance(value, int) else winreg.REG_SZ, value)


def is_on(name=NAME):
    """이 위치의 앱이 자동 실행으로 등록돼 있고, 작업 관리자에서 끄지 않았는지."""
    flag = _read(APPROVED, name)
    return _read(RUN, name) == command() and not (isinstance(flag, bytes) and flag[:1] and flag[0] & 1)


def turn(on, name=NAME):
    """등록하거나 지운다. 실제로 바뀐 뒤의 상태를 돌려준다."""
    if sys.platform != "win32":
        return False
    _write(APPROVED, name, None)
    _write(RUN, name, command() if on else None)
    return is_on(name)


def ai_wanted():
    return _read(OURS, "UseAI") != 0


def save_ai(on):
    if sys.platform == "win32":
        _write(OURS, "UseAI", int(on))
