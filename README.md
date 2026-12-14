# 오늘의 카드뉴스

매일 아침 7시(KST)에 Google 뉴스 RSS에서 분야별 주요 뉴스를 모아 카드뉴스 페이지로 만듭니다.

- 페이지: `docs/index.html` (GitHub Pages, `main` 브랜치 `/docs` 폴더)
- 지난 카드뉴스: `docs/archive/`
- 생성 스크립트: `scripts/build.py` (파이썬 표준 라이브러리만 사용, API 키 불필요)
- 자동 실행: `.github/workflows/daily.yml` (Actions 탭에서 "Run workflow"로 바로 갱신 가능)

분야나 기사 수는 `scripts/build.py`의 `CATEGORIES`, `PER_CATEGORY`에서 바꿀 수 있어요.
