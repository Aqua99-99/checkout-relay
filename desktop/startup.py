"""윈도우에 남기는 앱 설정 두 가지: 로그인할 때 자동 실행, AI 판단 켬/끔.
둘 다 지금 로그인한 계정에만 적용된다. 자동 실행은 처음 켤 때 등록하면서 화면에 알리고, 언제든 끌 수 있다."""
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


def switch(on):
    """사용자가 고른 것을 기억하면서 바꾼다. 한 번 끄면 다시 저절로 켜지지 않는다."""
    now = turn(on)
    if sys.platform == "win32":
        _write(OURS, "Startup", int(on))
    return now


def prepare():
    """exe를 처음 켰을 때 한 번 등록한다. 방금 등록했으면 True (화면에서 알려야 한다)."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False                        # 소스로 켠 개발용 실행은 등록하지 않는다
    try:
        chosen = _read(OURS, "Startup")
        if chosen is None:
            flag = _read(APPROVED, NAME)
            if isinstance(flag, bytes) and flag[:1] and flag[0] & 1:
                return False                # 작업 관리자에서 이미 껐다
            return switch(True)
        if chosen == 1 and _read(RUN, NAME) not in (None, command()):
            turn(True)                      # exe를 옮겼으면 새 위치로 고친다
    except OSError:
        pass                                # 학교 정책으로 막혀 있어도 앱은 돌아가야 한다
    return False


def first_close():
    """창을 처음 닫을 때 한 번만 True. 꺼지지 않고 작업 표시줄로 간다고 알려주려고."""
    if sys.platform != "win32" or _read(OURS, "ToldClose") == 1:
        return False
    try:
        _write(OURS, "ToldClose", 1)
    except OSError:
        return False
    return True


def ai_wanted():
    return _read(OURS, "UseAI") != 0


def save_ai(on):
    if sys.platform == "win32":
        _write(OURS, "UseAI", int(on))
