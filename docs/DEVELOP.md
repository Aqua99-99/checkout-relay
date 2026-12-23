[← 처음으로](../README.md)

# 개발 문서

## 소스로 실행하기
1. python.org에서 Python을 설치한다 (py launcher 포함).
2. `desktop/run.bat`을 더블클릭한다. **내 PC를 실제로 검사하고, 정리를 누르면 실제로 지운다.**
3. 지우지 않고 검사만 하려면 `desktop`에서 `py scan_only.py`를 실행한다.

| 하고 싶은 것 | 방법 (`desktop` 폴더에서) |
|---|---|
| 자동 검사 81개 | `py -m unittest` (가짜 데이터만 사용) |
| AI 연결 확인 | `check.bat` |
| AI와 기본 규칙 비교 | `eval.bat` |
| 가짜 데이터로 화면 캡처 | `preview.bat` |
| 가짜 데이터로 시연 화면 녹화 | `make_video.bat` |
| exe 만들기 | `build_here.bat` |

## AI 연결
`config.example.json`을 `config.json`으로 복사하고 API 키를 넣는다. exe로 쓸 때는 exe 옆에 둔다.
키가 없거나 인터넷이 끊기면 기본 규칙으로 판단한다. `config.json`은 남에게 주거나 깃허브에 올리지 않는다.
연결만 확인하려면 `py check_ai.py`를 실행한다. 키를 화면에 보여주지 않고 가짜 파일 1개로 판단 요청만 보낸다.

**exe 하나만 받아도 AI가 된다.** 중계 서버 주소가 exe에 들어 있고 키는 서버에만 있다 (`ai.py`의 `RELAY_URL`).
서버를 바꾸려면 exe 옆 `relay.txt`에 새 주소를 적는다. `config.json`이 있으면 그쪽(내 키)을 먼저 쓴다.
중계 서버를 쓰면 가린 파일 정보가 중계 서버를 거쳐 AI로 간다. 서버에 OpenAI 키를 넣었으면 GPT-6 Luna로, BAZE 키를 넣었으면 BAZE(마인드로직)를 거쳐 GPT-6 Luna(OpenAI)로, 구글 키를 넣었으면 Gemini로 간다. 서버 코드는 그 내용을 저장하지 않는다.

중계 서버 올리는 방법은 [desktop/relay/README.md](../desktop/relay/README.md)에 있다.

## 고치고 배포하기
**`desktop` 폴더의 파일만 고쳐 `main`에 올리면** 나머지는 자동이다.

1. 키나 개인 설정이 섞였는지 확인
2. 윈도우에서 자동 검사, 화면 캡처, exe 만들기, 실행 확인, **진짜 크롬·엣지로 실제 삭제 검증**
3. 통과하면 새 exe와 페이지를 `public/`에 커밋 → Vercel이 배포
4. 실제 주소에서 새 exe, 페이지, AI 서버를 확인

하나라도 실패하면 배포하지 않고 지금 버전을 그대로 둔다. 진행 상황과 화면 캡처는 **Actions** 탭에 있다.
`public/`과 `api/`는 자동으로 만들어지므로 직접 고치면 다음 배포에서 덮어쓴다.
되돌리려면 Vercel의 Deployments에서 이전 배포를 고른다. AI 키는 Vercel 환경 변수에만 있다.

## 파일별 역할
| 파일 | 하는 일 |
|---|---|
| core.py | 탐색, 개인정보 가리기, 삭제 |
| ai.py | 파일 종류와 추천 이유 판단, 실패하면 기본 규칙 |
| check_ai.py | AI 연결만 따로 확인 |
| scan_only.py | 실제 PC를 검사만 하고 아무것도 지우지 않음 (`py scan_only.py`). 브라우저는 직접 닫고 실행 |
| eval_ai.py | 가짜 파일 24개로 기본 규칙과 AI 판단을 비교 (`py eval_ai.py`), 지시문 주입 2건 포함 |
| traces.py | 최근 문서·임시 파일·실행 기록 등 윈도우 흔적 |
| accounts.py | 프로그램 로그인, 인증서, 자격 증명, 휴지통 등 브라우저 밖의 흔적 |
| app.py | 화면 (종류·상태 필터, 전체 선택·해제, AI 판단·자동 실행 스위치) |
| update.py, build_number.py | 새 버전 확인과 교체, 배포 번호 |
| tray.py | 시계 옆 트레이 아이콘, 두 개 켜지지 않게 하기 |
| power.py | PC를 끌 때 정리하지 않았으면 알리기 |
| startup.py | 로그인할 때 자동 실행 등록과 AI 판단 설정 저장 (지금 계정에만) |
| logo.py, checkout.ico | 로고 |
| site/, make_upload.py | 다운로드 페이지와 올릴 파일 묶음 만들기 |
| demo_video.py | 가짜 PC로 시연 화면 녹화. 진짜 브라우저와 파일은 건드리지 않음 |
| fake_pc.py | 자동 검사용 가짜 PC (exe에는 들어가지 않음) |
| test_checkout.py | 자동 검사 (`py -m unittest`) |
