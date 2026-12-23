"""체크아웃 - 화면. 실행: python app.py  (항상 연습 모드로 시작한다)"""
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox

import accounts
import ai
import core
import demo
import logo

BRAND, BRAND_D, PALE = "#B3202E", "#8C1623", "#F8D9DB"      # 로고와 발표 자료의 빨강
NIGHT, OK = "#0F1C24", "#1E7A46"                            # 첫 화면 바탕, 정리가 끝났을 때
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


GROUPS = [("", "전체"), ("로그인", "로그인·인증"), ("브라우저", "기록과 흔적"), ("파일", "파일")]
STATES = [("", "모든 상태"), (core.HIGH, "위험"), (core.MID, "보통"), (core.ASK, "확인 필요"), (core.KEEP, "유지"),
          ("checked", "체크한 것")]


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
        self.demo, self.busy, self.jobs = True, False, queue.Queue()
        self.config_ai = ai.load_config(APP_DIR)
        self.use_ai = True                  # 연습 모드는 가짜 데이터라 켜고 시작한다
        self.real_start, self.start_found = core.session_start_info()
        self.body = None
        self.bind_all("<MouseWheel>", self.wheel)
        self.after(80, self.poll)
        self.home()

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
        text = "연습 모드 · 가짜 데이터" if self.demo else "실제 모드 · 진짜로 지워요"
        fg, bg = (INK, "#E8E5DE") if self.demo else LEVELS[core.HIGH]
        tk.Label(bar, text=text, bg=bg, fg=fg, font=(FONT, 10, "bold"), padx=self.px(12), pady=self.px(5)) \
            .pack(side="right", padx=self.px(24))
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
                    self.home()
                else:
                    done(result)
        except queue.Empty:
            pass
        self.after(80, self.poll)

    def wheel(self, event):
        if self.canvas and self.canvas.yview() != (0.0, 1.0):
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    # ------------------------------------------------ 1. 첫 화면

    def home(self):
        page = self.page()
        hero = tk.Frame(page, bg=NIGHT)
        hero.pack(fill="both", expand=True)
        box = tk.Frame(hero, bg=NIGHT)
        box.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(box, image=self.picture(self.px(96)), bg=NIGHT).pack(pady=(0, self.px(12)))
        self.label(box, "다 쓰셨나요?", 34, "#FFFFFF", True).pack()
        self.label(box, "이 PC에 남은 내 로그인, 기록, 파일을 찾아드릴게요", 13, "#C9C1C0").pack(
            pady=(self.px(4), self.px(28)))
        go = Button(box, "퇴실하기", self.begin, 28, padx=self.px(96), pady=self.px(22))
        go.colors = ("#EC5A5F", "#FF7A7E", NIGHT)
        go.config(bg="#EC5A5F", fg=NIGHT, highlightbackground="#EC5A5F", highlightcolor="#FFFFFF")
        go.pack()
        go.focus_set()
        self.label(box, "찾기  →  직접 체크  →  삭제  →  다시 검사  →  PC 끄기", 11, "#C9C1C0").pack(
            pady=(self.px(24), 0))

        foot = tk.Frame(page, bg=BG)
        foot.pack(fill="x", padx=self.px(24), pady=self.px(20))
        row = tk.Frame(foot, bg=BG)
        row.pack()
        self.label(row, "언제부터 쓰셨어요?", 11, bold=True).pack(side="left")
        start = time.time() - 7200 if self.demo else self.real_start
        self.when = tk.StringVar(value=datetime.fromtimestamp(start).strftime("%m-%d %H:%M"))
        tk.Entry(row, textvariable=self.when, width=12, font=(FONT, 12), justify="center",
                 relief="solid", bd=1, state="disabled" if self.demo else "normal").pack(
            side="left", padx=self.px(10), ipady=self.px(4))
        self.label(row, "이후에 생긴 것만 찾아요", 11, SUB).pack(side="left")
        if not self.demo and not self.start_found:
            self.label(foot, "시작 시각을 자동으로 찾지 못해 1시간 전으로 넣었어요. 직접 고쳐주세요",
                       10, LEVELS[core.HIGH][0]).pack(pady=(self.px(8), 0))

        row = tk.Frame(foot, bg=BG)
        row.pack(pady=(self.px(16), 0))
        if self.config_ai:
            self.ai_button = Button(row, self.ai_text(), self.toggle_ai, 10, main=False,
                                    padx=self.px(14), pady=self.px(6))
            self.ai_button.pack(side="left", padx=self.px(4))
        else:
            self.label(row, "AI 연결 설정이 없어 기본 규칙으로만 판단해요", 10, SUB).pack(
                side="left", padx=self.px(8))
        Button(row, "실제 모드로 바꾸기" if self.demo else "연습 모드로 돌아가기",
               self.switch, 10, main=False, padx=self.px(14), pady=self.px(6)).pack(side="left", padx=self.px(4))

    def ai_text(self):
        if not self.use_ai:
            return "AI 판단 꺼짐 · 파일 정보를 밖으로 보내지 않아요"
        if ai.is_local(self.config_ai):
            return "AI 판단 켜짐 · 이 PC 안의 AI라 밖으로 보내지 않아요"
        return "AI 판단 켜짐 · " + ("가짜 파일 정보만 외부 AI로 보내요" if self.demo
                                else "가린 파일 정보를 외부 AI로 보내요")

    def toggle_ai(self):
        if self.busy:
            return
        self.use_ai = not self.use_ai
        self.ai_button.config(text=self.ai_text())

    def switch(self):
        sends = self.config_ai and not ai.is_local(self.config_ai)
        if self.demo and not messagebox.askyesno(
                "실제 모드로 바꿀까요?",
                "이 PC의 진짜 로그인과 파일을 찾습니다.\n\n"
                "개인 노트북에서는 내 크롬 로그인이 풀릴 수 있어요.\n"
                "지우기 전에는 항상 목록을 먼저 보여드려요."
                + ("\n\n파일 판단을 위해 파일 이름과 개인정보를 가린 내용 일부를 외부 AI로 보냅니다. "
                   "원하지 않으면 다음 화면에서 AI 판단을 끄세요." if sends else ""), default="no"):
            return
        self.demo = not self.demo
        self.use_ai = True                  # 전환할 때 알려주고, 첫 화면에서 언제든 끌 수 있다
        self.home()

    def begin(self):
        if self.busy:
            return
        if self.demo:
            self.env, self.start = demo.make()
            return self.search([])
        try:
            now = datetime.now()
            t = datetime.strptime(f"{now.year}-{self.when.get().strip()}", "%Y-%m-%d %H:%M")
            if t > now:
                t = t.replace(year=now.year - 1)
        except ValueError:
            messagebox.showwarning("시각을 확인해주세요", "12-23 09:00 처럼 적어주세요.")
            return
        self.env, self.start = core.real_env(), t.timestamp()
        if self.start < time.time() - 24 * 3600 and not messagebox.askyesno(
                "시각을 확인해주세요",
                "시작 시각이 하루보다 전이에요. 앞사람 흔적까지 찾을 수 있어요.\n"
                "이 시각이 맞나요?", default="no"):
            return
        running = core.running_apps(self.env)
        if running and not messagebox.askokcancel(
                "프로그램을 닫을게요",
                ", ".join(core.APPS[r] for r in running) + "을(를) 닫아야 검사할 수 있어요.\n"
                "작성 중인 글이 있다면 먼저 저장하세요."):
            return
        self.search(running)

    def search(self, running):
        self.waiting("남은 흔적을 찾고 있어요", "로그인 → 방문 기록 → 파일 → 판단 순서로 봐요")

        def job():
            left = core.close_apps(running)
            items, problems = core.scan(self.env, self.start, APP_DIR)
            problems += [f"{core.APPS[x]}이(가) 닫히지 않았어요. 직접 닫고 다시 검사해주세요" for x in left]
            status = ai.judge(items, self.config_ai if self.use_ai else None)
            if not self.use_ai:
                status = "이 PC 안에서 기본 규칙으로 판단했어요 (밖으로 보낸 것 없음)"
            return items, problems, status
        self.work(job, self.results)

    def waiting(self, title, sub):
        box = tk.Frame(self.page(), bg=BG)
        box.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(box, image=self.picture(self.px(96)), bg=BG).pack(pady=(0, self.px(18)))
        self.label(box, title, 22, bold=True).pack()
        self.label(box, sub, 11, SUB).pack(pady=self.px(8))
        track = tk.Canvas(box, width=self.px(260), height=self.px(6), bg=LINE, highlightthickness=0)
        track.pack(pady=self.px(14))
        block = track.create_rectangle(0, 0, self.px(80), self.px(6), fill=BRAND, width=0)

        def move(x=0):                      # 멈춘 것이 아니라는 표시
            if track.winfo_exists():
                track.coords(block, x, 0, x + self.px(80), self.px(6))
                track.after(30, move, x + self.px(5) if x < self.px(260) else -self.px(80))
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
        for p in problems:
            self.label(head, "검사 못 한 부분: " + p, 10, LEVELS[core.HIGH][0],
                       wraplength=self.px(760)).pack(anchor="w")

        foot = tk.Frame(page, bg=CARD, highlightthickness=1, highlightbackground=LINE)
        foot.pack(side="bottom", fill="x")
        self.go = Button(foot, "", self.confirm, 13, padx=self.px(26))
        self.go.pack(side="right", padx=pad, pady=self.px(12))
        Button(foot, "처음으로", self.home, 11, main=False).pack(side="left", padx=pad)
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
        if not self.demo:
            names = {**core.APPS, **accounts.needs_closing(chosen)}
            running = core.running_apps(self.env, names)
            if running and not messagebox.askokcancel(
                    "프로그램을 닫을게요",
                    "켜져 있는 프로그램: " + ", ".join(dict.fromkeys(names[r] for r in running)) + "\n"
                    "정리하려면 닫아야 해요. 작성 중인 글이 있다면 먼저 저장하세요."):
                return
        if not self.demo and not messagebox.askyesno(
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
        Button(row, "끄지 않고 처음으로", self.home, 13, main=False).pack(side="left", padx=self.px(6))

    def shutdown(self):
        if self.demo:
            messagebox.showinfo("연습 모드", "연습 모드라 PC를 끄지 않아요. 실제 모드에서는 한 번 더 물어보고 꺼요.")
        elif sys.platform == "win32" and messagebox.askyesno("PC 끄기", "PC를 끌까요?"):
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
