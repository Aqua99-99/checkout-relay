#!/usr/bin/env bash
# 검사를 통과한 묶음을 배포 위치(public, api)에 넣고 커밋한다. Vercel이 이 커밋을 보고 배포한다.
set -euo pipefail
bundle="$1"
for f in public/Checkout.exe public/index.html public/version.json api/judge.py; do test -s "$bundle/$f"; done
mkdir -p api public
cp "$bundle/public/Checkout.exe" "$bundle/public/index.html" "$bundle/public/version.json" public/
cp "$bundle/api/judge.py" api/judge.py
git rm -q --ignore-unmatch Checkout.exe index.html test_checkout.py desktop/demo.py desktop/CHANGELOG.md      # 이제 안 쓰는 예전 파일
git add public api/judge.py
if git diff --cached --quiet; then echo "바뀐 것이 없어요"; exit 0; fi
# 비공개 저장소의 무료 Vercel은 프로젝트 주인의 커밋만 배포한다. 이 자동화를 부른 커밋의 작성자를 그대로 쓴다.
git config user.name "$(git log -1 --format=%an)"
git config user.email "$(git log -1 --format=%ae)"
git commit -q -m "자동 배포: ${GITHUB_SHA:0:7}에서 만든 exe와 페이지"
git push -q
echo "커밋했어요: $(git rev-parse --short HEAD)"
