# 네이버 카페 / 플레이스 크롤링

## 네이버 카페 (난이도: 매우 높음)

### 왜 어려운가

1. **회원 등급 제한**: 대부분의 글이 회원 전용, 인기 카페는 등급 제한 (활동 실적 필요)
2. **자동 로그인 위험**: 키보드 보안 모듈 + 2차 인증 + 이상 행동 감지 → **계정 영구 정지**
3. **이용약관 위반**: 네이버 이용약관에서 자동 수집 명시적으로 금지

### 접근 방법 (위험도 순)

#### 방법 1: 공식 카페 API (가장 안전, 관리자 협조 필요)

카페 관리자가 API 접근을 허용해야 사용 가능:

```python
import requests

def get_cafe_articles(cafe_id: str, menu_id: int, client_id: str, client_secret: str) -> dict:
    """네이버 카페 검색 API (공개 글만)"""
    resp = requests.get(
        "https://openapi.naver.com/v1/search/cafearticle.json",
        params={"query": "검색어", "display": 10, "start": 1, "sort": "date"},
        headers={
            "X-Naver-Client-Id": client_id,
            "X-Naver-Client-Secret": client_secret,
        },
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()
```

**한계**: 검색 결과만 반환, 비공개 글 접근 불가, 본문 전체 미제공.

#### 방법 2: RSS 피드 (제한적)

일부 카페에서 RSS를 제공하는 경우:

```python
import feedparser

def get_cafe_rss(cafe_url_name: str) -> list[dict]:
    """카페 RSS 피드 (제공하는 카페만 가능)"""
    feed = feedparser.parse(f"https://rss.blog.naver.com/CafeRss.nhn?cafeUrl={cafe_url_name}")
    return [
        {
            "title": entry.title,
            "link": entry.link,
            "published": entry.published,
            "summary": entry.summary,
        }
        for entry in feed.entries
    ]
```

**한계**: RSS를 제공하는 카페가 적음, 최신 글 수십 개만 제공.

#### 방법 3: 수동 로그인 + 쿠키 기반 (중간 위험)

수동으로 브라우저에서 로그인한 뒤, 해당 세션 쿠키를 사용:

```python
from playwright.sync_api import sync_playwright
import time

def scrape_cafe_with_login(cafe_url: str, user_data_dir: str = "./data/playwright/naver"):
    """수동 로그인 후 카페 크롤링 (persistent context)"""
    pw = sync_playwright().start()
    try:
        context = pw.chromium.launch_persistent_context(
            user_data_dir=user_data_dir,
            headless=False,  # 반드시 headless=False
        )
        page = context.pages[0] if context.pages else context.new_page()

        # 로그인 확인
        page.goto("https://www.naver.com", wait_until="domcontentloaded")
        if "nid.naver.com" in page.url:
            print("브라우저에서 네이버 로그인을 완료하세요.")
            input("로그인 후 Enter 키를 눌러주세요...")

        # 카페 접근
        page.goto(cafe_url, wait_until="networkidle")

        # 카페는 iframe 구조 → 모든 프레임에서 탐색
        content = None
        for frame in page.frames:
            try:
                loc = frame.locator(".se-main-container, #postViewArea, .ContentRenderer")
                if loc.count() > 0:
                    content = loc.first.inner_text()
                    break
            except Exception:
                continue

        time.sleep(3)  # rate limit 준수
        context.close()
        return content
    finally:
        pw.stop()
```

**주의**:
- 반드시 **수동 로그인** (자동 로그인 시 계정 정지 위험)
- 요청 간 **3~5초** 딜레이
- 대량 크롤링 절대 금지 (계정 정지 + 법적 문제)
- `headless=False` 필수

### 카페 크롤링 권장사항

| 상황 | 권장 방법 |
|------|----------|
| 공개 카페 글 검색 | 공식 Search API |
| 소량 비공개 글 | 수동 로그인 + persistent context |
| 대량 / 상업적 | 전문 크롤링 API 서비스 (유료) |
| 자동화 금지 | RSS 피드 (가능한 카페만) |

---

## 네이버 플레이스 (난이도: 높음)

### 구조

- 모바일 웹 기반: `m.place.naver.com`
- **GraphQL API**로 데이터 로드
- API 구조가 복잡하고 자주 변경됨

### GraphQL API 분석

DevTools Network 탭에서 `graphql` 요청을 필터링하면 내부 API를 확인할 수 있다.

```python
import requests

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 "
        "Mobile/15E148 Safari/604.1"
    ),
    "Accept-Language": "ko-KR,ko;q=0.9",
    "Content-Type": "application/json",
    "Referer": "https://m.place.naver.com/",
}


def search_place(query: str) -> dict:
    """네이버 플레이스 GraphQL 검색 (변경 가능성 있음)"""
    url = "https://pcmap-api.place.naver.com/graphql"
    payload = {
        "operationName": "getPlacesList",
        "variables": {
            "input": {
                "query": query,
                "x": "126.9784",  # 경도 (서울 기준)
                "y": "37.5665",   # 위도
                "display": 20,
                "start": 1,
            }
        },
        "query": """
        query getPlacesList($input: PlacesInput!) {
            businesses: places(input: $input) {
                total
                items {
                    id
                    name
                    category
                    roadAddress
                    phone
                    x
                    y
                    reviewCount
                    avgRating
                }
            }
        }
        """,
    }
    resp = requests.post(url, json=payload, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    return resp.json()
```

**주의**: GraphQL 스키마는 **예고 없이 변경**된다. operationName, query 구조가 바뀌면 깨진다.

### 대안: 공식 Search API의 local 카테고리

안정적인 방법으로 공식 API 사용:

```python
def search_local(query: str, client_id: str, client_secret: str) -> dict:
    """네이버 지역 검색 API (장소/가게)"""
    resp = requests.get(
        "https://openapi.naver.com/v1/search/local.json",
        params={
            "query": query,
            "display": 5,
            "start": 1,
            "sort": "random",  # random(정확도), comment(리뷰순)
        },
        headers={
            "X-Naver-Client-Id": client_id,
            "X-Naver-Client-Secret": client_secret,
        },
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()
```

**한계**: 상세 리뷰, 메뉴, 영업시간 등은 미포함. 기본 정보(이름, 주소, 전화, 카테고리)만 제공.

### Playwright로 상세 정보 스크래핑

공식 API로 부족할 때 Playwright 사용:

```python
from playwright.sync_api import sync_playwright
import time

def scrape_place_detail(place_id: str) -> dict:
    """플레이스 상세 페이지 스크래핑"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()

        url = f"https://m.place.naver.com/restaurant/{place_id}/home"
        page.goto(url)
        page.wait_for_load_state("networkidle")

        # 안정적인 셀렉터 (text 기반)
        name = page.locator("span.GHAhO").first.inner_text()
        category = page.locator("span.lnJFt").first.inner_text()

        # 영업시간
        hours_el = page.locator('text=/영업시간/')
        hours = hours_el.inner_text() if hours_el.count() > 0 else ""

        time.sleep(3)
        browser.close()

    return {"name": name, "category": category, "hours": hours}
```

### 플레이스 이미지 스크래핑 (/photo 페이지)

example-fitness.com의 MoneyTaker AI가 사용하는 방식. 모바일 `/photo` 페이지를 cheerio로 파싱:

```python
# /photo 페이지에서 이미지 추출 시도
url = f"https://m.place.naver.com/restaurant/{place_id}/photo"
resp = requests.get(url, headers=MOBILE_HEADERS, timeout=15)
# img 태그 + JSON 블록에서 pstatic.net URL 추출
```

**주의 (2026년 4월 확인):**
- 로컬 `requests`로는 CSR 빈 페이지만 반환됨 (실제 이미지 URL 0건)
- Vercel/클라우드 서버에서는 다른 결과가 나올 수 있음 (IP/환경 차이)
- 확실한 방법은 Playwright `headless=False` 사용

### 플레이스 크롤링 권장사항

| 상황 | 권장 방법 |
|------|----------|
| 기본 정보 (이름, 주소, 전화) | 공식 Local Search API |
| 이미지 수집 | `/photo` 페이지 스크래핑 (클라우드 환경) 또는 Playwright |
| 상세 정보 (메뉴, 리뷰, 영업시간) | GraphQL API 또는 Playwright |
| 대량 수집 | 전문 크롤링 API 서비스 |

---

## Rate Limit 정리

| 대상 | 권장 딜레이 | 비고 |
|------|-----------|------|
| 카페 (로그인 상태) | 3~5초 | 계정 보호 최우선 |
| 플레이스 GraphQL | 1~3초 | 모바일 UA 사용 |
| 공식 Search API | 제한 없음 | 일 25,000건 |
