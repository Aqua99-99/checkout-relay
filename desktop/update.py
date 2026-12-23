"""자동 업데이트. 켜져 있는 동안 5분마다 다운로드 페이지에 더 새 버전이 있는지 본다.
쓰는 중이면 사용자가 누를 때, 작업 표시줄에서 기다리는 중이면 알아서 받아 바꾼다.

- 주소는 우리 사이트 하나로 고정한다. 다른 곳으로 넘겨도 따라가지 않는다.
- 파일 확인값(SHA-256)과 크기가 맞을 때만 바꾼다. 틀리면 지금 버전을 그대로 둔다.
- 예전 버전으로는 바꾸지 않는다. 직접 만든 exe(BUILD = 0)와 소스 실행에서는 아무것도 하지 않는다.
확인할 때 이 PC나 파일 정보는 보내지 않는다.
"""
import hashlib
import http.client
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from build_number import BUILD

SITE = "https://checkoutrelay.vercel.app"
BIGGEST = 200 * 1024 * 1024


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _open(path, timeout):
    opener = urllib.request.build_opener(_Stay)
    return opener.open(urllib.request.Request(f"{SITE}{path}?t={time.time_ns()}", headers={"User-Agent": "checkout"}), timeout=timeout)


def possible():
    return BUILD > 0 and getattr(sys, "frozen", False) and sys.platform == "win32"


def read_info(raw):
    """사이트가 준 버전 정보. 모양이 이상하면 None."""
    try:
        info = json.loads(raw)
        build, digest, size = info["build"], info["sha256"], info["size"]
    except (ValueError, KeyError, TypeError):
        return None
    good = type(build) is int and type(size) is int and 0 < size <= BIGGEST \
        and isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest)
    return {"build": build, "sha256": digest, "size": size} if good else None


def newer():
    """더 새 버전이 있으면 그 정보, 없거나 확인하지 못하면 None. 인터넷이 없어도 앱은 그대로 돌아가야 한다."""
    if not possible():
        return None
    try:
        with _open("/version.json", 8) as r:
            info = read_info(r.read(4096))
    except (OSError, ValueError, http.client.HTTPException):
        return None
    return info if info and info["build"] > BUILD else None


def download(info, exe, tell=lambda part: None):
    """새 exe를 옆에 받아 확인한다. 문제가 있으면 받은 것을 지우고 ValueError(안내 문장)."""
    new = exe.with_name(exe.name + ".new")
    seen, digest = 0, hashlib.sha256()
    try:
        with _open("/Checkout.exe", 30) as r, open(new, "wb") as f:
            while chunk := r.read(256 * 1024):
                seen += len(chunk)
                if seen > info["size"]:
                    break
                digest.update(chunk)
                f.write(chunk)
                tell(seen / info["size"])
        if seen != info["size"] or digest.hexdigest() != info["sha256"]:
            raise ValueError("받은 파일이 사이트의 확인값과 달라서 바꾸지 않았어요. 지금 버전을 그대로 써도 돼요.")
    except PermissionError:
        raise ValueError("이 폴더에는 파일을 쓸 수 없어요. 프로그램을 바탕화면으로 옮긴 뒤 다시 해주세요.") from None
    except (OSError, http.client.HTTPException):
        new.unlink(missing_ok=True)
        raise ValueError("새 버전을 받지 못했어요. 인터넷을 확인하고 다시 해주세요. 지금 버전을 그대로 써도 돼요.") from None
    except ValueError:
        new.unlink(missing_ok=True)
        raise
    return new


def swap(exe, new):
    """켜져 있는 exe는 지울 수 없지만 이름은 바꿀 수 있다. 새 파일을 못 넣으면 원래대로 되돌린다."""
    old = exe.with_name(exe.name + ".old")
    old.unlink(missing_ok=True)
    os.replace(exe, old)
    try:
        os.replace(new, exe)
    except OSError:
        os.replace(old, exe)
        raise


def start_again(exe, *options):
    # PyInstaller로 만든 프로그램이 자기 자신을 새로 켤 때는 물려받은 설정을 지워야 한다
    return subprocess.Popen([str(exe), *options], cwd=exe.parent, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}, close_fds=True)


def sweep(exe):
    """지난 업데이트가 남긴 예전 파일을 지운다. 예전 프로그램이 꺼지는 중이면 잠깐 기다린다."""
    for name in (exe.name + ".old", exe.name + ".new"):
        for _ in range(20):
            try:
                exe.with_name(name).unlink(missing_ok=True)
                break
            except OSError:
                time.sleep(.5)
