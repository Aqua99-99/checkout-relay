"""체크아웃 - 탐색과 삭제 (AI 없음, 규칙만 사용)

원칙
 1. 비밀번호, 쿠키 값은 읽지 않는다. "어느 사이트인지"와 "언제 생겼는지"만 본다.
 2. 내가 쓰기 시작한 시각(start) 이후에 생긴 것만 기본으로 고른다.
 3. 윈도우 이벤트 로그, 백신, 관리 프로그램 기록은 건드리지 않는다.
 4. 지우는 것은 clean()에 넘어온, 사람이 체크한 항목뿐이다.
"""
import html
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

HIGH, MID, ASK, KEEP = "위험", "보통", "확인", "유지"
EPOCH_GAP = 11644473600  # 크롬 시간(1601년 기준)과 유닉스 시간의 차이(초)


def to_chrome(ts):
    return int((ts + EPOCH_GAP) * 1_000_000)


def from_chrome(value):
    return value / 1_000_000 - EPOCH_GAP if value else 0


def when(ts):
    """문장에 넣을 시각. 오늘이면 '오늘 14:05', 아니면 '12-22 14:05'."""
    t = datetime.fromtimestamp(ts)
    return t.strftime("오늘 %H:%M") if t.date() == datetime.now().date() else t.strftime("%m-%d %H:%M")


def some(names, unit="곳"):
    """'a, b 등 5곳'처럼 앞의 두 개만 보여준다."""
    names = sorted(set(n for n in names if n))
    if not names:
        return ""
    return ", ".join(names[:2]) + (f" 등 {len(names)}{unit}" if len(names) > 2 else "")


def mask_mail(address):
    """누구 계정인지 알아볼 만큼만 보여준다. hong1234@gmail.com → ho***@gmail.com"""
    name, at, domain = str(address or "").partition("@")
    return f"{name[:2]}***@{domain}" if at and name else ""


def often(names):
    """많이 나온 것부터, 겹치지 않게."""
    return [n for n, _ in Counter(n for n in names if n).most_common()]


def _span(first, last):
    """'오늘 14:02부터 15:40까지 '. 같은 분이면 '오늘 14:02에 '."""
    a, b = when(first), when(last)
    return f"{a}에 " if a == b else f"{a}부터 {b[-5:]}까지 "


def _host(url):
    return re.sub(r"^[a-z]+://", "", str(url or "")).split("/")[0].split(":")[0].lstrip(".")


FOREVER = 4102444800                # 2100년. '까지'를 정하지 않았을 때


class Span(float):
    """내가 쓴 시간. 값은 '부터'이고 until이 '까지'. 까지가 없으면 지금까지 전부."""

    def __new__(cls, start, until=None):
        self = super().__new__(cls, start)
        self.until = FOREVER if until is None else until
        return self


def until_of(start):
    return getattr(start, "until", FOREVER)


def within(t, start):
    return start <= t <= until_of(start)


@dataclass
class Env:
    """어디를 뒤질지 모아둔 것. 자동 검사에서는 시험용 폴더를 가리킨다."""
    browsers: dict            # {"크롬": User Data 폴더}
    kakao: Path               # KakaoTalk 폴더
    folders: dict             # {"다운로드": 폴더}
    test: bool = False
    firefox: dict = field(default_factory=dict)   # {"파이어폭스": Profiles 폴더}
    traces: dict = field(default_factory=dict)    # 최근 문서, 임시 파일 폴더
    places: dict = field(default_factory=dict)    # 브라우저 밖의 로그인을 찾을 기준 폴더


@dataclass
class Item:
    id: str
    group: str                # 로그인 / 브라우저 / 파일
    title: str
    level: str
    reason: str
    checked: bool
    action: str
    data: dict = field(default_factory=dict)
    by_ai: bool = False


# ---------------------------------------------------------------- 환경

def _known_folder(name, fallback):
    """바탕화면이 OneDrive로 옮겨진 PC도 있어서 레지스트리에서 실제 위치를 읽는다."""
    try:
        import winreg
        key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            return Path(os.path.expandvars(winreg.QueryValueEx(k, name)[0]))
    except (ImportError, OSError):
        return Path.home() / fallback


KNOWN = {"Google/Chrome": "크롬", "Microsoft/Edge": "엣지", "Naver/Naver Whale": "웨일",
         "BraveSoftware/Brave-Browser": "브레이브", "Vivaldi": "비발디", "Chromium": "크로미움"}
FIREFOX_LIKE = {"Mozilla/Firefox": "파이어폭스", "librewolf": "리브레울프",
                "Waterfox": "워터폭스", "zen": "젠"}


def find_chromium(local, roaming):
    """크롬 계열은 모두 'User Data' 폴더와 그 안의 'Local State' 파일을 쓴다.
    그래서 이름을 모르는 브라우저도 이 모양으로 찾을 수 있다."""
    found = {}
    for pattern in ("*/User Data", "*/*/User Data"):
        for root in sorted(local.glob(pattern)):
            if (root / "Local State").is_file():
                rel = root.parent.relative_to(local).as_posix()
                found[KNOWN.get(rel, rel.replace("/", " "))] = root
    for folder, name in (("Opera Stable", "오페라"), ("Opera GX Stable", "오페라 GX")):
        root = roaming / "Opera Software" / folder       # 오페라만 위치가 다르다
        if root.is_dir():
            found[name] = root
    return found


def find_firefox(local, roaming):
    found = {name: roaming / rel / "Profiles" for rel, name in FIREFOX_LIKE.items()}
    for root in local.glob("Packages/Mozilla.Firefox_*/LocalCache/Roaming/Mozilla/Firefox/Profiles"):
        found["파이어폭스 스토어판"] = root
    return {name: root for name, root in found.items() if root.is_dir()}


def real_env():
    import accounts
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    roaming = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    return Env(
        browsers=find_chromium(local, roaming),
        firefox=find_firefox(local, roaming),
        traces=__import__("traces").env_paths(),
        places=accounts.real_places(),
        kakao=local / "Kakao/KakaoTalk",
        folders={
            "다운로드": _known_folder("{374DE290-123F-4565-9164-39C4925E467B}", "Downloads"),
            "바탕화면": _known_folder("Desktop", "Desktop"),
            "문서": _known_folder("Personal", "Documents"),
            "사진": _known_folder("My Pictures", "Pictures"),
            "동영상": _known_folder("My Video", "Videos"),
        },
    )


def _run(args, timeout=15):
    flags = 0x08000000 if sys.platform == "win32" else 0  # 검은 창이 뜨지 않게
    return subprocess.run(args, capture_output=True, text=True, errors="replace",
                          timeout=timeout, creationflags=flags)


def _logon_time():
    """윈도우가 기억하는 이 세션의 로그인 시각. 탐색기가 다시 켜져도 바뀌지 않는다."""
    import ctypes
    from ctypes import wintypes

    class WTSINFO(ctypes.Structure):
        _fields_ = [("State", wintypes.DWORD), ("SessionId", wintypes.DWORD), ("Traffic", wintypes.DWORD * 6),
                    ("Station", wintypes.WCHAR * 32), ("Domain", wintypes.WCHAR * 17), ("User", wintypes.WCHAR * 21),
                    ("ConnectTime", ctypes.c_int64), ("DisconnectTime", ctypes.c_int64),
                    ("LastInputTime", ctypes.c_int64), ("LogonTime", ctypes.c_int64), ("CurrentTime", ctypes.c_int64)]
    api = ctypes.WinDLL("wtsapi32")
    api.WTSQuerySessionInformationW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_int,
                                                ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD)]
    api.WTSFreeMemory.argtypes = [ctypes.c_void_p]
    box, size = ctypes.c_void_p(), wintypes.DWORD()
    if not api.WTSQuerySessionInformationW(None, 0xFFFFFFFF, 24, ctypes.byref(box), ctypes.byref(size)):
        return 0
    try:
        if size.value < ctypes.sizeof(WTSINFO):
            return 0
        t = ctypes.cast(box, ctypes.POINTER(WTSINFO)).contents.LogonTime
        return t / 10_000_000 - EPOCH_GAP if t > 0 else 0
    finally:
        api.WTSFreeMemory(box)


def _explorer_start():
    ps = ("$s=(Get-Process -Id $PID).SessionId;"
          "$t=(Get-Process explorer | ? SessionId -eq $s | sort StartTime | select -First 1).StartTime;"
          "[DateTimeOffset]::new($t).ToUnixTimeSeconds()")
    return float(_run(["powershell", "-NoProfile", "-Command", ps]).stdout.strip())


def _event_time(xml):
    """윈도우 이벤트 한 건에서 시각만 꺼낸다."""
    found = re.search(r"SystemTime=['\"](\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", xml)
    return datetime.fromisoformat(found.group(1) + "+00:00").timestamp() if found else 0


def _last_event(provider, number):
    """시스템 이벤트 로그에서 가장 최근 한 건의 시각. 읽기만 하고 지우지 않는다."""
    query = f"*[System[Provider[@Name='{provider}'] and (EventID={number})]]"
    return _event_time(_run(["wevtutil", "qe", "System", f"/q:{query}", "/c:1", "/rd:true", "/f:xml"]).stdout)


def start_points():
    """내가 쓰기 시작했을 만한 시각들. {"켬": 시각, "로그인": 시각, "깨움": 시각} 중 알아낸 것만.
    윈도우의 '빠른 시작' 때문에 켜져 있던 시간을 재는 방법은 틀릴 수 있어, 부팅 기록을 본다."""
    if sys.platform != "win32":
        return {}
    points, now = {}, time.time()
    for name, ways in (
            ("켬", [lambda: _last_event("Microsoft-Windows-Kernel-Boot", 27)]),
            ("로그인", [_logon_time, _explorer_start]),
            ("깨움", [lambda: _last_event("Microsoft-Windows-Power-Troubleshooter", 1)])):
        for way in ways:
            try:
                t = way()
            except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
                continue
            if 0 < t <= now:
                points[name] = t
                break
    # 로그인보다 먼저 깨어난 것은 내가 앉은 시각과 상관없다
    if points.get("깨움", 0) <= points.get("로그인", 0) + 60:
        points.pop("깨움", None)
    return points


def session_start_info(points=None):
    """돌려주는 값: (시각, 실제로 찾았는지). 못 찾았으면 화면에서 알려야 한다."""
    points = start_points() if points is None else points
    for name in ("켬", "로그인"):           # 기본은 PC를 켠 시각. 못 찾으면 로그인 시각
        if name in points:
            return points[name], True
    return time.time() - 3600, False


def session_start():
    return session_start_info()[0]


APPS = {"chrome.exe": "크롬", "msedge.exe": "엣지", "whale.exe": "웨일", "brave.exe": "브레이브",
        "opera.exe": "오페라", "vivaldi.exe": "비발디", "firefox.exe": "파이어폭스",
        "librewolf.exe": "리브레울프", "waterfox.exe": "워터폭스", "zen.exe": "젠",
        "KakaoTalk.exe": "카카오톡"}


def _session():
    """내 윈도우 로그인의 번호. 다른 계정이 켜 둔 프로그램은 내 것도 아니고 닫을 수도 없어 구분한다."""
    if sys.platform != "win32":
        return []
    import ctypes
    number = ctypes.c_ulong()
    if not ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(number)):
        return []
    return ["/FI", f"SESSION eq {number.value}"]


def _alive(exes):
    out = _run(["tasklist", *_session(), "/FO", "CSV", "/NH"]).stdout.lower()
    return [exe for exe in exes if f'"{exe.lower()}"' in out]


def running_apps(env, exes=None):
    """내 계정에서 켜져 있는 프로그램. exes를 주면 그것만, 아니면 브라우저와 카톡을 본다."""
    if env.test or sys.platform != "win32":
        return []
    return _alive(APPS if exes is None else exes)


def close_apps(exes):
    """먼저 정상 종료를 부탁하고, 남아 있으면 강제로 끈다. 끝까지 남은 것을 돌려준다.
    창을 닫아도 뒤에서 계속 돌거나 다시 켜지는 브라우저가 있어, 정말 꺼질 때까지 몇 번 더 한다."""
    left = list(exes)
    for tries, force in enumerate(([], ["/F", "/T"], ["/F", "/T"], ["/F", "/T"])):
        if not left:
            break
        for exe in left:
            _run(["taskkill", *force, *_session(), "/IM", exe])
        for _ in range(6 if tries else 4):
            time.sleep(0.5)
            left = _alive(left)
            if not left:
                break
    return left


# ---------------------------------------------------------------- 브라우저

# 로그인했을 때만 생기는 것으로 알려진 쿠키 이름 (사이트, 도메인, 쿠키 이름들)
LOGIN_COOKIES = [
    ("구글", "google.com", {"SID", "SAPISID", "__Secure-1PSID"}),
    ("유튜브", "youtube.com", {"SID", "SAPISID", "LOGIN_INFO"}),
    ("네이버", "naver.com", {"NID_AUT", "NID_SES"}),
    ("카카오", "kakao.com", {"_kawlt", "_karmt"}),
    ("인스타그램", "instagram.com", {"sessionid"}),
    ("페이스북", "facebook.com", {"c_user", "xs"}),
    ("깃허브", "github.com", {"user_session"}),
    ("마이크로소프트", "live.com", {"MSPAuth", "WLSSC"}),
    ("X(트위터)", "x.com", {"auth_token"}),
    ("마이크로소프트 365", "login.microsoftonline.com", {"ESTSAUTH", "ESTSAUTHPERSISTENT"}),
    ("챗GPT", "chatgpt.com", {"__Secure-next-auth.session-token", "__Secure-next-auth.session-token.0"}),
    ("클로드", "claude.ai", {"sessionKey"}),
    ("노션", "notion.so", {"token_v2"}),
    ("넷플릭스", "netflix.com", {"NetflixId"}),
    ("틱톡", "tiktok.com", {"sessionid"}),
    ("트위치", "twitch.tv", {"auth-token"}),
    ("레딧", "reddit.com", {"reddit_session"}),
]


# 사이트의 갈래. AI에는 이름 대신 이것만 보낸다
SITE_KINDS = {"구글": "포털·메일", "네이버": "포털·메일", "마이크로소프트": "포털·메일", "마이크로소프트 365": "업무·학습",
              "카카오": "메신저", "유튜브": "영상", "넷플릭스": "영상", "틱톡": "영상", "트위치": "영상",
              "인스타그램": "SNS", "페이스북": "SNS", "X(트위터)": "SNS", "레딧": "SNS",
              "깃허브": "업무·학습", "노션": "업무·학습", "챗GPT": "AI 도구", "클로드": "AI 도구"}


def add_clues(items, visits, start):
    """로그인이 누구 것인지 판단할 단서를 붙인다. visits = [(호스트, 시각)]. 시각과 횟수만 쓰고 주소는 남기지 않는다."""
    for i in items:
        if "site" not in i.data:
            continue
        times = [t for host, t in visits if _same_site(host, i.data["domain"])]
        i.data["clue"] = {"type": SITE_KINDS.get(i.data["site"], "학교"),
                          "visits_in_my_time": sum(within(t, start) for t in times),
                          "days_visited_before": len({int(t // 86400) for t in times if t < start})}


def _same_site(host, domain):
    host = host.lstrip(".")
    return host == domain or host.endswith("." + domain)


def _profiles(root):
    if not root.is_dir():
        return []
    found = [p for p in sorted(root.iterdir())
             if p.is_dir() and p.name != "System Profile" and (p / "Preferences").is_file()]
    if (root / "Preferences").is_file():      # 옛 오페라는 프로필 폴더 없이 바로 저장한다
        found.append(root)
    return found


def _query(db, sql, args=()):
    """읽기 전용으로 조회. 파일이 없거나 구조가 다르면 빈 목록."""
    if not db.is_file():
        return []
    con = None
    try:
        con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=2)
        return con.execute(sql, args).fetchall()
    except sqlite3.OperationalError as e:
        if "no such" in str(e):
            return []
        raise
    finally:
        if con:
            con.close()


def _execute(db, statements):
    """지운 자리를 0으로 덮어쓰면서 삭제한다."""
    if not db.is_file():
        return
    con = sqlite3.connect(db, timeout=5)
    try:
        con.execute("PRAGMA secure_delete=ON")
        for sql, args in statements:
            try:
                con.execute(sql, args)
            except sqlite3.OperationalError as e:
                if "no such" not in str(e):
                    raise
        con.commit()
        con.execute("VACUUM")
    finally:
        con.close()


def _cookie_db(profile):
    new = profile / "Network" / "Cookies"
    return new if new.is_file() else profile / "Cookies"


LOGIN_DBS = ("Login Data", "Login Data For Account")
SITE_STORES = ("Local Storage", "Session Storage", "IndexedDB", "Service Worker",
               "SessionStorage", "WebStorage")       # 뒤의 둘은 새 크롬이 쓰는 이름
LOCAL_DB = "LocalStorage"       # 새 크롬은 사이트 저장 데이터를 DB 파일 하나에 모은다. 줄 단위로 지운다
SIDE = ("", "-journal", "-wal", "-shm")


def _touched(path, start):
    """파일이면 그 파일이, 폴더면 안의 파일 중 하나가 시작 시각 이후에 바뀌었는지."""
    try:
        if path.is_file():
            return within(path.stat().st_mtime, start)
        return path.is_dir() and any(f.is_file() and within(f.stat().st_mtime, start) for f in path.rglob("*"))
    except OSError:
        return False


PAY_TABLES = [
    ("credit_cards", "카드 정보", HIGH, "다음 사람이 결제 칸을 누르면 내 카드가 추천으로 떠요. 카드 번호는 읽지 않았어요"),
    ("addresses", "주소·연락처", MID, "다음 사람이 배송지 칸을 누르면 내 이름, 주소, 전화번호가 떠요"),
]


def _cookie_items(rows, since, until, key, where, base, prefix, unix=None):
    """rows = [(도메인, 쿠키 이름, 만든 시각)]. since와 만든 시각은 같은 단위여야 한다.
    unix는 그 단위를 보통 시각(초)으로 바꾸는 함수. 문장에 '언제'를 넣는 데 쓴다."""
    unix = unix or from_chrome
    items, known = [], []
    for site, domain, names in LOGIN_COOKIES:
        hit = [r for r in rows if _same_site(r[0], domain) and r[1] in names]
        if not hit:
            continue
        known.append(domain)
        ours = [r[2] for r in hit if since <= r[2] <= until]
        mine, last = bool(ours), max(ours or [r[2] for r in hit])
        items.append(Item(
            f"cookie:{key}:{domain}", "로그인", f"{site} 로그인 ({where})",
            HIGH if mine else ASK,
            f"{when(unix(last))}에 {where}에서 {site}에 로그인한 상태가 그대로 남아 있어요. "
            f"지우지 않으면 다음 사람이 비밀번호 없이 내 {site} 계정을 쓸 수 있어요" if mine
            else f"{when(unix(last))}에 생긴 로그인이라 내가 {'일어난 뒤에 생긴' if last > until else '앉기 전부터 있던'} 거예요. "
                 f"{'다른 사람' if last > until else '앞사람'} 것일 수 있어 체크하지 않았어요. 내 것이면 체크하세요",
            mine, prefix + "cookies", {**base, "domain": domain, "mine": mine, "where": where, "site": site,
                                          "made": unix(last)}))
    # 학교 사이트는 쿠키 이름을 몰라도 따로 보여준다. 포털과 LMS는 성적·개인정보로 이어진다
    school = sorted({".".join(r[0].lstrip(".").split(".")[-3:]) for r in rows
                     if since <= r[2] <= until and _same_site(r[0], "ac.kr")})
    for domain in school:
        last = max(r[2] for r in rows if _same_site(r[0], domain) and since <= r[2] <= until)
        known.append(domain)
        items.append(Item(
            f"cookie:{key}:{domain}", "로그인", f"학교 사이트 {domain} ({where})", HIGH,
            f"{when(unix(last))}에 {where}에서 학교 사이트를 쓴 정보가 남아 있어요. "
            "로그아웃하지 않았다면 다음 사람이 내 포털, 성적, 과제 제출함에 들어갈 수 있어요",
            True, prefix + "cookies", {**base, "domain": domain, "mine": True, "where": where, "site": domain,
                                          "made": unix(last)}))
    others = [r for r in rows if since <= r[2] <= until and not any(_same_site(r[0], d) for d in known)]
    if others:
        sites = {r[0].lstrip(".") for r in others}
        items.append(Item(
            f"cookie:{key}:*", "브라우저", f"그 밖의 사이트 쿠키 {len(sites)}곳 ({where})", MID,
            f"이번에 {some(sites)}에 들어가면서 생긴 쿠키예요. "
            "쇼핑몰이나 커뮤니티처럼 여기에 로그인이 남는 사이트가 있어 함께 지우는 걸 추천해요",
            True, prefix + "cookies_rest", {**base, "keep": known, "names": sorted(sites)}))
    return items


def scan_browser(name, root, start):
    items = []
    since, until = to_chrome(start), to_chrome(getattr(start, "until", FOREVER))
    secs = (int(start), int(getattr(start, "until", FOREVER)))
    for prof in _profiles(root):
        where = name if prof.name == "Default" or prof == root else f"{name} {prof.name}"
        key = f"{name}/{prof.name}"
        base = {"profile": str(prof), "since": since, "until": until}

        # 1) 사이트 로그인
        rows = _query(_cookie_db(prof), "SELECT host_key, name, creation_utc FROM cookies")
        logins = _cookie_items(rows, since, until, key, where, base, "")
        if logins:
            add_clues(logins, [(_host(u), from_chrome(t)) for u, t in _query(
                prof / "History", "SELECT urls.url, visit_time FROM visits JOIN urls ON urls.id=visits.url"
                                  " WHERE visit_time>?", (since - 60 * 86400 * 1_000_000,))], start)
        items += logins

        # 2) 브라우저 자체에 로그인한 계정
        linked = _browser_accounts(prof)
        if linked:
            # 크롬에 로그인하면 구글 로그인 쿠키도 그때 생긴다. 모두 이번에 생겼을 때만 내가 연결한 것으로 본다
            made = [r[2] for r in rows if _same_site(r[0], "google.com") and r[1] in GOOGLE_COOKIES]
            ours = name == "크롬" and bool(made) and all(since <= t <= until for t in made)
            items.append(Item(
                f"account:{key}", "로그인", f"브라우저 계정 연결 ({where})", HIGH if ours else ASK,
                f"이번에 {where}에 연결한 계정이에요. 지우지 않으면 오른쪽 위에 내 사진과 이름이 남고, "
                "북마크와 비밀번호가 동기화될 수 있어요" if ours else
                f"{where} 오른쪽 위에 사진과 이름이 보이는 계정이에요. 북마크와 비밀번호가 동기화될 수 있어요. 내 계정이면 체크하세요",
                ours, "account", {**base, "where": where, "names": often(
                    mask_mail(a.get("email")) for a in linked if isinstance(a, dict))}))

        # 3) 저장된 비밀번호 (값은 읽지 않고 개수만 센다)
        dates = [r[0] for db in LOGIN_DBS for r in
                 _query(prof / db, "SELECT date_created FROM logins WHERE blacklisted_by_user=0")]
        mine = sum(since <= d <= until for d in dates)
        before = sum(d < since for d in dates)
        never = sum(len(_query(prof / db, "SELECT 1 FROM logins WHERE blacklisted_by_user=1"
                                          " AND date_created BETWEEN ? AND ?", (since, until))) for db in LOGIN_DBS)
        # 어느 사이트인지만 읽는다. 아이디와 비밀번호 값은 읽지 않는다
        hosts = sorted({_host(r[0]) for db in LOGIN_DBS for r in _query(
            prof / db, "SELECT origin_url FROM logins WHERE date_created BETWEEN ? AND ?", (since, until))} - {"", None})
        sites, saved = some(hosts), {**base, "where": where, "names": hosts}
        if mine:
            items.append(Item(
                f"pw:{key}", "로그인", f"저장된 비밀번호 {mine}개 ({where})", HIGH,
                f"이번에 로그인하면서 {sites} 비밀번호를 {where}에 저장했어요. "
                "지우지 않으면 다음 사람이 로그인 칸을 누르기만 해도 자동으로 채워져요",
                True, "passwords", saved))
        elif never:
            items.append(Item(
                f"pw:{key}", "로그인", f"비밀번호 '저장 안 함' 기록 {never}곳 ({where})", MID,
                f"{sites}에서 비밀번호 저장을 거절한 기록이에요. "
                "비밀번호는 없지만 내가 어느 사이트에 로그인했는지 설정 화면에 보여요",
                True, "passwords", saved))
        if before:
            items.append(Item(
                f"pw-old:{key}", "로그인", f"이전에 저장된 비밀번호 {before}개 ({where})", ASK,
                "내가 앉기 전에 저장된 비밀번호라 앞사람 것으로 보고 체크하지 않았어요. "
                "예전에 내가 저장한 것이면 체크하세요", False, "passwords_old", {**base, "where": where}))

        # 4) 자동완성, 방문 기록
        n = len(_query(prof / "Web Data",
                       "SELECT 1 FROM autofill WHERE date_created BETWEEN ? AND ?", secs))
        if n:
            items.append(Item(
                f"autofill:{key}", "브라우저", f"입력칸 자동완성 {n}개 ({where})", MID,
                f"이번에 로그인 칸이나 신청서에 적은 내용 {n}개가 {where}에 저장돼 있어요. "
                "다음 사람이 같은 칸을 누르면 내 이름, 아이디, 전화번호가 추천으로 떠요",
                True, "autofill", base))
        for table, name, level, why in PAY_TABLES:
            n = len(_query(prof / "Web Data", f"SELECT 1 FROM {table} WHERE date_modified BETWEEN ? AND ?", secs))
            if n:
                items.append(Item(
                    f"{table}:{key}", "로그인" if level == HIGH else "브라우저", f"저장된 {name} {n}개 ({where})", level,
                    f"이번에 결제나 신청을 하면서 {where}에 저장한 {name}예요. {why}", True, "pay",
                    {**base, "table": table}))
        times = [r[0] for r in _query(prof / "History", "SELECT visit_time FROM visits WHERE visit_time BETWEEN ? AND ?", (since, until))]
        visits = len(times)
        downs = len(_query(prof / "History", "SELECT 1 FROM downloads WHERE start_time BETWEEN ? AND ?", (since, until)))
        if visits or downs:
            span = _span(from_chrome(min(times)), from_chrome(max(times))) if times else "이번에 "
            items.append(Item(
                f"history:{key}", "브라우저", f"방문 {visits}건, 다운로드 기록 {downs}건 ({where})", MID,
                f"{span}{where}에서 연 페이지와 내려받은 파일의 기록이에요. "
                "다음 사람이 기록 화면이나 주소창 추천에서 내가 어디에 들어가고 무엇을 검색했는지 볼 수 있어요",
                True, "history", {**base, "names": often(_host(r[0]) for r in _query(
                    prof / "History", "SELECT urls.url FROM visits JOIN urls ON urls.id=visits.url"
                                      " WHERE visit_time BETWEEN ? AND ?", (since, until)))}))
        stores = [s for s in SITE_STORES if _touched(prof / s, start)]
        if _query(prof / LOCAL_DB, "SELECT 1 FROM maps WHERE last_modified BETWEEN ? AND ?", (since, until)):
            stores.append(LOCAL_DB)
        if stores:
            items.append(Item(
                f"store:{key}", "브라우저", f"사이트 저장 데이터 ({where})", MID,
                "이번에 들어간 사이트들이 이 PC에 저장해 둔 데이터예요. 쿠키 대신 여기에 로그인을 남기는 사이트가 있어 "
                "함께 지워야 로그인이 확실히 풀려요. 이번에 바뀐 것만 지워요",
                True, "stores", {**base, "stores": stores}))
    return items


GOOGLE_COOKIES = next(names for site, _, names in LOGIN_COOKIES if site == "구글")

# 계정에 딸려 내려받은 것. 연결을 끊으면 이 PC에 있을 이유가 없고, 로컬에만 저장한 것은 여기에 없다
ACCOUNT_FILES = ("Google Profile Picture.png", "Edge Profile Picture.png", "Accounts", "Login Data For Account", "Login Data For Account-journal",
                 "Account Web Data", "Account Web Data-journal", "AccountBookmarks", "AccountBookmarks.bak", "Sync Data")


def _json(path):
    try:
        found = json.loads(path.read_text("utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path, value):
    """쓰다가 꺼져도 설정이 깨지지 않게 옆에 다 쓴 뒤 바꿔 넣는다."""
    new = path.with_name(path.name + ".checkout")
    new.write_text(json.dumps(value, ensure_ascii=False), "utf-8")
    os.replace(new, path)


def _profile_card(prof):
    """크롬이 프로필 밖(Local State)에 따로 적어 두는 프로필 이름과 사진 정보."""
    state = _json(prof.parent / "Local State")
    card = state.get("profile", {}).get("info_cache", {}).get(prof.name) if isinstance(state.get("profile"), dict) else None
    return state, card if isinstance(card, dict) else {}


def _browser_accounts(prof):
    linked = _json(prof / "Preferences").get("account_info") or []
    if linked:
        return linked
    card = _profile_card(prof)[1]               # 연결은 끊겼는데 사진과 이름만 남은 경우
    if card.get("user_name") or card.get("gaia_name"):
        return [{"email": card.get("user_name", "")}]
    return []


def _forget_account(prof):
    _execute(prof / "Web Data", [("DELETE FROM token_service", ())])
    for name in ("Preferences", "Secure Preferences"):
        path = prof / name
        pref = _json(path)
        if not pref:
            continue
        pref.pop("account_info", None)
        services = pref.get("google", {}).get("services", {})
        for k in ("account_id", "last_account_id", "last_username", "last_gaia_id", "last_signed_in_username", "username"):
            services.pop(k, None)
        who = pref.get("profile", {})
        for k in [k for k in who if k.startswith("gaia_")]:
            who.pop(k)
        if "using_gaia_avatar" in who:
            who["using_gaia_avatar"] = False
        if name == "Preferences" and who.get("name"):
            who.update({"name": "사용자 1", "using_default_name": True, "using_default_avatar": True})
        _write_json(path, pref)
    state, card = _profile_card(prof)
    if card:
        for k in [k for k in card if k.startswith("gaia_") or k.startswith("last_downloaded_gaia_") or k in ("hosted_domain", "shortcut_name")]:
            card.pop(k)
        card.update({"user_name": "", "name": "사용자 1", "is_using_default_name": True, "is_using_default_avatar": True,
                     "use_gaia_picture": False, "is_consented_primary_account": False})
        _write_json(prof.parent / "Local State", state)
    for name in ACCOUNT_FILES:
        path = prof / name
        if path.is_symlink() or path.is_file():
            path.unlink()
        elif path.is_dir():
            shutil.rmtree(path)


def _remove_recent(path, start):
    """시작 시각 이후에 바뀐 파일만 지운다. 앞사람 데이터까지 지우지 않기 위해서다."""
    path = Path(path)
    try:
        if path.is_symlink() or path.is_file():
            if within(path.stat().st_mtime, start):
                path.unlink()
        elif path.is_dir():
            for f in sorted(path.rglob("*"), reverse=True):
                try:
                    if (f.is_symlink() or f.is_file()) and within(f.stat().st_mtime, start):
                        f.unlink()
                    elif f.is_dir() and not any(f.iterdir()):
                        f.rmdir()
                except OSError:
                    pass
    except OSError:
        pass


def _clean_browser(action, d):
    prof, since, until = Path(d["profile"]), d["since"], d["until"]
    span = Span(from_chrome(since), from_chrome(until))
    secs = (int(span), int(span.until))
    if action == "cookies":
        dom = d["domain"]
        # 내 로그인으로 판단된 경우 이번 세션에 생긴 쿠키만, 앞사람 것으로
        # 표시된 항목을 사람이 직접 체크한 경우에만 도메인 전체를 지운다.
        scope = " AND creation_utc BETWEEN ? AND ?" if d.get("mine") else ""
        args = (dom, "%." + dom, since, until) if d.get("mine") else (dom, "%." + dom)
        _execute(_cookie_db(prof), [(
            f"DELETE FROM cookies WHERE (host_key=? OR host_key LIKE ?){scope}", args)])
    elif action == "cookies_rest":
        keep = d["keep"]
        cond = "".join(" AND host_key<>? AND host_key NOT LIKE ?" for _ in keep)
        args = [since, until] + [a for k in keep for a in (k, "%." + k)]
        _execute(_cookie_db(prof), [(f"DELETE FROM cookies WHERE creation_utc BETWEEN ? AND ?{cond}", args)])
    elif action in ("passwords", "passwords_old"):
        orphan = "NOT IN (SELECT id FROM logins)"
        tail = [(f"DELETE FROM password_notes WHERE parent_id {orphan}", ()),
                (f"DELETE FROM insecure_credentials WHERE parent_id {orphan}", ())]
        if action == "passwords":       # 이번 세션 것: '저장 안 함'을 누른 사이트와 저장 창 기록까지
            head = [("DELETE FROM logins WHERE date_created BETWEEN ? AND ?", (since, until)),
                    ("DELETE FROM stats WHERE update_time BETWEEN ? AND ?", (since, until))]
        else:
            head = [("DELETE FROM logins WHERE blacklisted_by_user=0 AND date_created<?", (since,))]
        for db in LOGIN_DBS:
            _execute(prof / db, head + tail)
    elif action == "autofill":
        _execute(prof / "Web Data", [(
            "DELETE FROM autofill WHERE date_created BETWEEN ? AND ?", secs)])
    elif action == "pay" and d["table"] in [t[0] for t in PAY_TABLES]:
        _execute(prof / "Web Data", [
            (f"DELETE FROM {d['table']} WHERE date_modified BETWEEN ? AND ?", secs),
            ("DELETE FROM address_type_tokens WHERE guid NOT IN (SELECT guid FROM addresses)", ()),
            ("DELETE FROM local_stored_cvc WHERE guid NOT IN (SELECT guid FROM credit_cards)", ()),
        ])
    elif action == "history":
        gone = "NOT IN (SELECT id FROM visits)"
        _execute(prof / "History", [
            # 이번에만 들른 주소를 먼저 지운다. 앞사람도 들렀던 주소와,
            # 전부터 방문 없이 남아 있던 주소(앞사람 것)는 건드리지 않는다.
            ("DELETE FROM urls WHERE id IN (SELECT url FROM visits WHERE visit_time BETWEEN ? AND ?)"
             " AND id NOT IN (SELECT url FROM visits WHERE visit_time NOT BETWEEN ? AND ?)", (since, until, since, until)),
            # 다른 사람도 들렀던 주소는 내 방문을 뺀 수와 마지막 시각으로 되돌린다
            ("UPDATE urls SET visit_count=(SELECT COUNT(*) FROM visits WHERE visits.url=urls.id"
             " AND visit_time NOT BETWEEN ? AND ?), last_visit_time=(SELECT MAX(visit_time) FROM visits"
             " WHERE visits.url=urls.id AND visit_time NOT BETWEEN ? AND ?)"
             " WHERE id IN (SELECT url FROM visits WHERE visit_time BETWEEN ? AND ?)", (since, until) * 3),
            ("DELETE FROM visits WHERE visit_time BETWEEN ? AND ?", (since, until)),
            # 방문에 딸린 표: 검색어, 페이지 분류, 묶음(여정) 이름이 여기에 남는다
            (f"DELETE FROM visit_source WHERE id {gone}", ()),
            (f"DELETE FROM content_annotations WHERE visit_id {gone}", ()),
            (f"DELETE FROM context_annotations WHERE visit_id {gone}", ()),
            (f"DELETE FROM clusters_and_visits WHERE visit_id {gone}", ()),
            (f"DELETE FROM cluster_visit_duplicates WHERE visit_id {gone} OR duplicate_visit_id {gone}", ()),
            ("DELETE FROM clusters WHERE cluster_id NOT IN (SELECT cluster_id FROM clusters_and_visits)", ()),
            ("DELETE FROM cluster_keywords WHERE cluster_id NOT IN (SELECT cluster_id FROM clusters)", ()),
            ("DELETE FROM keyword_search_terms WHERE url_id NOT IN (SELECT id FROM urls)", ()),
            ("DELETE FROM segments WHERE url_id NOT IN (SELECT id FROM urls)", ()),
            ("DELETE FROM segment_usage WHERE segment_id NOT IN (SELECT id FROM segments)", ()),
            ("DELETE FROM visited_links WHERE link_url_id NOT IN (SELECT id FROM urls)", ()),
            ("DELETE FROM downloads WHERE start_time BETWEEN ? AND ?", (since, until)),
            ("DELETE FROM downloads_url_chains WHERE id NOT IN (SELECT id FROM downloads)", ()),
            ("DELETE FROM downloads_slices WHERE download_id NOT IN (SELECT id FROM downloads)", ()),
        ])
        # 크롬이 추천 기능에 쓰려고 따로 적어두는 방문 주소 (프로필 밖, 브라우저 폴더에 있다)
        _execute(prof.parent / "segmentation_platform" / "ukm_db", [
            ("DELETE FROM urls WHERE last_timestamp BETWEEN ? AND ?", (since, until)),
            ("DELETE FROM metrics WHERE event_timestamp BETWEEN ? AND ?", (since, until)),
            ("DELETE FROM uma_metrics WHERE event_timestamp BETWEEN ? AND ?", (since, until)),
        ])
        _forget_sites_in_preferences(prof, since, until)
        for name in ("Sessions", "Sessions_Encrypted", "Cache",
                     "Top Sites", "Favicons", "Shortcuts", "Visited Links"):
            # 열었던 탭, 캐시처럼 저절로 다시 생기는 것. 뒷사람 것과 한 파일에 섞이므로 '까지' 뒤에 바뀐 파일도 지운다.
            _remove_recent(prof / name, Span(span))
    elif action == "stores":
        for name in d["stores"]:
            if name == LOCAL_DB:
                _execute(prof / name, [
                    ("DELETE FROM maps WHERE last_modified BETWEEN ? AND ?", (since, until)),
                    ("DELETE FROM map_entries WHERE map_id NOT IN (SELECT row_id FROM maps)", ()),
                ])
            elif name in SITE_STORES:                # 목록 밖 이름은 건드리지 않는다
                for tail in SIDE:
                    _remove_recent(prof / (name + tail), span)
    elif action == "account":
        _forget_account(prof)


def _forget_sites_in_preferences(prof, since, until):
    """크롬은 설정 파일에도 '사이트별 기록'(얼마나 자주 들렀는지 등)을 시각과 함께 적는다.
    이번 세션에 적힌 사이트만 뺀다. 파일을 못 읽으면 건드리지 않는다."""
    path = prof / "Preferences"
    try:
        pref = json.loads(path.read_text("utf-8"))
        groups = pref["profile"]["content_settings"]["exceptions"]
    except (OSError, ValueError, KeyError, TypeError):
        return
    changed = False
    for sites in groups.values():
        if not isinstance(sites, dict):
            continue
        for site in list(sites):
            info = sites[site]
            try:
                recent = since <= int(info.get("last_modified", 0)) <= until
            except (AttributeError, TypeError, ValueError):
                continue
            if recent:
                del sites[site]
                changed = True
    if changed:
        path.write_text(json.dumps(pref, ensure_ascii=False), "utf-8")


# ---------------------------------------------------------------- 파이어폭스 계열
# 저장 방식이 크롬과 완전히 달라서 따로 처리한다. 시각은 1970년 기준 마이크로초.

FF_LOGINS = ("logins.json", "logins-backup.json")


def _ff_logins(prof):
    try:
        return json.loads((prof / "logins.json").read_text("utf-8")).get("logins", [])
    except (OSError, ValueError, AttributeError):
        return []


def scan_firefox(name, root, start):
    items, since, until = [], int(start * 1_000_000), int(getattr(start, "until", FOREVER) * 1_000_000)
    profs = [p for p in sorted(root.iterdir()) if p.is_dir()] if root.is_dir() else []
    for prof in profs:
        where = name if len(profs) == 1 else f"{name} {prof.name.split('.', 1)[-1]}"
        key = f"{name}/{prof.name}"
        base = {"profile": str(prof), "since": since, "until": until}
        rows = _query(prof / "cookies.sqlite", "SELECT host, name, creationTime FROM moz_cookies")
        logins = _cookie_items(rows, since, until, key, where, base, "ff_", lambda v: v / 1_000_000)
        if logins:
            add_clues(logins, [(_host(u), t / 1_000_000) for u, t in _query(
                prof / "places.sqlite", "SELECT moz_places.url, visit_date FROM moz_historyvisits JOIN moz_places"
                                        " ON moz_places.id=place_id WHERE visit_date>?", (since - 60 * 86400 * 1_000_000,))], start)
        items += logins
        if (prof / "signedInUser.json").is_file():
            items.append(Item(
                f"account:{key}", "로그인", f"브라우저 계정 연결 ({where})", ASK,
                "북마크와 비밀번호가 동기화될 수 있어요. 내 계정이면 체크하세요",
                False, "ff_account", base))
        logins = _ff_logins(prof)
        dates = [x.get("timeCreated", 0) * 1000 for x in logins]
        mine = sum(since <= d <= until for d in dates)
        before = sum(d < since for d in dates)
        if mine:
            hosts = sorted({_host(x.get("hostname")) for x in logins
                            if since <= x.get("timeCreated", 0) * 1000 <= until} - {"", None})
            sites = some(hosts)
            items.append(Item(
                f"pw:{key}", "로그인", f"저장된 비밀번호 {mine}개 ({where})", HIGH,
                f"이번에 로그인하면서 {sites} 비밀번호를 {where}에 저장했어요. "
                "지우지 않으면 다음 사람이 로그인 칸을 누르기만 해도 자동으로 채워져요",
                True, "ff_passwords", {**base, "where": where, "names": hosts}))
        if before:
            items.append(Item(
                f"pw-old:{key}", "로그인", f"이전에 저장된 비밀번호 {before}개 ({where})", ASK,
                "내가 앉기 전에 저장된 비밀번호라 앞사람 것으로 보고 체크하지 않았어요. "
                "예전에 내가 저장한 것이면 체크하세요", False, "ff_passwords_old", {**base, "where": where}))
        n = len(_query(prof / "formhistory.sqlite",
                       "SELECT 1 FROM moz_formhistory WHERE firstUsed BETWEEN ? AND ?", (since, until)))
        if n:
            items.append(Item(
                f"autofill:{key}", "브라우저", f"입력칸 자동완성 {n}개 ({where})", MID,
                f"이번에 로그인 칸이나 신청서에 적은 내용 {n}개가 {where}에 저장돼 있어요. "
                "다음 사람이 같은 칸을 누르면 내 이름, 아이디, 전화번호가 추천으로 떠요",
                True, "ff_autofill", base))
        times = [r[0] for r in _query(prof / "places.sqlite",
                                      "SELECT visit_date FROM moz_historyvisits WHERE visit_date BETWEEN ? AND ?", (since, until))]
        n = len(times)
        if n:
            items.append(Item(
                f"history:{key}", "브라우저", f"방문 {n}건 ({where})", MID,
                f"{_span(min(times) / 1e6, max(times) / 1e6)}{where}에서 연 페이지의 기록이에요. "
                "다음 사람이 기록 화면이나 주소창 추천에서 내가 어디에 들어가고 무엇을 검색했는지 볼 수 있어요",
                True, "ff_history", {**base, "names": often(_host(r[0]) for r in _query(
                    prof / "places.sqlite", "SELECT moz_places.url FROM moz_historyvisits JOIN moz_places"
                    " ON moz_places.id=place_id WHERE visit_date BETWEEN ? AND ?", (since, until)))}))
        store = prof / "storage" / "default"
        if store.is_dir() and any(f.is_file() and within(f.stat().st_mtime, start) and "http" in str(f)
                                  for f in store.rglob("*")):
            items.append(Item(
                f"store:{key}", "브라우저", f"사이트 저장 데이터 ({where})", MID,
                "이번에 들어간 사이트들이 이 PC에 저장해 둔 데이터예요. 쿠키 대신 여기에 로그인을 남기는 사이트가 있어 "
                "함께 지워야 로그인이 확실히 풀려요. 이번에 바뀐 것만 지워요",
                True, "ff_stores", base))
    return items


def _clean_firefox(action, d):
    prof, since, until = Path(d["profile"]), d["since"], d["until"]
    span = Span(since / 1_000_000, until / 1_000_000)
    if action == "ff_cookies":
        dom = d["domain"]
        scope = " AND creationTime BETWEEN ? AND ?" if d.get("mine") else ""
        args = (dom, "%." + dom, since, until) if d.get("mine") else (dom, "%." + dom)
        _execute(prof / "cookies.sqlite", [(
            f"DELETE FROM moz_cookies WHERE (host=? OR host LIKE ?){scope}", args)])
    elif action == "ff_cookies_rest":
        cond = "".join(" AND host<>? AND host NOT LIKE ?" for _ in d["keep"])
        args = [since, until] + [a for k in d["keep"] for a in (k, "%." + k)]
        _execute(prof / "cookies.sqlite", [(f"DELETE FROM moz_cookies WHERE creationTime BETWEEN ? AND ?{cond}", args)])
    elif action in ("ff_passwords", "ff_passwords_old"):
        for name in FF_LOGINS:
            path = prof / name
            if path.is_file():
                box = json.loads(path.read_text("utf-8"))
                drop = (lambda t: since <= t <= until) if action == "ff_passwords" else (lambda t: t < since)
                box["logins"] = [x for x in box.get("logins", []) if not drop(x.get("timeCreated", 0) * 1000)]
                path.write_text(json.dumps(box), "utf-8")
    elif action == "ff_autofill":
        _execute(prof / "formhistory.sqlite", [(
            "DELETE FROM moz_formhistory WHERE firstUsed BETWEEN ? AND ?", (since, until))])
    elif action == "ff_history":
        _execute(prof / "places.sqlite", [
            # 다른 사람도 들렀던 주소는 내 방문을 뺀 수와 마지막 시각으로 되돌린다
            ("UPDATE moz_places SET visit_count=(SELECT COUNT(*) FROM moz_historyvisits WHERE place_id=moz_places.id"
             " AND visit_date NOT BETWEEN ? AND ?), last_visit_date=(SELECT MAX(visit_date) FROM moz_historyvisits"
             " WHERE place_id=moz_places.id AND visit_date NOT BETWEEN ? AND ?)"
             " WHERE id IN (SELECT place_id FROM moz_historyvisits WHERE visit_date BETWEEN ? AND ?)", (since, until) * 3),
            ("DELETE FROM moz_historyvisits WHERE visit_date BETWEEN ? AND ?", (since, until)),
            # 북마크된 주소는 남긴다
            ("DELETE FROM moz_places WHERE id NOT IN (SELECT place_id FROM moz_historyvisits)"
             " AND id NOT IN (SELECT fk FROM moz_bookmarks WHERE fk IS NOT NULL)", ()),
            ("DELETE FROM moz_annos WHERE place_id NOT IN (SELECT id FROM moz_places)", ()),
            ("DELETE FROM moz_inputhistory WHERE place_id NOT IN (SELECT id FROM moz_places)", ()),
            ("DELETE FROM moz_places_metadata WHERE place_id NOT IN (SELECT id FROM moz_places)", ()),
            ("DELETE FROM moz_places_metadata_search_queries WHERE id NOT IN"
             " (SELECT search_query_id FROM moz_places_metadata WHERE search_query_id IS NOT NULL)", ()),
            ("DELETE FROM moz_origins WHERE id NOT IN"
             " (SELECT origin_id FROM moz_places WHERE origin_id IS NOT NULL)", ()),
        ])
        for name in ("sessionstore.jsonlz4", "sessionstore-backups", "favicons.sqlite"):
            _remove_recent(prof / name, Span(span))       # 크롬과 같은 까닭
    elif action == "ff_stores":
        for p in (prof / "storage" / "default").glob("http*"):   # 브라우저 자체 데이터는 둔다
            _remove_recent(p, span)
        _remove_recent(prof / "webappsstore.sqlite", span)
    elif action == "ff_account":
        _remove(prof / "signedInUser.json")


# ---------------------------------------------------------------- 카카오톡

def _kakao_login_files(root):
    users = root / "users"
    return [f for f in users.iterdir() if f.is_file() and f.suffix.lower() == ".dat"] \
        if users.is_dir() else []


def scan_kakao(root, start):
    items = []
    files = _kakao_login_files(root)
    if files:
        times = [f.stat().st_mtime for f in files]
        ours = [t for t in times if within(t, start)]
        # 마지막으로 바뀐 것이 내 시간 밖이면 다른 사람이 그 뒤에 로그인한 것일 수 있다
        mine, last = bool(ours) and max(times) == max(ours), max(times)
        items.append(Item(
            "kakao:login", "로그인", "카카오톡 로그인 정보", HIGH if mine else ASK,
            f"{when(last)}에 이 PC에서 카카오톡에 로그인한 정보가 남아 있어요. "
            "지우지 않으면 다음 사람이 카톡을 켰을 때 내 계정이 뜨거나 자동으로 로그인될 수 있어요" if mine
            else f"{when(last)}에 저장된 카톡 정보라 내가 쓴 시간에 생긴 것이 아니에요. "
                 "다른 사람 것일 수 있어 체크하지 않았어요",
            mine, "kakao_login", {"root": str(root), "mine": mine, "start": start, "made": last, "clue": {"type": "메신저"}}))
    users = root / "users"
    chats = [d for d in users.iterdir() if d.is_dir() and not d.is_symlink()] if users.is_dir() else []
    recent = [d for d in chats
              if any(f.is_file() and within(f.stat().st_mtime, start) for f in d.rglob("*"))]
    if recent:
        items.append(Item(
            "kakao:chats", "로그인", "이 PC에 저장된 카톡 대화", ASK,
            "휴대폰에는 남아 있지만, PC에만 있던 옛 대화는 사라질 수 있어요",
            False, "kakao_chats", {"paths": [str(d) for d in recent]}))
    return items


# ---------------------------------------------------------------- 파일

_SECRET_WORD = r"(?:비밀번호|비번|암호|패스워드|password|passwd|pwd|pw|passcode|api[_ -]?key|access[_ -]?token|secret|토큰|token)"
# 값에 숫자나 기호가 있거나 영문 6자 이상일 때만 비밀값으로 본다.
# 보안 과제의 "password: 사용자가 입력하는 값" 같은 설명문을 잡지 않기 위해서다.
_SECRET_VALUE = r"(?:(?=\S*[0-9!@#$%^&*_\-])\S{4,}|[A-Za-z]{6,})"
_REGION = (r"(?:[가-힣]+(?:시|도)|서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주)")

PII = {
    "비밀값": re.compile(
        r"(?i)(?<![A-Za-z])" + _SECRET_WORD + r"(?![A-Za-z])(?:\s*[:=]\s*" + _SECRET_VALUE
        # 구분 기호 없이 띄어 쓴 경우는 영문·숫자·기호로만 된 값일 때만 ("비밀번호 12자리"는 아님)
        + r"|(?:은|는|이|가)?\s+(?=[!-~]*[0-9!@#$%^&*])[!-~]{4,}(?![가-힣]))"
        + r"|Bearer\s+\S+|sk-[A-Za-z0-9_-]{10,}"
        r"|(?:ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{20,}|AIza[0-9A-Za-z_-]{20,}"
        r"|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_.-]+"
        r"|(?<=[?&])(?:token|key|code|auth|sig|session|sid|access_token|api_key)=[^&\s]+"),
    "경로": re.compile(r"[A-Za-z]:\\[^\s\"']+|/(?:home|Users)/[^\s\"']+"),
    "주민등록번호": re.compile(r"(?<!\d)\d{6}\s?-\s?[1-8][\d*]{6}(?!\d)"),
    "면허번호": re.compile(r"(?<!\d)\d{2}-\d{2}-\d{6}-\d{2}(?!\d)"),
    "전화번호": re.compile(
        r"(?<![\d.])(?:\+?82[-.\s]?\(?0?|\(?0)\d{1,2}\)?[-.\s]?\d{3,4}[-.\s]?\d{4}(?!\d)"),
    "이메일": re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    "카드번호": re.compile(r"(?<!\d)(?:\d{4}[- ]\d{4}[- ]\d{4}[- ]\d{4}|\d{4}[- ]\d{6}[- ]\d{5})(?!\d)"),
    "계좌번호": re.compile(r"(?<!\d)\d{3,6}-\d{2,6}-\d{4,7}(?!\d)"),
    "학번": re.compile(r"(?:학번|학생번호)\s*[:：]?\s*\d{4,10}"),
    "생년월일": re.compile(
        r"(?:생년월일|생일|출생)\s*[:：]?\s*\d{2,4}\s?[.\-/년]\s?\d{1,2}\s?[.\-/월]\s?\d{1,2}일?"),
    # 번지(숫자)까지 있어야 주소로 본다. "성남시 분당구 정자동 일대" 같은 지역 이름은 잡지 않는다.
    "주소": re.compile(
        _REGION + r"\s[가-힣]+(?:구|군|시)(?:\s[가-힣]+구)?\s[가-힣\d]+(?:로|길|동|읍|면|리)\s?\d[\d-]*(?:번길\s?\d+)?"
        r"(?:\s?[가-힣A-Za-z\d]*\s?\d+동\s?\d+호|\s?\d+호)?"),
    "이름": re.compile(r"(?:이름|성명|작성자|제출자|지원자|신청인)\s*[:：]?\s*[가-힣]{2,4}"
                     r"|(?i:\bname)\s*[:：]\s*[A-Za-z]+(?:\s[A-Za-z]+){0,2}"),
    "긴숫자": re.compile(r"(?<!\d)\d{7,}(?!\d)"),
}


def find_pii(text):
    """개인정보 종류를 세고, 가린 글을 함께 돌려준다. 앞에서 가린 것은 뒤에서 또 세지 않는다."""
    found = {}
    for kind, pattern in PII.items():
        text, n = pattern.subn(f"[{kind}]", text)
        if n:
            found[kind] = n
    return found, text


def mask_name(name):
    """파일 이름에 있는 학번, 전화번호 같은 긴 숫자와 이메일을 가린다."""
    return re.sub(r"\d{6,}", "[숫자]", find_pii(name)[1])


def _zip_text(path, pattern):
    with zipfile.ZipFile(path) as z:
        out, total = [], 0
        for info in z.infolist():
            if re.fullmatch(pattern, info.filename) and info.file_size < 5_000_000:
                total += info.file_size
                if total > 10_000_000:      # 압축 해제 폭탄 방지
                    break
                xml = z.read(info).decode("utf-8", "replace")
                # 태그를 걷어내고, &#51060; &amp; 처럼 적힌 글자를 원래 글자로 되돌린다
                out.append(html.unescape(
                    re.sub(r"<[^>]+>", "", re.sub(r"</(?:w:p|a:p|hp:p|si|c)>", "\n", xml))))
        return "\n".join(out)


def read_text(path, limit=20000):
    """문서 앞부분의 글자만 꺼낸다. 못 읽는 형식이면 None."""
    ext = path.suffix.lower()
    try:
        if path.stat().st_size > 30_000_000:
            return None
        if ext in (".txt", ".csv", ".md", ".log", ".json", ".py", ".java", ".c", ".html"):
            raw = path.read_bytes()[:limit * 3]
            if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):       # 메모장의 '유니코드'(UTF-16) 저장
                return raw[:len(raw) // 2 * 2].decode("utf-16", "replace")[:limit]
            try:
                return raw.decode("utf-8-sig")[:limit]
            except UnicodeDecodeError:
                return raw.decode("cp949", "replace")[:limit]
        if ext == ".docx":
            return _zip_text(path, r"word/document\.xml")[:limit]
        if ext == ".pptx":
            return _zip_text(path, r"ppt/slides/slide\d+\.xml")[:limit]
        if ext == ".xlsx":
            # 글자는 sharedStrings에, 숫자로 적은 값과 일부 프로그램이 만든 글자는 시트 안에 있다
            return _zip_text(path, r"xl/(?:sharedStrings|worksheets/sheet\d+)\.xml")[:limit]
        if ext == ".hwpx":
            return _zip_text(path, r"Contents/section\d+\.xml")[:limit]
        if ext == ".hwp":
            import olefile
            with olefile.OleFileIO(str(path)) as ole:
                return ole.openstream("PrvText").read().decode("utf-16-le", "replace")[:limit]
        if ext == ".pdf":
            import logging
            from pypdf import PdfReader
            logging.getLogger("pypdf").setLevel(logging.CRITICAL)   # 깨진 PDF 경고가 화면에 찍히지 않게
            return "\n".join(p.extract_text() or "" for p in PdfReader(str(path)).pages[:3])[:limit]
    except Exception:       # 깨진 문서 하나 때문에 전체 탐색이 멈추면 안 된다
        return None
    return None


SKIP_NAMES = {"desktop.ini", "thumbs.db"}
SKIP_EXT = {".lnk", ".url"}
MAX_FILES = 300


def _created(st):
    if os.name != "nt":                       # 개발용 리눅스에는 만든 시각이 없을 수 있다
        return min(st.st_ctime, st.st_mtime)
    return getattr(st, "st_birthtime", st.st_ctime)


def scan_files(folders, start, own_dir=None):
    """돌려주는 값: (항목 목록, 개수 제한에 걸렸는지)"""
    # exe로 켰으면 그 파일만, 소스로 켰으면 소스 폴더만 뺀다. exe가 다운로드 폴더에 있어도 나머지는 검사해야 한다.
    own = own_dir if own_dir is not None and own_dir.is_file() else None
    own_dir = None if own else own_dir
    items, seen = [], set()
    for label, root in folders.items():
        if not root.is_dir():
            continue
        for cur, dirs, names in os.walk(root):
            here = Path(cur)
            depth = len(here.relative_to(root).parts)
            dirs[:] = [] if depth >= 3 else [
                d for d in dirs if not d.startswith(".") and d not in ("node_modules", "__pycache__")
                and not (here / d).is_symlink() and not _is_junction(here / d)
                and (own_dir is None or (here / d).resolve() != own_dir)]
            if own_dir is not None and here.resolve() == own_dir:
                dirs[:] = []
                continue                      # 우리 프로그램 폴더는 건너뛴다
            for name in names:
                path = here / name
                if own and here.resolve() == own.parent and name.lower() in (
                        own.name.lower(), own.name.lower() + ".old", own.name.lower() + ".new", "config.json", "relay.txt"):
                    continue                  # 우리 프로그램과 설정(내 AI 키가 들어 있다)
                if name.lower() in SKIP_NAMES or path.suffix.lower() in SKIP_EXT \
                        or name.startswith("~$") or path.is_symlink() or path in seen:
                    continue
                try:
                    st = path.stat()
                except OSError:
                    continue
                later = st.st_mtime > getattr(start, "until", FOREVER)   # 내가 일어난 뒤에 누가 고쳤다
                new = within(_created(st), start)
                if not new and not within(st.st_mtime, start):
                    continue                  # 앞사람 파일
                if len(items) >= MAX_FILES:
                    return items, True
                seen.add(path)
                what = "새로 생긴" if new else "있던 것을 이번에 고친"
                if later:
                    what, new = "생겼지만 내가 쓴 시간 뒤에 또 고쳐진", False
                text = read_text(path)
                pii, masked = find_pii(text or "")
                items.append(Item(
                    f"file:{path}", "파일", name, ASK, "", False, "file",
                    {"path": str(path), "folder": label, "size": st.st_size, "mtime": st.st_mtime,
                     "new": new, "later": later, "pii": pii, "readable": text is not None,
                     "context": f"{when(_created(st) if new or later else st.st_mtime)}에 {label} 폴더에 "
                                + what + " 파일이에요",
                     "excerpt": re.sub(r"\s+", " ", masked)[:300]}))
    return items, False


def _is_junction(path):
    return getattr(path, "is_junction", lambda: False)()


# ---------------------------------------------------------------- 탐색 / 삭제

def scan(env, start, own_dir=None, skip=(), tell=lambda step, what="": None):
    """돌려주는 값: (항목 목록, 검사하지 못한 것 목록). skip은 켜져 있어 이번에 건너뛸 브라우저 이름.
    tell(단계 0~3, 지금 보는 것)은 화면에 진행 상황을 알린다."""
    items, problems = [], []
    for finder, roots in ((scan_browser, env.browsers), (scan_firefox, env.firefox)):
        for name, root in roots.items():
            if name.startswith(tuple(skip)):
                continue
            tell(0, name)
            try:
                items += finder(name, root, start)
            except (sqlite3.Error, OSError) as e:
                problems.append(f"{name}: 검사하지 못했어요. 브라우저를 직접 닫고 다시 해주세요 ({e})")
    tell(0, "카카오톡")
    try:
        items += scan_kakao(env.kakao, start)
    except OSError as e:
        problems.append(f"카카오톡: 검사하지 못했어요 ({e})")
    import traces
    tell(1)
    try:
        items += traces.scan(env.traces or traces.env_paths(), start)
    except OSError as e:
        problems.append(f"윈도우 흔적: 일부를 검사하지 못했어요 ({e})")
    import accounts
    tell(2)
    more, failed = accounts.scan(env.places, start)
    items += more
    problems += failed
    tell(3)
    files, capped = scan_files(env.folders, start, own_dir)
    if capped:
        problems.append(f"파일이 많아 {MAX_FILES}개까지만 검사했어요")
    return items + files, problems


def _remove(path):
    path = Path(path)
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def failures(results, again):
    """정리 결과와 재검사 결과를 비교한다.
    돌려주는 값: ([(제목, 이유)], 사용 중이라 남긴 임시 파일 수)

    - 임시 파일/최근 문서는 다른 프로그램이 쓰는 중이면 못 지운다. 실패가 아니라 따로 센다.
    - 내 것만 지운 뒤 앞사람 것이 남아 같은 항목이 다시 보이는 것은 실패가 아니다.
    """
    remaining = {i.id for i in again if i.data.get("mine", True)}
    failed, in_use = [], 0
    for it, err in results:
        if err:
            failed.append((it.title, err))
        elif it.action == "trace_files":
            in_use += len(it.data.get("left", []))
        elif it.id in remaining:
            failed.append((it.title, "다시 검사했더니 아직 남아 있어요"))
    return failed, in_use


def clean(items, tell=lambda n: None, done=lambda n, error: None):
    """체크된 항목만 지운다. 돌려주는 값: [(항목, 오류 글 또는 None)]
    n번째를 지우기 직전에 tell(n), 끝난 뒤에 done(n, 오류)를 불러 화면에 알린다."""
    results = []
    for n, it in enumerate(items):
        tell(n)
        try:
            if it.action == "file":
                path = Path(it.data["path"])
                if path.is_dir() and not path.is_symlink():
                    raise OSError("파일이 폴더로 바뀌어서 지우지 않았어요")
                if path.exists() and path.stat().st_mtime != it.data["mtime"]:
                    raise OSError("검사한 뒤에 파일이 바뀌어서 지우지 않았어요")
                _remove(path)
            elif it.action == "kakao_login":
                for f in _kakao_login_files(Path(it.data["root"])):
                    # 내 로그인으로 판단되면 이번 세션에 바뀐 파일만 지운다
                    if not it.data.get("mine") or within(f.stat().st_mtime, it.data.get("start", 0)):
                        _remove(f)
            elif it.action == "kakao_chats":
                for d in it.data["paths"]:
                    _remove(d)
            elif it.action.startswith("trace_"):
                __import__("traces").clean(it.action, it.data)
            elif it.action.startswith("acct_"):
                import accounts
                accounts.clean(it.action, it.data)
            elif it.action.startswith("ff_"):
                _clean_firefox(it.action, it.data)
            else:
                _clean_browser(it.action, it.data)
            results.append((it, None))
        except (OSError, sqlite3.Error, ValueError) as e:
            results.append((it, str(e)))
        done(n, results[-1][1])
    return results
