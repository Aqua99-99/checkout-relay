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
import startup
import update

BLUE, RED, GREEN, SUB, NOTE = "#0067C0", "#B3202E", "#0F7B0F", "#5A5A5A", "#FFF4CE"
INK, PICK = "#1B1B1B", "#CFE4F7"
DOTS = {core.HIGH: "#D13438", core.MID: "#E8A200", core.ASK: "#4A90D9", core.KEEP: "#A6A6A6"}      # 상태를 나타내는 점
FONT = "Malgun Gothic" if sys.platform == "win32" else "Noto Sans CJK KR"
FROZEN = getattr(sys, "frozen", False)
APP_DIR = Path(sys.executable if FROZEN else __file__).resolve().parent
OWN = Path(sys.executable).resolve() if FROZEN else APP_DIR     # 검사에서 뺄 우리 프로그램


STARTS = [("켬", "PC 켬"), ("로그인", "로그인"), ("깨움", "절전 해제")]
SCAN_STEPS = ["브라우저와 카카오톡 로그인", "윈도우에 남은 흔적", "프로그램 로그인과 인증서", "내가 만든 파일",
              "파일이 무엇인지 판단"]
UPDATE_STEPS = ["새 버전 받기", "받은 파일이 맞는지 확인", "바꾸고 다시 켜기"]
GROUPS = [("", "전체"), ("로그인", "로그인·인증"), ("브라우저", "기록과 흔적"), ("파일", "파일")]
STATES = [("", "모든 상태"), (core.HIGH, "위험"), (core.MID, "보통"), (core.ASK, "확인 필요"), (core.KEEP, "유지"),
          ("checked", "체크한 것")]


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


def first_sentence(text):
    """표에는 첫 문장만 넣는다. 나머지는 '자세히'에 나온다."""
    return re.split(r"(?<=[요다])\.\s", text, maxsplit=1)[0].rstrip(".")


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


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.s = max(1.0, self.winfo_fpixels("1i") / 96)
        self.title("체크아웃")
        self.pics = {}
        self.iconphoto(True, *(self.picture(n) for n in (192, 64, 48, 32)))
        w, h = self.px(980), min(self.px(700), self.winfo_screenheight() - self.px(80))
        self.geometry(f"{w}x{h}")
        self.minsize(self.px(780), self.px(520))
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
        self.bars()
        self.after(80, self.poll)
        self.news, self.fresh = queue.Queue(), None
        if update.possible():
            threading.Thread(target=self.look_for_update, daemon=True).start()
            self.after(500, self.hear_update)
        self.sleeping = "--startup" in sys.argv
        if self.sleeping:                   # 자동 실행: 작업 표시줄에서 기다리다가 창을 열면 검사한다
            self.waiting("체크아웃이 켜져 있어요", "자리를 뜰 때 이 창을 열면 바로 검사해요")
            self.bind("<Map>", self.wake)
            self.iconify()
        else:
            self.search([])

    def wake(self, _=None):
        if self.sleeping and self.state() == "normal":
            self.sleeping = False
            self.search([])

    def px(self, n):
        return int(n * self.s)

    def picture(self, size):
        """화면 배율에 가장 가까운 로고 그림."""
        n = min(logo.PNG, key=lambda k: abs(k - size))
        if n not in self.pics:
            self.pics[n] = tk.PhotoImage(master=self, data=logo.PNG[n])
        return self.pics[n]

    # ------------------------------------------------ 공통

    def look(self):
        """윈도우 기본 모양을 그대로 쓰고, 글꼴과 줄 높이만 맞춘다."""
        for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont", "TkMenuFont"):
            tkfont.nametofont(name, self).configure(family=FONT, size=10, weight="normal")
        self.font = tkfont.Font(self, family=FONT, size=10)
        style = ttk.Style(self)
        style.configure("Treeview", rowheight=self.px(30))
        style.map("Treeview", background=[("selected", PICK)], foreground=[("selected", INK)])
        style.configure("Go.TButton", font=(FONT, 11, "bold"), padding=(self.px(18), self.px(6)))
        self.face = "#%02x%02x%02x" % tuple(v // 256 for v in self.winfo_rgb(
            style.lookup("TFrame", "background") or "#F0F0F0"))
        self.marks = {(on, level): self.mark(on, DOTS[level]) for on in (False, True) for level in DOTS}
        self.icons, self.spin = self.step_icons(self.face)
        self.line_icons, _ = self.step_icons("")      # 표에 넣는 것은 바탕이 투명하다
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

    def mark(self, on, dot):
        """표의 줄 앞에 넣는 체크 상자와 상태 점."""
        n, w = self.px(17), self.px(36)
        r, line = n * .2, max(1.0, self.s)
        if on:
            shapes = [(rgb(BLUE), round_box(0, 0, n, n, r)),
                      (rgb("#FFFFFF"), stroke(((n * .25, n * .53), (n * .43, n * .70), (n * .76, n * .32)), n * .06))]
        else:
            shapes = [(rgb("#767676"), round_box(0, 0, n, n, r)),
                      (rgb("#FFFFFF"), round_box(line, line, n - line, n - line, max(0.5, r - line)))]
        k = self.px(4)
        cx, cy = n + self.px(12), n / 2
        shapes.append((rgb(dot), round_box(cx - k, cy - k, cx + k, cy + k, k)))
        return self.photo(paint(w, n, shapes))

    def step_icons(self, back):
        """단계 앞에 넣는 그림: 끝남(초록 체크), 실패(빨간 X), 기다림(회색 점), 하는 중(도는 점 여덟 개)."""
        n = self.px(18)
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

    def switch_image(self, on):
        w, h, m = self.px(40), self.px(20), self.px(1)
        line, k = max(1.0, self.s), h * (.30 if on else .27)
        x = w - h / 2 if on else h / 2
        shapes = [(rgb(self.face), lambda x, y: -1), (rgb(BLUE if on else "#767676"), round_box(m, m, w - m, h - m, h / 2 - m))]
        if not on:                          # 꺼짐은 윈도우 11처럼 테두리만
            shapes.append((rgb("#FAFAFA"), round_box(m + line, m + line, w - m - line, h - m - line, h / 2 - m - line)))
        shapes.append((rgb("#FFFFFF" if on else "#5C5C5C"), round_box(x - k, h / 2 - k, x + k, h / 2 + k, k)))
        return self.photo(paint(w, h, shapes))

    def bars(self):
        """위쪽 도구 모음과 아래쪽 상태 표시줄. 화면이 바뀌어도 그대로 있다."""
        tools = ttk.Frame(self, padding=(self.px(10), self.px(7)))
        tools.pack(side="top", fill="x")
        ttk.Button(tools, text="다시 검사", command=lambda: self.search([])).pack(side="left")
        ttk.Button(tools, text="시간 정하기...", command=self.change_start).pack(side="left", padx=self.px(6))
        self.tools = tools
        self.auto_switch = self.switch(tools, "로그인할 때 자동 실행", self.toggle_auto)
        self.auto_switch(startup.is_on())
        self.ai_switch = self.switch(tools, "AI 판단", self.toggle_ai)
        self.ai_switch(self.use_ai)
        ttk.Separator(self).pack(side="top", fill="x")
        foot = ttk.Frame(self, padding=(self.px(10), self.px(3)))
        foot.pack(side="bottom", fill="x")
        self.status = ttk.Label(foot, text="", foreground=SUB)
        self.status.pack(side="left")
        ttk.Label(foot, text="체크한 것만 지워요 · " + (f"버전 {update.BUILD}" if update.BUILD else "직접 만든 버전"),
                  foreground=SUB).pack(side="right")
        ttk.Separator(self).pack(side="bottom", fill="x")

    def switch(self, parent, text, command):
        """켜고 끄는 단추. 돌려주는 함수에 True/False를 넣으면 모양이 바뀐다."""
        box = ttk.Frame(parent)
        box.pack(side="right", padx=(self.px(20), 0))
        word = ttk.Label(box, text=text)
        word.pack(side="left", padx=(0, self.px(8)))
        pic = tk.Label(box, bg=self.face, bd=0, highlightthickness=1, highlightbackground=self.face,
                       highlightcolor=BLUE, takefocus=1, cursor="hand2")
        pic.pack(side="left")
        state = ttk.Label(box, text="", width=2)
        state.pack(side="left", padx=(self.px(6), 0))

        def show(on):
            pic.config(image=self.switches[bool(on)])
            state.config(text="켬" if on else "끔")
        for widget in (word, pic, state):
            widget.bind("<Button-1>", lambda e: command())
        pic.bind("<space>", lambda e: command())
        return show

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
            now = startup.turn(want)
        except OSError as e:
            messagebox.showerror("자동 실행을 바꾸지 못했어요", f"이 PC의 설정 때문에 막혔을 수 있어요.\n{e}")
            return
        self.auto_switch(now)
        if now:
            messagebox.showinfo("자동 실행을 켰어요", "이 계정으로 로그인하면 체크아웃이 작업 표시줄에서 기다려요.\n"
                                "자리를 뜰 때 창을 열면 바로 검사해요.\n\n프로그램 파일을 옮기면 다시 켜야 해요.")
        elif want:
            messagebox.showwarning("자동 실행을 켜지 못했어요", "윈도우에서만 쓸 수 있거나, 이 PC의 설정 때문에 막혔어요.")

    # ------------------------------------------------ 업데이트

    def look_for_update(self):
        update.sweep(OWN)
        self.news.put(update.newer())

    def hear_update(self):
        try:
            self.fresh = self.news.get_nowait()
        except queue.Empty:
            self.after(500, self.hear_update)
            return
        if self.fresh:                      # 저절로 바꾸지 않고 단추만 보여준다
            ttk.Button(self.tools, text="새 버전으로 업데이트", command=self.install_update).pack(side="left")

    def install_update(self):
        if self.busy or not self.fresh:
            return
        if not messagebox.askokcancel("새 버전으로 업데이트", "새 버전을 받아 프로그램을 다시 켤게요.\n"
                                      "지금 목록은 닫히고, 켜진 뒤에 처음부터 다시 검사해요. 아무것도 지우지 않아요."):
            return
        self.waiting("새 버전으로 바꾸고 있어요", "끝나면 저절로 다시 켜져요", UPDATE_STEPS)

        def job():
            try:
                new = update.download(self.fresh, OWN, lambda part: self.at(0, f"{part:.0%}", part))
                self.at(2)
                update.swap(OWN, new)
                update.start_again(OWN)
            except ValueError as e:
                return str(e)
            except OSError as e:
                return f"프로그램 파일을 바꾸지 못했어요. 지금 버전을 그대로 써도 돼요.\n{e}"
        self.work(job, self.updated)

    def updated(self, error):
        if error:
            messagebox.showwarning("업데이트하지 못했어요", error)
            self.search([])
        else:
            self.destroy()

    def page(self):
        if self.body:
            self.body.destroy()
        self.note = None
        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True)
        return self.body

    def label(self, parent, text, size=10, color="", bold=False, **kw):
        return ttk.Label(parent, text=text, foreground=color, justify="left",
                         font=(FONT, size, "bold" if bold else "normal"), **kw)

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
        self.after(80, self.poll)

    # ------------------------------------------------ 1. 켜자마자 검사

    def failed(self):
        self.view = "failed"
        box = ttk.Frame(self.page())
        box.place(relx=0.5, rely=0.45, anchor="center")
        self.label(box, "검사를 끝내지 못했어요", 13, bold=True).pack(pady=self.px(12))
        ttk.Button(box, text="다시 검사", command=lambda: self.search([])).pack()
        self.status.config(text="검사 실패")

    def outside(self):
        """파일 정보를 이 PC 밖으로 보내게 되는지."""
        return bool(self.use_ai and self.config_ai and not ai.is_local(self.config_ai))

    def tell(self):
        """검사하는 동안, 무엇을 밖으로 보내는지 알려준다."""
        if self.note is not None:
            self.note.config(text="AI 판단이 켜져 있어요. 파일이 무엇인지 알아보려고 파일 이름과, 개인정보를 가린 내용 일부를\n"
                             "외부 AI(Google)로 보내요. 가리기가 놓치는 내용이 있을 수 있어요. 끄려면 오른쪽 위 'AI 판단'을 누르세요."
                             if self.outside() else "이번 검사는 이미 AI로 보냈어요. 끈 것은 다음 검사부터 적용돼요."
                             if self.sent else "이 PC 안에서 판단해요. 밖으로 보내지 않아요.")

    def search(self, close):
        """close에 있는 프로그램만 닫고 검사한다. 켜져 있는 브라우저는 마음대로 닫지 않고 건너뛴다."""
        if self.busy:
            return
        self.sleeping, self.sent = False, False
        self.waiting("이 PC에 남은 흔적을 찾고 있어요", "찾기만 하고, 지우는 것은 직접 고른 뒤에 해요", SCAN_STEPS)
        self.note = self.label(self.wait_box, "", 9, SUB)
        self.note.pack(anchor="w", pady=(self.px(14), 0))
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
            return items, problems, status
        self.work(job, self.results)

    def close_and_search(self):
        names = ", ".join(core.APPS[x] for x in self.open_)
        if messagebox.askokcancel("브라우저를 닫을게요", f"{names}: 닫고 마저 검사해요.\n"
                                  "작성 중인 글이 있다면 먼저 저장하세요."):
            self.search(self.open_)

    def change_start(self):
        """몇 시부터 몇 시까지 썼는지 고르는 창."""
        if self.busy or not self.start:
            return
        win = tk.Toplevel(self, bg=self.face, padx=self.px(18), pady=self.px(14))
        win.title("시간 정하기")
        win.resizable(False, False)
        win.transient(self)
        self.label(win, "내가 쓴 시간에 생긴 것만 찾아서 지워요.").pack(anchor="w")
        begin, now = datetime.fromtimestamp(self.start), datetime.now()
        to_now = core.until_of(self.start) == core.FOREVER
        end = now if to_now else datetime.fromtimestamp(core.until_of(self.start))
        days = [(now - timedelta(days=n)).date() for n in range(8)]
        names = [("오늘", "어제")[n] if n < 2 else d.strftime("%m-%d") for n, d in enumerate(days)]
        row = ttk.Frame(win)
        row.pack(pady=self.px(12))
        day = ttk.Combobox(row, values=names, width=6, state="readonly")
        day.current(days.index(begin.date()) if begin.date() in days else 0)
        day.pack(side="left", padx=(0, self.px(8)))
        boxes = []
        for text, value, top in (("", begin.hour, 23), (":", begin.minute, 59), ("부터   ", end.hour, 23), (":", end.minute, 59)):
            self.label(row, text).pack(side="left", padx=self.px(2))
            box = ttk.Spinbox(row, from_=0, to=top, width=3, format="%02.0f", wrap=True)
            box.set(f"{value:02d}")
            box.pack(side="left")
            boxes.append(box)
        self.label(row, "까지").pack(side="left", padx=self.px(2))
        still = tk.BooleanVar(win, to_now)

        def lock():
            for box in boxes[2:]:
                box.config(state="disabled" if still.get() else "normal")
        ttk.Checkbutton(win, text="지금까지 (아직 쓰는 중)", variable=still, command=lock).pack(anchor="w")
        lock()
        error = self.label(win, "", 9, RED)
        error.pack(anchor="w", pady=(self.px(6), 0))

        def done():
            try:
                a, b, c, d = (int(x.get()) for x in boxes)
                span = make_span(days[day.current()], (a, b), None if still.get() else (c, d), datetime.now())
            except ValueError as e:
                error.config(text=str(e) if "요" in str(e) else "시각을 숫자로 적어주세요")
                return
            win.destroy()
            self.set_start(span)
        foot = ttk.Frame(win)
        foot.pack(fill="x", pady=(self.px(8), 0))
        ttk.Button(foot, text="취소", command=win.destroy).pack(side="right")
        ttk.Button(foot, text="이 시간으로 검사", command=done, default="active").pack(side="right", padx=self.px(6))
        win.bind("<Return>", lambda e: done())
        win.bind("<Escape>", lambda e: win.destroy())
        win.grab_set()
        return win, boxes, still, done

    def set_start(self, t):
        if self.busy or same_span(t, self.start):
            return
        self.start, self.start_found = t, True
        self.search([])

    def waiting(self, title, sub, steps=()):
        """기다리는 화면. steps가 있으면 지금 어느 단계인지 보여준다. 단계는 at()으로 바꾼다."""
        self.view, self.now = "waiting", (0, "", 0.0)
        box = self.wait_box = ttk.Frame(self.page())
        box.place(relx=0.5, rely=0.44, anchor="center")
        top = ttk.Frame(box)
        top.pack(anchor="w")
        ttk.Label(top, image=self.picture(self.px(48))).pack(side="left", padx=(0, self.px(14)))
        words = ttk.Frame(top)
        words.pack(side="left")
        self.label(words, title, 14, INK, True).pack(anchor="w")
        self.label(words, sub, 10, SUB).pack(anchor="w", pady=(self.px(2), 0))
        self.status.config(text=title)
        self.rows = []
        if not steps:
            return
        w, h = self.px(520), self.px(4)
        bar = tk.Canvas(box, width=w, height=h, bg="#D9D9D9", highlightthickness=0)
        bar.pack(anchor="w", pady=(self.px(18), self.px(14)))
        fill = bar.create_rectangle(0, 0, 0, h, fill=BLUE, width=0)
        for text in steps:
            line = ttk.Frame(box)
            line.pack(anchor="w", pady=self.px(3))
            icon = ttk.Label(line, image=self.icons["wait"])
            icon.pack(side="left", padx=(0, self.px(10)))
            name = self.label(line, text, 10, SUB)
            name.pack(side="left")
            more = self.label(line, "", 9, SUB)
            more.pack(side="left", padx=(self.px(10), 0))
            self.rows.append((icon, name, more))

        def tick(turn=0, shown=0.0):
            if not bar.winfo_exists():
                return
            step, what, part = self.now
            goal = min(1.0, (step + part) / len(steps))
            shown += (goal - shown) * .18                # 뚝뚝 끊기지 않게 따라간다
            bar.coords(fill, 0, 0, w * shown, h)
            for n, (icon, name, more) in enumerate(self.rows):
                state = "done" if n < step else self.spin[turn // 2 % len(self.spin)] if n == step else "wait"
                icon.config(image=self.icons[state])
                name.config(foreground=SUB if n > step else INK)
                more.config(text=shorten(what, self.px(280), self.font.measure) if n == step else "")
            bar.after(40, tick, turn + 1, shown)
        tick()

    def deleting(self, chosen):
        """지우는 화면. 표의 항목이 하나씩 '지움'으로 바뀐다. 실제로 지운 일이 self.events로 온다."""
        self.view, self.events = "deleting", queue.Queue()
        page = self.page()
        page.config(padding=(self.px(14), self.px(12)))
        top = ttk.Frame(page)
        top.pack(fill="x")
        title = self.label(top, "켜져 있는 프로그램을 닫고 있어요", 14, INK, True)
        title.pack(side="left")
        number = self.label(top, "", 14, BLUE, True)
        number.pack(side="right")
        bar = tk.Canvas(page, height=self.px(8), bg="#D9D9D9", highlightthickness=0)
        bar.pack(fill="x", pady=(self.px(10), self.px(12)))
        fill = bar.create_rectangle(0, 0, 0, self.px(8), fill=BLUE, width=0)
        self.label(page, "끝날 때까지 PC를 끄지 마세요", 9, SUB).pack(side="bottom", anchor="w", pady=(self.px(8), 0))
        table = self.make_table(page, (("state", "진행", 130, False), ("where", "종류", 130, True)), "지우는 항목", 560)
        table.tag_configure("wait", foreground="#8A8A8A")
        table.tag_configure("now", foreground=INK, background="#E5F1FB")
        table.tag_configure("done", foreground=INK)
        table.tag_configure("bad", foreground=RED)
        kinds = dict(GROUPS)
        lines = [table.insert("", "end", text=" " + shorten(it.title, self.px(500), self.font.measure), image=self.line_icons["wait"],
                              values=("기다리는 중", kinds.get(it.group, it.group)), tags=("wait",)) for it in chosen]
        self.lines_now = table, lines
        self.status.config(text="정리하고 있어요")

        def tick(turn=0, shown=0.0, goal=0.0, now=-1):
            if not bar.winfo_exists():
                return
            while True:
                try:
                    what, n, error = self.events.get_nowait()
                except queue.Empty:
                    break
                if what == "start":
                    now = n
                    table.item(lines[n], tags=("now",))
                    table.set(lines[n], "state", "지우는 중")
                    table.see(lines[n])
                    title.config(text="하나씩 지우고 있어요")
                    number.config(text=f"{n} / {len(lines)}")
                elif what == "end":
                    now, goal = -1, .85 * (n + 1) / len(lines)
                    table.item(lines[n], image=self.line_icons["fail" if error else "done"], tags=("bad" if error else "done",))
                    table.set(lines[n], "state", "못 지움" if error else "지움")
                    number.config(text=f"{n + 1} / {len(lines)}")
                else:
                    goal = max(goal, .85 + .15 * n)
                    title.config(text="정말 사라졌는지 다시 검사하고 있어요")
            if now >= 0:
                table.item(lines[now], image=self.line_icons[self.spin[turn // 2 % len(self.spin)]])
            shown += (goal - shown) * .25
            bar.coords(fill, 0, 0, bar.winfo_width() * shown, self.px(8))
            bar.after(40, tick, turn + 1, shown, goal, now)
        tick()

    def at(self, step, what="", part=0.0):
        """뒤에서 일하는 쪽이 부른다. 값만 바꾸고, 그리는 것은 화면 쪽이 한다."""
        self.now = step, what, part

    # ------------------------------------------------ 2. 결과 화면

    def notice(self, parent, text, button="", command=None):
        """표 위의 노란 알림 줄."""
        line = tk.Frame(parent, bg=NOTE)
        line.pack(fill="x", pady=(0, self.px(5)))
        if command:
            ttk.Button(line, text=button, command=command).pack(side="right", padx=self.px(8), pady=self.px(4))
        word = tk.Label(line, text=text, bg=NOTE, fg="#3B2F00", justify="left", anchor="w", font=(FONT, 9))
        word.pack(side="left", fill="x", expand=True, padx=self.px(10), pady=self.px(5))
        word.bind("<Configure>", lambda e: word.config(wraplength=max(self.px(200), e.width - self.px(8))))

    def results(self, found):
        items, problems, status = found
        self.items, self.problems = items, problems
        self.kind_, self.state_, self.view = "", "", "results"
        page = self.page()
        page.config(padding=(self.px(10), self.px(8)))
        self.status.config(text=f"{len(items)}개 찾음 · {status}")

        when = ttk.Frame(page)
        when.pack(fill="x", pady=(0, self.px(6)))
        self.label(when, "검사한 시간: " + span_text(self.start), bold=True).pack(side="left", padx=(0, self.px(12)))
        picked = tk.StringVar(page, next((n for n, t in self.points.items() if same_span(t, self.start)), ""))
        for name, text in STARTS:
            if name in self.points:
                t = self.points[name]
                ttk.Radiobutton(when, text=f"{text} {core.when(t).removeprefix('오늘 ')}", value=name, variable=picked,
                                command=lambda t=t: self.set_start(t)).pack(side="left", padx=(0, self.px(8)))
        self.picked = picked                # 변수가 먼저 사라지면 선택 표시가 풀린다

        if self.open_:
            self.notice(page, ", ".join(core.APPS[x] for x in self.open_) + ": 켜져 있어 로그인과 기록을 아직 못 봤어요",
                        "닫고 마저 검사", self.close_and_search)
        if not self.start_found:
            self.notice(page, "시작 시각을 자동으로 찾지 못해 1시간 전으로 넣었어요. '시간 정하기'로 바꿔주세요")
        elif time.time() - self.start > 24 * 3600:
            self.notice(page, "시작 시각이 하루보다 전이라 앞사람 흔적이 섞였을 수 있어요. '시간 정하기'로 바꿔주세요")
        elif "깨움" in self.points and self.start < self.points["깨움"] - 1:
            self.notice(page, "켜져 있던 PC를 깨워서 쓰기 시작했다면 '절전 해제'를 고르세요. 앞사람 흔적이 섞이지 않아요")
        if core.until_of(self.start) < core.FOREVER:
            self.notice(page, "클립보드나 실행 기록처럼 시각이 안 남는 것은 시간과 상관없이 보여요. 체크를 확인해주세요")
        if problems:
            self.notice(page, "검사 못 한 부분: " + " / ".join(problems[:4]))

        tools = ttk.Frame(page)
        tools.pack(fill="x", pady=(0, self.px(6)))
        self.combos = {}
        for name, title, options in (("kind_", "종류", GROUPS), ("state_", "상태", STATES)):
            self.label(tools, title).pack(side="left", padx=(0, self.px(4)))
            box = ttk.Combobox(tools, state="readonly", width=16)
            box.pack(side="left", padx=(0, self.px(14)))
            box.bind("<<ComboboxSelected>>", lambda e, n=name, b=box, o=options: (
                b.selection_clear(), self.filter(n, o[b.current()][0])))
            self.combos[name] = box, options
        ttk.Button(tools, text="선택 해제", command=lambda: self.select(False)).pack(side="right")
        ttk.Button(tools, text="전체 선택", command=lambda: self.select(True)).pack(side="right", padx=self.px(6))

        foot = ttk.Frame(page)
        foot.pack(side="bottom", fill="x", pady=(self.px(8), 0))
        self.go = ttk.Button(foot, text="", style="Go.TButton", command=self.confirm)
        self.go.pack(side="right")
        self.hidden = self.label(foot, "", 10, SUB)
        self.hidden.pack(side="left")

        more = tk.Frame(page, bg="#FFFFFF", height=self.px(88), highlightthickness=1, highlightbackground="#D0D0D0")
        more.pack(side="bottom", fill="x", pady=(self.px(8), 0))
        more.pack_propagate(False)
        self.detail_name = tk.Label(more, bg="#FFFFFF", fg=INK, anchor="w", font=(FONT, 10, "bold"))
        self.detail_name.pack(fill="x", padx=self.px(12), pady=(self.px(8), 0))
        self.detail = tk.Label(more, bg="#FFFFFF", fg="#3C3C3C", anchor="nw", justify="left", font=(FONT, 10))
        self.detail.pack(fill="both", expand=True, padx=self.px(12), pady=(self.px(2), self.px(4)))
        self.detail.bind("<Configure>", lambda e: self.detail.config(wraplength=max(self.px(200), e.width - self.px(8))))

        self.table = self.make_table(page, (("level", "상태", 64, False), ("by", "판단", 56, False),
                                            ("why", "이유", 400, True)), "지울 항목", 320)
        if not any(i.action == "file" for i in items):        # 파일이 없으면 빈 칸을 보여주지 않는다
            self.table.config(displaycolumns=("level", "why"))
        self.table.tag_configure(core.KEEP, foreground=SUB)
        self.table.tag_configure("group", font=(FONT, 10, "bold"))
        self.table.bind("<Button-1>", self.click)
        self.table.bind("<Double-1>", self.double)
        self.table.bind("<space>", self.space)
        self.table.bind("<<TreeviewSelect>>", self.describe)
        self.fitted = None
        self.table.bind("<Configure>", lambda e: self.after_idle(self.fit))
        self.table.bind("<ButtonRelease-1>", lambda e: self.after_idle(self.fit))      # 칸 너비를 바꿨을 때
        self.fill()

    def make_table(self, page, columns, first, width):
        wrap = ttk.Frame(page)
        wrap.pack(fill="both", expand=True)
        table = ttk.Treeview(wrap, columns=[c[0] for c in columns], show="tree headings", selectmode="browse")
        table.heading("#0", text=first, anchor="w")
        table.column("#0", width=self.px(width), stretch=False)
        for name, text, size, stretch in columns:
            table.heading(name, text=text, anchor="w")
            table.column(name, width=self.px(size), stretch=stretch)
        bar = ttk.Scrollbar(wrap, command=table.yview)
        table.config(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        table.pack(side="left", fill="both", expand=True)
        return table

    def filter(self, name, value):
        setattr(self, name, value)
        self.fill()

    def fill(self):
        """필터에 맞는 항목만 다시 그린다."""
        self.table.delete(*self.table.get_children())
        self.shown = visible(self.items, self.kind_, self.state_)
        self.lines = {}
        order = [core.HIGH, core.MID, core.ASK, core.KEEP]
        for group, name in GROUPS[1:]:
            rows = sorted((i for i in self.shown if i.group == group), key=lambda i: order.index(i.level))
            if rows:
                parent = self.table.insert("", "end", text=f"{name} ({len(rows)})", open=True, tags=("group",))
                for it in rows:
                    by = ("AI" if it.by_ai else "규칙") if it.action == "file" else ""
                    line = self.table.insert(parent, "end", text=" " + it.title, image=self.marks[bool(it.checked), it.level],
                                             values=(it.level, by, first_sentence(it.reason)), tags=(it.level,))
                    self.lines[line] = it
        if self.lines:
            first = next(iter(self.lines))
            self.table.selection_set(first)
            self.table.focus(first)
        else:
            self.detail_name.config(text="")
            self.detail.config(text="이 조건에 맞는 항목이 없어요" if self.items else "남은 흔적이 없어요. 가셔도 돼요.")
        self.fitted = None
        self.fit()
        self.count()

    def fit(self):
        """칸 너비에 맞춰 제목과 이유를 줄인다."""
        if self.view != "results" or not self.table.winfo_exists():
            return
        size = self.table.column("#0", "width"), self.table.column("why", "width")
        if size == self.fitted:
            return
        self.fitted = size
        for line, it in self.lines.items():
            self.table.item(line, text=" " + shorten(it.title, size[0] - self.px(92), self.font.measure))
            self.table.set(line, "why", shorten(first_sentence(it.reason), size[1] - self.px(14), self.font.measure))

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

    def toggle(self, line):
        it = self.lines.get(line)
        if it:
            it.checked = not it.checked
            self.table.item(line, image=self.marks[bool(it.checked), it.level])
            self.count()

    def click(self, event):
        """체크 상자를 누르면 바로 바뀌고, 줄을 누르면 설명만 보인다."""
        if "image" in str(self.table.identify_element(event.x, event.y)):
            self.toggle(self.table.identify_row(event.y))

    def double(self, event):
        line = self.table.identify_row(event.y)
        if line in self.lines:
            self.toggle(line)
            return "break"

    def space(self, _=None):
        for line in self.table.selection():
            self.toggle(line)
        return "break"

    def describe(self, _=None):
        it = next((self.lines[x] for x in self.table.selection() if x in self.lines), None)
        if it:
            note = f"{'AI' if it.by_ai else '규칙'} 판단: {it.data['kind']}. " if it.action == "file" else ""
            self.detail_name.config(text=it.title)
            self.detail.config(text=note + it.reason)

    def count(self):
        n = sum(i.checked for i in self.items)
        self.go.config(text=f"선택한 {n}개 정리" if n else "선택한 것이 없어요", state="normal" if n else "disabled")
        # 필터로 가려진 것도 체크돼 있으면 지워진다. 모르고 지우지 않게 알려준다
        ids = {i.id for i in self.shown}
        away = sum(i.checked and i.id not in ids for i in self.items)
        self.hidden.config(text=f"전체 {len(self.items)}개 중 {n}개 선택"
                           + (f" (지금 안 보이는 {away}개 포함)" if away else ""))
        for name, (box, options) in self.combos.items():
            totals = [len(visible(self.items, v, self.state_) if name == "kind_" else visible(self.items, self.kind_, v))
                      for v, _ in options]
            box.config(values=[f"{text} ({total})" for (_, text), total in zip(options, totals)])
            box.current([v for v, _ in options].index(getattr(self, name)))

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
        page.config(padding=(self.px(14), self.px(12)))
        good = not failed and not problems
        self.label(page, "정리 끝, 가셔도 돼요" if good else "확인이 필요한 것이 있어요", 14,
                   GREEN if good else RED, True).pack(anchor="w")
        lines = [f"{len(results)}개 중 {len(results) - len(failed)}개를 지웠고, "
                 + ("다시 검사해서 사라진 것을 확인했어요." if good else "아래 표의 항목은 직접 확인해주세요.")]
        if skipped:
            lines.append(f"체크하지 않은 {skipped}개는 그대로 두었어요.")
        if in_use:
            lines.append(f"다른 프로그램이 쓰고 있는 임시 파일 {in_use}개는 지울 수 없어 남겼어요.")
        self.label(page, "\n".join(lines)).pack(anchor="w", pady=(self.px(4), self.px(10)))
        foot = ttk.Frame(page)
        foot.pack(side="bottom", fill="x", pady=(self.px(10), 0))
        self.label(foot, "이제 PC를 끌까요?" if good else "확인한 뒤에 PC를 꺼주세요", 11, bold=True).pack(side="left")
        ttk.Button(foot, text="끄지 않고 닫기", command=self.destroy).pack(side="right")
        ttk.Button(foot, text="PC 끄기", style="Go.TButton", command=self.shutdown).pack(side="right", padx=self.px(8))
        self.label(page, "중요한 계정은 휴대폰에서 '다른 기기 로그아웃'도 해두면 더 안전해요", 9, SUB).pack(
            side="bottom", anchor="w", pady=(self.px(8), 0))
        table = self.make_table(page, (("why", "내용", 420, True),), "항목", 400)
        table.tag_configure("bad", foreground=RED)
        bad = dict(failed)
        for title, why in failed + [("검사", p) for p in problems]:
            table.insert("", "end", text=title, values=(why,), tags=("bad",))
        for it, _ in results:
            if it.title not in bad:
                table.insert("", "end", text=it.title, values=("지움",))
        self.status.config(text="정리 끝" if good else "확인 필요")

    def shutdown(self):
        if sys.platform == "win32" and messagebox.askyesno("PC 끄기", "PC를 끌까요?"):
            subprocess.run(["shutdown", "/s", "/t", "0"], creationflags=0x08000000)


if __name__ == "__main__":
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Checkout.App")   # 작업 표시줄 로고
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    App().mainloop()
