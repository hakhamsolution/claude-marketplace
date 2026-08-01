# 네이버 쇼핑 / 스마트스토어 크롤링

## 네이버 쇼핑

### 구조

네이버 쇼핑은 **SPA 구조**로, HTML 응답에 상품 데이터가 없다. 두 가지 접근법이 있다:

1. **내부 API 직접 호출** (빠르고 안정적, 엔드포인트 변경 위험)
2. **Playwright 브라우저 렌더링** (느리지만 확실)

### 방법 1: 내부 API 직접 호출

DevTools Network 탭에서 XHR 요청을 분석하면 내부 API를 찾을 수 있다.

```python
import requests
import time

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ko-KR,ko;q=0.9",
    # Referer 필수! 없으면 403 반환
    "Referer": "https://search.shopping.naver.com/",
}


def search_shopping(query: str, page: int = 1, page_size: int = 40) -> dict:
    """네이버 쇼핑 내부 API 호출"""
    url = "https://search.shopping.naver.com/api/search/all"
    params = {
        "query": query,
        "pagingIndex": page,
        "pagingSize": page_size,
        "sort": "rel",       # rel(관련성), price_asc, price_dsc, date, review
        "productSet": "total",
    }
    resp = requests.get(url, params=params, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    return resp.json()


def crawl_shopping_results(query: str, max_pages: int = 5) -> list[dict]:
    """쇼핑 검색 결과 전체 크롤링"""
    all_items = []
    for page in range(1, max_pages + 1):
        data = search_shopping(query, page=page)
        items = data.get("shoppingResult", {}).get("products", [])
        if not items:
            break
        all_items.extend(items)
        time.sleep(1.5)  # 1-3초 딜레이
    return all_items
```

**주의사항:**
- `Referer` 헤더가 없으면 **403 Forbidden** 반환
- 내부 API 엔드포인트는 **예고 없이 변경**될 수 있음
- 과다 요청 시 IP 차단 (1~3초 딜레이 권장)

### 방법 2: Playwright 브라우저 렌더링

```python
from playwright.sync_api import sync_playwright
import time

def scrape_shopping_playwright(query: str, max_pages: int = 3) -> list[dict]:
    """Playwright로 쇼핑 결과 스크래핑"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        all_items = []
        for pg in range(1, max_pages + 1):
            url = f"https://search.shopping.naver.com/search/all?query={query}&pagingIndex={pg}"
            page.goto(url)
            page.wait_for_selector('[class*="product_item"]', timeout=10000)

            items = page.query_selector_all('[class*="product_item"]')
            for item in items:
                title_el = item.query_selector('[class*="product_title"]')
                price_el = item.query_selector('[class*="price_num"]')
                all_items.append({
                    "title": title_el.inner_text() if title_el else "",
                    "price": price_el.inner_text() if price_el else "",
                })
            time.sleep(2)

        browser.close()
    return all_items
```

### 방법 3: 공식 Search API

안정적이지만 데이터가 제한적이다. [naver-api.md](naver-api.md) 참조.

---

## 스마트스토어

### 구조 및 난이도

스마트스토어는 네이버 크롤링 중 **가장 어려운 축**에 속한다:
- 완전한 SPA 구조 (HTML에 상품 데이터 없음)
- 캡챠 발생 (짧은 시간 다수 페이지 접근 시)
- **동적 CSS 클래스명**: 빌드마다 클래스명이 변경됨 (예: `._3StrMSMN5r`)

### 규모별 전략

| 규모 | 방법 | 성공률 |
|------|------|--------|
| 소량 (일 수십 건) | Playwright + 5~10초 딜레이 | 70~90% |
| 중량 (일 수백 건) | 크롤링 API 서비스 | 95%+ |
| 대량 (일 수천 건+) | 전문 크롤링 서비스 | 99%+ |

### Playwright 크롤링 (소량)

```python
from playwright.sync_api import sync_playwright
import time

def scrape_smartstore_product(store_name: str, product_no: str) -> dict:
    """스마트스토어 개별 상품 스크래핑"""
    with sync_playwright() as p:
        # headless=False 권장 (캡챠 방지)
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()

        url = f"https://smartstore.naver.com/{store_name}/products/{product_no}"
        page.goto(url)
        page.wait_for_load_state("networkidle")

        # 동적 클래스명 대신 text/attribute 셀렉터 사용
        title = page.locator('h3:has-text("")').first.inner_text()

        # 가격: 숫자가 포함된 요소 탐색
        price_el = page.locator('[class*="price"] >> text=/\\d+/').first
        price = price_el.inner_text() if price_el else ""

        # 리뷰 수
        review_el = page.locator('text=/리뷰\\s*\\d+/').first
        review = review_el.inner_text() if review_el else ""

        time.sleep(5)  # 캡챠 방지 딜레이
        browser.close()

    return {"title": title, "price": price, "review": review, "url": url}
```

**핵심 팁:**
- `headless=False` 사용 (봇 탐지 우회)
- CSS 클래스 대신 `text=`, `[data-testid]`, `[aria-label]` 셀렉터 사용
- 페이지 간 **5~10초** 딜레이 (1~3초면 캡챠 발생 가능)
- persistent context로 세션 재사용

### 동적 클래스명 대응 전략

```python
# BAD: 빌드마다 바뀌는 클래스명
page.locator("._3StrMSMN5r")  # 다음 배포에서 깨짐

# GOOD: 안정적인 셀렉터
page.locator('[data-testid="product-title"]')
page.locator('h3:has-text("")')
page.locator('[aria-label*="상품명"]')
page.locator('text=/\\d{1,3}(,\\d{3})*원/')  # 가격 패턴
```

---

## 스마트스토어 Commerce API (판매자용)

판매자 계정이 있다면 공식 API가 가장 안정적이다.

### HMAC-SHA256 토큰 생성

```python
import base64
import hashlib
import hmac
import time
import requests


class SmartStoreAPI:
    """스마트스토어 Commerce API 클라이언트"""

    BASE_URL = "https://api.commerce.naver.com"

    def __init__(self, client_id: str, client_secret: str):
        self.client_id = client_id
        self.client_secret = client_secret
        self._token: str | None = None
        self._token_expires: float = 0.0

    def _get_token(self) -> str:
        """OAuth 토큰 발급 (만료 전 자동 갱신)"""
        if self._token and time.time() < self._token_expires - 60:
            return self._token

        timestamp = int(time.time() * 1000)
        password = f"{self.client_id}_{timestamp}"
        hashed = hmac.new(
            self.client_secret.encode("utf-8"),
            password.encode("utf-8"),
            hashlib.sha256,
        ).digest()
        client_secret_sign = base64.b64encode(hashed).decode("utf-8")

        resp = requests.post(
            f"{self.BASE_URL}/external/v1/oauth2/token",
            data={
                "client_id": self.client_id,
                "timestamp": timestamp,
                "client_secret_sign": client_secret_sign,
                "grant_type": "client_credentials",
                "type": "SELLER",
            },
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        self._token = data["access_token"]
        self._token_expires = time.time() + data.get("expires_in", 3600)
        return self._token

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self._get_token()}",
            "Content-Type": "application/json",
        }

    def get_product(self, channel_product_no: str) -> dict:
        """채널 상품 정보 조회"""
        url = f"{self.BASE_URL}/external/v2/products/channel-products/{channel_product_no}"
        resp = requests.get(url, headers=self._headers(), timeout=10)
        resp.raise_for_status()
        return resp.json()

    def update_stock(self, channel_product_no: str, quantity: int, status: str = "SALE") -> dict:
        """재고 수량 및 판매 상태 변경"""
        url = f"{self.BASE_URL}/external/v2/products/channel-products/{channel_product_no}"
        payload = {
            "channelProductNo": channel_product_no,
            "stockQuantity": quantity,
            "saleStatus": status,  # "SALE" | "SUSPENSION" | "SOLD_OUT"
        }
        resp = requests.patch(url, json=payload, headers=self._headers(), timeout=10)
        resp.raise_for_status()
        return resp.json()

# 사용법:
# api = SmartStoreAPI(os.environ["SS_CLIENT_ID"], os.environ["SS_CLIENT_SECRET"])
# product = api.get_product("12345678")
```

### Commerce API 키 발급

1. **스마트스토어센터** 로그인
2. **판매자정보** → **API 관리**
3. **Client ID** + **Client Secret** 발급
4. `.env` 파일에 저장:
   ```
   SS_CLIENT_ID=your_client_id
   SS_CLIENT_SECRET=your_client_secret
   ```

---

## Rate Limit 정리

| 대상 | 권장 딜레이 | 비고 |
|------|-----------|------|
| 쇼핑 내부 API | 1~3초 | Referer 필수 |
| 스마트스토어 페이지 | 5~10초 | headless=False |
| Commerce API | 제한 없음 (합리적 사용) | 공식 API |
