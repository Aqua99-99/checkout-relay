"""PC를 끄거나 로그아웃할 때, 아직 정리하지 않았으면 윈도우의 종료 화면에 알린다.

윈도우는 끄기 전에 켜져 있는 창마다 꺼도 되는지 묻는다(WM_QUERYENDSESSION). '아직'이라고 답하면
윈도우가 우리 문장과 함께 '그래도 종료'와 '취소'를 보여준다. 고르는 것은 사용자이고, 우리가 종료를 막을 수는 없다.
"""
import sys

QUERY, END, GONE = 0x0011, 0x0016, 0x0082
CRITICAL, CLOSE_APP = 0x40000000, 0x1        # 강제 종료와 프로그램 설치 때문에 닫는 것은 붙잡지 않는다
MESSAGE = "아직 정리하지 않았어요. 로그인과 파일이 이 PC에 남을 수 있어요. '취소'를 누르면 바로 검사해요."
_kept = []                                  # 윈도우가 계속 부르는 함수라 없어지지 않게 붙들어 둔다


def watch(window, unsaved, cancelled, other=lambda message, data: None):
    """window(창 번호)에 붙는다. unsaved()가 참이면 종료를 알리고, 사용자가 종료를 취소하면 cancelled()를 부른다.
    other에는 그 밖의 신호(트레이 아이콘 등)를 넘긴다. 이 함수들은 윈도우가 부르는 중에 실행되므로 화면을 직접 건드리면 안 된다. 붙었으면 True."""
    if sys.platform != "win32" or not window:
        return False
    import ctypes
    from ctypes import wintypes
    number, answer = ctypes.c_size_t, ctypes.c_ssize_t
    kind = ctypes.WINFUNCTYPE(answer, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, number, number)
    # 창의 원래 동작에 덧붙이는 정식 함수. 예전 판에는 이름이 없어 번호로 부른다
    lib, user = ctypes.WinDLL("comctl32"), ctypes.WinDLL("user32")
    attach, detach, usual = lib[410], lib[412], lib[413]
    attach.argtypes, attach.restype = [wintypes.HWND, kind, number, number], wintypes.BOOL
    detach.argtypes, detach.restype = [wintypes.HWND, kind, number], wintypes.BOOL
    usual.argtypes, usual.restype = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM], answer
    user.ShutdownBlockReasonCreate.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
    user.ShutdownBlockReasonDestroy.argtypes = [wintypes.HWND]
    held = []

    def heard(hwnd, message, w, l, _id, _data):
        try:
            if message == QUERY and not l & (CRITICAL | CLOSE_APP) and unsaved():
                user.ShutdownBlockReasonCreate(hwnd, MESSAGE)
                held.append(1)
                return 0
            if message == END and held:
                held.clear()
                user.ShutdownBlockReasonDestroy(hwnd)
                if not w:                   # 종료가 취소됐다
                    cancelled()
            other(message, l)
            if message == GONE:
                detach(hwnd, call, 1)
        except Exception:
            pass                            # 우리 쪽 문제로 PC 종료가 걸리면 안 된다
        return usual(hwnd, message, w, l)
    call = kind(heard)
    _kept.append(call)
    # 다른 프로그램보다 먼저 물어보게 한다. 취소했을 때 브라우저가 이미 닫혀 있지 않도록
    ctypes.WinDLL("kernel32").SetProcessShutdownParameters(0x3FF, 0)
    return bool(attach(window, call, 1, 0))
