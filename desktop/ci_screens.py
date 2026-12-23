"""깃허브의 윈도우에서 앱 화면을 띄워 캡처한다. 가짜 데이터만 쓰고 AI는 부르지 않는다."""
import sys
import tempfile
import time
from pathlib import Path

from PIL import ImageGrab

import ai
import app
import core
import demo

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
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


gui.home()
snap("1-home")
gui.waiting("남은 흔적을 찾고 있어요", "로그인 → 방문 기록 → 파일 → 판단 순서로 봐요")
snap("2-waiting")
gui.env, gui.start = demo.make(Path(tempfile.mkdtemp()) / "pc")
items, problems = core.scan(gui.env, gui.start)
gui.results((items, problems, ai.judge(items, None)))
snap("3-list")
gui.filter("kind_", "파일")
snap("4-filter")
gui.finish(([(i, None) for i in items if i.checked], ([], 0), []))
snap("5-done")
gui.destroy()
