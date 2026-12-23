"""체크아웃 - 윈도우에 남는 내 흔적

여기서 지우는 것은 '이 PC를 다음 사람이 봤을 때 내가 뭘 했는지 드러나는 것'이다.
윈도우 이벤트 로그, 백신, 관리 프로그램 기록은 관리자 소유라 건드리지 않는다.
"""
import os
import shutil
import sys
import time
from pathlib import Path

from core import ASK, HIGH, Item, MID, _remove, some, within


# 탐색기의 '즐겨찾기 고정'이 들어 있는 파일. 지우면 고정이 풀려서 건드리지 않는다
PINNED = ("5f7b5f1e01b83767", "f01b4d95cf55d32a")


def env_paths(test_root=None):
    """흔적이 모여 있는 폴더들. 자동 검사에서는 시험용 폴더를 돌려준다."""
    if test_root:
        root = Path(test_root)
        return {"recent": root / "Recent", "temp": root / "Temp",
                "clipboard": root / "Clipboard.txt"}
    app = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
    return {"recent": app / "Microsoft/Windows/Recent",
            "temp": Path(os.environ.get("TEMP", Path.home() / "AppData/Local/Temp")),
            "clipboard": True}


def _newer(folder, start, pattern="*"):
    if not folder.is_dir():
        return []
    out = []
    for f in folder.glob(pattern):
        try:
            if f.is_file() and not f.is_symlink() and within(f.stat().st_mtime, start):
                out.append(f)
        except OSError:
            pass
    return out


def scan(paths, start):
    items = []
    recent = _newer(paths["recent"], start, "*.lnk")
    if recent:
        items.append(Item(
            "trace:recent", "브라우저", f"최근 연 문서 기록 {len(recent)}개", MID,
            f"이번에 연 파일의 이름이 남은 기록이에요 ({some([f.stem for f in recent], '개')}). 파일을 지워도 이름은 여기에 남아서, "
            "다음 사람이 탐색기의 '최근 항목'에서 내가 무엇을 열었는지 볼 수 있어요",
            True, "trace_files", {"paths": [str(f) for f in recent], "names": sorted({f.stem for f in recent})}))
    jumps = [f for sub in ("AutomaticDestinations", "CustomDestinations") for f in _newer(paths["recent"] / sub, start)
             if not f.name.startswith(PINNED)]
    if jumps:
        items.append(Item(
            "trace:jump", "브라우저", f"작업 표시줄 최근 목록 {len(jumps)}개", ASK,
            "작업 표시줄의 프로그램을 오른쪽 클릭하면 이번에 연 파일 이름이 보여요. "
            "프로그램별로 통째로 지워져 앞사람의 최근 목록도 사라지니 직접 체크하세요",
            False, "trace_files", {"paths": [str(f) for f in jumps]}))
    # 임시 파일은 용량이 커서 개수와 크기만 보여주고, 안전한 것만 지운다
    temp = _newer(paths["temp"], start)
    if temp:
        sizes = []
        for f in temp:
            try:
                sizes.append(f.stat().st_size)
            except OSError:
                pass
        mb = sum(sizes) // (1024 * 1024)
        items.append(Item(
            "trace:temp", "브라우저", f"임시 파일 {len(temp)}개 ({mb}MB)", MID,
            "이번에 프로그램들이 작업하면서 임시 폴더에 만들어 둔 파일이에요. "
            "내려받다 만 파일이나 열어 본 문서의 사본이 섞여 있을 수 있어 지우는 걸 추천해요",
            True, "trace_files", {"paths": [str(f) for f in temp]}))
    clip = paths.get("clipboard")
    if (clip is True and clipboard_filled()) or \
            (isinstance(clip, (str, Path)) and Path(clip).exists()):
        items.append(Item(
            "trace:clipboard", "브라우저", "클립보드 비우기", ASK,
            "복사한 비밀번호나 글이 남아 있을 수 있어요. 언제 복사했는지 알 수 없어 직접 체크하세요",
            False, "trace_clipboard",
            {"marker": str(clip) if isinstance(clip, (str, Path)) else ""}))
    items += _registry_items()
    return items


# 레지스트리에 남는 기록. 윈도우에서만 돌고, 시각이 없어 통째로 다룬다.
MRU_KEYS = [
    ("실행창(Win+R) 기록", r"Software\Microsoft\Windows\CurrentVersion\Explorer\RunMRU"),
    ("탐색기 주소창 기록", r"Software\Microsoft\Windows\CurrentVersion\Explorer\TypedPaths"),
    ("탐색기 검색 기록", r"Software\Microsoft\Windows\CurrentVersion\Explorer\WordWheelQuery"),
    ("열기/저장 창 기록", r"Software\Microsoft\Windows\CurrentVersion\Explorer\ComDlg32\OpenSavePidlMRU"),
]


def _registry_items():
    if sys.platform != "win32":
        return []
    import winreg
    items = []
    for label, key in MRU_KEYS:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                if winreg.QueryInfoKey(k)[1] or winreg.QueryInfoKey(k)[0]:
                    items.append(Item(
                        f"reg:{key}", "브라우저", label, MID,
                        "언제 생겼는지 알 수 없어 기록 전체를 지워요. 이번에 쓴 것만 지울 수는 없어요",
                        False, "trace_reg", {"key": key}))
        except OSError:
            pass
    return items


def clean(action, data):
    if action == "trace_files":
        left = []
        for p in data["paths"]:
            try:
                if Path(p).is_dir() and not Path(p).is_symlink():
                    continue            # 검사 뒤 폴더로 바뀐 것은 건드리지 않는다
                _remove(p)
            except OSError:
                left.append(p)  # 다른 프로그램이 쓰는 임시 파일은 건너뛰고 적어둔다
        data["left"] = left
    elif action == "trace_clipboard":
        if data.get("marker"):
            _remove(data["marker"])     # 자동 검사용 표시 파일
        clear_clipboard()
    elif action == "trace_reg" and sys.platform == "win32":
        import winreg
        _delete_key(winreg.HKEY_CURRENT_USER, data["key"])


def _delete_key(root, key):
    import winreg
    with winreg.OpenKey(root, key, 0, winreg.KEY_ALL_ACCESS) as k:
        while True:
            try:
                name = winreg.EnumKey(k, 0)
            except OSError:
                break
            _delete_key(root, key + "\\" + name)
            winreg.DeleteKey(k, name)       # 못 지우면 OSError로 멈춘다 (같은 키를 계속 읽지 않게)
        while True:
            try:
                winreg.DeleteValue(k, winreg.EnumValue(k, 0)[0])
            except OSError:
                break


def clipboard_filled():
    """클립보드에 무언가 들어 있는지만 본다. 내용은 읽지 않는다."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        return ctypes.windll.user32.CountClipboardFormats() > 0
    except (OSError, AttributeError):
        return True             # 알 수 없으면 항목을 보여주는 쪽이 안전하다


def clear_clipboard():
    """클립보드는 시각이 없어, 정리를 누른 순간 통째로 비운다."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        u = ctypes.windll.user32
        if u.OpenClipboard(0):
            u.EmptyClipboard()
            u.CloseClipboard()
    except OSError:
        pass
