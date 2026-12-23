"""빌드한 exe로 배포할 파일 묶음(upload 폴더)을 만든다. 깃허브 자동화와 build.bat이 함께 쓴다."""
import hashlib
import shutil
from pathlib import Path

here = Path(__file__).resolve().parent
exe, out = here / "dist/Checkout.exe", here / "upload"
shutil.rmtree(out, ignore_errors=True)
(out / "api").mkdir(parents=True)
(out / "public").mkdir()
shutil.copy2(exe, out / "public/Checkout.exe")
shutil.copy2(here / "relay/api/judge.py", out / "api/judge.py")
page = (here / "site/index.html").read_text("utf-8")
assert page.count("@SHA256@") == 1, "페이지에 파일 확인용 값 자리가 없어요"
digest = hashlib.sha256(exe.read_bytes()).hexdigest()
(out / "public/index.html").write_text(page.replace("@SHA256@", digest), "utf-8", newline="\n")
print("upload:", digest)
