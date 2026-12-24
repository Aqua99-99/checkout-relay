"""체크아웃 - 화면. 켜면 바로 이 PC를 검사한다. 검사만으로는 아무것도 지우지 않는다."""
import itertools
import math
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import font as tkfont
from tkinter import messagebox, ttk

import accounts
import ai
import core
import logo
import power
import startup
import tray
import update

BG, CARD, INK, SUB, LINE = "#F2F2F7", "#FFFFFF", "#1C1C1E", "#636366", "#E3E3E8"
BLUE, DEEP, RED, GREEN, NOTE = "#0064D6", "#0052B0", "#C0271F", "#23813D", "#FFF3CD"
TONES = {core.HIGH: RED, core.MID: "#8A5A00", core.ASK: "#2B5FA8", core.KEEP: SUB}
FONT = "Malgun Gothic" if sys.platform == "win32" else "Noto Sans CJK KR"
FROZEN = getattr(sys, "frozen", False)
APP_DIR = Path(sys.executable if FROZEN else __file__).resolve().parent
OWN = Path(sys.executable).resolve() if FROZEN else APP_DIR     # 검사에서 뺄 우리 프로그램


STARTS = [("켬", "PC 켬"), ("로그인", "로그인"), ("깨움", "절전 해제")]
SCAN_STEPS = ["브라우저와 카카오톡 로그인", "윈도우에 남은 흔적", "프로그램 로그인과 인증서", "내가 만든 파일",
              "파일이 무엇인지 판단"]
UPDATE_STEPS = ["새 버전 받기", "받은 파일이 맞는지 확인", "바꾸고 다시 켜기"]
GROUPS = [("", "전체"), ("로그인", "로그인·인증"), ("브라우저", "기록과 흔적"), ("파일", "파일")]
STATES = [("", "모두"), (core.HIGH, "위험"), (core.ASK, "확인 필요"), ("checked", "선택함")]


def make_span(day, begin, end, now):
    """고른 날짜와 시:분을 내가 쓴 시간으로. end가 None이면 지금까지. 잘못 고르면 ValueError(안내 문장)."""
    for h, m in (begin, end or begin):
        if not (0 <= h <= 23 and 0 <= m <= 59):
            raise ValueError("시는 0~23, 분은 0~59로 적어주세요")
    a = datetime(day.year, day.month, day.day, *begin)
    if a > now:
        raise ValueError("시작이 지금보다 늦어요")
    if end is None:
        return core.Span(a.timestamp())
    b = datetime(day.year, day.month, day.day, *end)
    if b < a:                                   # 밤 11시부터 새벽 1시까지처럼 자정을 넘긴 경우
        b += timedelta(days=1)
    if b > now + timedelta(minutes=1):
        raise ValueError("끝이 지금보다 늦어요. 아직 쓰는 중이면 '지금까지'를 고르세요")
    return core.Span(a.timestamp(), b.timestamp() + 59.999)     # 고른 '분'이 끝날 때까지


def same_span(a, b):
    return abs(a - b) < 1 and abs(core.until_of(a) - core.until_of(b)) < 1


def span_text(span):
    if core.until_of(span) == core.FOREVER:
        return f"{core.when(span)}부터 지금까지"
    a, b = core.when(span), core.when(span.until)
    return f"{a}부터 {b.split()[1] if a.split()[0] == b.split()[0] else b}까지"


def visible(items, group="", state=""):
    """필터에 걸리는 항목만. 보여주는 것만 바꾸고 체크는 건드리지 않는다."""
    return [i for i in items if group in ("", i.group)
            and (state == "" or (i.checked if state == "checked" else i.level == state))]


def careful(items):
    """'전체 선택'에 그냥 넣으면 안 되는 것: 앞사람 것일 수 있거나, 내 과제이거나, 되돌리기 어려운 인증서."""
    return [i for i in items if not i.checked and (
        i.level == core.ASK or i.id in ("cert:new", "ssh") or i.data.get("kind") == "과제")]


def shorten(text, width, measure):
    """칸보다 길면 글자 중간에서 잘리지 않게 …로 줄인다."""
    if measure(text) <= width:
        return text
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if measure(text[:mid] + "…") <= width:
            low = mid
        else:
            high = mid - 1
    return text[:low].rstrip() + "…"


HALF = ["오전", "오후"]


def to_12(h):
    """14시 → (1, 2) = 오후 2시. 두 번째 값은 12를 0으로 센다."""
    return h // 12, h % 12


def clock_text(h, m):
    half, hour = to_12(h)
    return f"{HALF[half]} {hour or 12}:{m:02d}"


def fold(names, opened, width, measure):
    """묶인 이름들을 한 줄로. 돌려주는 값: (글, 접거나 펼 수 있는지)"""
    whole = ", ".join(names)
    if measure(whole) <= width:
        return whole, False
    if opened:
        rest = len(names) - 60
        return ", ".join(names[:60]) + (f" 외 {rest}개" if rest > 0 else "") + "  접기 ▴", True
    n = 1
    while n < len(names) and measure(", ".join(names[:n + 1]) + f" 외 {len(names) - n - 1}개 ▾") <= width:
        n += 1
    tail = f" 외 {len(names) - n}개 ▾" if n < len(names) else " ▾"
    return shorten(", ".join(names[:n]), width - measure(tail), measure) + tail, True


def grouped(items):
    """로그인은 어디에 있는지로 다시 묶는다. [(제목, 항목들)]"""
    places = {}
    for i in items:
        places.setdefault(i.data.get("where", ""), []).append(i)
    return [(f"{where} 로그인" if where else "프로그램 로그인과 인증서", rows)
            for where, rows in sorted(places.items(), key=lambda p: p[0] == "")]


def paint(w, h, shapes):
    """(색, 모양까지의 거리 함수)를 차례로 칠한 그림을 줄마다 돌려준다. 가장자리를 섞어 계단처럼 보이지 않게 한다.
    거리가 음수면 안쪽이다. 아무것도 안 칠해진 점은 None(투명)."""
    rows = []
    for y in range(h):
        row = []
        for x in range(w):
            color = None
            for (red, green, blue), far in shapes:
                a = max(0.0, min(1.0, 0.5 - far(x + .5, y + .5)))
                if a > 0:
                    under = color or (255, 255, 255)
                    color = tuple(u + (c - u) * a for u, c in zip(under, (red, green, blue)))
            row.append(color)
        rows.append(row)
    return rows


def rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def round_box(x0, y0, x1, y1, r):
    def far(x, y):
        dx, dy = max(x0 + r - x, x - x1 + r), max(y0 + r - y, y - y1 + r)
        return (max(dx, 0) ** 2 + max(dy, 0) ** 2) ** .5 + min(max(dx, dy), 0) - r
    return far


def stroke(points, half):
    """꺾은선. half는 굵기의 절반."""
    def far(x, y):
        best = 1e9
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            dx, dy = bx - ax, by - ay
            t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
            best = min(best, ((x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2) ** .5)
        return best - half
    return far


class Sheet:
    """둥근 흰 카드에 줄을 담은 목록. 줄이 많아도 빠르게 그림판 하나에 그린다.
    sections = [(제목, [줄])], 줄 = {key, icon, title, sub, right, tone, fg, names}
    names는 묶인 항목에 든 이름들. 한 줄로 줄여 보여주고, 누르면 모두 펼친다."""

    def __init__(self, app, parent, click=None):
        self.app, self.click, self.px = app, click, app.px
        self.wrap = tk.Frame(parent, bg=BG)
        self.c = tk.Canvas(self.wrap, bg=BG, highlightthickness=0, takefocus=1 if click else 0, yscrollincrement=1,
                           cursor="hand2" if click else "")
        self.bar = tk.Canvas(self.wrap, bg=BG, width=self.px(10), highlightthickness=0)
        self.bar.pack(side="right", fill="y")
        self.c.pack(side="left", fill="both", expand=True)
        self.thumb = self.bar.create_line(0, 0, 0, 0, fill="#C2C2C8", width=self.px(5), capstyle="round")
        self.sections, self.rows, self.width, self.spot = [], {}, 0, None
        self.opened = set()
        self.c.config(yscrollcommand=self.scrolled)
        self.c.bind("<Configure>", self.resized)
        self.bar.bind("<Button-1>", self.drag)
        self.bar.bind("<B1-Motion>", self.drag)
        if click:
            self.c.bind("<Button-1>", self.pressed)
            for key in ("<Left>", "<Right>"):
                self.c.bind(key, lambda e: self.unfold(self.spot))
            self.c.bind("<space>", lambda e: self.press(self.spot))
            self.c.bind("<Down>", lambda e: self.step(1))
            self.c.bind("<Up>", lambda e: self.step(-1))
            self.c.bind("<FocusOut>", lambda e: self.c.delete("focus"))
        app.sheet = self

    def set(self, sections):
        self.sections, self.spot = sections, None
        self.draw()
        self.c.yview_moveto(0)

    def resized(self, event):
        if event.width != self.width:
            self.width = event.width
            top = self.c.canvasy(0)
            self.draw()
            self.c.yview_moveto(0)
            self.c.yview_scroll(int(top), "units")

    def draw(self):
        c, px, app = self.c, self.px, self.app
        c.delete("all")
        self.rows = {}
        w = self.width or c.winfo_width()
        if w < px(200):                     # 아직 크기가 정해지지 않았다. 정해지면 다시 불린다
            return
        y = 0
        for n, (name, rows) in enumerate(self.sections):
            y += px(18) if n else 0
            if name:
                c.create_text(px(16), y, text=shorten(name, w - px(32), app.f(13).measure), anchor="nw", font=app.f(13), fill=SUB)
                y += px(26)
            top = y
            for i, row in enumerate(rows):
                left, right = px(54), w - px(16)
                tag = c.create_text(right, 0, text=row.get("right", ""), anchor="e", font=app.f(13, True), fill=row.get("tone", SUB))
                room = right - left - max(px(76), c.bbox(tag)[2] - c.bbox(tag)[0] + px(16) if row.get("right") else 0)
                title = c.create_text(left, y + px(10), text=shorten(row["title"], room, app.f(16).measure), anchor="nw",
                                      font=app.f(16), fill=row.get("fg", INK))
                high = px(54)
                more = None
                if row.get("sub"):          # 이유는 줄이지 않고 줄을 바꿔 모두 보여준다
                    at = y + px(34)
                    if row.get("names"):
                        text, folds = fold(row["names"], row["key"] in self.opened, room, app.f(13).measure)
                        names = c.create_text(left, at, text=text, anchor="nw", width=room, font=app.f(13), fill=BLUE if folds else INK)
                        low = c.bbox(names)[3]
                        more = (at - px(2), low) if folds else None
                        at = low + px(2)
                    sub = c.create_text(left, at, text=row["sub"], anchor="nw", width=room, font=app.f(13), fill=SUB)
                    high = max(px(62), c.bbox(sub)[3] - y + px(11))
                else:
                    c.coords(title, left, y + high / 2)
                    c.itemconfig(title, anchor="w")
                c.coords(tag, right, y + high / 2)
                icon = c.create_image(px(16), y + high / 2, image=row["icon"], anchor="w")
                if i:
                    c.create_line(left, y, w, y, fill=LINE)
                self.rows[row["key"]] = {"top": y, "bottom": y + high, "icon": icon, "right": tag, "title": title, "more": more}
                y += high
            c.tag_lower(c.create_rectangle(0, top, w, y, fill=CARD, width=0))
            nw, ne, sw, se = app.corners(CARD, BG)
            for x, yy, image, anchor in ((0, top, nw, "nw"), (w, top, ne, "ne"), (0, y, sw, "sw"), (w, y, se, "se")):
                c.create_image(x, yy, image=image, anchor=anchor)
        c.config(scrollregion=(0, 0, w, y + px(8)))

    def change(self, key, icon=None, right=None, tone=None, fg=None):
        row = self.rows.get(key)
        if row:
            if icon is not None:
                self.c.itemconfig(row["icon"], image=icon)
            if right is not None:
                self.c.itemconfig(row["right"], text=right, fill=tone or SUB)
            if fg is not None:
                self.c.itemconfig(row["title"], fill=fg)

    def find(self, y):
        y = self.c.canvasy(y)
        return next((k for k, r in self.rows.items() if r["top"] <= y < r["bottom"]), None)

    def pressed(self, event):
        self.c.focus_set()
        key, y = self.find(event.y), self.c.canvasy(event.y)
        more = self.rows[key]["more"] if key in self.rows else None
        if more and more[0] <= y <= more[1] and event.x >= self.px(48):
            self.unfold(key)                # 이름 줄을 누르면 체크는 그대로 두고 펼치기만 한다
        else:
            self.press(key)

    def unfold(self, key):
        if key in self.rows and self.rows[key]["more"]:
            self.opened ^= {key}
            top = self.c.canvasy(0)
            self.draw()
            self.c.yview_moveto(0)
            self.c.yview_scroll(int(top), "units")
        return "break"

    def press(self, key):
        if self.click and key in self.rows:
            self.spot = key
            self.click(key)

    def step(self, by):
        """화살표로 옮겨 다니고 스페이스로 고른다."""
        keys = list(self.rows)
        if not keys:
            return "break"
        at = keys.index(self.spot) + by if self.spot in keys else 0
        self.spot = keys[max(0, min(len(keys) - 1, at))]
        row = self.rows[self.spot]
        self.c.delete("focus")
        self.c.create_rectangle(self.px(3), row["top"] + self.px(3), self.width - self.px(4), row["bottom"] - self.px(3),
                                outline=BLUE, width=2, tags="focus")
        self.see(self.spot)
        return "break"

    def see(self, key):
        row = self.rows.get(key)
        if row:
            top, high = self.c.canvasy(0), self.c.winfo_height()
            if row["top"] < top:
                self.c.yview_scroll(int(row["top"] - top), "units")
            elif row["bottom"] > top + high:
                self.c.yview_scroll(int(row["bottom"] - top - high + self.px(8)), "units")

    def scrolled(self, first, last):
        first, last, h, x = float(first), float(last), self.bar.winfo_height(), self.px(6)
        if last - first >= 1:
            self.bar.coords(self.thumb, -20, 0, -20, 0)
        else:
            self.bar.coords(self.thumb, x, h * first + self.px(4), x, max(h * last, h * first + self.px(30)) - self.px(4))

    def drag(self, event):
        first, last = self.c.yview()
        self.c.yview_moveto(event.y / max(1, self.bar.winfo_height()) - (last - first) / 2)

    def wheel(self, delta):
        if self.c.yview() != (0.0, 1.0):
            self.c.yview_scroll(int(-delta / 120 * self.px(70)), "units")


class Wheels:
    """돌려서 고르는 시각. 끌기, 마우스 휠, 누르기, 화살표로 움직이고 가까운 칸에 저절로 맞는다.
    columns = [(보여줄 글 목록, 처음 위치, 너비, 끝에서 처음으로 이어지는지)]. 바뀌면 changed(위치들)를 부른다."""

    def __init__(self, app, parent, columns, changed):
        self.app, self.columns, self.changed = app, columns, changed
        self.row, self.high = app.px(36), app.px(36) * 5
        self.pos = [float(c[1]) for c in columns]
        self.goal = list(self.pos)
        self.told = [c[1] for c in columns]
        self.held, self.moving, self.focus = None, False, len(columns) - 1
        self.edges, x = [], app.px(14)
        for _, _, width, _ in columns:
            self.edges.append((x, x + app.px(width)))
            x += app.px(width)
        self.width = x + app.px(14)
        self.c = tk.Canvas(parent, width=self.width, height=self.high, bg=CARD, highlightthickness=0, takefocus=1, cursor="hand2")
        self.c.bind("<Button-1>", self.grab)
        self.c.bind("<B1-Motion>", self.pull)
        self.c.bind("<ButtonRelease-1>", self.drop)
        self.c.bind("<MouseWheel>", self.roll)
        for key, by in (("<Up>", -1), ("<Down>", 1)):
            self.c.bind(key, lambda e, by=by: self.move(self.focus, by))
        for key, by in (("<Left>", -1), ("<Right>", 1)):
            self.c.bind(key, lambda e, by=by: self.look(by))
        self.draw()

    def column(self, x):
        return next((n for n, (a, b) in enumerate(self.edges) if a <= x < b), None)

    def limit(self, n, value):
        names, _, _, loops = self.columns[n]
        return value if loops else max(0, min(len(names) - 1, value))

    def grab(self, event):
        self.c.focus_set()
        n = self.column(event.x)
        self.held = None if n is None else (n, event.y, self.pos[n], event.y)
        if n is not None:
            self.focus = n

    def pull(self, event):
        if self.held:
            n, y, was, _ = self.held
            self.pos[n] = self.goal[n] = self.limit(n, was - (event.y - y) / self.row)
            self.draw()

    def drop(self, event):
        if self.held:
            n, y, _, _ = self.held
            self.held = None
            if abs(event.y - y) < self.app.px(4):          # 끌지 않고 눌렀으면 그 칸으로 간다
                self.move(n, round((event.y - self.high / 2) / self.row))
            else:
                self.goal[n] = round(self.pos[n])
                self.settle()

    def roll(self, event):
        n = self.column(event.x)
        if n is not None:
            self.move(n, -1 if event.delta > 0 else 1)
        return "break"

    def look(self, by):
        self.focus = max(0, min(len(self.columns) - 1, self.focus + by))
        self.draw()
        return "break"

    def move(self, n, by):
        self.goal[n] = self.limit(n, round(self.goal[n]) + by)
        self.settle()
        return "break"

    def values(self):
        """지금 고른 위치들."""
        return [int(g) % len(c[0]) for g, c in zip(self.goal, self.columns)]

    def settle(self):
        if self.values() != self.told:
            self.told = self.values()
            self.changed(self.told)
        if not self.moving:
            self.moving = True
            self.slide()

    def slide(self):
        if not self.c.winfo_exists():
            return
        busy = False
        for n in range(len(self.pos)):
            if self.held and self.held[0] == n:
                continue
            gap = self.goal[n] - self.pos[n]
            self.pos[n] = self.goal[n] if abs(gap) < .02 else self.pos[n] + gap * .35
            busy = busy or self.pos[n] != self.goal[n]
        self.draw()
        self.moving = busy
        if busy:
            self.c.after(16, self.slide)

    def draw(self):
        c, px, app, mid = self.c, self.app.px, self.app, self.high / 2
        c.delete("all")
        c.create_image(px(8), mid - self.row / 2, image=app.rounded(self.width - px(16), self.row, px(8), "#ECECF1", CARD), anchor="nw")
        for n, ((names, _, _, loops), (a, b)) in enumerate(zip(self.columns, self.edges)):
            near = round(self.pos[n])
            for i in range(near - 3, near + 4):
                if not loops and not 0 <= i < len(names):
                    continue
                far = abs(i - self.pos[n])
                size, color = (20, INK) if far < .5 else (17, "#8A8A8F") if far < 1.5 else (15, "#BDBDC3")
                c.create_text((a + b) / 2, mid + (i - self.pos[n]) * self.row, text=names[i % len(names)],
                              font=app.f(size, far < .5 and n == self.focus), fill=color)


class App(tk.Tk):
    closed = frozenset()                    # ✕로 닫은 알림. 다시 검사하면 비운다

    def __init__(self):
        super().__init__()
        self.s = max(1.0, self.winfo_fpixels("1i") / 96)
        self.title("체크아웃")
        self.configure(bg=BG)
        self.pics, self.shapes, self.fonts = {}, {}, {}
        self.iconphoto(True, *(self.picture(n) for n in (192, 64, 48, 32)))
        w, h = self.px(1000), min(self.px(740), self.winfo_screenheight() - self.px(80))
        self.geometry(f"{w}x{h}")
        self.minsize(self.px(880), min(h, self.px(640)))
        self.look()
        self.busy, self.jobs = False, queue.Queue()
        self.config_ai = ai.load_config(APP_DIR)
        self.use_ai = startup.ai_wanted()
        self.env: core.Env | None = None
        self.start, self.start_found = 0.0, True      # 0이면 아직 못 정했다
        self.points = {}                    # 켠 시각, 로그인, 절전에서 깬 시각
        self.open_ = []                     # 켜져 있어서 이번에 건너뛴 브라우저
        self.rows, self.now = [], (0, "", 0.0)     # 기다리는 화면의 단계와 지금 위치
        self.view, self.note, self.body, self.sent = "", None, None, False
        self.sheet = None
        self.cleaned_at = time.time() if "--cleaned" in sys.argv else 0.0      # 마지막으로 정리를 마쳤거나, 지울 것이 없다고 확인한 때
        self.back, self.watched = False, 0  # 종료를 취소하고 돌아왔는지, 종료 알림을 붙인 창
        self.helper, self.tray, self.asked = None, None, ""      # 신호를 받는 창, 트레이 아이콘, 트레이에서 고른 것
        self.first = startup.prepare()      # 처음 켜서 방금 자동 실행을 등록했는지
        self.ai_switch = self.auto_switch = lambda on: None
        self.protocol("WM_DELETE_WINDOW", self.closing)
        self.bind("<Map>", self.wake)
        self.after(300, self.guard)
        self.bind_all("<MouseWheel>", lambda e: self.sheet and self.sheet.wheel(e.delta))
        self.after(80, self.poll)
        self.news, self.fresh, self.tried = queue.Queue(), None, 0
        if update.possible():
            threading.Thread(target=self.look_for_update, daemon=True).start()
            self.after(500, self.hear_update)
        self.sleeping = "--startup" in sys.argv
        if self.sleeping:                   # 자동 실행: 트레이가 준비되면 guard가 트레이로 옮긴다
            self.waiting("체크아웃이 켜져 있어요", "자리를 뜰 때 이 창을 열면 바로 검사해요")
            self.iconify()
        else:
            self.search([])

    def wake(self, event=None):
        if self.sleeping and self.state() == "normal" and (event is None or event.widget is self):
            self.search([])

    def hide(self):
        """시계 옆 트레이로 들어간다. 아이콘을 못 만들었으면 다시 열 방법이 없어지니 작업 표시줄에 둔다."""
        if self.tray and self.tray.add():
            self.withdraw()
        else:
            self.iconify()

    def rest(self):
        """숨어서 기다린다. 창을 다시 열면 검사한다."""
        self.waiting("체크아웃이 켜져 있어요", "자리를 뜰 때 이 창을 열면 바로 검사해요")
        self.hide()
        self.after(400, lambda: setattr(self, "sleeping", True))

    def open(self):
        """트레이에서 꺼낸다. 기다리는 중이었으면 창이 나타나면서 바로 검사한다."""
        self.deiconify()
        self.lift()
        self.focus_force()

    def closing(self):
        """창의 X. 끄지 않고 트레이로 들어간다. 켜 두어야 PC를 끌 때 알려줄 수 있다."""
        if self.state() == "iconic" and not (self.tray and self.tray.shown):
            if not self.busy:
                self.destroy()              # 트레이를 못 쓰는 PC: 작업 표시줄에서 '창 닫기'를 누르면 끈다
            return
        if startup.first_close():
            messagebox.showinfo("시계 옆에서 기다릴게요", "창을 닫아도 꺼지지 않고, PC를 끌 때 정리했는지 알려드려요.\n\n"
                                "아이콘은 화면 오른쪽 아래 시계 옆에 있어요. 안 보이면 ∧ 를 누르세요.\n"
                                "완전히 끄려면 아이콘을 오른쪽 클릭해 '완전히 끄기'를 누르세요.")
        if self.busy:
            self.hide()                     # 검사나 정리는 뒤에서 마저 하고, 열면 결과가 보인다
        else:
            self.rest()

    def destroy(self):
        if self.tray:
            self.tray.remove()              # 안 지우면 마우스를 올릴 때까지 빈 아이콘이 남는다
        super().destroy()

    def unsaved(self):
        """PC를 끌 때 알려야 하는지. 정리한 지 10분이 지나면 그사이 또 썼을 수 있다고 본다."""
        return time.time() - self.cleaned_at > 600

    def guard(self):
        """종료 알림과 트레이 신호를 받을 창을 만들어 붙인다.
        창이 하나도 안 보이는 프로그램은 윈도우가 종료를 잠깐 멈춰 주지 않는다. 트레이에 숨어 있어도 알릴 수 있게,
        화면 밖에 투명한 창을 하나 늘 띄워 둔다."""
        try:
            if self.helper is None:
                self.helper = tk.Toplevel(self)
                self.helper.title(tray.HELPER)
                self.helper.overrideredirect(True)
                self.helper.geometry("1x1-9000-9000")
                if sys.platform == "win32":
                    self.helper.attributes("-alpha", 0.0)
                self.helper.update_idletasks()
            window = int(self.helper.wm_frame(), 16)
            if window != self.watched and power.watch(window, self.unsaved, lambda: setattr(self, "back", True), self.heard):
                self.watched = window
                self.tray = tray.Tray(window, sys.executable if FROZEN else APP_DIR / "checkout.ico")
            if self.tray and not self.tray.shown and self.tray.add() and self.sleeping and self.state() == "iconic":
                self.withdraw()             # 로그인 직후라 트레이가 늦게 준비됐다. 작업 표시줄에서 옮긴다
        except (ValueError, OSError, AttributeError, tk.TclError):
            pass
        self.after(3000, self.guard)

    def heard(self, message, data):
        """윈도우가 부르는 중이라 적어 두기만 하고, 처리는 poll이 한다."""
        if message == tray.CLICK and data & 0xFFFF in (tray.LEFT, tray.RIGHT):
            self.asked = "열기" if data & 0xFFFF == tray.LEFT else "메뉴"
        elif message == tray.SHOW:
            self.asked = "열기"
        elif self.tray and message == self.tray.reborn:
            self.tray.shown = False         # 탐색기가 다시 켜져 아이콘이 사라졌다. guard가 다시 만든다

    def tray_menu(self):
        menu = tk.Menu(self.helper, tearoff=0, font=self.f(13))
        menu.add_command(label="열기", command=self.open)
        menu.add_command(label="지금 검사", command=lambda: (self.open(), self.search([])))
        menu.add_separator()
        menu.add_command(label="완전히 끄기", command=self.quit_all)
        tray.forward(self.watched)
        try:
            menu.tk_popup(*self.winfo_pointerxy())
        finally:
            menu.grab_release()

    def quit_all(self):
        if self.busy and self.view == "deleting":
            messagebox.showinfo("정리하는 중이에요", "지우는 중에는 끌 수 없어요. 끝난 뒤에 다시 눌러주세요.")
        else:
            self.destroy()

    def come_back(self):
        """사용자가 종료를 취소했다. 창을 앞으로 꺼내 바로 검사한다."""
        self.back = False
        self.sleeping = False
        self.deiconify()
        self.lift()
        self.attributes("-topmost", True)
        self.after(800, lambda: self.attributes("-topmost", False))
        if self.view != "results":
            self.search([])

    def px(self, n):
        return int(n * self.s)

    def f(self, size, bold=False):
        """화면 배율에 맞춘 글꼴."""
        if (size, bold) not in self.fonts:
            self.fonts[size, bold] = tkfont.Font(self, family=FONT, size=-self.px(size), weight="bold" if bold else "normal")
        return self.fonts[size, bold]

    def picture(self, size):
        """화면 배율에 가장 가까운 로고 그림."""
        n = min(logo.PNG, key=lambda k: abs(k - size))
        if n not in self.pics:
            self.pics[n] = tk.PhotoImage(master=self, data=logo.PNG[n])
        return self.pics[n]

    # ------------------------------------------------ 그림과 부품

    def look(self):
        style = ttk.Style(self)
        for name in ("TFrame", "TLabel", "TCheckbutton"):
            style.configure(name, background=BG, font=self.f(14))
        self.font = self.f(13)
        self.face = CARD
        self.icons, self.spin = self.step_icons(CARD)
        self.checks = {on: self.check_image(on) for on in (False, True)}
        self.switches = {on: self.switch_image(on) for on in (False, True)}

    def photo(self, rows):
        pic = tk.PhotoImage(master=self, width=len(rows[0]), height=len(rows))
        for y, row in enumerate(rows):
            for clear, part in itertools.groupby(enumerate(row), key=lambda v: v[1] is None):
                if not clear:
                    part = list(part)
                    colors = " ".join("#%02x%02x%02x" % tuple(round(v) for v in c) for _, c in part)
                    pic.put("{" + colors + "}", to=(part[0][0], y))
        return pic

    def rounded(self, w, h, r, fill, back):
        """모서리가 둥근 네모. 모서리만 계산하고 나머지는 한 번에 채운다."""
        key = w, h, r, fill, back
        if key not in self.shapes:
            pic = tk.PhotoImage(master=self, width=w, height=h)
            pic.put(fill, to=(0, 0, w, h))
            for y, row in enumerate(self.quarter(r, fill, back)):
                for x, color in enumerate(row):
                    if color != fill:
                        for a, b in ((x, y), (w - 1 - x, y), (x, h - 1 - y), (w - 1 - x, h - 1 - y)):
                            pic.put(color, to=(a, b))
            self.shapes[key] = pic
        return self.shapes[key]

    def quarter(self, r, fill, back):
        """왼쪽 위 모서리의 색."""
        rows = paint(r, r, [(rgb(back), lambda x, y: -1), (rgb(fill), round_box(0, 0, r * 4, r * 4, r))])
        return [["#%02x%02x%02x" % tuple(round(v) for v in c) for c in row] for row in rows]

    def corners(self, fill, back):
        """카드 네 귀퉁이에 덧대는 그림: 왼쪽 위, 오른쪽 위, 왼쪽 아래, 오른쪽 아래."""
        key = "corner", fill, back
        if key not in self.shapes:
            rows, r, pics = self.quarter(self.px(14), fill, back), self.px(14), []
            for up, left in ((1, 1), (1, 0), (0, 1), (0, 0)):
                pic = tk.PhotoImage(master=self, width=r, height=r)
                for y, row in enumerate(rows if up else rows[::-1]):
                    pic.put("{" + " ".join(row if left else row[::-1]) + "}", to=(0, y))
                pics.append(pic)
            self.shapes[key] = pics
        return self.shapes[key]

    def card(self, parent, fill=CARD, back=BG):
        """모서리가 둥근 상자. 안에 다 넣은 뒤 round_off를 불러야 귀퉁이가 위에 덮인다."""
        box = tk.Frame(parent, bg=fill)
        box.fill = fill, back
        return box

    def round_off(self, box):
        for pic, (x, y, anchor) in zip(self.corners(*box.fill), ((0, 0, "nw"), (1, 0, "ne"), (0, 1, "sw"), (1, 1, "se"))):
            tk.Label(box, image=pic, bd=0, padx=0, pady=0, bg=box.fill[0]).place(relx=x, rely=y, anchor=anchor)

    def label(self, parent, text, size=14, color=INK, bold=False, **kw):
        return tk.Label(parent, text=text, bg=parent["bg"], fg=color, justify=kw.pop("justify", "left"), bd=0,
                        font=self.f(size, bold), **kw)

    def link(self, parent, text, command, size=15, color=BLUE):
        """글자만 있는 단추."""
        word = tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=self.f(size), cursor="hand2", takefocus=1, bd=0,
                        padx=self.px(8), pady=self.px(7), highlightthickness=1, highlightbackground=parent["bg"], highlightcolor=BLUE)
        for key in ("<Button-1>", "<Return>", "<space>"):
            word.bind(key, lambda e: (command(), "break")[1])
        word.bind("<Enter>", lambda e: word.config(fg=DEEP))
        word.bind("<Leave>", lambda e: word.config(fg=color))
        return word

    def pill(self, parent, text, command, width=240, height=50):
        """파란 큰 단추. 돌려주는 단추의 turn(글, 켤지)으로 바꾼다."""
        w, h, r = self.px(width), self.px(height), self.px(14)
        back = parent["bg"]
        looks = {k: self.rounded(w, h, r, c, back) for k, c in (("on", BLUE), ("over", DEEP), ("off", "#C7C7CC"))}
        word = tk.Label(parent, text=text, image=looks["on"], compound="center", bg=back, fg="#FFFFFF", font=self.f(17, True),
                        bd=0, padx=0, pady=0, cursor="hand2", takefocus=1, highlightthickness=2, highlightbackground=back,
                        highlightcolor=INK)
        word.live = True

        def turn(text, on=True):
            word.live = on
            word.config(text=text, image=looks["on" if on else "off"], cursor="hand2" if on else "arrow", fg="#FFFFFF" if on else "#4A4A4E")
        word.turn = turn
        for key in ("<Button-1>", "<Return>", "<space>"):
            word.bind(key, lambda e: (word.live and command(), "break")[1])
        word.bind("<Enter>", lambda e: word.live and word.config(image=looks["over"]))
        word.bind("<Leave>", lambda e: word.live and word.config(image=looks["on"]))
        return word

    def check_image(self, on):
        n = self.px(24)
        c = n / 2
        dot = lambda k: round_box(c - k, c - k, c + k, c + k, k)
        if on:
            return self.photo(paint(n, n, [(rgb(BLUE), dot(c - .5)), (rgb("#FFFFFF"), stroke(
                ((n * .30, n * .52), (n * .44, n * .66), (n * .71, n * .36)), n * .048))]))
        return self.photo(paint(n, n, [(rgb("#B4B4BB"), dot(c - .5)), (rgb("#FFFFFF"), dot(c - .5 - 1.5 * self.s))]))

    def switch_image(self, on):
        w, h, gap = self.px(48), self.px(29), self.px(2)
        x, k = (w - h / 2 if on else h / 2), h / 2 - gap
        return self.photo(paint(w, h, [(rgb(CARD), lambda x, y: -1), (rgb("#2FA84F" if on else "#D1D1D8"), round_box(0, 0, w, h, h / 2)),
                                       (rgb("#FFFFFF"), round_box(x - k, h / 2 - k, x + k, h / 2 + k, k))]))

    def step_icons(self, back):
        """단계 앞에 넣는 그림: 끝남(초록 체크), 실패(빨간 X), 기다림(회색 점), 하는 중(도는 점 여덟 개)."""
        n = self.px(24)
        c, face = n / 2, rgb(back or "#FFFFFF")
        base = [(face, lambda x, y: -1)] if back else []
        dot = lambda x, y, k: round_box(x - k, y - k, x + k, y + k, k)
        icons = {"done": [*base, (rgb(GREEN), dot(c, c, c - .5)),
                          (rgb("#FFFFFF"), stroke(((n * .29, n * .52), (n * .44, n * .67), (n * .72, n * .36)), n * .055))],
                 "fail": [*base, (rgb(RED), dot(c, c, c - .5)),
                          *((rgb("#FFFFFF"), stroke(((n * .34, n * a), (n * .66, n * b)), n * .055)) for a, b in ((.34, .66), (.66, .34)))],
                 "wait": [*base, (rgb("#B8B8B8"), dot(c, c, n * .14))]}
        names = []
        for turn in range(8):
            shapes = list(base)
            for i in range(8):
                fade = ((turn - i) % 8) / 8
                color = tuple(b + (f - b) * fade for b, f in zip(rgb(BLUE), face))
                angle = math.pi / 4 * i
                shapes.append((color, dot(c + math.sin(angle) * n * .36, c - math.cos(angle) * n * .36, n * .095)))
            names.append(f"spin{turn}")
            icons[names[-1]] = shapes
        return {k: self.photo(paint(n, n, v)) for k, v in icons.items()}, names

    def switch(self, parent, text, command):
        """카드 안의 켜고 끄는 줄. 돌려주는 함수에 True/False를 넣으면 모양이 바뀐다."""
        line = tk.Frame(parent, bg=CARD, cursor="hand2")
        line.pack(fill="x")
        word = self.label(line, text, 15)
        word.pack(side="left", padx=self.px(14), pady=self.px(13))
        pic = tk.Label(line, bg=CARD, bd=0, takefocus=1, highlightthickness=1, highlightbackground=CARD, highlightcolor=BLUE)
        pic.pack(side="right", padx=self.px(12))
        for widget in (line, word, pic):
            widget.bind("<Button-1>", lambda e: command())
        pic.bind("<space>", lambda e: command())
        return lambda on: pic.winfo_exists() and pic.config(image=self.switches[bool(on)])

    def rule(self, parent):
        tk.Frame(parent, bg=LINE, height=1).pack(fill="x", padx=(self.px(14), 0))

    def toggle_ai(self):
        self.use_ai = not self.use_ai
        startup.save_ai(self.use_ai)
        self.ai_switch(self.use_ai)
        self.tell()
        if self.view == "results" and not self.busy:
            self.search([])                 # 바뀐 방법으로 다시 판단한다

    def toggle_auto(self):
        want = not startup.is_on()
        try:
            now = startup.switch(want)
        except OSError as e:
            messagebox.showerror("자동 실행을 바꾸지 못했어요", f"이 PC의 설정 때문에 막혔을 수 있어요.\n{e}")
            return
        self.auto_switch(now)
        if now:
            messagebox.showinfo("자동 실행을 켰어요", "이 계정으로 로그인하면 체크아웃이 시계 옆에서 기다려요.\n"
                                "PC를 끌 때 아직 정리하지 않았으면 알려드려요.\n\n프로그램 파일을 옮기면 다시 켜야 해요.")
        elif want:
            messagebox.showwarning("자동 실행을 켜지 못했어요", "윈도우에서만 쓸 수 있거나, 이 PC의 설정 때문에 막혔어요.")

    # ------------------------------------------------ 업데이트

    def look_for_update(self):
        """켜져 있는 동안 5분마다 확인한다. 뒤에서만 돌고 화면은 건드리지 않는다."""
        update.sweep(OWN)
        while True:
            self.news.put(update.newer())
            time.sleep(300)

    def hear_update(self):
        try:
            while True:
                found = self.news.get_nowait()
                if found and found["build"] > (self.fresh or {"build": 0})["build"]:
                    self.fresh = found
                    self.offer_update()
        except queue.Empty:
            pass
        # 트레이에서 기다리는 중이면 방해되지 않으니 알아서 바꾼다. 같은 버전은 한 번만 해 본다
        if self.fresh and self.sleeping and not self.busy and self.fresh["build"] > self.tried:
            self.install_update(ask=False)
        self.after(1000, self.hear_update)

    def offer_update(self):
        """쓰는 중이면 저절로 바꾸지 않고, 목록 위에 알리기만 한다."""
        if not self.fresh or self.view != "results":
            return
        for w in self.news_box.winfo_children():
            w.destroy()
        card = self.card(self.news_box, "#DCEBFC")
        card.pack(fill="x", padx=(0, self.px(10)), pady=(0, self.px(12)))
        self.link(card, "지금 업데이트", self.install_update, 14).pack(side="right", padx=self.px(8), pady=self.px(4))
        self.label(card, f"새 버전이 나왔어요 (버전 {update.BUILD} → {self.fresh['build']})", 13, "#0B3D73", True).pack(
            side="left", padx=self.px(16), pady=self.px(10))
        self.round_off(card)

    def install_update(self, ask=True):
        if self.busy or not self.fresh:
            return
        if ask and not messagebox.askokcancel("새 버전으로 업데이트", "새 버전을 받아 프로그램을 다시 켤게요.\n"
                                              "지금 목록은 닫히고, 켜진 뒤에 처음부터 다시 검사해요. 아무것도 지우지 않아요."):
            return
        self.tried, quiet = self.fresh["build"], not ask
        self.waiting("새 버전으로 바꾸고 있어요", "끝나면 저절로 다시 켜져요", UPDATE_STEPS)

        def job():
            try:
                new = update.download(self.fresh, OWN, lambda part: self.at(0, f"{part:.0%}", part))
                self.at(2)
                update.swap(OWN, new)
            except ValueError as e:
                return str(e)
            except OSError as e:
                return f"프로그램 파일을 바꾸지 못했어요. 지금 버전을 그대로 써도 돼요.\n{e}"
        self.work(job, lambda error: self.updated(error, quiet))

    def updated(self, error, quiet=False):
        hidden = self.state() != "normal"
        if not error:
            try:                            # 숨어 있던 것은 새 버전도 숨어서 시작한다
                update.start_again(OWN, "--restart", *(["--startup"] if hidden else []), *([] if self.unsaved() else ["--cleaned"]))
            except OSError as e:
                error = f"새 버전으로 바꿨지만 다시 켜지 못했어요. 프로그램을 직접 켜주세요.\n{e}"
        if not error:
            self.destroy()
        elif quiet and hidden:              # 뒤에서 하던 일이라 조용히 넘어가고 하던 대로 기다린다
            self.waiting("체크아웃이 켜져 있어요", "자리를 뜰 때 이 창을 열면 바로 검사해요")
            self.sleeping = True
        else:
            messagebox.showwarning("업데이트하지 못했어요", error)
            self.search([])

    # ------------------------------------------------ 공통

    def page(self):
        if self.body:
            self.body.destroy()
        self.note = self.sheet = None
        self.ai_switch = self.auto_switch = lambda on: None
        self.body = tk.Frame(self, bg=BG)
        self.body.pack(fill="both", expand=True)
        return self.body

    def brand(self, parent):
        """왼쪽 위의 로고와 이름."""
        box = tk.Frame(parent, bg=BG)
        tk.Label(box, image=self.picture(self.px(40)), bg=BG, bd=0).pack(side="left")
        self.label(box, "체크아웃", 19, INK, True).pack(side="left", padx=(self.px(10), 0))
        return box

    def work(self, job, done):
        """오래 걸리는 일은 뒤에서 하고, 끝나면 화면 쪽에서 done을 부른다."""
        self.busy = True

        def run():
            try:
                self.jobs.put((done, job(), None))
            except Exception as e:
                self.jobs.put((done, None, e))
        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        try:
            while True:
                done, result, error = self.jobs.get_nowait()
                self.busy = False
                if error:
                    messagebox.showerror("문제가 생겼어요", f"{type(error).__name__}: {error}")
                    self.failed()
                else:
                    done(result)
        except queue.Empty:
            pass
        if self.back:
            self.come_back()
        asked, self.asked = self.asked, ""
        if asked == "열기":
            self.open()
        elif asked == "메뉴":
            self.tray_menu()
        self.after(80, self.poll)

    # ------------------------------------------------ 1. 켜자마자 검사

    def failed(self):
        self.view = "failed"
        page = self.page()
        self.brand(page).place(x=self.px(24), y=self.px(16))
        box = tk.Frame(page, bg=BG)
        box.place(relx=0.5, rely=0.47, anchor="center")
        self.label(box, "검사를 끝내지 못했어요", 24, INK, True).pack(pady=self.px(18))
        self.pill(box, "다시 검사", lambda: self.search([])).pack()

    def outside(self):
        """파일 정보를 이 PC 밖으로 보내게 되는지."""
        return bool(self.use_ai and self.config_ai and not ai.is_local(self.config_ai))

    def tell(self):
        """검사하는 동안, 무엇을 밖으로 보내는지 알려준다."""
        if self.note is not None:
            self.note.config(text="파일이 무엇인지 알아보려고 파일 이름과, 개인정보를 가린 내용 일부를\n"
                             "외부 AI(OpenAI)로 보내요. 가리기가 놓치는 내용이 있을 수 있어요.\n"
                             "로그인은 사이트 이름과 계정을 빼고, 생긴 때와 들어간 횟수만 보내요."
                             if self.outside() else "이번 검사는 이미 AI로 보냈어요. 끈 것은 다음 검사부터 적용돼요."
                             if self.sent else "이 PC 안에서 판단해요. 밖으로 보내지 않아요.")

    def search(self, close):
        """close에 있는 프로그램만 닫고 검사한다. 켜져 있는 브라우저는 마음대로 닫지 않고 건너뛴다."""
        if self.busy:
            return
        self.sleeping, self.sent = False, False
        self.closed = frozenset()
        self.waiting("이 PC에 남은 흔적을 찾고 있어요", "찾기만 하고, 지우는 것은 직접 고른 뒤에 해요", SCAN_STEPS)
        self.ai_row()
        self.note = self.label(self.wait_box, "", 13, SUB, justify="center")
        self.note.pack(pady=(self.px(10), 0))
        self.tell()
        shown = time.time()

        def job():
            if not self.start:
                self.points = core.start_points()
                self.start, self.start_found = core.session_start_info(self.points)
            left = core.close_apps(close)
            self.env = core.real_env()
            self.open_ = [x for x in core.running_apps(self.env) if x != "KakaoTalk.exe"]
            items, problems = core.scan(self.env, self.start, OWN, [core.APPS[x] for x in self.open_], self.at)
            problems += [f"{core.APPS[x]}: 프로그램이 닫히지 않았어요. 직접 닫고 다시 검사해주세요" for x in left]
            self.at(4, "안내를 읽을 수 있게 잠시 기다려요" if self.outside() else "")
            while self.outside() and time.time() - shown < 3:      # 안내를 읽고 끌 시간을 준 뒤에만 보낸다
                time.sleep(0.1)
            sends = self.use_ai
            self.sent = self.outside()
            self.at(4, "파일이 많으면 조금 걸려요" if self.sent else "", 0.5)
            status = ai.judge(items, self.config_ai if sends else None)
            if not sends:
                status = "AI 끔: 이 PC 안에서 기본 규칙으로 판단했어요"
            total, done = ai.judge_logins(items, self.config_ai if sends else None, self.start, self.points.get("로그인", 0))
            if done:
                status = status.replace("판단할 파일이 없어요", "판단할 파일은 없어요") + f" · 로그인 {total}개 중 {done}개도 AI가 판단했어요"
            return items, problems, status
        self.work(job, self.results)

    def close_and_search(self):
        names = ", ".join(core.APPS[x] for x in self.open_)
        if messagebox.askokcancel("브라우저를 닫을게요", f"{names}: 닫고 마저 검사해요.\n"
                                  "작성 중인 글이 있다면 먼저 저장하세요."):
            self.search(self.open_)

    def ai_row(self):
        """검사하는 동안에도 AI를 끌 수 있게."""
        card = self.card(self.wait_box)
        card.pack(fill="x", pady=(self.px(14), 0))
        self.ai_switch = self.switch(card, "AI 판단", self.toggle_ai)
        self.ai_switch(self.use_ai)
        self.round_off(card)

    def change_start(self):
        """몇 시부터 몇 시까지 썼는지 휠을 돌려 고르는 창. 시작과 끝 줄을 누르면 그 휠이 나온다."""
        if self.busy or not self.start:
            return
        win = tk.Toplevel(self, bg=BG, padx=self.px(24), pady=self.px(20))
        win.title("시간 정하기")
        win.resizable(False, False)
        win.transient(self)
        self.label(win, "언제 쓰셨어요?", 22, INK, True).pack(anchor="w")
        self.label(win, "이 시간에 생긴 것만 찾아서 지워요", 13, SUB).pack(anchor="w", pady=(self.px(2), self.px(14)))
        begin, now = datetime.fromtimestamp(self.start), datetime.now()
        to_now = core.until_of(self.start) == core.FOREVER
        end = now if to_now else datetime.fromtimestamp(core.until_of(self.start))
        days = [(now - timedelta(days=n)).date() for n in range(7, -1, -1)]         # 아래로 갈수록 오늘
        names = [f"{d.month}월 {d.day}일 {'월화수목금토일'[d.weekday()]}" for d in days[:-2]] + ["어제", "오늘"]
        pick = self.pick = {"day": days.index(begin.date()) if begin.date() in days else len(days) - 1,
                            "from": [begin.hour, begin.minute], "to": [end.hour, end.minute], "still": to_now, "open": "from"}

        card = self.card(win)
        card.pack(fill="x")
        rows = {}
        for key, text in (("from", "시작"), ("to", "끝")):
            line = tk.Frame(card, bg=CARD, cursor="hand2")
            line.pack(fill="x")
            word = self.label(line, text, 16)
            word.pack(side="left", padx=self.px(16), pady=self.px(12))
            value = self.label(line, "", 16, BLUE)
            value.pack(side="right", padx=self.px(16))
            for widget in (line, word, value):
                widget.bind("<Button-1>", lambda e, key=key: turn_to(key))
            rows[key] = value
            self.rule(card)

        def flip():
            pick["still"] = not pick["still"]
            show(pick["still"])
            turn_to("from" if pick["still"] else "to")
        show = self.switch(card, "지금까지 (아직 쓰는 중)", flip)
        show(to_now)
        self.round_off(card)

        drum = self.card(win)
        drum.pack(pady=(self.px(14), 0))
        inside = tk.Frame(drum, bg=CARD, width=self.px(400), height=self.px(196))
        inside.pack()
        inside.pack_propagate(False)
        self.round_off(drum)
        note = self.label(win, "", 13, SUB)
        note.pack(pady=(self.px(10), self.px(10)))

        def turn_to(key):
            if key == "to" and pick["still"]:
                pick["still"] = False       # 끝을 누르면 '지금까지'가 풀린다
                show(False)
            pick["open"] = key
            for w in inside.winfo_children():
                w.destroy()
            half, hour = to_12(pick[key][0])
            columns = [(HALF, half, 84, False), ([str(h or 12) for h in range(12)], hour, 76, True),
                       ([f"{m:02d}" for m in range(60)], pick[key][1], 76, True)]
            if key == "from":
                columns.insert(0, (names, pick["day"], 136, False))

            def changed(at):
                if key == "from":
                    pick["day"], *at = at
                pick[key] = [at[0] * 12 + at[1], at[2]]
                tell()
            self.wheels = Wheels(self, inside, columns, changed)
            self.wheels.c.place(relx=.5, rely=.5, anchor="center")
            self.wheels.c.focus_set()
            tell()

        def span():
            return make_span(days[pick["day"]], pick["from"], None if pick["still"] else pick["to"], datetime.now())

        def tell():
            rows["from"].config(text=f"{names[pick['day']]}  {clock_text(*pick['from'])}")
            rows["to"].config(text="지금" if pick["still"] else clock_text(*pick["to"]), fg=SUB if pick["still"] else BLUE)
            try:
                got = span()
            except ValueError as e:
                note.config(text=str(e), fg=RED)
                go.turn("이 시간으로 검사", False)
                return
            last = time.time() if pick["still"] else got.until
            minutes = max(0, round((last - got) / 60) if pick["still"] else int((last - got) // 60))
            note.config(text=(f"{minutes // 60}시간 " if minutes >= 60 else "") + f"{minutes % 60}분 동안 쓴 흔적을 찾아요", fg=SUB)
            go.turn("이 시간으로 검사", True)

        def done():
            try:
                got = span()
            except ValueError:
                tell()
                return
            win.destroy()
            self.set_start(got)
        go = self.pill(win, "이 시간으로 검사", done, 400, 50)
        go.pack()
        self.link(win, "취소", win.destroy).pack(pady=(self.px(4), 0))
        turn_to("from")
        win.bind("<Return>", lambda e: done())
        win.bind("<Escape>", lambda e: win.destroy())
        win.grab_set()
        return win, turn_to, tell, done

    def set_start(self, t):
        if self.busy or same_span(t, self.start):
            return
        self.start, self.start_found = t, True
        self.search([])

    def waiting(self, title, sub, steps=()):
        """기다리는 화면. steps가 있으면 지금 어느 단계인지 보여준다. 단계는 at()으로 바꾼다."""
        self.view, self.now = "waiting", (0, "", 0.0)
        page = self.page()
        box = self.wait_box = tk.Frame(page, bg=BG)
        box.place(relx=0.5, rely=0.48, anchor="center")
        tk.Label(box, image=self.picture(self.px(96)), bg=BG, bd=0).pack()
        self.label(box, title, 25, INK, True).pack(pady=(self.px(14), 0))
        self.label(box, sub, 15, SUB).pack(pady=(self.px(2), self.px(18)))
        self.rows = []
        if not steps:
            return
        card = self.card(box)
        card.pack()
        tk.Frame(card, bg=CARD, width=self.px(480), height=0).pack()         # 글이 바뀌어도 너비가 흔들리지 않게
        for n, text in enumerate(steps):
            if n:
                tk.Frame(card, bg=LINE, height=1).pack(fill="x", padx=(self.px(52), 0))
            line = tk.Frame(card, bg=CARD, height=self.px(48))
            line.pack(fill="x")
            line.pack_propagate(False)
            icon = tk.Label(line, image=self.icons["wait"], bg=CARD, bd=0)
            icon.pack(side="left", padx=(self.px(18), self.px(14)))
            name = self.label(line, text, 15, SUB)
            name.pack(side="left")
            more = self.label(line, "", 13, SUB)
            more.pack(side="right", padx=(0, self.px(18)))
            self.rows.append((icon, name, more))
        self.round_off(card)

        def tick(turn=0):
            if not card.winfo_exists():
                return
            step, what, _ = self.now
            for n, (icon, name, more) in enumerate(self.rows):
                state = "done" if n < step else self.spin[turn // 2 % len(self.spin)] if n == step else "wait"
                icon.config(image=self.icons[state])
                name.config(fg=SUB if n > step else INK)
                more.config(text=shorten(what, self.px(190), self.f(13).measure) if n == step else "")
            card.after(40, tick, turn + 1)
        tick()

    def ring(self, parent):
        """원형 진행 표시. 돌려주는 함수에 0~1을 넣으면 그만큼 차오른다.
        미리 칠할 점을 각도 순서로 정리해 두고, 새로 지나간 점만 칠해서 부드럽고 빠르다."""
        n, thick = self.px(210), self.px(14)
        r, c = (n - thick) / 2 - 1, n / 2
        if "ring" not in self.shapes:
            dots, base = [], []
            for y in range(n):
                row = []
                for x in range(n):
                    dx, dy = x + .5 - c, y + .5 - c
                    a = max(0.0, min(1.0, thick / 2 + .5 - abs(math.hypot(dx, dy) - r)))
                    color = tuple(b + (g - b) * a for b, g in zip(rgb(BG), rgb("#DFDFE6")))
                    row.append(color)
                    if a > 0:
                        blue = "#%02x%02x%02x" % tuple(round(b + (g - b) * a) for b, g in zip(rgb(BG), rgb(BLUE)))
                        dots.append((math.atan2(dx, -dy) % (2 * math.pi) / (2 * math.pi), x, y, blue))
                base.append(row)
            self.shapes["ring"] = sorted(dots), base
        dots, base = self.shapes["ring"]
        pic = self.photo(base)
        area = tk.Canvas(parent, width=n, height=n, bg=BG, highlightthickness=0)
        area.create_image(0, 0, image=pic, anchor="nw")
        area.pic, at = pic, [0]
        area.number = area.create_text(c, c - self.px(8), text="", font=self.f(50, True), fill=INK)
        area.total = area.create_text(c, c + self.px(36), text="", font=self.f(15), fill=SUB)

        def show(part):
            while at[0] < len(dots) and dots[at[0]][0] <= part:
                _, x, y, blue = dots[at[0]]
                pic.put(blue, to=(x, y))
                at[0] += 1
        return area, show

    def deleting(self, chosen):
        """지우는 화면. 목록의 항목이 하나씩 '지움'으로 바뀐다. 실제로 지운 일이 self.events로 온다."""
        self.view, self.events = "deleting", queue.Queue()
        page = self.page()
        self.brand(page).pack(anchor="w", padx=self.px(24), pady=(self.px(16), self.px(8)))
        both = tk.Frame(page, bg=BG)
        both.pack(fill="both", expand=True, padx=self.px(40), pady=(0, self.px(28)))
        left = tk.Frame(both, bg=BG, width=self.px(330))
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        mid = tk.Frame(left, bg=BG)
        mid.place(relx=.45, rely=.46, anchor="center")
        area, show = self.ring(mid)
        area.pack()
        title = self.label(mid, "프로그램을 닫고 있어요", 21, INK, True)
        title.pack(pady=(self.px(20), 0))
        self.label(mid, "끝날 때까지 PC를 끄지 마세요", 14, SUB).pack(pady=(self.px(3), 0))
        area.itemconfig(area.number, text="0")
        area.itemconfig(area.total, text=f"{len(chosen)}개 중")
        sheet = Sheet(self, both)
        sheet.wrap.pack(side="left", fill="both", expand=True, pady=(self.px(20), 0))
        sheet.set([("", [{"key": n, "icon": self.icons["wait"], "title": it.title, "right": "기다리는 중", "fg": SUB}
                         for n, it in enumerate(chosen)])])
        self.states = {n: "기다리는 중" for n in range(len(chosen))}

        def mark(n, text, icon, tone):
            self.states[n] = text
            row = sheet.sections[0][1][n]
            row.update(icon=icon, right=text, tone=tone, fg=INK)          # 창 크기가 바뀌어 다시 그려도 그대로이게
            sheet.change(n, icon, text, tone, INK)

        def tick(turn=0, shown=0.0, goal=0.0, now=-1):
            if not area.winfo_exists():
                return
            while True:
                try:
                    what, n, error = self.events.get_nowait()
                except queue.Empty:
                    break
                if what == "start":
                    now = n
                    mark(n, "지우는 중", self.icons[self.spin[0]], BLUE)
                    sheet.see(n)
                    title.config(text="하나씩 지우고 있어요")
                elif what == "end":
                    now, goal = -1, .9 * (n + 1) / len(chosen)
                    mark(n, "못 지움" if error else "지움", self.icons["fail" if error else "done"], RED if error else GREEN)
                    area.itemconfig(area.number, text=str(n + 1))
                else:
                    goal = max(goal, .9 + .1 * n)
                    title.config(text="사라졌는지 확인해요")
            if now >= 0:
                sheet.change(now, self.icons[self.spin[turn // 2 % len(self.spin)]])
            shown = goal if goal - shown < .002 else shown + (goal - shown) * .25
            show(shown)
            area.after(40, tick, turn + 1, shown, goal, now)
        tick()

    def at(self, step, what="", part=0.0):
        """뒤에서 일하는 쪽이 부른다. 값만 바꾸고, 그리는 것은 화면 쪽이 한다."""
        self.now = step, what, part

    # ------------------------------------------------ 2. 결과 화면

    def results(self, found):
        items, problems, status = self.found = found
        self.items, self.problems = items, problems
        if not problems and not self.open_ and not any(i.checked for i in items):
            self.cleaned_at = time.time()   # 지우라고 권할 것이 없다
        self.kind_, self.state_, self.view = "", "", "results"
        page = self.page()
        self.side(page).pack(side="left", fill="y", padx=(self.px(20), self.px(22)), pady=(self.px(16), self.px(12)))
        main = tk.Frame(page, bg=BG)
        main.pack(side="left", fill="both", expand=True, padx=(0, self.px(14)), pady=(self.px(16), 0))

        self.label(main, f"흔적 {len(items)}개를 찾았어요" if items else "남은 흔적이 없어요", 25, INK, True).pack(anchor="w")
        self.label(main, status, 13, SUB).pack(anchor="w", pady=(self.px(1), self.px(12)))
        self.news_box = tk.Frame(main, bg=BG)
        self.news_box.pack(fill="x")
        self.note_box = tk.Frame(main, bg=BG)
        self.note_box.pack(fill="x")
        self.notices(self.note_box, problems)

        tools = tk.Frame(main, bg=BG)
        tools.pack(fill="x", padx=(0, self.px(10)), pady=(0, self.px(12)))
        self.tabs = self.segments(tools, STATES, lambda v: self.filter("state_", v))
        self.link(tools, "선택 해제", lambda: self.select(False), 14).pack(side="right")
        self.link(tools, "전체 선택", lambda: self.select(True), 14).pack(side="right")

        foot = tk.Frame(main, bg=BG)
        foot.pack(side="bottom", fill="x", padx=(0, self.px(10)), pady=(self.px(10), self.px(14)))
        self.go = self.pill(foot, "", self.confirm)
        self.go.pack(side="right")
        self.hidden = self.label(foot, "", 14, SUB)
        self.hidden.pack(side="left", padx=(self.px(8), self.px(4)))
        self.link(foot, "다시 검사", lambda: self.search([]), 14).pack(side="left")

        self.sheet = Sheet(self, main, self.toggle)
        self.sheet.wrap.pack(fill="both", expand=True)
        self.fill()
        self.offer_update()

    def side(self, page):
        """왼쪽: 로고, 종류, 내가 쓴 시간, 스위치."""
        w = 246
        side = tk.Frame(page, bg=BG, width=self.px(w))
        side.pack_propagate(False)
        self.brand(side).pack(anchor="w", padx=self.px(4), pady=(0, self.px(14)))
        self.menu = tk.Canvas(side, width=self.px(w), height=self.px(42 * len(GROUPS)), bg=BG, highlightthickness=0, takefocus=1,
                              cursor="hand2")
        self.menu.pack(anchor="w")
        self.menu.bind("<Button-1>", lambda e: self.filter("kind_", GROUPS[min(len(GROUPS) - 1, max(0, e.y // self.px(42)))][0]))
        for key, by in (("<Up>", -1), ("<Down>", 1)):
            self.menu.bind(key, lambda e, by=by: self.filter("kind_", self.next_of(GROUPS, self.kind_, by)))

        self.label(side, "내가 쓴 시간", 13, SUB).pack(anchor="w", padx=self.px(14), pady=(self.px(16), self.px(5)))
        card = self.card(side)
        card.pack(fill="x")
        choices = [(text, core.when(self.points[n]).removeprefix("오늘 "), self.points[n]) for n, text in STARTS if n in self.points]
        if not any(same_span(t, self.start) for _, _, t in choices):
            a, b = core.when(self.start).removeprefix("오늘 "), core.until_of(self.start)
            choices.append(("정한 시간", a + "~" + ("" if b == core.FOREVER else core.when(b).split()[1]), self.start))
        self.picks = []
        for text, when, t in choices:
            on = same_span(t, self.start)
            line = tk.Frame(card, bg=CARD, cursor="hand2")
            line.pack(fill="x")
            word = self.label(line, text, 15, BLUE if on else INK, on)
            word.pack(side="left", padx=self.px(14), pady=self.px(9))
            clock = self.label(line, when + ("" if "~" in when else "부터"), 14, BLUE if on else SUB)
            clock.pack(side="right", padx=self.px(14))
            for widget in (line, word, clock):
                widget.bind("<Button-1>", lambda e, t=t: self.set_start(t))
            self.rule(card)
            self.picks.append((text, on))
        self.link(card, "시간 정하기", self.change_start).pack(anchor="w", padx=self.px(5), pady=self.px(2))
        self.round_off(card)

        card = self.card(side)
        card.pack(fill="x", pady=(self.px(16), 0))
        self.ai_switch = self.switch(card, "AI 판단", self.toggle_ai)
        self.ai_switch(self.use_ai)
        self.rule(card)
        self.auto_switch = self.switch(card, "자동 실행", self.toggle_auto)
        self.auto_switch(startup.is_on())
        self.round_off(card)
        self.version = self.label(side, f"버전 {update.BUILD}" if update.BUILD else "직접 만든 버전", 12, SUB)
        self.version.pack(anchor="w", padx=self.px(14), pady=(self.px(6), 0))
        self.quit_link = self.link(side, "완전히 끄기", self.destroy, 12, SUB)
        self.quit_link.pack(anchor="w", padx=self.px(5))
        return side

    @staticmethod
    def next_of(options, value, by):
        values = [v for v, _ in options]
        return values[max(0, min(len(values) - 1, values.index(value) + by))]

    def notices(self, main, problems):
        """목록 위의 노란 알림."""
        lines = []
        if self.first:
            lines.append(("로그인할 때 저절로 켜지게 해뒀어요. PC를 끌 때 정리했는지 알려드려요", "자동 실행 끄기", self.refuse_auto))
        if self.open_:
            lines.append((", ".join(core.APPS[x] for x in self.open_) + ": 켜져 있어 로그인과 기록을 아직 못 봤어요", "닫고 검사", self.close_and_search))
        if not self.start_found:
            lines.append(("시작 시각을 찾지 못해 1시간 전으로 넣었어요. '시간 정하기'로 바꿔주세요", "", None))
        elif time.time() - self.start > 24 * 3600:
            lines.append(("시작 시각이 하루보다 전이라 앞사람 흔적이 섞였을 수 있어요. '시간 정하기'로 바꿔주세요", "", None))
        elif same_span(self.start, self.points.get("켬", 0)) and self.points.get("로그인", 0) - self.start > 600:
            lines.append(("PC를 켠 뒤 다른 사람이 먼저 썼다면 앞사람 것도 체크돼 있을 수 있어요", "로그인 시각으로",
                          lambda: self.set_start(self.points["로그인"])))
        elif "깨움" in self.points and self.start < self.points["깨움"] - 1:
            lines.append(("켜져 있던 PC를 깨워서 쓰기 시작했다면 왼쪽에서 '절전 해제'를 고르세요", "", None))
        picks = [i for i in self.items if i.data.get("ai_pick") and not i.checked]
        if picks:
            lines.insert(0, (f"AI가 내용을 읽어 보고 개인 서류 {len(picks)}개를 더 지우라고 추천해요", f"{len(picks)}개 고르기", self.take_picks))
        if core.until_of(self.start) < core.FOREVER:
            lines.append(("클립보드나 실행 기록은 시각이 안 남아서 시간과 상관없이 보여요. 체크를 확인해주세요", "", None))
        if problems:
            lines.append(("검사 못 한 부분: " + " / ".join(problems[:3]), "", None))
        lines = [line for line in lines if line[0] not in self.closed]
        if not lines:
            return
        card = self.card(main, NOTE)
        card.pack(fill="x", padx=(0, self.px(10)), pady=(0, self.px(12)))
        for n, (text, button, command) in enumerate(lines):
            row = tk.Frame(card, bg=NOTE)
            row.pack(fill="x", padx=self.px(8), pady=(self.px(6) if n == 0 else 0, self.px(6)))
            self.link(row, "✕", lambda text=text: self.close_note(text), 13, "#8A7430").pack(side="right")
            if command:
                self.link(row, button, command, 14).pack(side="right")
            word = self.label(row, text, 13, "#4A3A00", anchor="w")
            word.pack(side="left", fill="x", expand=True, padx=(self.px(8), self.px(4)))
            word.bind("<Configure>", lambda e, word=word: word.config(wraplength=max(self.px(200), e.width - self.px(4))))
        self.round_off(card)

    def close_note(self, text):
        """알림 한 줄을 닫는다. 목록과 체크는 그대로 둔다."""
        self.closed = self.closed | {text}
        if text.startswith("로그인할 때 저절로"):
            self.first = False              # 처음 한 번만 알리는 줄이라 다시 검사해도 띄우지 않는다
        for part in self.note_box.winfo_children():
            part.destroy()
        self.note_box.config(height=1)      # 비어도 높이가 남지 않게
        self.notices(self.note_box, self.problems)

    def take_picks(self):
        """AI가 추천한 개인 서류를 체크한다. 사람이 단추를 눌렀을 때만 부르고, 지우기 전에 이름을 한 번 더 보여준다."""
        for i in self.items:
            i.checked = i.checked or bool(i.data.get("ai_pick"))
        self.results(self.found)

    def refuse_auto(self):
        self.first = False
        self.toggle_auto()
        self.results(self.found)

    def segments(self, parent, options, pick):
        """나란히 붙은 선택 단추. 돌려주는 함수에 값을 넣으면 그 칸이 켜진다."""
        one, h, gap = self.px(80), self.px(34), self.px(2)
        w = one * len(options) + gap * 2
        bar = tk.Canvas(parent, width=w, height=h, bg=BG, highlightthickness=0, takefocus=1, cursor="hand2")
        bar.pack(side="left")
        bar.bind("<Button-1>", lambda e: pick(options[min(len(options) - 1, max(0, (e.x - gap) // one))][0]))
        for key, by in (("<Left>", -1), ("<Right>", 1)):
            bar.bind(key, lambda e, by=by: pick(self.next_of(options, self.state_, by)))

        def show(value):
            bar.delete("all")
            bar.create_image(0, 0, image=self.rounded(w, h, self.px(9), "#E3E3E9", BG), anchor="nw")
            for n, (v, text) in enumerate(options):
                x = gap + one * n
                if v == value:
                    bar.create_image(x, gap, image=self.rounded(one, h - gap * 2, self.px(7), CARD, "#E3E3E9"), anchor="nw")
                bar.create_text(x + one / 2, h / 2, text=text, font=self.f(13, v == value), fill=INK)
        return show

    def filter(self, name, value):
        setattr(self, name, value)
        self.fill()

    def fill(self):
        """필터에 맞는 항목만 다시 그린다."""
        self.shown = visible(self.items, self.kind_, self.state_)
        self.lines = {it.id: it for it in self.shown}
        order, sections = [core.HIGH, core.MID, core.ASK, core.KEEP], []
        for group, name in GROUPS[1:]:
            rows = sorted((i for i in self.shown if i.group == group), key=lambda i: (order.index(i.level), not i.data.get("ai_pick")))
            if group == "로그인":
                sections += [(title, [self.line_of(i) for i in some]) for title, some in grouped(rows)]
            elif rows:
                sections.append((name, [self.line_of(i) for i in rows]))
        if not sections:
            sections = [("", [{"key": "", "icon": self.icons["done"], "title": "이 조건에 맞는 항목이 없어요" if self.items
                               else "남은 흔적이 없어요. 가셔도 돼요"}])]
        self.sheet.set(sections)
        self.count()

    def line_of(self, it):
        verdict = it.data["kind"] if it.action == "file" else it.data.get("owner")
        by = f"{'AI' if it.by_ai else '규칙'} 판단 · {verdict} · " if verdict else ""
        where = it.data.get("where")        # 위 제목에 '크롬 로그인'이라고 있으므로 줄에서는 뺀다
        title = it.title.removesuffix(f" ({where})") if where else it.title
        return {"key": it.id, "icon": self.checks[bool(it.checked)], "title": title, "sub": by + it.reason,
                "names": it.data.get("names"),
                "right": "AI 추천" if it.data.get("ai_pick") else it.level, "tone": RED if it.data.get("ai_pick") else TONES[it.level]}

    def select(self, on):
        """지금 보이는 항목만 한꺼번에 체크하거나 푼다."""
        targets = list(self.shown)
        if on:
            risky = careful(targets)
            if risky:
                answer = messagebox.askyesnocancel(
                    "확인이 필요한 항목이 있어요",
                    f"앞사람 것일 수 있거나 되돌리기 어려운 항목이 {len(risky)}개 있어요.\n\n"
                    + "\n".join(f"· {i.title[:40]}" for i in risky[:6])
                    + (f"\n외 {len(risky) - 6}개" if len(risky) > 6 else "")
                    + "\n\n이것까지 모두 체크할까요?\n'아니요'를 누르면 이 항목은 빼고 체크해요.", default="no")
                if answer is None:
                    return
                if not answer:
                    skip = {i.id for i in risky}
                    targets = [i for i in targets if i.id not in skip]
        for i in targets:
            i.checked = on
        self.fill()

    def toggle(self, key):
        it = self.lines.get(key)
        if it:
            it.checked = not it.checked
            icon = self.checks[bool(it.checked)]
            self.sheet.change(key, icon)
            for _, rows in self.sheet.sections:
                for row in rows:
                    if row["key"] == key:
                        row["icon"] = icon              # 창 크기가 바뀌어 다시 그려도 그대로이게
            self.count()

    def count(self):
        n = sum(i.checked for i in self.items)
        self.go.turn(f"{n}개 정리" if n else "선택한 것이 없어요", n > 0)
        # 필터로 가려진 것도 체크돼 있으면 지워진다. 모르고 지우지 않게 알려준다
        ids = {i.id for i in self.shown}
        away = sum(i.checked and i.id not in ids for i in self.items)
        self.hidden.config(text=f"{len(self.items)}개 중 {n}개 선택" + (f" (안 보이는 {away}개 포함)" if away else ""))
        self.tabs(self.state_)
        self.menu.delete("all")
        w, h = int(self.menu["width"]), self.px(42)
        for n, (value, text) in enumerate(GROUPS):
            on, y = value == self.kind_, h * n
            if on:
                self.menu.create_image(0, y, image=self.rounded(w, h, self.px(10), BLUE, BG), anchor="nw")
            color = "#FFFFFF" if on else INK
            self.menu.create_text(self.px(14), y + h / 2, text=text, anchor="w", font=self.f(15, on), fill=color)
            self.menu.create_text(w - self.px(14), y + h / 2, text=str(len(visible(self.items, value, self.state_))), anchor="e",
                                  font=self.f(14), fill=color)

    # ------------------------------------------------ 3. 삭제와 재검사

    def confirm(self):
        chosen = [i for i in self.items if i.checked]
        files = [i for i in chosen if i.action == "file"]
        names = {**core.APPS, **accounts.needs_closing(chosen)}
        running = core.running_apps(self.env, names)
        if running and not messagebox.askokcancel(
                "프로그램을 닫을게요",
                "켜져 있는 프로그램: " + ", ".join(dict.fromkeys(names[r] for r in running)) + "\n"
                "정리하려면 닫아야 해요. 작성 중인 글이 있다면 먼저 저장하세요."):
            return
        if not messagebox.askyesno(
                "정리할까요?", f"{len(chosen)}개를 지웁니다. 휴지통으로 가지 않아 되돌릴 수 없어요."
                + ("\n\n지울 파일:\n" + "\n".join(
                    f"· {i.title} ({i.data['folder']}, {i.data['kind']}"
                    + (", " + "·".join(list(i.data['pii'])[:2]) + " 포함" if i.data['pii'] else "") + ")"
                    for i in files[:10]) if files else "")
                + (f"\n외 {len(files) - 10}개" if len(files) > 10 else ""), default="no"):
            return
        self.deleting(chosen)
        events = self.events
        pause = min(.25, 5 / len(chosen))       # 너무 빨라 안 보이지 않게 항목마다 잠깐 쉰다. 모두 합쳐 5초까지만

        def job():
            names = {**core.APPS, **accounts.needs_closing(chosen)}
            left = core.close_apps(core.running_apps(self.env, names))

            def begin(n):
                events.put(("start", n, None))
                time.sleep(pause)
            results = core.clean(chosen, begin, lambda n, error: events.put(("end", n, error)))
            again, problems = core.scan(self.env, self.start, OWN,
                                        tell=lambda step, what="": events.put(("check", step / 4, None)))
            events.put(("check", 1, None))
            time.sleep(.6)                      # 막대가 끝까지 차는 것을 보여준다
            problems += [f"{names[x]}: 프로그램이 닫히지 않았어요" for x in left]
            return results, core.failures(results, again), problems
        self.work(job, self.finish)

    def finish(self, result):
        results, (failed, in_use), problems = result
        self.view = "done"
        skipped = sum(not i.checked for i in self.items)
        page = self.page()
        self.brand(page).place(x=self.px(24), y=self.px(16))
        good = not failed and not problems
        if good:
            self.cleaned_at = time.time()
        box = tk.Frame(page, bg=BG)
        box.place(relx=0.5, rely=0.51, anchor="center")
        tk.Label(box, image=self.big_mark(good), bg=BG, bd=0).pack()
        self.label(box, "정리 끝, 가셔도 돼요" if good else "확인이 필요한 것이 있어요", 29, INK, True).pack(pady=(self.px(16), 0))
        self.label(box, "다시 검사해서 사라진 것을 확인했어요" if good else "아래 항목은 직접 확인해주세요", 15, SUB).pack(
            pady=(self.px(2), self.px(18)))
        w = 440
        if not good:
            why = tk.Frame(box, bg=BG, width=self.px(w + 60), height=self.px(170))
            why.pack(pady=(0, self.px(12)))
            why.pack_propagate(False)
            sheet = Sheet(self, why)
            sheet.wrap.pack(fill="both", expand=True)
            sheet.set([("", [{"key": n, "icon": self.icons["fail"], "title": title, "sub": text}
                             for n, (title, text) in enumerate(failed + [("검사", p) for p in problems])])])
        card = self.card(box)
        card.pack()
        facts = [("지운 항목", f"{len(results) - len(failed)}개"), ("그대로 둔 항목", f"{skipped}개")]
        if failed:
            facts.append(("못 지운 항목", f"{len(failed)}개"))
        if in_use:
            facts.append(("쓰는 중이라 남긴 임시 파일", f"{in_use}개"))
        tk.Frame(card, bg=CARD, width=self.px(w), height=0).pack()
        for n, (name, value) in enumerate(facts):
            if n:
                self.rule(card)
            line = tk.Frame(card, bg=CARD)
            line.pack(fill="x")
            self.label(line, name, 15).pack(side="left", padx=self.px(16), pady=self.px(12))
            self.label(line, value, 15, INK if n == 0 else SUB, n == 0).pack(side="right", padx=self.px(16))
        self.round_off(card)
        self.pill(box, "PC 끄기", self.shutdown, w, 52).pack(pady=(self.px(20), 0))
        row = tk.Frame(box, bg=BG)
        row.pack(pady=(self.px(4), self.px(10)))
        self.link(row, "다시 검사", lambda: self.search([])).pack(side="left", padx=self.px(8))
        self.link(row, "창 닫기", self.closing).pack(side="left", padx=self.px(8))
        self.link(row, "완전히 끄기", self.destroy).pack(side="left", padx=self.px(8))
        self.label(box, "중요한 계정은 휴대폰에서 '다른 기기 로그아웃'도 해두면 더 안전해요", 13, SUB).pack()

    def big_mark(self, good):
        n = self.px(84)
        c, key = n / 2, ("mark", good)
        if key not in self.shapes:
            shapes = [(rgb(BG), lambda x, y: -1), (rgb(GREEN if good else "#D98A00"), round_box(0, 0, n, n, c))]
            if good:
                shapes.append((rgb("#FFFFFF"), stroke(((n * .29, n * .52), (n * .43, n * .66), (n * .71, n * .35)), n * .04)))
            else:
                shapes += [(rgb("#FFFFFF"), stroke(((c, n * .26), (c, n * .56)), n * .045)),
                           (rgb("#FFFFFF"), round_box(c - n * .055, n * .66, c + n * .055, n * .77, n * .055))]
            self.shapes[key] = self.photo(paint(n, n, shapes))
        return self.shapes[key]

    def shutdown(self):
        if sys.platform == "win32" and messagebox.askyesno("PC 끄기", "PC를 끌까요?"):
            self.cleaned_at = time.time()   # 여기서 끄는 것은 알고 끄는 것이라 다시 묻지 않는다
            subprocess.run(["shutdown", "/s", "/t", "0"], creationflags=0x08000000)


if __name__ == "__main__":
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Checkout.App")   # 작업 표시줄 로고
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    if tray.only_one(20 if "--restart" in sys.argv else 0):
        App().mainloop()
