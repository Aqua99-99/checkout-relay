"""실제 PC 검사만 한다. 아무것도 지우지 않는다. 실행: py scan_only.py

학교 PC나 테스트 계정에서 실제 모드가 무엇을 찾는지 먼저 확인할 때 쓴다.
AI도 부르지 않고, 삭제도 하지 않는다.
"""
from collections import Counter
from datetime import datetime
from pathlib import Path
import sys

import core

APP_DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
OWN = Path(sys.executable).resolve() if getattr(sys, "frozen", False) else APP_DIR


def main():
    env = core.real_env()
    start, found = core.session_start_info()
    print("시작 시각:", datetime.fromtimestamp(start).strftime("%m-%d %H:%M"),
          "" if found else "(자동으로 찾지 못해 1시간 전으로 넣었어요)")
    print("찾은 브라우저:", ", ".join([*env.browsers, *env.firefox]) or "없음")
    running = core.running_apps(env)
    if running:
        print("켜져 있음:", ", ".join(core.APPS[r] for r in running),
              "→ 직접 닫고 다시 실행해야 로그인·기록을 검사할 수 있어요 (이 프로그램은 닫지 않아요)")
    print()
    items, problems = core.scan(env, start, OWN)
    print(f"검사만 했어요. 지운 것은 없어요. 흔적 {len(items)}개를 찾았어요.")
    for group, count in Counter(i.group for i in items).most_common():
        print(f"- {group}: {count}개")
    print()
    for i in items:
        mark = "기본 체크" if i.checked else "체크 해제"
        print(f"[{mark}] {i.group} · {i.title}")
    if problems:
        print()
        print("확인 못 한 것:")
        for p in problems:
            print(f"- {p}")
    return 0


if __name__ == "__main__":
    code = main()
    if getattr(sys, "frozen", False):       # exe를 더블클릭하면 창이 바로 닫히므로 결과를 볼 때까지 기다린다
        try:
            input("\nEnter 키를 누르면 창을 닫아요.")
        except EOFError:
            pass
    raise SystemExit(code)
