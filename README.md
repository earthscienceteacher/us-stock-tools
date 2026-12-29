# 서학툴즈 (US Stock Tools)

한국 서학개미를 위한 **QLD · SCHD · SCHG 3대 ETF** 중심의 무료 미국주식 계산기 및 일일 추가매수 시그널 정적 웹앱입니다.
백엔드·DB·빌드 도구 없이 유지비 0원으로 GitHub Pages 또는 Cloudflare Pages에 즉시 배포하고 Google AdSense 승인을 준비할 수 있도록 구성했습니다.

## 주요 기능 및 페이지 구성

- `index.html`: 허브 대시보드 (QLD · SCHD · SCHG 3종 시그널 한눈에 비교 카드 + 4대 핵심 계산기 카드)
- `qld-signal.html`: QLD(QQQ 기준) · SCHD · SCHG 추가매수 시그널 체커 (3종 비교 요약 + 탭별 60/120/200일 이평선, VIX, CNN 공포·탐욕 게이지, Wilder RSI(14) + 수동 입력 시뮬레이터)
- `dividend.html`: 미국 ETF 배당금 · 복리 계산기 (SCHD · SCHG · QLD 3대 ETF 프리셋, 배당세 15%, DRIP ON/OFF 비교, 순수 SVG 차트, 1~30년 상세표)
- `average.html`: 미국주식 물타기 · 평단가 계산기 (QLD/SCHD/SCHG 예시 프리셋, 수량/투자금 입력, 본전 회복 필요 상승률, 목표 평단가 역산 탭)
- `tax.html`: 해외주식 양도소득세 계산기 (원화 / 달러+환율 입력, 타 종목 손익통산, 기본공제 250만 원, 22% 세율, 연내 손실 실현 절세 규모, 가이드 & FAQ)
- `about.html`, `privacy.html`, `terms.html`: Google AdSense 심사 필수 정책·소개 페이지
- `robots.txt`, `sitemap.xml`, `ads.txt`, `.nojekyll`: SEO 및 AdSense 연동 파일

## 자동 일일 시그널 파이프라인

- `scripts/update_signal.py`: Python 표준 라이브러리와 `curl`만 사용하여 Yahoo Finance(`QQQ`, `SCHD`, `SCHG`, `^VIX`)와 CNN Fear & Greed API를 조회해 3종 ETF 각각의 4대 조건 및 `signal`(`true`/`false`)을 `data/signal.json`에 저장합니다.
- `.github/workflows/update-signal.yml`: 매주 화~토 오전 7:00 KST (`0 22 * * 1-5` UTC) 및 수동 실행(`workflow_dispatch`)으로 `data/signal.json`을 자동 갱신·커밋합니다.
- `.github/workflows/deploy-pages.yml`: `main` 브랜치 푸시 시 정적 사이트를 GitHub Pages로 자동 배포합니다.

## 로컬 실행 및 테스트

```bash
# 1. 최신 3종 ETF 시그널 데이터 갱신 (QQQ/QLD, SCHD, SCHG, VIX, CNN F&G)
python3 scripts/update_signal.py

# 2. 계산기 로직 + JS 교차 검증 + 로컬 HTTP 페이지/링크/JSON 검증 테스트
python3 tests/test_calculators.py

# 3. 로컬 정적 서버 실행
python3 -m http.server 8000
# 브라우저에서 http://localhost:8000 접속
```

## 배포 및 Google AdSense 연동 체크리스트

1. GitHub 저장소 생성 후 `main` 브랜치에 푸시합니다.
2. GitHub 저장소 **Settings → Pages → Build and deployment → Source**를 **GitHub Actions**로 설정합니다.
3. 기본 GitHub Pages URL(`https://earthscienceteacher.github.io/us-stock-tools/`)이 `robots.txt`, `sitemap.xml`, 각 HTML `canonical`/`og:url`에 반영되어 있으며, 커스텀 도메인 연결 시 해당 URL을 교체합니다.
4. Google AdSense 가입 후:
   - `ads.txt`의 `pub-0000000000000000`을 본인 게시자 ID로 교체합니다.
   - 각 HTML `<head>`에 AdSense 스크립트를 추가하고, `<!-- ADSENSE_SLOT -->` 위치에 반응형 `<ins class="adsbygoogle">` 코드를 삽입합니다.
