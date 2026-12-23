"""체크아웃 - 화면. 켜면 바로 이 PC를 검사한다. 검사만으로는 아무것도 지우지 않는다."""
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import messagebox, ttk

import accounts
import ai
import core
import logo

BRAND, BRAND_D, PALE = "#B3202E", "#8C1623", "#F8D9DB"      # 로고와 발표 자료의 빨강
NIGHT, OK = "#0F1C24", "#1E7A46"                            # 검사 화면 바탕, 정리가 끝났을 때
INK, SUB, LINE, BG, CARD = "#0F1C24", "#4A5560", "#DDD8D2", "#F6F5F0", "#FFFFFF"
LEVELS = {core.HIGH: ("#B3202E", "#FBE9E7"), core.MID: ("#8A5A00", "#FCF1DC"),
          core.ASK: ("#1F5AA6", "#E6EFFA"), core.KEEP: (SUB, "#EDF0EE")}
FONT = "Malgun Gothic" if sys.platform == "win32" else "Noto Sans CJK KR"
APP_DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent


class Button(tk.Label):
    """색이 확실히 나오는 납작한 버튼. 마우스와 키보드(Tab, Enter, Space) 둘 다 된다."""

    def __init__(self, parent, text, command, size=11, main=True, padx=22, pady=11):
        self.colors = (BRAND, BRAND_D, "#FFFFFF") if main else (CARD, PALE, INK)
        super().__init__(parent, text=text, font=(FONT, size, "bold"), bg=self.colors[0],
                         fg=self.colors[2], padx=padx, pady=pady, cursor="hand2", takefocus=1,
                         highlightthickness=2, highlightbackground=BRAND if main else LINE,
                         highlightcolor=INK)
        self.command, self.enabled = command, True
        self.bind("<Button-1>", self.press)
        self.bind("<Return>", self.press)
        self.bind("<space>", self.press)
        self.bind("<Enter>", lambda e: self.enabled and self.config(bg=self.colors[1]))
        self.bind("<Leave>", lambda e: self.enabled and self.config(bg=self.colors[0]))

    def press(self, _=None):
        if self.enabled:
            self.command()
        return "break"

    def enable(self, on):
        self.enabled = on
        self.config(bg=self.colors[0] if on else "#A9B5AD", cursor="hand2" if on else "arrow",
                    highlightbackground=self.colors[0] if on else "#A9B5AD")


class Chip(tk.Label):
    """누르면 켜지는 필터 단추."""

    def __init__(self, parent, text, command, padx, pady):
        super().__init__(parent, text=text, font=(FONT, 10, "bold"), padx=padx, pady=pady, cursor="hand2",
                         takefocus=1, highlightthickness=1, highlightcolor=INK)
        for key in ("<Button-1>", "<Return>", "<space>"):
            self.bind(key, lambda e: (command(), "break")[1])

    def show(self, text, on):
        self.config(text=text, bg=INK if on else CARD, fg="#FFFFFF" if on else INK,
                    highlightbackground=INK if on else LINE)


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
        self.configure(bg=BG)
        self.pics = {}
        self.iconphoto(True, *(self.picture(n) for n in (192, 64, 48, 32)))
        w, h = self.px(880), min(self.px(760), self.winfo_screenheight() - self.px(80))
        self.geometry(f"{w}x{h}")
        self.minsize(self.px(720), self.px(600))
        self.busy, self.jobs = False, queue.Queue()
        self.config_ai = ai.load_config(APP_DIR)
        self.use_ai = True                  # 검사 화면에서 알려주고, 그 자리에서 끌 수 있다
        self.env, self.start, self.start_found = None, None, True
        self.points = {}                    # 켠 시각, 로그인, 절전에서 깬 시각
        self.open_ = []                     # 켜져 있어서 이번에 건너뛴 브라우저
        self.body = None
        self.bind_all("<MouseWheel>", self.wheel)
        self.after(80, self.poll)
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

    def page(self):
        if self.body:
            self.body.destroy()
        self.canvas = None
        self.body = tk.Frame(self, bg=BG)
        self.body.pack(fill="both", expand=True)
        bar = tk.Frame(self.body, bg=CARD)
        bar.pack(fill="x")
        tk.Label(bar, image=self.picture(self.px(32)), bg=CARD).pack(
            side="left", padx=(self.px(24), self.px(10)), pady=self.px(10))
        self.label(bar, "체크아웃", 14, bold=True).pack(side="left")
        self.label(bar, "체크한 것만 지워요", 10, SUB).pack(side="right", padx=self.px(24))
        tk.Frame(self.body, bg=LINE, height=1).pack(fill="x")
        return self.body

    def label(self, parent, text, size=11, color=INK, bold=False, **kw):
        return tk.Label(parent, text=text, bg=kw.pop("bg", parent["bg"]), fg=color, justify="left",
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

    def wheel(self, event):
        if self.canvas and self.canvas.yview() != (0.0, 1.0):
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    # ------------------------------------------------ 1. 켜자마자 검사

    def failed(self):
        box = tk.Frame(self.page(), bg=BG)
        box.place(relx=0.5, rely=0.5, anchor="center")
        self.label(box, "검사를 끝내지 못했어요", 22, bold=True).pack(pady=self.px(16))
        Button(box, "다시 검사하기", lambda: self.search([]), 13).pack()

    def outside(self):
        """파일 정보를 이 PC 밖으로 보내게 되는지."""
        return bool(self.use_ai and self.config_ai and not ai.is_local(self.config_ai))

    def search(self, close):
        """close에 있는 프로그램만 닫고 검사한다. 켜져 있는 브라우저는 마음대로 닫지 않고 건너뛴다."""
        if self.busy:
            return
        self.waiting("이 PC에 남은 흔적을 찾고 있어요", "찾기만 하고, 지우는 것은 직접 고른 뒤에 해요")
        if self.outside():
            note = self.label(self.wait_box, "파일이 무엇인지 알아보려고 파일 이름과, 개인정보를 가린 내용 일부를\n"
                              "외부 AI(Google)로 보내요. 가리기가 놓치는 내용이 있을 수 있어요.", 10, "#C9C1C0")
            note.config(justify="center")
            note.pack(pady=(self.px(18), self.px(8)))

            def stop():
                self.use_ai = False
                note.config(text="AI 없이 기본 규칙으로 판단할게요. 밖으로 보내지 않아요.")
                button.destroy()
            button = Button(self.wait_box, "AI 없이 검사하기", stop, 10, main=False, padx=self.px(14), pady=self.px(6))
            button.pack()
        shown = time.time()

        def job():
            if self.start is None:
                self.points = core.start_points()
                self.start, self.start_found = core.session_start_info(self.points)
            left = core.close_apps(close)
            self.env = core.real_env()
            self.open_ = [x for x in core.running_apps(self.env) if x != "KakaoTalk.exe"]
            items, problems = core.scan(self.env, self.start, APP_DIR, [core.APPS[x] for x in self.open_])
            problems += [f"{core.APPS[x]}: 프로그램이 닫히지 않았어요. 직접 닫고 다시 검사해주세요" for x in left]
            while self.outside() and time.time() - shown < 4:      # 안내를 읽고 끌 시간을 준 뒤에만 보낸다
                time.sleep(0.1)
            sends = self.use_ai
            status = ai.judge(items, self.config_ai if sends else None)
            if not sends:
                status = "이 PC 안에서 기본 규칙으로 판단했어요 (밖으로 보낸 것 없음)"
            return items, problems, status
        self.work(job, self.results)

    def close_and_search(self):
        names = ", ".join(core.APPS[x] for x in self.open_)
        if messagebox.askokcancel("브라우저를 닫을게요", f"{names}: 닫고 마저 검사해요.\n"
                                  "작성 중인 글이 있다면 먼저 저장하세요."):
            self.search(self.open_)

    def change_start(self):
        """몇 시부터 몇 시까지 썼는지 고르는 창."""
        if self.busy:
            return
        win = tk.Toplevel(self, bg=CARD)
        win.title("내가 쓴 시간")
        win.resizable(False, False)
        win.transient(self)
        self.label(win, "몇 시부터 몇 시까지 쓰셨어요?", 14, INK, True).pack(anchor="w", padx=self.px(24), pady=(self.px(20), 0))
        self.label(win, "이 시간에 생긴 것만 찾아서 지워요", 10, SUB).pack(anchor="w", padx=self.px(24))
        begin, now = datetime.fromtimestamp(self.start), datetime.now()
        to_now = core.until_of(self.start) == core.FOREVER
        end = now if to_now else datetime.fromtimestamp(self.start.until)
        days = [(now - timedelta(days=n)).date() for n in range(8)]
        names = [("오늘", "어제")[n] if n < 2 else d.strftime("%m-%d") for n, d in enumerate(days)]
        row = tk.Frame(win, bg=CARD)
        row.pack(padx=self.px(24), pady=self.px(16))
        day = ttk.Combobox(row, values=names, width=6, state="readonly", font=(FONT, 12))
        day.current(days.index(begin.date()) if begin.date() in days else 0)
        day.pack(side="left", padx=(0, self.px(10)))
        boxes = []
        for text, value, top in (("", begin.hour, 23), (":", begin.minute, 59), ("부터   ", end.hour, 23), (":", end.minute, 59)):
            self.label(row, text, 12).pack(side="left", padx=self.px(3))
            box = tk.Spinbox(row, from_=0, to=top, width=3, format="%02.0f", wrap=True, font=(FONT, 14), justify="center")
            box.delete(0, "end")
            box.insert(0, f"{value:02d}")
            box.pack(side="left")
            boxes.append(box)
        self.label(row, "까지", 12).pack(side="left", padx=self.px(3))
        still = tk.BooleanVar(win, to_now)

        def lock():
            for box in boxes[2:]:
                box.config(state="disabled" if still.get() else "normal")
        tk.Checkbutton(win, text="지금까지 (아직 쓰는 중)", variable=still, command=lock, bg=CARD, activebackground=CARD,
                       font=(FONT, 11)).pack(anchor="w", padx=self.px(20))
        lock()
        error = self.label(win, "", 10, LEVELS[core.HIGH][0])
        error.pack(anchor="w", padx=self.px(24))

        def done():
            try:
                a, b, c, d = (int(x.get()) for x in boxes)
                span = make_span(days[day.current()], (a, b), None if still.get() else (c, d), datetime.now())
            except ValueError as e:
                error.config(text=str(e) if "요" in str(e) else "시각을 숫자로 적어주세요")
                return
            win.destroy()
            self.set_start(span)
        foot = tk.Frame(win, bg=CARD)
        foot.pack(fill="x", padx=self.px(24), pady=self.px(18))
        Button(foot, "이 시간으로 검사", done, 12, padx=self.px(20)).pack(side="right")
        Button(foot, "취소", win.destroy, 11, main=False).pack(side="right", padx=self.px(8))
        win.grab_set()
        return win, boxes, still, done

    def set_start(self, t):
        if self.busy or same_span(t, self.start):
            return
        self.start, self.start_found = t, True
        self.search([])

    def waiting(self, title, sub):
        hero = tk.Frame(self.page(), bg=NIGHT)
        hero.pack(fill="both", expand=True)
        box = self.wait_box = tk.Frame(hero, bg=NIGHT)
        box.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(box, image=self.picture(self.px(128)), bg=NIGHT).pack(pady=(0, self.px(20)))
        self.label(box, title, 24, "#FFFFFF", True).pack()
        self.label(box, sub, 12, "#C9C1C0").pack(pady=self.px(8))
        track = tk.Canvas(box, width=self.px(300), height=self.px(6), bg="#2A4250", highlightthickness=0)
        track.pack(pady=self.px(14))
        block = track.create_rectangle(0, 0, self.px(80), self.px(6), fill="#EC5A5F", width=0)

        def move(x=0):                      # 멈춘 것이 아니라는 표시
            if track.winfo_exists():
                track.coords(block, x, 0, x + self.px(80), self.px(6))
                track.after(30, move, x + self.px(5) if x < self.px(300) else -self.px(80))
        move()

    # ------------------------------------------------ 2. 결과 화면

    def results(self, found):
        items, problems, status = found
        self.items, self.problems = items, problems
        self.kind_, self.state_ = "", ""
        page = self.page()
        pad = self.px(24)
        head = tk.Frame(page, bg=BG)
        head.pack(fill="x", padx=pad, pady=(self.px(16), self.px(8)))
        self.label(head, f"흔적 {len(items)}개를 찾았어요" if items else "남은 흔적이 없어요",
                   22, bold=True).pack(anchor="w")
        self.label(head, f"{status}. 체크한 것만 지워요.", 10, SUB).pack(anchor="w")
        line = tk.Frame(head, bg=BG)
        line.pack(anchor="w", pady=(self.px(4), 0))
        self.label(line, span_text(self.start) + "에 생긴 것만 찾았어요", 10, INK, True).pack(
            side="left", padx=(0, self.px(10)))
        for name, text in STARTS:
            if name in self.points:
                t = self.points[name]
                chip = Chip(line, "", lambda t=t: self.set_start(t), self.px(9), self.px(2))
                chip.show(f"{text} {core.when(t).removeprefix('오늘 ')}", same_span(t, self.start))
                chip.pack(side="left", padx=(0, self.px(5)))
        Button(line, "시간 정하기", self.change_start, 9, main=False, padx=self.px(9), pady=self.px(1)).pack(side="left")
        if core.until_of(self.start) < core.FOREVER:
            self.label(head, "클립보드나 실행 기록처럼 시각이 안 남는 것은 시간과 상관없이 보여요. 체크를 확인해주세요", 10,
                       SUB).pack(anchor="w", pady=(self.px(3), 0))
        if "깨움" in self.points and self.start < self.points["깨움"] - 1:
            self.label(head, "켜져 있던 PC를 깨워서 쓰기 시작했다면 '절전 해제'를 고르세요. 앞사람 흔적이 섞이지 않아요", 10,
                       SUB).pack(anchor="w", pady=(self.px(3), 0))
        if not self.start_found:
            self.label(head, "시작 시각을 자동으로 찾지 못해 1시간 전으로 넣었어요. '시간 정하기'로 바꿔주세요", 10,
                       LEVELS[core.HIGH][0]).pack(anchor="w")
        elif time.time() - self.start > 24 * 3600:
            self.label(head, "시작 시각이 하루보다 전이라 앞사람 흔적이 섞였을 수 있어요. '시간 정하기'로 바꿔주세요", 10,
                       LEVELS[core.HIGH][0]).pack(anchor="w")
        if self.open_:
            warn = tk.Frame(head, bg=PALE)
            warn.pack(fill="x", pady=(self.px(8), 0))
            self.label(warn, ", ".join(core.APPS[x] for x in self.open_) + ": 켜져 있어 로그인과 기록을 아직 못 봤어요",
                       11, BRAND_D, True).pack(side="left", padx=self.px(14), pady=self.px(8))
            Button(warn, "닫고 마저 검사하기", self.close_and_search, 10, padx=self.px(14), pady=self.px(4)).pack(
                side="right", padx=self.px(10), pady=self.px(6))
        for p in problems:
            self.label(head, "검사 못 한 부분: " + p, 10, LEVELS[core.HIGH][0],
                       wraplength=self.px(760)).pack(anchor="w")

        foot = tk.Frame(page, bg=CARD, highlightthickness=1, highlightbackground=LINE)
        foot.pack(side="bottom", fill="x")
        self.go = Button(foot, "", self.confirm, 13, padx=self.px(26))
        self.go.pack(side="right", padx=pad, pady=self.px(12))
        Button(foot, "다시 검사", lambda: self.search([]), 11, main=False).pack(side="left", padx=pad)
        self.hidden = self.label(foot, "", 10, SUB)
        self.hidden.pack(side="right")

        self.chips = []
        if items:
            tools = tk.Frame(page, bg=BG)
            tools.pack(fill="x", padx=pad)
            for line, (options, name) in enumerate(((GROUPS, "kind_"), (STATES, "state_"))):
                row = tk.Frame(tools, bg=BG)
                row.pack(fill="x", pady=self.px(3))
                for value, text in options:
                    chip = Chip(row, text, lambda n=name, v=value: self.filter(n, v), self.px(12), self.px(5))
                    chip.pack(side="left", padx=(0, self.px(6)))
                    self.chips.append((chip, name, value, text))
                if line == 0:
                    for text, on in (("선택 해제", False), ("전체 선택", True)):
                        Button(row, text, lambda v=on: self.select(v), 10, main=False,
                               padx=self.px(12), pady=self.px(4)).pack(side="right", padx=(self.px(6), 0))

        wrap = tk.Frame(page, bg=BG)
        wrap.pack(fill="both", expand=True, padx=(pad, self.px(8)), pady=(self.px(6), 0))
        self.canvas = tk.Canvas(wrap, bg=BG, highlightthickness=0, yscrollincrement=self.px(30))
        bar = tk.Scrollbar(wrap, command=self.canvas.yview)
        self.canvas.config(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.list = tk.Frame(self.canvas, bg=BG)
        win = self.canvas.create_window(0, 0, window=self.list, anchor="nw")
        self.list.bind("<Configure>", lambda e: self.canvas.config(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig(win, width=e.width - self.px(8)))
        self.fill()

    def filter(self, name, value):
        setattr(self, name, value)
        self.fill()

    def fill(self):
        """필터에 맞는 항목만 다시 그린다."""
        for w in self.list.winfo_children():
            w.destroy()
        self.shown = visible(self.items, self.kind_, self.state_)
        order = [core.HIGH, core.MID, core.ASK, core.KEEP]
        for group, name in GROUPS[1:]:
            rows = sorted((i for i in self.shown if i.group == group), key=lambda i: order.index(i.level))
            if rows:
                self.label(self.list, f"{name}  {len(rows)}", 11, SUB, True).pack(
                    anchor="w", pady=(self.px(10), self.px(4)))
            for it in rows:
                self.row(self.list, it)
        if self.items and not self.shown:
            self.label(self.list, "이 조건에 맞는 항목이 없어요", 12, SUB).pack(pady=self.px(50))
        self.canvas.yview_moveto(0)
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

    def row(self, parent, it):
        fg, bg = LEVELS[it.level]
        f = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=LINE,
                     highlightcolor=BRAND, takefocus=1, cursor="hand2")
        f.pack(fill="x", pady=self.px(3))
        tk.Frame(f, bg=fg, width=self.px(4)).pack(side="left", fill="y")
        n = self.px(22)
        box = tk.Canvas(f, width=n, height=n, bg=CARD, highlightthickness=0)
        box.pack(side="left", padx=self.px(14))
        tk.Label(f, text=it.level, fg=fg, bg=bg, font=(FONT, 10, "bold"),
                 padx=self.px(10), pady=self.px(3)).pack(side="right", padx=self.px(14))
        text = tk.Frame(f, bg=CARD)
        text.pack(side="left", fill="x", expand=True, pady=self.px(9))
        name = it.title if len(it.title) <= 48 else it.title[:30] + "…" + it.title[-15:]
        self.label(text, name, 12, bold=True).pack(anchor="w")
        note = it.reason
        if it.action == "file":
            note = f"{'AI 판단' if it.by_ai else '규칙 판단'} · {it.data['kind']} · {note}"
        why = self.label(text, note, 10, SUB, wraplength=self.px(600))
        why.pack(anchor="w")
        text.bind("<Configure>", lambda e: why.config(wraplength=max(self.px(200), e.width - self.px(4))))

        def draw():
            box.delete("all")
            box.create_rectangle(1, 1, n - 2, n - 2, width=2, outline=BRAND if it.checked else "#8B978F",
                                 fill=BRAND if it.checked else CARD)
            if it.checked:
                box.create_line(n * .24, n * .52, n * .43, n * .71, n * .76, n * .30,
                                fill="#FFFFFF", width=max(2, self.px(3)))

        def toggle(_=None):
            it.checked = not it.checked
            draw()
            self.count()
            return "break"
        for w in (f, box, text, *text.winfo_children(), *f.winfo_children()):
            w.bind("<Button-1>", toggle)
        f.bind("<space>", toggle)
        draw()

    def count(self):
        n = sum(i.checked for i in self.items)
        self.go.config(text=f"{n}개 싹 정리하기" if n else "선택한 것이 없어요")
        self.go.enable(n > 0)
        # 필터로 가려진 것도 체크돼 있으면 지워진다. 모르고 지우지 않게 알려준다
        ids = {i.id for i in self.shown}
        away = sum(i.checked and i.id not in ids for i in self.items)
        self.hidden.config(text=f"지금 안 보이는 {away}개도 체크돼 있어요" if away else "")
        for chip, name, value, text in self.chips:
            total = len(visible(self.items, value, self.state_) if name == "kind_"
                        else visible(self.items, self.kind_, value))
            chip.show(f"{text} {total}", getattr(self, name) == value)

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
            again, problems = core.scan(self.env, self.start, APP_DIR)
            problems += [f"{names[x]}: 프로그램이 닫히지 않았어요" for x in left]
            return results, core.failures(results, again), problems
        self.work(job, self.finish)

    def finish(self, result):
        results, (failed, in_use), problems = result
        skipped = sum(not i.checked for i in self.items)
        page = self.page()
        box = tk.Frame(page, bg=BG)
        box.place(relx=0.5, rely=0.5, anchor="center")
        good = not failed and not problems
        if good:
            tk.Label(box, image=self.picture(self.px(96)), bg=BG).pack(pady=(0, self.px(14)))
        self.label(box, "정리 끝, 가셔도 돼요" if good else "확인이 필요한 것이 있어요", 26,
                   OK if good else LEVELS[core.HIGH][0], True).pack()
        self.label(box, f"{len(results)}개 중 {len(results) - len(failed)}개를 지웠고, "
                        + ("다시 검사해서 사라진 것을 확인했어요" if good else "아래 항목은 직접 확인해주세요"),
                   12).pack(pady=(self.px(8), 0))
        if skipped:
            self.label(box, f"체크하지 않은 {skipped}개는 그대로 두었어요", 11, SUB).pack(pady=self.px(4))
        if in_use:
            self.label(box, f"다른 프로그램이 쓰고 있는 임시 파일 {in_use}개는 지울 수 없어 남겼어요",
                       11, SUB).pack(pady=self.px(4))
        for title, why in (failed + [("검사", p) for p in problems])[:6]:
            self.label(box, f"{title}: {why}", 10, LEVELS[core.HIGH][0],
                       wraplength=self.px(620)).pack(pady=self.px(2))
        tip = tk.Frame(box, bg=PALE)
        tip.pack(pady=self.px(24))
        self.label(tip, "중요한 계정은 휴대폰에서 '다른 기기 로그아웃'도 해두면 더 안전해요", 11).pack(
            padx=self.px(20), pady=self.px(12))
        self.label(box, "이제 PC를 끌까요?" if good else "확인한 뒤에 PC를 꺼주세요", 16, bold=True).pack(
            pady=(0, self.px(12)))
        row = tk.Frame(box, bg=BG)
        row.pack()
        Button(row, "PC 끄기", self.shutdown, 13, main=good).pack(side="left", padx=self.px(6))
        Button(row, "다시 검사", lambda: self.search([]), 13, main=False).pack(side="left", padx=self.px(6))
        Button(row, "끄지 않고 닫기", self.destroy, 13, main=False).pack(side="left", padx=self.px(6))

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
