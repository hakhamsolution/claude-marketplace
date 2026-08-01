---
name: naver-crawling
description: |
  네이버 크롤링/스크래핑 종합 레퍼런스. 서비스별(블로그, 쇼핑, 스마트스토어, 카페, 플레이스)
  크롤링 전략, 5단계 방어 체계 대응, Playwright/BeautifulSoup 코드 패턴 포함.
  Use when: (1) 네이버 크롤링/스크래핑 구현, (2) 네이버 봇 감지 대응, (3) 네이버 API 활용,
  (4) Playwright로 네이버 자동화, (5) "naver", "네이버", "크롤링", "스크래핑", "smartstore",
  "스마트스토어", "네이버 블로그", "네이버 쇼핑", "네이버 카페", "네이버 플레이스" 키워드 요청.
---

# 네이버 크롤링 종합 가이드

## 서비스별 판단 매트릭스

서비스를 파악한 뒤, 해당 reference 파일을 읽고 구현한다.

| 서비스 | 난이도 | 추천 방법 | requests 가능 | Reference |
|--------|--------|----------|:------------:|-----------|
| **검색** (블로그/뉴스/쇼핑) | 낮음 | 공식 Search API (일 25,000건) | O | [naver-api.md](references/naver-api.md) |
| **블로그 본문** | 낮음 | PostView URL + BS4 | O | [blog.md](references/blog.md) |
| **블로그 통계** | 중간 | Playwright persistent context | X | [blog.md](references/blog.md) |
| **쇼핑** | 중간 | 내부 API + Referer 헤더 | O | [shopping.md](references/shopping.md) |
| **스마트스토어** | 높음 | Playwright headless=False / Commerce API | X | [shopping.md](references/shopping.md) |
| **카페** | 매우 높음 | 쿠키 기반 / RSS / 공식 API | 제한적 | [cafe-place.md](references/cafe-place.md) |
| **플레이스** | 높음 | GraphQL API 분석 | O | [cafe-place.md](references/cafe-place.md) |

---

## 네이버 5단계 방어 체계

### Layer 1: robots.txt
- 주요 크롤러(Googlebot 등) 외 대부분 차단
- 법적 강제력은 없으나 한국 법원에서 업무방해 판단 근거로 참고된 사례 있음
- **대응**: 브라우저 수준의 User-Agent 설정, 과도한 크롤링 자제

### Layer 2: Rate Limiting
- IP당 분당 요청 수 제한, 초과 시 5~30분 일시 차단
- **대응**: 서비스별 딜레이 적용

| 서비스 | 권장 딜레이 | 차단 기준 (추정) |
|--------|-----------|----------------|
| 블로그 | 1~2초 | 분당 60~100건 |
| 쇼핑 | 1~3초 | IP 기반 |
| 스마트스토어 | 5~10초 | 짧은 시간 다수 접근 |
| 카페/플레이스 | 3~5초 | 비로그인 상태 |

### Layer 3: JavaScript 렌더링
- 쇼핑, 스마트스토어, 플레이스는 SPA 구조 (HTML에 데이터 없음)
- **대응**: Playwright 사용 또는 내부 API 직접 호출

### Layer 4: 캡챠
- 스마트스토어 중심으로 의심 접근 시 네이버 자체 캡챠 표시 (빈도 증가 추세)
- **대응**: `headless=False`, 긴 딜레이, 세션 재사용

### Layer 5: 로그인/인증
- 카페 회원 등급별 접근 제한, 블로그 통계는 관리자만
- **대응**: persistent context로 세션 유지, 수동 로그인 후 쿠키 재사용

---

## 핵심 코드 패턴 (검증된 프로덕션 코드)

### Pattern A: Multi-selector Fallback

네이버 페이지 구조는 자주 변경된다. 셀렉터 하나에 의존하면 깨진다.

```python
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

# 사용 예시
SELECTORS = {
    "title": ['h3.se-title-text', '.tit_h3', '#title'],
    "content": ['.se-main-container', '#postViewArea', '.post-view'],
}

title_loc = pick_first_locator(page, SELECTORS["title"])
```

### Pattern B: Frame-aware 요소 탐색

네이버 블로그/카페는 iframe을 사용한다. 메인 프레임에서 찾지 못하면 모든 프레임을 순회한다.

```python
def first_locator_any_frame(page, selectors: list[str]):
    """메인 프레임 + 모든 iframe에서 요소 탐색"""
    for frame in page.frames:
        for sel in selectors:
            try:
                loc = frame.locator(sel)
                if loc.count() > 0:
                    return loc.first
            except Exception:
                continue
    return None
```

### Pattern C: Persistent Browser Context

로그인 세션을 디스크에 저장하고 재사용한다. 매번 로그인하지 않아도 된다.

```python
from playwright.sync_api import sync_playwright

def launch_persistent(user_data_dir: str, headless: bool = False):
    pw = sync_playwright().start()
    context = pw.chromium.launch_persistent_context(
        user_data_dir=user_data_dir,
        headless=headless,
    )
    page = context.pages[0] if context.pages else context.new_page()
    return pw, context, page

def ensure_logged_in(page, target_url: str):
    """로그인 상태 확인, 필요 시 수동 로그인 유도"""
    page.goto(target_url, wait_until="domcontentloaded")
    if "nid.naver.com" in page.url:
        print("브라우저에서 네이버 로그인을 완료하세요.")
        input("로그인 후 Enter 키를 눌러주세요...")
        page.goto(target_url, wait_until="domcontentloaded")
        if "nid.naver.com" in page.url:
            raise RuntimeError("로그인 실패")
```

### Pattern D: Trace on Error

에러 발생 시 Playwright trace를 자동 저장한다. `playwright show-trace trace.zip`으로 디버깅.

```python
def with_trace(context, trace_dir: str, name: str, fn):
    """에러 시 trace 파일 자동 저장"""
    trace_path = f"{trace_dir}/{name}.zip"
    context.tracing.start(screenshots=True, snapshots=True, sources=False)
    try:
        result = fn()
        context.tracing.stop()
        return result
    except Exception:
        context.tracing.stop(path=trace_path)
        raise
```

### Pattern E: BS4 + requests (정적 페이지)

JS 렌더링이 불필요한 페이지(블로그 본문 등)에 사용.

```python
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

def fetch_html(url: str, referer: str | None = None) -> BeautifulSoup:
    headers = {**HEADERS}
    if referer:
        headers["Referer"] = referer
    resp = requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()
    resp.encoding = "utf-8"
    return BeautifulSoup(resp.text, "html.parser")
```

### Pattern F: 필수 헤더

| 대상 | 필수 헤더 | 없으면 |
|------|----------|--------|
| 네이버 쇼핑 API | `Referer: https://search.shopping.naver.com/...` | 403 |
| 블로그 이미지 | `Referer: https://blog.naver.com` | 403 / 빈 이미지 |
| 모든 요청 | `User-Agent` (브라우저 수준) | 차단 또는 제한된 응답 |
| 모든 요청 | `Accept-Language: ko-KR,ko;q=0.9` | 일부 콘텐츠 누락 |

### Pattern G: 이미지 프록시 (웹앱 필수)

브라우저 `<img>` 태그는 Referer 헤더를 제어할 수 없다. 네이버 CDN은 Referer 없이 **403 또는 빈 이미지**를 반환한다. 웹앱에서 네이버 이미지를 표시하려면 서버사이드 프록시가 필수.

```python
ALLOWED_IMG_HOSTS = ("pstatic.net", "blogfiles", "postfiles", "naver.net")

@app.get("/api/image-proxy")
async def image_proxy(url: str = Query(...)):
    if not any(host in url for host in ALLOWED_IMG_HOSTS):
        raise HTTPException(400, "허용되지 않는 도메인")
    resp = requests.get(url, headers={
        **BROWSER_HEADERS, "Referer": "https://blog.naver.com",
    }, timeout=10)
    resp.raise_for_status()
    return Response(content=resp.content,
        media_type=resp.headers.get("Content-Type", "image/jpeg"),
        headers={"Cache-Control": "public, max-age=86400"})
```

**핵심:** 오픈 프록시 방지 위해 도메인 화이트리스트 필수. Cache-Control로 중복 요청 최소화.

### Pattern H: 블로그 이미지 추출 (3가지 소스, 함정 주의)

블로그 이미지는 **3가지 소스**에 분산. `img` 태그만 확인하면 절반을 놓친다.

1. **`img` 태그** — `data-lazy-src` > `data-src` > `src` (lazy-load 대응)
2. **`a[data-linkdata]`** — `se-imageGroup`(콜라주/슬라이드/링크복사)에 숨겨진 원본. `img` 태그 없이 `<a>` JSON 속성에만 URL 존재
3. **`background-image` style** — 구 에디터/커스텀 템플릿

```python
import json, re

NAVER_IMG_PATTERNS = ("pstatic.net", "blogfiles", "postfiles", "naver.net")

def extract_images(content_tag) -> list[str]:
    seen, images = set(), []
    def add(src):
        if src and src.startswith("http") and src not in seen:
            if any(p in src for p in NAVER_IMG_PATTERNS):
                seen.add(src); images.append(src)

    # 1) img 태그
    for img in content_tag.find_all("img"):
        add(img.get("data-lazy-src") or img.get("data-src") or img.get("src") or "")

    # 2) a[data-linkdata] — 콜라주/슬라이드/링크복사 이미지 (핵심!)
    for a in content_tag.find_all("a", attrs={"data-linkdata": True}):
        try: add(json.loads(a["data-linkdata"]).get("src", ""))
        except: pass

    # 3) background-image
    for el in content_tag.find_all(style=True):
        m = re.search(r'url\(["\']?(https?://[^"\')]+)', el.get("style",""))
        if m: add(m.group(1))

    return images
```

**실측:** 같은 글에서 `img`만 → 18장, 3가지 모두 → 38장.

**CDN URL 패턴:** `postfiles.pstatic.net` (가장 흔함), `blogfiles.pstatic.net` (레거시), `dthumb-phinf.pstatic.net` (썸네일)

---

## 네이버 vs 쿠팡(Akamai) 비교

| 기준 | 쿠팡 (Akamai Bot Manager) | 네이버 (자체 개발) |
|------|--------------------------|-------------------|
| TLS Fingerprint 검사 | 전면 적용 | 대부분만 |
| JavaScript 챌린지 | 전면 적용 | 서비스별 다름 |
| 캡챠 | 드문 | 스마트스토어 간헐적 |
| `requests` 접근 | **100% 차단** | 서비스에 따라 가능 |
| 난이도 | 매우 높음 | 서비스별 편차 큼 |

**결론**: 네이버는 전반적으로 쿠팡보다 쉬우나, 스마트스토어/플레이스는 난이도가 높다.

---

## 법적 고려사항

- **공개 정보** (상품 가격, 가게 정보): 일반적으로 문제 없음
- **로그인 필요 영역** 자동 수집: 이용약관 위반, 계정 정지 위험
- **robots.txt 위반 + 대규모 크롤링**: 한국 법원에서 업무방해 판단 근거로 참고된 사례 존재
- **초당 수십~수백 건** 과도한 요청: 서비스 장애 유발 시 법적 문제 가능
- **상업적 이용**: 법률 자문 권장

---

## 트러블슈팅 빠른 참조

| 증상 | 원인 | 해결 |
|------|------|------|
| **403 Forbidden** | User-Agent 또는 Referer 누락 | Pattern F 참조, 헤더 설정 |
| **블로그 이미지 403/빈 이미지** | 브라우저 `<img>`에서 Referer 설정 불가 | 서버사이드 이미지 프록시 필요 (Pattern G 참조) |
| **이미지 0건 추출** | `src`만 확인 + URL 패턴 부족 | `data-lazy-src`/`data-src` 속성 + `pstatic.net` CDN 매칭 (Pattern H 참조) |
| **빈 응답 / 데이터 없음** | JS 렌더링 필요 (SPA) | Playwright 사용 또는 내부 API 탐색 |
| **로그인 페이지 리다이렉트** | 세션 만료 | Persistent context + 재로그인 |
| **캡챠 페이지** | Rate limit 초과 | 딜레이 증가, `headless=False` |
| **셀렉터 미발견** | 페이지 구조 변경 | Multi-selector fallback (Pattern A) |
| **iframe 내 콘텐츠 접근 불가** | Cross-frame 구조 | Frame-aware 탐색 (Pattern B) |
| **동적 CSS 클래스** | 빌드마다 난독화 변경 | `text=`, `[data-*]`, `[aria-label]` 셀렉터 사용 |
| **Connection reset** | IP 일시 차단 (5~30분) | 대기 후 재시도 |
| **JSON 직렬화 에러** | 내부 API 응답 형식 변경 | DevTools로 최신 응답 구조 확인 |

---

## 레퍼런스 파일 안내

서비스를 확인한 후 해당 reference를 읽어라:

- **블로그 크롤링** (본문 추출, 통계, iframe 처리): [references/blog.md](references/blog.md)
- **쇼핑 / 스마트스토어** (내부 API, Playwright, Commerce API): [references/shopping.md](references/shopping.md)
- **카페 / 플레이스** (쿠키 기반, RSS, GraphQL): [references/cafe-place.md](references/cafe-place.md)
- **공식 네이버 API** (Search API, Commerce API, DataLab): [references/naver-api.md](references/naver-api.md)
