"""진짜 윈도우에서 실제로 지워 보는 검증. 깃허브가 빌려주는, 쓰고 버리는 윈도우에서만 돌아간다.

앞사람 세션 → (시작 시각) → 내 세션을 진짜 크롬·엣지와 윈도우 기능으로 만든 뒤, 앱의 실제 코드로
찾기 → 기본 체크된 것 삭제 → 재검사까지 하고, 내 흔적이 사라졌는지와 앞사람 것이 남았는지 확인한다.
"""
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

if sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true":
    sys.exit("이 PC의 진짜 기록을 지우는 검증이라 깃허브의 윈도우에서만 실행해요.")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "desktop"))
import accounts  # noqa: E402
import ai  # noqa: E402
import core  # noqa: E402

MINE, PREV = "MYSECRETZX", "PREVUSERQW"
HOME = Path.home()
rows, failed = [], []


def check(name, ok, detail="", strict=True):
    mark = "통과" if ok else ("실패" if strict else "참고")
    rows.append(f"| {name} | {mark} | {detail} |")
    print(f"[{mark}] {name} {detail}", flush=True)
    if not ok and strict:
        failed.append(name)


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        who = MINE if MINE in self.path else PREV
        host = self.headers.get("Host", "").split(":")[0]
        base = ".".join(host.split(".")[-3 if host.endswith("ac.kr") else -2:])     # .ac.kr 전체에는 쿠키를 못 심는다
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if "login" in self.path:
            name = {"naver.com": "NID_AUT", "kakao.com": "_kawlt"}.get(base, "JSESSIONID")
            self.send_header("Set-Cookie", f"{name}={who}cookie; Domain=.{base}; Max-Age=86400; Path=/")
        self.end_headers()
        self.wfile.write(f"<title>{who} page</title><script>localStorage.setItem('k','{who}store')</script>{who}".encode())

    def log_message(self, *args):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
port = server.server_port
threading.Thread(target=server.serve_forever, daemon=True).start()

PROGRAMS = {"크롬": ("chrome.exe", r"Google\Chrome\Application\chrome.exe", r"Google\Chrome\User Data"),
            "엣지": ("msedge.exe", r"Microsoft\Edge\Application\msedge.exe", r"Microsoft\Edge\User Data")}
found = {}
for name, (exe, rel, data) in PROGRAMS.items():
    for base in (os.environ["ProgramFiles"], os.environ["ProgramFiles(x86)"]):
        if (Path(base) / rel).is_file():
            found[name] = (exe, Path(base) / rel, Path(os.environ["LOCALAPPDATA"]) / data)


def visit(name, *urls):
    exe, path, data = found[name]
    subprocess.run(["taskkill", "/F", "/T", "/IM", exe], capture_output=True)     # 미리 떠 있던 것에 넘어가지 않게
    for url in urls:
        try:
            subprocess.run([path, "--headless=new", "--disable-gpu", "--no-first-run", "--no-proxy-server",
                            f"--user-data-dir={data}",       # 안 정하면 화면 없는 크롬은 임시 폴더를 쓰고 버린다
                            "--host-resolver-rules=MAP * 127.0.0.1", "--virtual-time-budget=1500", "--dump-dom", url],
                           capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            pass
    time.sleep(2)
    subprocess.run(["taskkill", "/F", "/T", "/IM", exe], capture_output=True)
    time.sleep(1)


def saved(name, word):
    """크롬이 정말 이 방문을 저장했는지. 시험 준비가 안 된 것과 앱이 못 찾은 것을 구분한다."""
    return any(word in r[0] for r in core._query(found[name][2] / "Default/History", "SELECT url FROM urls"))


def to_recycle_bin(path):
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Add-Type -AssemblyName Microsoft.VisualBasic;"
                    f"[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile('{path}','OnlyErrorDialogs','SendToRecycleBin')"],
                   capture_output=True, timeout=60)


def where(root, word):
    """폴더 전체에서 표식 글자가 남은 파일."""
    out = []
    for f in root.rglob("*"):
        try:
            if f.is_file():
                raw = f.read_bytes()
                if word.encode() in raw or word.encode("utf-16-le") in raw:
                    out.append(str(f.relative_to(root)))
        except OSError:
            pass
    return out


# ---------------------------------------------------------------- 앞사람
env = core.real_env()
down, desk = env.folders["다운로드"], env.folders["바탕화면"]
for d in (down, desk):
    d.mkdir(parents=True, exist_ok=True)
(down / f"{PREV}.txt").write_text(f"{PREV} 010-1111-2222", "utf-8")
old_trash = down / f"{PREV}_trash.txt"
old_trash.write_text(PREV, "utf-8")
to_recycle_bin(old_trash)
for name in found:
    before = f"http://www.kakao.com:{port}/login?u={PREV}", f"http://search.example.com:{port}/?q={PREV}"
    visit(name, *before)
    if not saved(name, PREV):                    # 기본 폴더에 저장하지 못하면 같은 모양의 새 폴더에서 시험한다
        exe, path, _ = found[name]
        found[name] = exe, path, Path(os.environ["LOCALAPPDATA"]) / "CheckoutTest" / exe[:-4] / "User Data"
        visit(name, *before)
time.sleep(2)
start = time.time()
time.sleep(2)

# ---------------------------------------------------------------- 나
for name in found:
    visit(name, f"http://www.naver.com:{port}/login?u={MINE}", f"http://search.example.com:{port}/?q={MINE}",
          f"http://portal.example.ac.kr:{port}/login?u={MINE}")
server.shutdown()
for name in found:
    check(f"{name}: 시험용 기록이 만들어짐", saved(name, PREV) and saved(name, MINE), str(found[name][2]), strict=name == "크롬")
resume, homework = down / "이력서_검증.txt", desk / "네트워크_과제_검증.txt"
resume.write_text(f"이력서 {MINE} 전화 010-3333-4444", "utf-8")
homework.write_text(f"네트워크 과제 {MINE}", "utf-8")
my_trash = down / f"{MINE}_trash.txt"
my_trash.write_text(MINE, "utf-8")
to_recycle_bin(my_trash)
git = HOME / ".git-credentials"
git.write_text(f"https://{MINE}:x@example.com", "utf-8")
history = Path(os.environ["APPDATA"]) / "Microsoft/Windows/PowerShell/PSReadLine/ConsoleHost_history.txt"
history.parent.mkdir(parents=True, exist_ok=True)
had_history = history.exists()
with open(history, "a", encoding="utf-8") as f:
    f.write(MINE + "\n")
target = "git:https://checkout-real-test.invalid"
subprocess.run(["cmdkey", f"/generic:{target}", "/user:demo", "/pass:x"], capture_output=True)

# ---------------------------------------------------------------- 찾기 → 삭제 → 재검사 (앱과 같은 코드)
env = core.real_env()                            # 브라우저 폴더가 방금 처음 생겼을 수 있어 다시 찾는다
for name, (_, _, data) in found.items():
    env.browsers = {k: v for k, v in env.browsers.items() if v != data and k != name} | {name: data}
if "크롬" in found:                              # 진짜 구글 계정은 없으니, 연결하면 적히는 이름과 메일을 흉내 낸다
    data = found["크롬"][2]
    state = core._json(data / "Local State")
    state.setdefault("profile", {}).setdefault("info_cache", {}).setdefault("Default", {}).update(
        {"user_name": f"{MINE}@example.com", "gaia_name": MINE, "name": MINE})
    core._write_json(data / "Local State", state)
items, problems = core.scan(env, start)
ai.judge(items, None)
check("검사 중 오류 없음", not problems, "; ".join(problems))
by = {i.title: i for i in items}
print("\n".join(f"  [{'v' if i.checked else ' '}] {i.title}" for i in items if i.action != "file"), flush=True)
check("시험할 크롬이 있음", "크롬" in found, ", ".join(found))
for name in found:
    must = name == "크롬"                         # 엣지는 결과를 보여주되 배포를 막지는 않는다
    mine, prev = by.get(f"네이버 로그인 ({name})"), by.get(f"카카오 로그인 ({name})")
    check(f"{name}: 내 네이버 로그인을 찾아 미리 체크", bool(mine and mine.checked), strict=must)
    check(f"{name}: 학교 사이트를 찾아 미리 체크", bool((x := by.get(f"학교 사이트 example.ac.kr ({name})")) and x.checked), strict=must)
    check(f"{name}: 앞사람 로그인은 체크하지 않음", bool(prev and not prev.checked), strict=must)
check("이력서는 미리 체크", bool(by.get(resume.name) and by[resume.name].checked))
early = core.scan(env, core.Span(start - 7200, start - 3600))[0]          # 아무도 안 쓴 시간을 고르면
check("고른 시간 밖에 생긴 로그인은 체크하지 않음",
      not [i for i in early if i.checked and i.title.endswith("(크롬)")])
check("과제는 체크하지 않음", bool(by.get(homework.name) and not by[homework.name].checked))
check("앞사람 파일은 목록에 없음", f"{PREV}.txt" not in by)

linked = by.get("브라우저 계정 연결 (크롬)")
check("크롬: 프로필에 남은 계정 이름을 찾음", bool(linked), strict=False)
if linked:
    linked.checked = True
chosen = [i for i in items if i.checked]
for item in chosen:                              # 이 검증이 만든 파일 말고 다른 파일은 지우지 않는다
    if item.action == "file" and MINE not in Path(item.data["path"]).read_text("utf-8", "ignore"):
        item.checked = False
chosen = [i for i in chosen if i.checked]
core.close_apps(core.running_apps(env, {**core.APPS, **accounts.needs_closing(chosen)}))
results = core.clean(chosen)
again, problems = core.scan(env, start)
wrong, in_use = core.failures(results, again)
check(f"체크한 {len(chosen)}개를 지우고 재검사", not wrong and not problems,
      "; ".join(f"{t}: {w}" for t, w in wrong) + "; ".join(problems))
if in_use:
    check("사용 중이라 남긴 임시 파일", False, f"{in_use}개", strict=False)

# ---------------------------------------------------------------- 정말 사라졌는지 파일을 직접 열어 확인
for name, (exe, path, data) in found.items():
    must = name == "크롬"
    profile = data / "Default"
    cookies = core._query(core._cookie_db(profile), "SELECT host_key FROM cookies")
    hosts = {r[0] for r in cookies}
    check(f"{name}: 내 로그인 쿠키 삭제", not any("naver.com" in h or "ac.kr" in h for h in hosts), strict=must)
    check(f"{name}: 앞사람 로그인 쿠키 유지", any("kakao.com" in h for h in hosts), strict=must)
    urls = " ".join(r[0] for r in core._query(profile / "History", "SELECT url FROM urls"))
    check(f"{name}: 내 방문 기록 삭제", MINE not in urls, strict=must)
    check(f"{name}: 앞사람 방문 기록 유지", PREV in urls, strict=must)
    left = where(data, MINE)
    check(f"{name}: 폴더 전체에 내 검색어 없음", not left, ", ".join(left[:6]), strict=False)
    try:
        code = subprocess.run([path, "--headless=new", "--disable-gpu", f"--user-data-dir={data}", "--dump-dom", "about:blank"],
                              capture_output=True, timeout=60).returncode
    except subprocess.TimeoutExpired:
        code = "시간 초과"
    if name == "크롬":
        check("크롬: 다시 켜도 프로필에 내 이름이 없음", MINE not in (data / "Local State").read_text("utf-8"), strict=False)
    check(f"{name}: 정리한 뒤 다시 켜짐", code == 0, "" if code == 0 else str(code), strict=must)
check("이력서 삭제", not resume.exists())
check("과제 유지", homework.exists())
check("앞사람 파일 유지", (down / f"{PREV}.txt").exists())
check("깃 인증 파일 삭제", not git.exists())
if not had_history:
    check("파워셸 명령 기록 삭제", not history.exists())
left = {t for t, _, _ in accounts.list_credentials()}
check("윈도우 자격 증명 삭제", not any(target in t for t in left))
trash = [f for d in accounts._recycle_folders() for f in d.glob("$R*")]
texts = []
for f in trash:
    try:
        texts.append(f.read_text("utf-8", "ignore"))
    except OSError:
        pass
if any(PREV in t for t in texts) or any(MINE in t for t in texts):
    check("휴지통: 내가 버린 파일만 비움", not any(MINE in t for t in texts) and any(PREV in t for t in texts))
else:
    check("휴지통", False, "이 윈도우에서는 휴지통에 들어가지 않아 확인 못 함", strict=False)

report = "## 진짜 윈도우에서 실제 삭제 검증\n\n| 확인한 것 | 결과 | 내용 |\n|---|---|---|\n" + "\n".join(rows) + "\n"
out = Path(__file__).resolve().parent.parent / "desktop/screens"
out.mkdir(exist_ok=True)
(out / "real-windows.md").write_text(report, "utf-8")
with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
    f.write(report)
if failed:
    sys.exit("::error::실제 삭제 검증 실패: " + ", ".join(failed))
print("실제 삭제 검증을 모두 통과했어요")
