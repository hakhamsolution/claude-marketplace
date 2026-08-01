# 네이버 블로그 크롤링

## 블로그 구조 이해

네이버 블로그는 **iframe 기반 구조**다:
- 메인 URL (`blog.naver.com/{blogId}/{logNo}`)은 레이아웃만 포함
- 실제 글 내용은 iframe 안 **PostView** 페이지에 존재
- 직접 PostView URL을 호출하면 iframe 없이 본문 HTML을 받을 수 있음

## 블로그 본문 추출 (requests + BS4)

### PostView URL 패턴

```
https://blog.naver.com/PostView.naver?blogId={blog_id}&logNo={log_no}
```

### 에디터 버전 분기

네이버 블로그 에디터는 2가지 버전이 공존한다. 반드시 양쪽 모두 처리해야 한다.

| 에디터 | 셀렉터 | 특징 |
|--------|--------|------|
| SmartEditor ONE (신규) | `.se-main-container` | 2020년 이후 기본 에디터 |
| 구 에디터 | `#postViewArea` | 레거시, 일부 오래된 글 |

### 완성 코드 템플릿

```python
import re
import time
import requests
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ko-KR,ko;q=0.9",
}


def extract_blog_post(blog_id: str, log_no: str) -> dict:
    """네이버 블로그 글 본문 추출"""
    url = f"https://blog.naver.com/PostView.naver?blogId={blog_id}&logNo={log_no}"
    resp = requests.get(url, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    resp.encoding = "utf-8"
    soup = BeautifulSoup(resp.text, "html.parser")

    # 제목
    title_tag = (
        soup.select_one(".se-title-text")       # SmartEditor ONE
        or soup.select_one(".pcol1 .itemSubjectBoldfont")  # 구 에디터
    )
    title = title_tag.get_text(strip=True) if title_tag else ""

    # 본문 (에디터 버전 분기)
    content_tag = (
        soup.select_one(".se-main-container")    # SmartEditor ONE
        or soup.select_one("#postViewArea")       # 구 에디터
    )
    text = content_tag.get_text(separator="\n", strip=True) if content_tag else ""

    # 이미지 URL 추출 — 3가지 소스를 모두 탐색해야 함
    # 1) img 태그 (data-lazy-src > data-src > src)
    # 2) a[data-linkdata] — 콜라주/슬라이드/링크복사 이미지 (img 태그 없이 JSON에만 존재)
    # 3) background-image style — 구 에디터 일부
    # 주의: img 태그만 확인하면 절반 누락 (실측: 18장 vs 38장)
    import json as _json
    NAVER_IMG_PATTERNS = ("pstatic.net", "blogfiles", "postfiles", "naver.net")
    images = []
    seen = set()
    if content_tag:
        def _add(src):
            if src and src.startswith("http") and src not in seen:
                if any(p in src for p in NAVER_IMG_PATTERNS):
                    seen.add(src); images.append(src)

        for img in content_tag.find_all("img"):
            _add(img.get("data-lazy-src") or img.get("data-src") or img.get("src") or "")

        for a in content_tag.find_all("a", attrs={"data-linkdata": True}):
            try: _add(_json.loads(a["data-linkdata"]).get("src", ""))
            except: pass

        for el in content_tag.find_all(style=True):
            m = re.search(r'url\(["\']?(https?://[^"\')]+)', el.get("style",""))
            if m: _add(m.group(1))

    return {"title": title, "text": text, "images": images, "url": url}


def crawl_blog_posts(blog_id: str, log_nos: list[str], delay: float = 1.5) -> list[dict]:
    """여러 블로그 글 크롤링 (rate limit 준수)"""
    results = []
    for log_no in log_nos:
        try:
            post = extract_blog_post(blog_id, log_no)
            results.append(post)
        except Exception as e:
            results.append({"log_no": log_no, "error": str(e)})
        time.sleep(delay)  # 분당 60-100건 이상 시 차단
    return results
```

### 블로그 이미지 다운로드

네이버 블로그 이미지는 **Referer 헤더** 없이 접근하면 403 또는 빈 이미지를 반환한다.
**웹앱에서 `<img>` 태그로 직접 표시하면 100% 실패한다** — 서버사이드 이미지 프록시가 필요하다 (SKILL.md Pattern G 참조).

```python
def download_blog_image(image_url: str, save_path: str) -> None:
    """블로그 이미지 다운로드 (Referer 필수)"""
    headers = {
        **HEADERS,
        "Referer": "https://blog.naver.com",
    }
    resp = requests.get(image_url, headers=headers, timeout=15)
    resp.raise_for_status()
    with open(save_path, "wb") as f:
        f.write(resp.content)
```

### 블로그 글 목록 가져오기 (RSS 또는 공식 API)

블로그 글 목록은 공식 Search API가 더 안정적이다:

```python
def search_blog_posts(query: str, client_id: str, client_secret: str) -> list[dict]:
    """네이버 블로그 검색 API"""
    resp = requests.get(
        "https://openapi.naver.com/v1/search/blog.json",
        params={"query": query, "display": 100, "start": 1, "sort": "date"},
        headers={
            "X-Naver-Client-Id": client_id,
            "X-Naver-Client-Secret": client_secret,
        },
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()["items"]
```

---

## 블로그 통계 스크래핑 (Playwright)

블로그 관리자 통계(`admin.blog.naver.com`)는 로그인이 필요하다. requests로는 불가능.

### 접근 URL

```
https://admin.blog.naver.com/{blog_id}/stat/rank_pv
```

### 완성 코드 템플릿

```python
from pathlib import Path
from playwright.sync_api import sync_playwright

# ---- Multi-selector 정의 ----
SELECTORS = {
    "month_selector": [
        'select[name="month"]',
        'select.month-selector',
        'div.date-selector select',
    ],
    "stats_table": [
        'table.rank-table',
        'div.stats-content table',
        'table',
    ],
    "table_rows": [
        'table.rank-table tbody tr',
        'div.stats-content table tbody tr',
        'table tbody tr',
    ],
}

def pick_first_locator(page, selectors: list[str]):
    """여러 셀렉터 중 첫 번째로 발견된 요소 반환"""
    for sel in selectors:
        try:
            loc = page.locator(sel)
            if loc.count() > 0:
                return loc.first
        except Exception:
            continue
    return None


def scrape_blog_stats(blog_id: str, user_data_dir: str = "./data/playwright/naver"):
    """블로그 통계 스크래핑 (persistent context)"""
    pw = sync_playwright().start()
    try:
        context = pw.chromium.launch_persistent_context(
            user_data_dir=user_data_dir,
            headless=False,
        )
        page = context.pages[0] if context.pages else context.new_page()

        # 로그인 확인
        target = f"https://admin.blog.naver.com/{blog_id}/stat/rank_pv"
        page.goto(target, wait_until="domcontentloaded")

        if "nid.naver.com" in page.url:
            print("브라우저에서 네이버 로그인을 완료하세요.")
            input("로그인 후 Enter 키를 눌러주세요...")
            page.goto(target, wait_until="domcontentloaded")
            if "nid.naver.com" in page.url:
                raise RuntimeError("로그인 실패")

        # 통계 테이블 읽기
        page.wait_for_load_state("networkidle")
        rows_loc = pick_first_locator(page, SELECTORS["table_rows"])
        if rows_loc is None:
            raise RuntimeError("통계 테이블을 찾을 수 없습니다")

        # ... 테이블 파싱 로직 ...

        context.close()
    finally:
        pw.stop()
```

### Trace 디버깅

통계 스크래핑 실패 시 trace 파일을 저장하면 정확한 실패 지점을 파악할 수 있다:

```python
def with_trace(context, trace_dir: str, name: str, fn):
    """에러 시 trace 파일 자동 저장 → playwright show-trace {name}.zip"""
    Path(trace_dir).mkdir(parents=True, exist_ok=True)
    trace_path = f"{trace_dir}/{name}.zip"
    context.tracing.start(screenshots=True, snapshots=True, sources=False)
    try:
        result = fn()
        context.tracing.stop()
        return result
    except Exception:
        context.tracing.stop(path=trace_path)
        raise

# 사용법:
# with_trace(context, "./data/traces", "blog-stats", lambda: scrape_stats(page))
# 실패 시: playwright show-trace ./data/traces/blog-stats.zip
```

---

## Rate Limit 정리

| 동작 | 권장 딜레이 | 차단 기준 (추정) |
|------|-----------|----------------|
| 블로그 본문 크롤링 | 1~2초 | 분당 60~100건 |
| 블로그 이미지 다운로드 | 0.5~1초 | 동시 다운로드 제한 |
| 블로그 통계 페이지 이동 | 2~3초 | AJAX 로드 대기 포함 |
| Search API (공식) | 제한 없음 | 일 25,000건 |

## 블로그 글 목록 가져오기 (RSS)

Search API 대신 특정 블로그의 글 목록을 직접 가져오려면 RSS가 가장 경량이다. 일부 블로그는 RSS를 비활성화하므로 fallback 필요.

```python
import xml.etree.ElementTree as ET

def fetch_blog_rss(blog_id: str) -> list[dict]:
    """RSS 피드로 글 목록 (경량, 밴 위험 낮음)"""
    url = f"https://rss.blog.naver.com/{blog_id}.xml"
    resp = requests.get(url, headers=HEADERS, timeout=10)
    resp.raise_for_status()
    root = ET.fromstring(resp.text)

    posts = []
    for item in root.iter("item"):
        title = item.findtext("title", "")
        link = item.findtext("link", "")
        pub_date = item.findtext("pubDate", "")
        posts.append({"title": title, "link": link, "pubDate": pub_date})
    return posts
```

**주의:** RSS가 비활성화된 블로그는 빈 응답 또는 404를 반환한다. PostList 페이지 크롤링으로 fallback 필요.

---

## blogId 추출 (함정 주의)

다양한 URL 형태를 모두 처리해야 한다:

```python
import re

def extract_blog_id(url: str) -> str:
    """다양한 형태의 블로그 URL에서 blogId 추출"""
    # 모바일 URL 정규화 (반드시 먼저!)
    url = url.strip().replace("m.blog.naver.com", "blog.naver.com")

    # https://blog.naver.com/blogid 또는 /blogid/12345
    match = re.search(r"blog\.naver\.com/([^/?#]+)", url)
    if match:
        return match.group(1)

    # blogId=xxx 쿼리 파라미터
    match = re.search(r"blogId=([^&]+)", url)
    if match:
        return match.group(1)

    # URL이 아닌 blogId 자체 (영문+숫자+밑줄)
    if re.match(r"^[a-zA-Z0-9_]+$", url):
        return url

    return ""
```

**함정:** `parts[-2]` 방식으로 분할하면 쿼리 파라미터가 있는 URL, 모바일 URL, blogId만 입력한 경우를 처리 못함.

---

## 주의사항

- **비공개/이웃공개 글**: 로그인 쿠키 없이 접근 불가
- **에디터 버전**: 반드시 `.se-main-container`와 `#postViewArea` 양쪽 모두 처리
- **이미지 추출**: `src`만 확인하면 lazy-load 이미지 누락 (상단 코드 참조)
- **이미지 웹 표시**: 브라우저 `<img>`로 직접 불가능, 서버 프록시 필요 (SKILL.md Pattern G)
- **모바일 URL 변환**: `m.blog.naver.com` → `blog.naver.com`으로 변환 후 처리
