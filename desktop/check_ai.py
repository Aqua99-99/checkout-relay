"""AI 연결만 따로 확인한다. 실행: py check_ai.py

config.json의 키를 화면에 보여주지 않고, 가짜 파일 1개로 판단 요청만 보낸다.
성공하면 모델 이름과 AI 판단을, 실패하면 확인할 곳을 알려준다.
"""
import sys
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import ai

APP_DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent


def main():
    config = ai.load_config(APP_DIR)
    if not config:
        print("AI 연결 설정이 없어요. 둘 중 하나가 필요해요.")
        print("- relay.txt: 중계 서버 주소 한 줄 (여러 PC에서 쓸 때)")
        print("- config.json: 내 Gemini API 키 (내 PC나 USB에서만)")
        return 1
    sample = SimpleNamespace(
        title="네트워크보안_과제_최종.docx",
        data={"folder": "바탕화면", "size": 20480, "new": True, "pii": {},
              "excerpt": "네트워크 보안 과제. 방화벽의 역할을 설명하시오."})
    try:
        verdict = ai.ask_ai(config, [sample])
    except urllib.error.HTTPError as e:
        print(f"AI 연결 실패 (HTTP {e.code}).")
        try:
            print(e.read().decode("utf-8", "replace")[:500])
        except Exception:
            pass
        print("인터넷과 relay.txt 주소 또는 config.json의 키·모델 이름을 확인하세요.")
        print("앱은 이 상태에서도 기본 규칙으로 동작해요.")
        return 1
    except Exception as e:
        print(f"AI 연결 실패 ({type(e).__name__}).")
        print("인터넷과 relay.txt 주소 또는 config.json의 키·모델 이름을 확인하세요.")
        print("앱은 이 상태에서도 기본 규칙으로 동작해요.")
        return 1
    if 0 not in verdict:
        print("AI가 답했지만 형식이 맞지 않아요. 앱은 기본 규칙으로 동작해요.")
        return 1
    kind, advice, reason = verdict[0]
    print("AI 연결 성공: " + ("중계 서버" if config.get("relay_url") else f"내 키, 모델 {config['model']}"))
    print(f"샘플 판단: {kind} / {advice} / {reason}")
    return 0


if __name__ == "__main__":
    code = main()
    if getattr(sys, "frozen", False):       # exe를 더블클릭하면 창이 바로 닫히므로 결과를 볼 때까지 기다린다
        try:
            input("\nEnter 키를 누르면 창을 닫아요.")
        except EOFError:
            pass
    raise SystemExit(code)
