"""깃허브의 윈도우에서 앱 화면을 띄워 캡처한다. 지어낸 데이터만 쓰고 AI는 부르지 않는다."""
import sys
import tempfile
import time
from pathlib import Path

from PIL import ImageGrab

import ai
import app
import core
import fake_pc

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
app.App.search = lambda self, close: None
gui = app.App()
gui.geometry("+0+0")
gui.attributes("-topmost", True)
gui.config_ai = {"relay_url": "https://example.com", "model": "예시"}


def snap(name):
    for _ in range(20):
        gui.update()
        time.sleep(0.03)
    x, y = gui.winfo_rootx(), gui.winfo_rooty()
    ImageGrab.grab((x, y, x + gui.winfo_width(), y + gui.winfo_height())).save(out / f"{name}.png")


gui.waiting("이 PC에 남은 흔적을 찾고 있어요", "찾기만 하고, 지우는 것은 직접 고른 뒤에 해요", app.SCAN_STEPS)
gui.at(2)
gui.ai_row()
gui.note = gui.label(gui.wait_box, "", 13, app.SUB, justify="center")
gui.note.pack(pady=(gui.px(10), 0))
gui.tell()
snap("1-scan")
gui.env, gui.start = fake_pc.make(Path(tempfile.mkdtemp()) / "pc")
items, problems = core.scan(gui.env, gui.start)
gui.open_ = ["chrome.exe"]
gui.points = {"켬": gui.start - 5400, "로그인": gui.start, "깨움": gui.start + 3600}
gui.results((items, problems, ai.judge(items, None)))
snap("2-list")
gui.filter("kind_", "파일")
snap("3-filter")
win, *_ = gui.change_start()
win.geometry("+200+200")
for _ in range(20):
    gui.update()
    time.sleep(0.03)
x, y = win.winfo_rootx(), win.winfo_rooty()
ImageGrab.grab((x, y, x + win.winfo_width(), y + win.winfo_height())).save(out / "3-time.png")
win.destroy()
chosen = [i for i in items if i.checked]
gui.deleting(chosen)
for n in range(4):
    gui.events.put(("start", n, None))
    if n < 3:
        gui.events.put(("end", n, None))
snap("4-clean")
gui.finish(([(i, None) for i in items if i.checked], ([], 0), []))
snap("5-done")
gui.destroy()
