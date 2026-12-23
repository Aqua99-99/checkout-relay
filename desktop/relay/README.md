# 중계 서버 올리기 (Vercel)

키는 Vercel의 환경 변수에만 넣는다. 이 폴더, 깃허브, 채팅에는 넣지 않는다.

1. 깃허브에 비공개 저장소를 만들고 **이 relay 폴더 안의 내용만** 올린다 (`api/judge.py`, `vercel.json`).
2. vercel.com에 깃허브 계정으로 들어가 새 프로젝트로 그 저장소를 가져온다. Framework는 Other.
3. 배포 전에 Environment Variables에 `GEMINI_API_KEY`를 추가하고 값에 키를 붙여 넣는다. OpenAI 키(`sk-`), BAZE 키(`baze_`), 구글 키 모두 된다.
   나중에 추가했다면 다시 배포(Redeploy)해야 적용된다.
4. Deploy를 누른다. 프로젝트의 대표 주소를 쓴다 (배포마다 새로 생기는 긴 주소는 로그인을 요구할 수 있다).
5. 브라우저로 `https://프로젝트주소/api/judge`를 연다. `"key_registered": true`가 보이면 된다.
6. exe 옆 `relay.txt`에 `https://프로젝트주소/api/judge` 한 줄을 적는다. 이 주소는 비밀이 아니라 함께 배포해도 된다.
7. `CheckAI.exe`를 실행해 "AI 연결 성공"을 확인한다.

모델을 바꾸려면 환경 변수 `GEMINI_MODEL`을 추가하고 다시 배포한다. 앱은 다시 만들 필요가 없다.
횟수 제한: IP별 분당 30회, 전체 하루 500회 (서버 메모리 기준). `api/judge.py` 위쪽에서 바꾼다.
