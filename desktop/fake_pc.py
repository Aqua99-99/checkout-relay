"""자동 검사용 가짜 PC. 전부 지어낸 정보이고 임시 폴더 안에만 만든다. 앱(exe)에는 들어가지 않는다."""
import json
import os
import shutil
import sqlite3
import struct
import tempfile
import time
import zipfile
from pathlib import Path

from core import Env, to_chrome


def _db(path, script, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.executescript(script)
    for sql, args in rows:
        con.execute(sql, args)
    con.commit()
    con.close()


def _docx(path, text):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", "".join(f"<w:p>{line}</w:p>" for line in text.split("\n")))


def _recycled(folder, name, when, body=b"demo"):
    folder.mkdir(parents=True, exist_ok=True)
    path = "C:\\Users\\demo\\Desktop\\" + name
    (folder / ("$I" + name)).write_bytes(struct.pack("<QQQI", 2, len(body), to_chrome(when) * 10, len(path) + 1)
                                         + (path + "\0").encode("utf-16-le"))
    (folder / ("$R" + name)).write_bytes(body)


def make(root=None):
    """돌려주는 값: (Env, 시작 시각)"""
    root = Path(root or Path(tempfile.gettempdir()) / "checkout_demo")
    if root.exists():
        shutil.rmtree(root)
    now = time.time()
    start = now - 2 * 3600
    mine, old = to_chrome(now - 600), to_chrome(start - 86400)

    chrome = root / "Chrome"
    prof = chrome / "Default"
    cookie = "INSERT INTO cookies VALUES(?,?,?)"
    _db(prof / "Network/Cookies", "CREATE TABLE cookies(host_key TEXT, name TEXT, creation_utc INTEGER);", [
        (cookie, (".google.com", "SID", mine)),
        (cookie, (".naver.com", "NID_AUT", mine)),
        (cookie, (".instagram.com", "sessionid", old)),        # 이전 사용자
        (cookie, ("lms.example.ac.kr", "JSESSIONID", mine)),
    ])
    login = "INSERT INTO logins VALUES(?,?,0)"
    _db(prof / "Login Data",
        "CREATE TABLE logins(origin_url TEXT, date_created INTEGER, blacklisted_by_user INTEGER);", [
            (login, ("https://lms.example.ac.kr", mine)),
            (login, ("https://shop.example.com", mine)),
        ])
    _db(prof / "Web Data", "CREATE TABLE autofill(name TEXT, value TEXT, date_created INTEGER);"
        "CREATE TABLE credit_cards(guid TEXT, date_modified INTEGER);",
        [("INSERT INTO credit_cards VALUES('demo',?)", (int(now - 600),))] + [("INSERT INTO autofill VALUES(?,?,?)", (n, "가짜 값", int(now - 600)))
         for n in ("name", "phone", "student_id")])
    hist = []
    for i in range(1, 39):
        hist += [("INSERT INTO urls VALUES(?,?)", (i, f"https://example.com/{i}")),
                 ("INSERT INTO visits VALUES(?,?,?)", (i, i, mine))]
    hist += [("INSERT INTO urls VALUES(99,'https://example.com/old')", ()),
             ("INSERT INTO visits VALUES(99,99,?)", (old,)),
             ("INSERT INTO downloads VALUES(1,?)", (mine,))]
    _db(prof / "History",
        "CREATE TABLE urls(id INTEGER, url TEXT); CREATE TABLE visits(id INTEGER, url INTEGER, visit_time INTEGER);"
        "CREATE TABLE downloads(id INTEGER, start_time INTEGER);", hist)
    (prof / "Preferences").write_text(json.dumps({"account_info": []}), "utf-8")

    whale = root / "Whale"
    _db(whale / "Default/Network/Cookies",
        "CREATE TABLE cookies(host_key TEXT, name TEXT, creation_utc INTEGER);",
        [(cookie, (".naver.com", "NID_AUT", mine))])
    (whale / "Default/Preferences").write_text("{}", "utf-8")

    fox = root / "Firefox"
    fp = fox / "demo.default-release"
    us, us_old = int((now - 600) * 1e6), int((start - 86400) * 1e6)
    _db(fp / "cookies.sqlite", "CREATE TABLE moz_cookies(host TEXT, name TEXT, creationTime INTEGER);",
        [("INSERT INTO moz_cookies VALUES(?,?,?)", (".github.com", "user_session", us))])
    _db(fp / "places.sqlite",
        "CREATE TABLE moz_places(id INTEGER, url TEXT);"
        "CREATE TABLE moz_historyvisits(id INTEGER, place_id INTEGER, visit_date INTEGER);"
        "CREATE TABLE moz_bookmarks(id INTEGER, fk INTEGER);",
        [("INSERT INTO moz_places VALUES(1,'https://example.com/new'),(2,'https://example.com/old'),"
          "(3,'https://example.com/bookmark')", ()),
         ("INSERT INTO moz_historyvisits VALUES(1,1,?),(2,2,?),(3,3,?)", (us, us_old, us)),
         ("INSERT INTO moz_bookmarks VALUES(1,3)", ())])
    (fp / "logins.json").write_text(json.dumps({"logins": [
        {"hostname": "https://example.com", "timeCreated": us // 1000},
        {"hostname": "https://old.example.com", "timeCreated": us_old // 1000}]}), "utf-8")

    recent = root / "Recent"
    recent.mkdir()
    for n in ("이력서 홍길동.lnk", "방화벽 과제.lnk", "MT 정산표.lnk"):
        (recent / n).write_bytes(b"shortcut")
    tmp = root / "Temp"
    tmp.mkdir()
    (tmp / "download.crdownload").write_bytes(b"0" * 2_000_000)
    (tmp / "preview.tmp").write_bytes(b"doc")
    (root / "Clipboard.txt").write_text("복사해 둔 가짜 비밀번호", "utf-8")

    kakao = root / "KakaoTalk"
    (kakao / "users/abc123").mkdir(parents=True)
    (kakao / "users/login_list.dat").write_bytes(b"demo")
    (kakao / "users/abc123/chat.edb").write_bytes(b"demo")

    # 브라우저 밖의 로그인
    roaming, local, low, home = root / "Roaming", root / "Local", root / "LocalLow", root / "Home"
    for d in (roaming / "discord/Local Storage/leveldb", low / "NPKI/yessign/USER/cn=demo",
              roaming / "Microsoft/Windows/PowerShell/PSReadLine", local, home):
        d.mkdir(parents=True)
    (roaming / "discord/Local Storage/leveldb/000003.log").write_bytes(b"demo")
    (low / "NPKI/yessign/USER/cn=demo/signCert.der").write_bytes(b"demo")
    (home / ".git-credentials").write_text("https://demo:fake@example.com", "utf-8")
    (roaming / "Microsoft/Windows/PowerShell/PSReadLine/ConsoleHost_history.txt").write_text("ssh demo@example.com", "utf-8")
    trash = root / "Recycle"
    _recycled(trash, "NEW.docx", now - 600)
    _recycled(trash, "OLD.docx", start - 86400)              # 앞사람이 버린 것

    down, desk, docs = root / "Downloads", root / "Desktop", root / "Documents"
    for d in (down, desk, docs):
        d.mkdir()
    _docx(down / "이력서_홍길동.docx",
          "이력서\n이름: 홍길동\n전화 010-0000-0000\n주소 대구시 남구 가짜로 12\nhong@example.com")
    (down / "실습자료_3주차.txt").write_text("3주차 실습: 방화벽 규칙을 작성하고 결과를 확인한다.", "utf-8")
    _docx(desk / "네트워크보안_과제_최종.docx",
          "네트워크 보안 과제\n학번: 20260000\n이름: 홍길동\n1. 방화벽의 역할을 설명하시오.")
    (desk / "새 텍스트 문서.txt").write_text("와이파이 바꾼 거 메모\n계좌 000-00-000000 월세 보내기", "utf-8")
    (docs / "프로그램_설치.exe").write_bytes(b"MZ demo")
    before = docs / "이전사용자_레포트.txt"
    before.write_text("이전 사용자의 파일입니다.", "utf-8")
    _make_old(before, start - 86400)
    return Env({"크롬": chrome, "웨일": whale}, kakao,
               {"다운로드": down, "바탕화면": desk, "문서": docs}, test=True,
               firefox={"파이어폭스": fox},
               places={"home": home, "roaming": roaming, "local": local, "locallow": low,
                       "programs": root / "Programs", "recycle": [trash], "windows": False},
               traces={"recent": recent, "temp": tmp,
                       "clipboard": root / "Clipboard.txt"}), start


def _make_old(path, when):
    os.utime(path, (when, when))
    if os.name != "nt":
        return
    # 윈도우는 만든 시각이 따로 있어서 그것도 옛날로 돌린다
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                              wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k.SetFileTime.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 3
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    v = to_chrome(when) * 10
    ft = wintypes.FILETIME(v & 0xFFFFFFFF, v >> 32)
    h = k.CreateFileW(str(path), 0x100, 0, None, 3, 0x80, None)
    if h and h != wintypes.HANDLE(-1).value:
        k.SetFileTime(h, ctypes.byref(ft), None, None)
        k.CloseHandle(h)
