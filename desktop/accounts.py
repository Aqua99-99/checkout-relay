"""체크아웃 - 브라우저 밖에 남는 로그인과 인증 정보

 - 프로그램 로그인: 디스코드, 슬랙, VS Code, 게임 런처 등
 - 인증 파일: 공동인증서, SSH 키, 깃·클라우드 인증 정보
 - 윈도우 자격 증명, Office 계정, 원격 접속 기록, 명령 기록, 휴지통

원칙
 1. 비밀번호, 토큰, 인증서의 내용은 읽지 않는다. 있는지와 시각만 본다.
 2. 이번에 '새로 생긴' 것만 미리 체크한다. 전부터 있다가 이번에 바뀌기만 한 것은
    앞사람 로그인일 수 있어 체크하지 않고 물어본다. 이번에 건드리지 않은 것은 보여주지 않는다.
 3. 되돌리기 어려운 인증서와 SSH 키는 새로 생겼어도 미리 체크하지 않는다.
 4. 정해 둔 위치만 지운다. 프로그램 자체와 설정 폴더 전체는 지우지 않는다.
"""
import os
import re
import struct
import sys
from pathlib import Path

import core
from core import ASK, HIGH, MID, Item, when, within

ELECTRON = ("Local Storage", "Session Storage", "IndexedDB", "Network", "Cookies", "Cookies-journal", "Partitions")

# (이름, 실행 파일, 기준 폴더, 프로그램 폴더, 로그인이 들어 있는 하위 경로)
PROGRAMS = [
    ("디스코드", "Discord.exe", "roaming", "discord", ELECTRON),
    ("슬랙", "slack.exe", "roaming", "Slack", ELECTRON),
    ("노션", "Notion.exe", "roaming", "Notion", ELECTRON),
    ("피그마", "Figma.exe", "roaming", "Figma", ELECTRON),
    ("깃허브 데스크톱", "GitHubDesktop.exe", "roaming", "GitHub Desktop", ELECTRON),
    ("클로드 앱", "claude.exe", "roaming", "Claude", ELECTRON + ("config.json",)),
    ("챗GPT 앱", "ChatGPT.exe", "local", "Packages/OpenAI.ChatGPT-Desktop_*/LocalCache/Roaming/ChatGPT", ELECTRON),
    ("팀즈", "ms-teams.exe", "local", "Packages/MSTeams_8wekyb3d8bbwe/LocalCache/Microsoft/MSTeams", ("EBWebView",)),
    ("줌", "Zoom.exe", "roaming", "Zoom", ("data",)),
    ("텔레그램", "Telegram.exe", "roaming", "Telegram Desktop", ("tdata",)),
    ("라인", "LINE.exe", "local", "LINE", ("Data",)),
    ("스포티파이", "Spotify.exe", "roaming", "Spotify", ("Users", "prefs")),
    ("스팀", "steam.exe", "local", "Steam", ("local.vdf",)),
    ("스팀 계정 목록", "steam.exe", "programs", "Steam/config", ("loginusers.vdf",)),
    ("라이엇(롤·발로란트)", "RiotClientServices.exe", "local", "Riot Games/Riot Client/Data",
     ("RiotGamesPrivateSettings.yaml",)),
    ("배틀넷", "Battle.net.exe", "roaming", "Battle.net", ("Battle.net.config",)),
]

# VS Code 계열: 로그인 토큰만 DB 안에서 줄 단위로 지운다 (설정과 확장은 그대로)
EDITORS = [("VS Code", "Code.exe", "Code"), ("커서", "Cursor.exe", "Cursor")]

# (이름, 기준 폴더, 경로, 이유, 미리 체크해도 되는지)
SECRETS = [
    ("깃 인증 정보", "home", (".git-credentials", ".netrc", "_netrc"),
     "깃허브 같은 저장소의 아이디와 토큰이 글자 그대로 들어 있을 수 있어요", True),
    ("깃 사용자 정보", "home", (".gitconfig",),
     "다음 사람이 커밋하면 내 이름과 이메일로 올라가요", True),
    ("깃허브 CLI 로그인", "roaming", ("GitHub CLI/hosts.yml",),
     "다음 사람이 명령창에서 내 깃허브 저장소를 다룰 수 있어요", True),
    ("개발 도구 인증 정보", "home",
     (".npmrc", ".pypirc", ".docker/config.json", ".kaggle/kaggle.json", ".aws/credentials", ".aws/sso/cache"),
     "클라우드나 패키지 저장소의 키가 들어 있을 수 있어요. 요금이 나올 수도 있어요", True),
    ("FTP 접속 정보", "roaming", ("FileZilla/recentservers.xml", "FileZilla/sitemanager.xml"),
     "접속한 서버 주소와 비밀번호가 들어 있을 수 있어요", True),
    ("명령 기록", "roaming", ("Microsoft/Windows/PowerShell/PSReadLine/ConsoleHost_history.txt",),
     "파워셸에 입력한 명령과 그 안에 적은 비밀번호·주소가 남아 있을 수 있어요", True),
    ("프로그래밍 명령 기록", "home", (".python_history", ".bash_history", ".mysql_history", ".node_repl_history"),
     "입력한 코드와 명령이 남아 있어요. DB 비밀번호가 섞여 있을 수도 있어요", True),
    ("스티커 메모", "local",
     ("Packages/Microsoft.MicrosoftStickyNotes_8wekyb3d8bbwe/LocalState/plum.sqlite",),
     "메모장에 붙여 둔 내용이 다음 사람에게 그대로 보여요. 필요한 메모는 먼저 옮기세요", False),
]
CERTS = [("locallow", "NPKI"), ("home", "NPKI")]
NOT_KEYS = ("known_hosts", "known_hosts.old", "config", "authorized_keys")

# 시각이 없는 레지스트리 기록. 통째로 지워야 해서 미리 체크하지 않는다
REG_KEYS = [
    ("Office 로그인 계정", r"Software\Microsoft\Office\16.0\Common\Identity", "로그인",
     "워드·엑셀에 로그인한 마이크로소프트 계정이 남아 있어요. 다음 사람이 내 원드라이브 문서를 열 수 있어요"),
    ("원격 데스크톱 접속 기록", r"Software\Microsoft\Terminal Server Client\Servers", "브라우저",
     "접속한 컴퓨터 주소와 사용자 이름이 남아 있어요"),
    ("PuTTY 접속 기록", r"Software\SimonTatham\PuTTY\Sessions", "브라우저",
     "접속한 서버 주소와 사용자 이름이 남아 있어요"),
    ("워드 최근 문서", r"Software\Microsoft\Office\16.0\Word\File MRU", "브라우저", "워드 첫 화면에 연 문서 이름이 보여요"),
    ("엑셀 최근 문서", r"Software\Microsoft\Office\16.0\Excel\File MRU", "브라우저", "엑셀 첫 화면에 연 문서 이름이 보여요"),
    ("파워포인트 최근 문서", r"Software\Microsoft\Office\16.0\PowerPoint\File MRU", "브라우저",
     "파워포인트 첫 화면에 연 문서 이름이 보여요"),
]

# 윈도우 자격 증명 중 사람이 로그인해서 생기는 것만. 윈도우가 쓰는 것은 건드리지 않는다
CREDENTIALS = [("git:", "깃"), ("github", "깃허브"), ("gh:", "깃허브 CLI"), ("microsoftoffice", "Office"),
               ("termsrv/", "원격 데스크톱"), ("vscode", "VS Code"), ("adobe", "어도비"), ("docker", "도커")]


def real_places():
    home = Path.home()
    return {"home": home,
            "roaming": Path(os.environ.get("APPDATA", home / "AppData/Roaming")),
            "local": Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local")),
            "locallow": home / "AppData/LocalLow",
            "programs": Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")),
            "recycle": _recycle_folders(), "windows": sys.platform == "win32"}


def _safe(path):
    """바로 가기 폴더(링크)를 따라가 엉뚱한 곳을 지우지 않게 한다."""
    return path.exists() and not path.is_symlink() and not core._is_junction(path)


def _made(path):
    return core._created(path.stat())


def _judge(paths, start):
    """돌려주는 값: '내것' / '애매' / None(이번에 건드리지 않음), 문장에 넣을 시각"""
    try:
        made = min(_made(p) for p in paths)
        later = any(p.stat().st_mtime > getattr(start, "until", core.FOREVER) for p in paths)
        if within(made, start) and not later:
            return "내것", made
        if any(within(_made(p), start) or core._touched(p, start) for p in paths):
            return "애매", made
    except OSError:
        pass
    return None, 0


def _path_item(key, group, title, paths, start, why, level=HIGH, precheck=True, exe=""):
    state, made = _judge(paths, start)
    if not state:
        return []
    mine = state == "내것"
    head = f"{when(made)}에 이 PC에 새로 생겼어요. " if mine else \
        "내가 쓴 시간 앞뒤로도 쓰인 흔적이 있어요. 다른 사람 것일 수 있어 체크하지 않았어요. "
    if mine and not precheck:
        head += "되돌릴 수 없으니 원본이나 백업이 있는지 확인하고 체크하세요. "
    return [Item(key, group, title, level if mine else ASK, head + why, mine and precheck, "acct_paths",
                 {"paths": [str(p) for p in paths], "exe": exe, "made": made,
                  **({"clue": {"type": "프로그램"}} if key.startswith("app:") else {})})]


# ---------------------------------------------------------------- 탐색

def scan(places, start):
    """돌려주는 값: (항목 목록, 검사하지 못한 것 목록). 하나가 실패해도 나머지는 계속한다."""
    items, problems = [], []
    if not places:
        return items, problems
    for label, finder in (("프로그램 로그인", _programs), ("편집기 로그인", _editors), ("인증 파일", _secrets),
                          ("공동인증서", _certs), ("SSH 키", _ssh), ("휴지통", _recycle),
                          ("윈도우 자격 증명", _credentials), ("계정·접속 기록", _registry)):
        try:
            items += finder(places, start)
        except Exception as e:
            problems.append(f"{label}: 검사하지 못했어요 ({type(e).__name__})")
    return items, problems


def _programs(places, start):
    items = []
    for name, exe, base, folder, subs in PROGRAMS:
        for n, root in enumerate(sorted(places[base].glob(folder))):
            paths = [root / s for s in subs if _safe(root / s)]
            if paths:
                items += _path_item(
                    f"app:{name}:{n}", "로그인", f"{name} 로그인", paths, start,
                    f"지우지 않으면 다음 사람이 {name}을(를) 켰을 때 내 계정으로 들어갈 수 있어요"
                    .replace("을(를)", _particle(name)), exe=exe)
    return items


def _particle(word):
    last = re.sub(r"\(.*\)", "", word).strip()[-1]
    if "가" <= last <= "힣":
        return "을" if (ord(last) - 0xAC00) % 28 else "를"
    return "를"


def _editors(places, start):
    items = []
    for name, exe, folder in EDITORS:
        db = places["roaming"] / folder / "User/globalStorage/state.vscdb"
        count = len(core._query(db, "SELECT 1 FROM ItemTable WHERE key LIKE 'secret://%'"))
        if not count:
            continue
        state, made = _judge([db], start)
        if state:
            mine = state == "내것"
            items.append(Item(
                f"editor:{name}", "로그인", f"{name} 로그인 {count}개", HIGH if mine else ASK,
                (f"{when(made)} 이후에 로그인한 깃허브·확장 프로그램 계정이 남아 있어요. " if mine else
                 "이번에 쓴 편집기에 로그인이 남아 있어요. 전부터 있던 앞사람 것일 수 있어 체크하지 않았어요. ")
                + "다음 사람이 내 저장소와 AI 도구를 쓸 수 있어요", mine, "acct_editor", {"db": str(db), "exe": exe}))
    return items


def _secrets(places, start):
    items = []
    for name, base, rels, why, precheck in SECRETS:
        paths = [places[base] / r for r in rels if _safe(places[base] / r)]
        for p in paths:                 # 파일마다 생긴 시각이 달라 따로 판단한다
            title = name if len(paths) == 1 else f"{name} ({p.name})"
            items += _path_item(f"secret:{p}", "로그인" if "기록" not in name and "메모" not in name else "브라우저",
                                title, [p], start, why, HIGH if "인증" in name or "로그인" in name or "FTP" in name
                                else MID, precheck)
    return items


def _certs(places, start):
    """인증서 폴더 이름에는 사람 이름이 들어 있어 화면에 보여주지 않는다."""
    fresh, touched, made = [], [], []
    for base, rel in CERTS:
        root = places[base] / rel
        if not _safe(root):
            continue
        for user in root.glob("*/USER/*"):
            if user.is_dir() and _safe(user):
                state, t = _judge([user], start)
                if state == "내것":
                    fresh.append(user)
                    made.append(t)
                elif state:
                    touched.append(user)
    items = []
    if fresh:
        items.append(Item(
            "cert:new", "로그인", f"공동인증서 {len(fresh)}개", HIGH,
            f"{when(min(made))}에 이 PC로 복사된 인증서예요. 비밀번호까지 알려지면 은행과 정부 사이트에서 나인 척할 수 있어요. "
            "지우면 되돌릴 수 없으니 휴대폰이나 USB에 원본이 있는지 확인하고 체크하세요",
            False, "acct_paths", {"paths": [str(p) for p in fresh], "exe": ""}))
    if touched:
        items.append(Item(
            "cert:old", "로그인", f"전부터 있던 공동인증서 {len(touched)}개", ASK,
            "내가 앉기 전부터 있던 인증서라 앞사람 것일 수 있어요. 내 것이 확실할 때만 체크하세요",
            False, "acct_paths", {"paths": [str(p) for p in touched], "exe": ""}))
    return items


def _ssh(places, start):
    root = places["home"] / ".ssh"
    if not root.is_dir() or not _safe(root):
        return []
    keys = [p for p in root.iterdir() if p.is_file() and _safe(p)
            and p.name not in NOT_KEYS and p.suffix != ".pub" and within(_made(p), start)]
    if not keys:
        return []
    paths = keys + [p.with_name(p.name + ".pub") for p in keys if p.with_name(p.name + ".pub").is_file()]
    return _path_item("ssh", "로그인", f"SSH 키 {len(keys)}개", paths, start,
                      "이 키로 내 서버나 깃허브에 비밀번호 없이 들어갈 수 있어요", precheck=False)


# ---------------------------------------------------------------- 휴지통

def _recycle_folders():
    """내 계정의 휴지통만. 다른 사용자의 휴지통은 보지 않는다."""
    if sys.platform != "win32":
        return []
    try:
        found = re.search(r"S-1-[\d-]+", core._run(["whoami", "/user", "/fo", "csv", "/nh"]).stdout)
    except Exception:
        return []
    if not found:
        return []
    return [p for p in (Path(f"{d}:/$Recycle.Bin/{found.group(0)}") for d in "CDEF") if p.is_dir()]


def _deleted_at(info):
    """$I 파일의 앞 24바이트: 버전, 원래 크기, 버린 시각."""
    with open(info, "rb") as f:
        head = f.read(24)
    return struct.unpack("<QQQ", head)[2] / 10_000_000 - core.EPOCH_GAP if len(head) == 24 else 0


def _recycle(places, start):
    pairs = []
    for folder in places["recycle"]:
        for info in folder.glob("$I*"):
            try:
                if within(_deleted_at(info), start):
                    pairs.append(str(info))
            except OSError:
                pass
    if not pairs:
        return []
    return [Item("recycle", "브라우저", f"휴지통에 버린 파일 {len(pairs)}개", MID,
                 "이번에 버린 파일이 휴지통에 그대로 있어요. 다음 사람이 '복원'만 누르면 다시 열어볼 수 있어요. "
                 "내가 앉은 뒤에 버린 것만 비워요", True, "acct_recycle", {"infos": pairs})]


# ---------------------------------------------------------------- 윈도우 자격 증명, 레지스트리

def _cred_api():
    import ctypes
    from ctypes import wintypes

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                    ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
                    ("BlobSize", wintypes.DWORD), ("Blob", ctypes.c_void_p), ("Persist", wintypes.DWORD),
                    ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]
    api = ctypes.WinDLL("advapi32", use_last_error=True)
    api.CredEnumerateW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                   ctypes.POINTER(ctypes.POINTER(ctypes.POINTER(CREDENTIAL)))]
    api.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    api.CredFree.argtypes = [ctypes.c_void_p]
    return ctypes, wintypes, CREDENTIAL, api


def list_credentials():
    """[(이름, 종류, 마지막으로 저장한 시각)]. 비밀번호 칸은 읽지 않는다."""
    ctypes, wintypes, CREDENTIAL, api = _cred_api()
    count, box = wintypes.DWORD(), ctypes.POINTER(ctypes.POINTER(CREDENTIAL))()
    if not api.CredEnumerateW(None, 0, ctypes.byref(count), ctypes.byref(box)):
        return []                       # 저장된 것이 없을 때도 여기로 온다
    try:
        out = []
        for i in range(count.value):
            c = box[i].contents
            t = (c.LastWritten.dwHighDateTime << 32) + c.LastWritten.dwLowDateTime
            out.append((c.TargetName or "", c.Type, t / 10_000_000 - core.EPOCH_GAP))
        return out
    finally:
        api.CredFree(box)


def credential_name(target):
    """사람이 로그인해서 생긴 것이면 보여줄 이름, 아니면 None."""
    bare = target.split("target=", 1)[-1].lower()
    return next((name for start, name in CREDENTIALS if bare.startswith(start)), None)


def _credentials(places, start):
    if not places["windows"]:
        return []
    items = []
    for target, kind, t in list_credentials():
        name = credential_name(target)
        if name and within(t, start):
            items.append(Item(
                f"cred:{kind}:{target}", "로그인", f"윈도우에 저장된 {name} 로그인", HIGH,
                f"{when(t)}에 윈도우 자격 증명에 저장됐어요. 프로그램이 묻지 않고 내 {name} 계정으로 연결해요",
                True, "acct_cred", {"target": target, "type": kind}))
    return items


def _registry(places, start):
    if not places["windows"]:
        return []
    import winreg
    items = []
    for name, key, group, why in REG_KEYS:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                info = winreg.QueryInfoKey(k)
        except OSError:
            continue
        if info[0] or info[1]:
            items.append(Item(
                f"reg:{key}", group, name, ASK,
                why + ". 언제 생겼는지 알 수 없어 앞사람 것까지 통째로 지워지니 직접 체크하세요",
                False, "trace_reg", {"key": key}))
    return items


# ---------------------------------------------------------------- 삭제

def clean(action, data):
    if action == "acct_paths":
        for p in map(Path, data["paths"]):
            if _safe(p):
                core._remove(p)
    elif action == "acct_editor":
        core._execute(Path(data["db"]), [("DELETE FROM ItemTable WHERE key LIKE 'secret://%'", ())])
        backup = Path(data["db"] + ".backup")       # 편집기가 만드는 사본에도 토큰이 있다
        if backup.is_file():
            core._execute(backup, [("DELETE FROM ItemTable WHERE key LIKE 'secret://%'", ())])
    elif action == "acct_recycle":
        for info in map(Path, data["infos"]):
            body = info.with_name("$R" + info.name[2:])
            if _safe(body):
                core._remove(body)
            if _safe(info):                          # 내용을 지운 뒤에 목록에서 뺀다
                core._remove(info)
    elif action == "acct_cred":
        ctypes, _, _, api = _cred_api()
        if not api.CredDeleteW(data["target"], data["type"], 0):
            raise OSError(f"자격 증명을 지우지 못했어요 (오류 {ctypes.get_last_error()})")


def needs_closing(items):
    """체크한 것을 지우려면 닫아야 하는 프로그램. {실행 파일: 이름}"""
    names = {exe: name for name, exe, *_ in PROGRAMS + EDITORS if name != "스팀 계정 목록"}
    return {i.data["exe"]: names[i.data["exe"]] for i in items
            if i.action.startswith("acct_") and i.data.get("exe") in names}
