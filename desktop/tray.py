"""시계 옆 시스템 트레이 아이콘과, 프로그램이 두 개 켜지지 않게 하는 것. 윈도우 기본 기능만 쓴다."""
import sys
import time

CLICK, SHOW = 0x8001, 0x8002                # 트레이가 보내는 신호, 두 번째로 켠 프로그램이 보내는 신호
LEFT, RIGHT = 0x0202, 0x0205
HELPER = "체크아웃 알림"                     # 신호를 받는 보이지 않는 창의 이름
_mutex = []


class Tray:
    """window(창 번호)로 신호를 보내는 아이콘. 탐색기가 아직 안 떴으면 add()가 False를 돌려주니 나중에 다시 부른다."""

    def __init__(self, window, icon_file, tip="체크아웃"):
        self.shown = False
        import ctypes
        from ctypes import wintypes

        class Data(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("window", wintypes.HWND), ("id", wintypes.UINT), ("flags", wintypes.UINT),
                        ("message", wintypes.UINT), ("icon", wintypes.HICON), ("tip", wintypes.WCHAR * 128),
                        ("state", wintypes.DWORD), ("mask", wintypes.DWORD), ("info", wintypes.WCHAR * 256),
                        ("version", wintypes.UINT), ("title", wintypes.WCHAR * 64), ("look", wintypes.DWORD),
                        ("guid", ctypes.c_byte * 16), ("balloon", wintypes.HICON)]
        shell, user = ctypes.WinDLL("shell32"), ctypes.WinDLL("user32")
        self.call = shell.Shell_NotifyIconW
        self.call.argtypes, self.call.restype = [wintypes.DWORD, ctypes.POINTER(Data)], wintypes.BOOL
        pick = shell.ExtractIconExW
        pick.argtypes = [wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(wintypes.HICON), ctypes.POINTER(wintypes.HICON), wintypes.UINT]
        big, small = wintypes.HICON(), wintypes.HICON()
        pick(str(icon_file), 0, ctypes.byref(big), ctypes.byref(small), 1)
        self.data = Data(size=ctypes.sizeof(Data), window=window, id=1, flags=1 | 2 | 4, message=CLICK,
                         icon=small.value or big.value, tip=tip)
        self.ref = ctypes.byref(self.data)
        user.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
        self.reborn = user.RegisterWindowMessageW("TaskbarCreated")      # 탐색기가 다시 켜졌다는 신호

    def add(self):
        if not self.shown:
            self.shown = bool(self.call(0, self.ref))
        return self.shown

    def remove(self):
        if self.shown:
            self.call(2, self.ref)
            self.shown = False


def forward(window):
    """트레이 메뉴 밖을 누르면 메뉴가 닫히도록 우리 창을 앞에 둔다."""
    import ctypes
    from ctypes import wintypes
    user = ctypes.WinDLL("user32")
    user.SetForegroundWindow.argtypes = [wintypes.HWND]
    user.SetForegroundWindow(window)


def only_one(wait=0.0):
    """이미 켜져 있으면 그 창을 열게 하고 False. wait초 동안은 먼저 켜진 것이 꺼지기를 기다린다 (업데이트로 다시 켤 때)."""
    if sys.platform != "win32":
        return True
    import ctypes
    from ctypes import wintypes
    kernel, user = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("user32")
    kernel.CreateMutexW.argtypes, kernel.CreateMutexW.restype = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR], wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    user.FindWindowW.argtypes, user.FindWindowW.restype = [wintypes.LPCWSTR, wintypes.LPCWSTR], wintypes.HWND
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    end = time.time() + wait
    while True:
        handle = kernel.CreateMutexW(None, False, "Local\\CheckoutTracesApp")
        if not handle or ctypes.get_last_error() != 183:          # 183 = 이미 있음
            _mutex.append(handle)
            return True
        kernel.CloseHandle(handle)
        if time.time() >= end:
            break
        time.sleep(.3)
    window = user.FindWindowW(None, HELPER)
    if not window:
        return True                         # 먼저 켜진 것이 응답할 수 없으면 새로 켠다
    user.AllowSetForegroundWindow(wintypes.DWORD(0xFFFFFFFF))
    user.PostMessageW(window, SHOW, 0, 0)
    return False
