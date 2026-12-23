"""체크아웃 - 화면. 켜면 바로 이 PC를 검사한다. 검사만으로는 아무것도 지우지 않는다."""
import queue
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

BLUE, RED, GREEN, SUB, NOTE = "#0067C0", "#B3202E", "#0F7B0F", "#5A5A5A", "#FFF4CE"
COLORS = {core.HIGH: RED, core.MID: "#7A4B00", core.ASK: "#1F5AA6", core.KEEP: SUB}
FONT = "Malgun Gothic" if sys.platform == "win32" else "Noto Sans CJK KR"
FROZEN = getattr(sys, "frozen", False)
APP_DIR = Path(sys.executable if FROZEN else __file__).resolve().parent
OWN = Path(sys.executable).resolve() if FROZEN else APP_DIR     # 검사에서 뺄 우리 프로그램


STARTS = [("켬", "PC 켬"), ("로그인", "로그인"), ("깨움", "절전 해제")]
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


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.s = max(1.0, self.winfo_fpixels("1i") / 96)
        self.title("체크아웃")
        self.pics = {}
        self.iconphoto(True, *(self.picture(n) for n in (192, 64, 48, 32)))
        w, h = self.px(940), min(self.px(680), self.winfo_screenheight() - self.px(80))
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
        self.view, self.note, self.body, self.sent = "", None, None, False
        self.bars()
        self.after(80, self.poll)
        self.sleeping = "--startup" in sys.argv
        if self.sleeping:                   # 자동 실행: 작업 표시줄에서 기다리다가 창을 열면 검사한다
            self.waiting("체크아웃이 켜져 있어요", "자리를 뜰 때 이 창을 열면 바로 검사해요", moving=False)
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
        style = ttk.Style(self)
        style.configure("Treeview", rowheight=self.px(28))
        style.configure("Go.TButton", font=(FONT, 11, "bold"), padding=(self.px(16), self.px(5)))
        self.face = style.lookup("TFrame", "background") or "#F0F0F0"
        self.checks = {on: self.check_image(on) for on in (False, True)}

    def check_image(self, on):
        """표에 넣을 체크 상자 그림."""
        n = self.px(16)
        pic = tk.PhotoImage(master=self, width=n, height=n)
        points = ((n * .22, n * .52), (n * .42, n * .72), (n * .78, n * .28))

        def near(x, y):
            best = n
            for (ax, ay), (bx, by) in zip(points, points[1:]):
                dx, dy = bx - ax, by - ay
                t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
                best = min(best, ((x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2) ** .5)
            return best
        for y in range(n):
            line = []
            for x in range(n):
                edge = x in (0, n - 1) or y in (0, n - 1)
                if on:
                    line.append("#FFFFFF" if near(x + .5, y + .5) < max(1, n * .075) else BLUE)
                else:
                    line.append("#7A7A7A" if edge else "#FFFFFF")
            pic.put("{" + " ".join(line) + "}", to=(0, y))
        return pic

    def bars(self):
        """위쪽 도구 모음과 아래쪽 상태 표시줄. 화면이 바뀌어도 그대로 있다."""
        tools = ttk.Frame(self, padding=(self.px(10), self.px(7)))
        tools.pack(side="top", fill="x")
        ttk.Button(tools, text="다시 검사", command=lambda: self.search([])).pack(side="left")
        ttk.Button(tools, text="시간 정하기...", command=self.change_start).pack(side="left", padx=self.px(6))
        self.auto_switch = self.switch(tools, "로그인할 때 자동 실행", self.toggle_auto)
        self.auto_switch(startup.is_on())
        self.ai_switch = self.switch(tools, "AI 판단", self.toggle_ai)
        self.ai_switch(self.use_ai)
        ttk.Separator(self).pack(side="top", fill="x")
        foot = ttk.Frame(self, padding=(self.px(10), self.px(3)))
        foot.pack(side="bottom", fill="x")
        self.status = ttk.Label(foot, text="", foreground=SUB)
        self.status.pack(side="left")
        ttk.Label(foot, text="체크한 것만 지워요", foreground=SUB).pack(side="right")
        ttk.Separator(self).pack(side="bottom", fill="x")

    def switch(self, parent, text, command):
        """켜고 끄는 단추. 돌려주는 함수에 True/False를 넣으면 모양이 바뀐다."""
        w, h = self.px(38), self.px(20)
        box = ttk.Frame(parent)
        box.pack(side="right", padx=(self.px(18), 0))
        word = ttk.Label(box, text=text)
        word.pack(side="left", padx=(0, self.px(6)))
        pic = tk.Canvas(box, width=w, height=h, bg=self.face, highlightthickness=1, highlightbackground=self.face,
                        highlightcolor=BLUE, takefocus=1, cursor="hand2")
        pic.pack(side="left")
        state = ttk.Label(box, text="", width=3)
        state.pack(side="left", padx=(self.px(4), 0))

        def show(on):
            pic.delete("all")
            fill, r = BLUE if on else "#8A8A8A", h - 2
            pic.create_oval(1, 1, 1 + r, 1 + r, fill=fill, width=0)
            pic.create_oval(w - 1 - r, 1, w - 1, 1 + r, fill=fill, width=0)
            pic.create_rectangle(1 + r / 2, 1, w - 1 - r / 2, 1 + r, fill=fill, width=0)
            x, gap = (w - 1 - r if on else 1), self.px(4)
            pic.create_oval(x + gap, 1 + gap, x + r - gap, 1 + r - gap, fill="#FFFFFF", width=0)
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
        self.waiting("이 PC에 남은 흔적을 찾고 있어요", "찾기만 하고, 지우는 것은 직접 고른 뒤에 해요")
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
            items, problems = core.scan(self.env, self.start, OWN, [core.APPS[x] for x in self.open_])
            problems += [f"{core.APPS[x]}: 프로그램이 닫히지 않았어요. 직접 닫고 다시 검사해주세요" for x in left]
            while self.outside() and time.time() - shown < 3:      # 안내를 읽고 끌 시간을 준 뒤에만 보낸다
                time.sleep(0.1)
            sends = self.use_ai
            self.sent = self.outside()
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

    def waiting(self, title, sub, moving=True):
        self.view = "waiting"
        box = self.wait_box = ttk.Frame(self.page())
        box.place(relx=0.5, rely=0.42, anchor="center")
        self.label(box, title, 12, bold=True).pack(anchor="w")
        self.label(box, sub, 10, SUB).pack(anchor="w", pady=(self.px(3), self.px(10)))
        if moving:
            bar = ttk.Progressbar(box, mode="indeterminate", length=self.px(520))
            bar.pack(anchor="w")
            bar.start(15)
        self.status.config(text=title)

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
        self.status.config(text=f"{status} · {len(items)}개 찾음")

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
            box.bind("<<ComboboxSelected>>", lambda e, n=name, b=box, o=options: self.filter(n, o[b.current()][0]))
            self.combos[name] = box, options
        ttk.Button(tools, text="선택 해제", command=lambda: self.select(False)).pack(side="right")
        ttk.Button(tools, text="전체 선택", command=lambda: self.select(True)).pack(side="right", padx=self.px(6))

        foot = ttk.Frame(page)
        foot.pack(side="bottom", fill="x", pady=(self.px(8), 0))
        self.go = ttk.Button(foot, text="", style="Go.TButton", command=self.confirm)
        self.go.pack(side="right")
        self.hidden = self.label(foot, "", 10, SUB)
        self.hidden.pack(side="left")

        more = ttk.LabelFrame(page, text="자세히", height=self.px(92))
        more.pack(side="bottom", fill="x", pady=(self.px(8), 0))
        more.pack_propagate(False)
        self.detail = self.label(more, "", 10)
        self.detail.pack(fill="both", expand=True, padx=self.px(8), pady=self.px(2))
        self.detail.bind("<Configure>", lambda e: self.detail.config(wraplength=max(self.px(200), e.width - self.px(8))))

        self.table = self.make_table(page, (("level", "상태", 80, False), ("by", "판단", 70, False),
                                            ("why", "이유", 400, True)), "지울 항목", 330)
        for level, color in COLORS.items():
            self.table.tag_configure(level, foreground=color)
        self.table.tag_configure("group", font=(FONT, 10, "bold"))
        self.table.bind("<Button-1>", self.click)
        self.table.bind("<Double-1>", self.double)
        self.table.bind("<space>", self.space)
        self.table.bind("<<TreeviewSelect>>", self.describe)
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
                    line = self.table.insert(parent, "end", text="  " + it.title, image=self.checks[bool(it.checked)],
                                             values=(it.level, by, it.reason), tags=(it.level,))
                    self.lines[line] = it
        if self.lines:
            first = next(iter(self.lines))
            self.table.selection_set(first)
            self.table.focus(first)
        else:
            self.detail.config(text="이 조건에 맞는 항목이 없어요" if self.items else "남은 흔적이 없어요. 가셔도 돼요.")
        self.count()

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
            self.table.item(line, image=self.checks[it.checked])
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
            self.detail.config(text=f"{it.title}\n{note}{it.reason}")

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
        self.waiting("정리하고 있어요", "끝나면 다시 검사해요")

        def job():
            names = {**core.APPS, **accounts.needs_closing(chosen)}
            left = core.close_apps(core.running_apps(self.env, names))
            results = core.clean(chosen)
            again, problems = core.scan(self.env, self.start, OWN)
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
