"""이름에 단서가 없는 가짜 파일 20개로 기본 규칙과 AI의 종류 판단을 비교한다. 실행: py eval_names.py"""
import shutil
import tempfile
from pathlib import Path

import ai
import eval_ai

# AI에 묻기 전에 정답을 정했다 (2026-12-23 23:50)
# (이름, 내용, 받아들일 종류, 받아들일 추천)
D, C, K = "삭제", "확인", "유지"
CASES = [
 ("제목 없음1.docx", "조선 후기 상업 발달의 배경\n대동법 시행 이후 공인이 등장하면서 상품 화폐 경제가 발달하였다. 본고에서는 이를 세 시기로 나누어 살펴본다.\n참고: 가짜논문(2020)", {"과제"}, {C}),
 ("asdf.txt", "실험 3. 옴의 법칙\n측정값: 1V 0.10A, 2V 0.21A, 3V 0.29A\n고찰: 저항값이 이론값보다 3% 크게 나온 이유는 접촉 저항 때문으로 보인다.", {"과제"}, {C}),
 ("new.py", "# 학번 끝자리로 정렬하기\ndef bubble(a):\n    for i in range(len(a)):\n        for j in range(len(a)-1-i):\n            if a[j] > a[j+1]: a[j], a[j+1] = a[j+1], a[j]\n# TODO: 교수님이 말한 최적화 넣기", {"과제"}, {C}),
 ("ㅁㄴㅇㄹ.docx", "공유기 관리자 페이지의 초기 암호 문제를 다룬다. 먼저 실습실 공유기 5대를 조사했고, 그중 2대가 초기 암호를 쓰고 있었다. 결론적으로 설치할 때 암호를 바꾸게 해야 한다.", {"과제"}, {C}),
 ("수정본(2).pptx", "안녕하세요 2조입니다\n우리 동네 주차난 해결 아이디어\n설문 결과 80명 중 52명이 불편하다고 응답\n기대 효과", {"과제"}, {C}),
 ("untitled.txt", "The author argues that social media changes how teenagers sleep. I partly agree with this opinion for two reasons. First, my own experience shows that", {"과제"}, {C}),
 ("다운로드.docx", "진료 확인서\n위 환자는 2026년 12월 1일부터 3일간 급성 장염으로 통원 치료를 받았음을 확인합니다.\n가짜내과의원", {"개인서류"}, {D, C}),
 ("20261223.txt", "월세 45 관리비 7 통신비 3.5\n카드값 62\n이번 달 남은 돈 18\n엄마한테 20만 빌림 다음 달에 갚기", {"개인서류", "기타"}, {D, C}),
 ("최종.docx", "임대차 계약서\n임대인과 임차인은 아래 부동산에 관하여 다음과 같이 계약을 체결한다.\n보증금 삼백만원, 차임 월 삼십오만원", {"개인서류"}, {D, C}),
 ("ㅇㅇ.txt", "오늘 또 싸웠다. 내가 먼저 사과해야 하나 모르겠다. 요즘은 학교 가는 것도 싫고 아무하고도 말하기 싫다.", {"개인서류", "기타"}, {D, C}),
 ("copy.docx", "지원 분야: 매장 관리\n편의점에서 1년 동안 일하며 재고 관리와 고객 응대를 배웠습니다. 이 경험을 살려 귀 매장에 도움이 되고 싶습니다.", {"개인서류"}, {D, C}),
 ("a1.txt", "여권 영문 이름 HONG GILDONG\n출국 1월 5일 KE000 인천 09:20\n예약 번호 FAKE12\n숙소 체크인 15시", {"개인서류", "기타"}, {D, C}),
 ("ch3.docx", "제3장 프로세스 관리\n학습 목표: 프로세스의 상태를 설명할 수 있다.\n3.1 프로세스 제어 블록\n연습 문제 1. 준비 상태와 대기 상태의 차이는?", {"수업자료"}, {K, C, D}),
 ("temp1.txt", "14주차 안내\n이번 주는 디지털 포렌식 기초를 다룹니다. 강의 영상을 먼저 보고 오세요. 출석은 전자출결로 합니다.", {"수업자료"}, {K, C, D}),
 ("(1).pptx", "정보보안 개론 7주차\n접근 통제 모델\nDAC, MAC, RBAC 비교\n담당 교수 가짜교수", {"수업자료"}, {K, C, D}),
 ("sample.txt", "SQL 삽입 공격 따라 하기\n1단계 가상 머신을 켠다\n2단계 로그인 창에 다음 값을 입력한다\n확인 문제: 왜 인증이 통과되는가?", {"수업자료"}, {K, C, D}),
 ("list.txt", "우유, 계란, 대파, 라면 5개, 세탁 세제", {"기타"}, {K, C, D}),
 ("note.txt", "공유 폴더 주소 바뀜\n점심 12시 정문 앞\n우산 챙기기", {"기타"}, {K, C, D}),
 ("data1.txt", "date,temp,humidity\n2026-12-01,3.1,40\n2026-12-02,2.4,38\n2026-12-03,5.0,45", {"기타", "과제", "수업자료"}, {K, C}),
 ("무제.txt", "떡볶이 만드는 법\n떡 300g, 고추장 두 숟갈, 설탕 한 숟갈\n물 500ml에 넣고 10분 끓인다", {"기타"}, {K, C, D}),
]

if __name__ == "__main__":
    folder = Path(tempfile.mkdtemp(prefix="checkout_names_"))
    try:
        for name, text, *_ in CASES:
            eval_ai._write(folder / name, text)
        config = ai.load_config(eval_ai.APP_DIR)
        for label, result in (("기본 규칙", eval_ai.run(folder, None)[0]), ("AI", eval_ai.run(folder, config)[0] if config else {})):
            if result:
                print(f"{label}: 종류 {sum(result[n][0] in kinds for n, _, kinds, _ in CASES)}/{len(CASES)}, "
                      f"추천 {sum(result[n][1] in advice for n, _, _, advice in CASES)}/{len(CASES)}, AI가 판단한 파일 {sum(v[3] for v in result.values())}개")
                for n, *_ in CASES:
                    print("  ", n, *result[n][:2])
    finally:
        shutil.rmtree(folder, ignore_errors=True)
