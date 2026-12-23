"""배포가 끝나 실제 주소에서 새 파일이 내려오는지 확인한다. AI 사용량은 쓰지 않는다."""
import hashlib
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

site = os.environ["SITE"].rstrip("/")
want = hashlib.sha256(Path("public/Checkout.exe").read_bytes()).hexdigest()


def get(path):
    req = urllib.request.Request(f"{site}{path}?t={time.time_ns()}", headers={"User-Agent": "checkout-ci"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


why = ""
for _ in range(int(os.environ.get("TRIES", "40"))):
    try:
        if want not in get("/").decode("utf-8"):
            why = "페이지가 아직 예전 버전"
        elif hashlib.sha256(get("/Checkout.exe")).hexdigest() != want:
            why = "exe가 아직 예전 버전"
        elif json.loads(get("/version.json")).get("sha256") != want:
            why = "업데이트 정보가 아직 예전 버전"
        elif json.loads(get("/api/judge")).get("key_registered") is not True:
            why = "AI 서버에 키가 없음"
        else:
            print("배포 확인: 페이지, exe, AI 서버가 모두 새 버전이고 정상이에요")
            sys.exit(0)
    except Exception as e:
        why = f"접속 실패 ({type(e).__name__})"
    time.sleep(float(os.environ.get("WAIT", "15")))
print("::error::배포를 확인하지 못했어요:", why, "- Vercel의 Deployments에서 막힌 이유를 확인하세요")
sys.exit(1)
