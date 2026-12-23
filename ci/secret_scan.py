"""키나 개인 설정이 저장소에 섞였는지 본다. 찾으면 배포를 멈춘다. 찾은 값은 출력하지 않는다."""
import re
import subprocess
import sys
from pathlib import Path

KEYS = re.compile(rb"\bsk-[0-9A-Za-z_-]{30,}|baze_[0-9A-Za-z]{30,}|AIza[0-9A-Za-z_-]{35}|AQ\.[0-9A-Za-z_-]{30,}|gh[pousr]_[0-9A-Za-z]{36}|github_pat_\w{40,}"
                  rb"|-----BEGIN [A-Z ]*PRIVATE KEY-----")
FORBIDDEN = {"config.json", "config.json.txt", ".env"}
bad = []
for name in subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0"):
    path = Path(name)
    if not name or not path.is_file():
        continue
    if path.name in FORBIDDEN:
        bad.append(f"{name}: 올리면 안 되는 설정 파일")
    elif path.suffix not in (".exe", ".ico", ".png") and KEYS.search(path.read_bytes()):
        bad.append(f"{name}: 키처럼 보이는 글자")
print("\n".join(bad) or "키나 개인 설정이 없어요")
sys.exit(bool(bad))
