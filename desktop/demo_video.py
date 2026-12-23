"""시연 영상 재료 찍기. 진짜 앱 화면과 진짜 AI를 쓰되, 찾고 지우는 대상은 임시 폴더에 만든 가짜 PC뿐이다.

내 브라우저, 파일, 레지스트리는 읽지도 지우지도 않는다. 앱 창 부분만 찍고, 끝나면 video 폴더에 frames.zip을 남긴다.
"""
import ctypes
import json
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

from PIL import Image, ImageGrab

import accounts
import app
import core
import fake_pc
import startup
import traces
import update

OUT = Path(__file__).resolve().parent / "video"
ROOT = (Path(tempfile.gettempdir()) / "checkout_video").resolve()
RESUME = "자기소개서\n저는 어릴 때부터 컴퓨터에 관심이 많았습니다. 귀사에 지원한 동기는 보안 관제 직무를 경험하고 싶어서입니다.\n성장 과정과 성격의 장단점은 다음과 같습니다."
REPORT = "정보보호개론 기말 보고서\n주제: 공용 PC의 개인정보 노출과 대응 방안\n1. 서론\n2. 노출 사례\n3. 대응 방안\n4. 결론\n참고문헌"

env, began = fake_pc.make(ROOT)
doc = env.folders["다운로드"] / "문서1.docx"
fake_pc._docx(doc, RESUME)
fake_pc._docx(env.folders["다운로드"] / "최종_진짜최종.docx", "정보보호개론 기말 보고서\n주제: 랜섬웨어 대응 절차\n1. 서론\n2. 본론\n3. 결론\n참고문헌")
(env.folders["문서"] / "lecture05.txt").write_text("5강. 대칭키 암호와 공개키 암호\nAES, RSA의 차이\n다음 주 퀴즈 범위: 4~5강", "utf-8")


def inside(value):
    """항목이 가리키는 모든 경로가 가짜 PC 안에 있는지"""
    if isinstance(value, dict):
        return all(inside(v) for v in value.values())
    if isinstance(value, (list, tuple, set)):
        return all(inside(v) for v in value)
    if isinstance(value, Path) or (isinstance(value, str) and value[1:3] == ":\\"):
        where = str(value).lower()
        return where.startswith(str(ROOT).lower()) or "\\users\\demo\\" in where      # 뒤의 것은 가짜 휴지통에 적힌 원래 자리
    return True


real_clean = core.clean


def clean(items, *more):
    if not env.test or not all(inside(i.data) and i.action != "trace_reg" for i in items):
        raise RuntimeError("가짜 PC 밖을 가리키는 항목이 있어 멈췄어요. 아무것도 지우지 않았어요")
    return real_clean(items, *more)


def never(*a, **k):
    raise RuntimeError("촬영 중에는 진짜 PC를 읽거나 지우는 기능을 쓰지 않아요")


core.clean = clean
traces._registry_items = lambda: []             # 진짜 윈도우 기록은 읽지도 지우지도 않는다
traces.clear_clipboard = lambda: None           # 가짜 클립보드 파일만 지운다
traces._delete_key = never
accounts.real_places = never
core._run = never                               # 프로그램 종료나 PowerShell 같은 바깥 명령도 막는다
startup._write = never
core.real_env = lambda: env
core.start_points = lambda: {"켬": began, "로그인": began}
core.running_apps = lambda *a: []
core.close_apps = lambda *a: []
startup.prepare = lambda *a: False
startup.ai_wanted = lambda *a: True
startup.save_ai = lambda *a: None
startup.is_on = lambda *a: True
update.possible = lambda *a: False
app.App.guard = lambda self: None               # 트레이와 종료 알림은 붙이지 않는다
app.App.shutdown = lambda self: None
app.App.shots = 0
show = app.App.results


def results(self, found):
    show(self, found)
    self.shots += 1


app.App.results = results

if sys.platform == "win32":
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
OUT.mkdir(exist_ok=True)
for old in OUT.glob("*"):
    if old.suffix in (".jpg", ".zip", ".json"):
        old.unlink()
gui = app.App()
gui.geometry("+0+0")
gui.attributes("-topmost", True)
gui.update()
box, times, marks, going, t0 = [0, 0, 100, 100], [], [], [True], time.perf_counter()


def place():
    box[:] = gui.winfo_rootx(), gui.winfo_rooty(), gui.winfo_rootx() + gui.winfo_width(), gui.winfo_rooty() + gui.winfo_height()


def mark(name, spot=None, **more):
    """spot은 창 안에서의 비율(0~1)로 적는다"""
    w, h = box[2] - box[0], box[3] - box[1]
    marks.append({"t": time.perf_counter() - t0, "name": name, **more,
                  "spot": spot and [(spot[0] - box[0]) / w, (spot[1] - box[1]) / h, (spot[2] - box[0]) / w, (spot[3] - box[1]) / h]})


def of(widget):
    return widget.winfo_rootx(), widget.winfo_rooty(), widget.winfo_rootx() + widget.winfo_width(), widget.winfo_rooty() + widget.winfo_height()


def record():
    while going[0]:
        now = time.perf_counter()
        try:
            shot = ImageGrab.grab(tuple(box)).convert("RGB")
        except OSError:
            time.sleep(.1)
            continue
        if shot.width > 1500:
            shot = shot.resize((1500, round(shot.height * 1500 / shot.width)), Image.LANCZOS)
        shot.save(OUT / f"{len(times):05d}.jpg", quality=92)
        times.append(now - t0)
        time.sleep(max(0, .09 - (time.perf_counter() - now)))


def say_yes():
    """'정리할까요?' 창을 읽을 시간을 준 뒤 '예'를 누른다"""
    user = ctypes.windll.user32
    user.FindWindowW.restype = ctypes.c_void_p
    for _ in range(100):
        window = user.FindWindowW(None, "정리할까요?")
        if window:
            time.sleep(3)
            user.PostMessageW(ctypes.c_void_p(window), 0x111, 6, 0)
            return
        time.sleep(.1)


def row(kind):
    """파일만 모아 보고 문서1 줄의 자리를 적는다"""
    gui.filter("kind_", "파일")
    gui.update_idletasks()
    item = next(i for i in gui.items if i.title == "문서1.docx")
    gui.sheet.see(item.id)
    gui.update()
    line, c = gui.sheet.rows[item.id], gui.sheet.c
    y = c.winfo_rooty() - c.canvasy(0)
    mark(kind, (c.winfo_rootx(), y + line["top"], c.winfo_rootx() + c.winfo_width(), y + line["bottom"]),
         kind=item.data["kind"], reason=item.reason, by_ai=item.by_ai)


def play():
    mark("검사")
    yield lambda: gui.shots == 1
    mark("목록", status=gui.found[2])
    yield 3
    row("처음")
    yield 5
    fake_pc._docx(doc, REPORT)
    mark("바꿈")
    gui.search([])
    yield lambda: gui.shots == 2
    row("나중")
    yield 5
    gui.filter("kind_", "")
    gui.update()
    mark("고르기", of(gui.go), status=gui.found[2])
    yield 3
    threading.Thread(target=say_yes, daemon=True).start()
    mark("확인")
    gui.confirm()
    mark("정리")
    yield lambda: gui.view == "done"
    mark("끝")
    yield 4


def forward(script):
    try:
        wait = next(script)
    except StopIteration:
        gui.destroy()
        return
    if callable(wait):
        def look():
            if wait():
                gui.after(150, lambda: forward(script))
            else:
                gui.after(80, look)
        look()
    else:
        gui.after(int(wait * 1000), lambda: forward(script))


failure = []


def broke(kind, error, trace):
    import traceback
    failure.append("".join(traceback.format_exception(kind, error, trace)))
    gui.destroy()


gui.report_callback_exception = broke
place()
gui.bind("<Configure>", lambda e: place(), add="+")
threading.Thread(target=record, daemon=True).start()
gui.after(200, lambda: forward(play()))
gui.after(240_000, gui.destroy)                 # 어디서 멈춰도 4분이면 끝낸다
gui.mainloop()
going[0] = False
time.sleep(.5)
if failure:
    sys.exit(failure[0])
if not marks or marks[-1]["name"] != "끝":
    sys.exit("끝까지 찍지 못했어요: " + str([m["name"] for m in marks]))
(OUT / "info.json").write_text(json.dumps({"times": times, "marks": marks}, ensure_ascii=False, indent=1), "utf-8")
with zipfile.ZipFile(OUT / "frames.zip", "w") as z:
    for f in [OUT / "info.json", *sorted(OUT.glob("*.jpg"))]:
        z.write(f, f.name)
for f in OUT.glob("*.jpg"):
    f.unlink()
print("다 찍었어요.", len(times), "장")
for m in marks:
    print(round(m["t"], 1), m["name"], m.get("kind", ""), m.get("status", ""))
