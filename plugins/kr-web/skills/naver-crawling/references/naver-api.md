# 네이버 공식 API 레퍼런스

## 개요

크롤링 전에 공식 API로 해결 가능한지 먼저 확인한다. 공식 API는 안정적이고 법적 위험이 없다.

### API vs 크롤링 판단 기준

| 상황 | 판단 |
|------|------|
| 검색 결과 수집 (블로그/뉴스/쇼핑) | **API** — 일 25,000건 무료 |
| 블로그 본문 전체 추출 | **크롤링** — API는 요약만 제공 |
| 쇼핑 상품 상세 스펙/리뷰 | **크롤링** — API는 기본 정보만 |
| 스마트스토어 판매자 관리 | **Commerce API** — HMAC 인증 |
| 검색 트렌드 분석 | **DataLab API** — 공식 지원 |
| 카페 비공개 글 | **크롤링** — API 접근 불가 |

---

## 네이버 개발자센터 설정

1. https://developers.naver.com/ 접속
2. **Application** → **애플리케이션 등록**
3. 사용할 API 선택 (검색, DataLab 등)
4. **Client ID** + **Client Secret** 발급

### 환경변수 설정

```
NAVER_CLIENT_ID=your_client_id
NAVER_CLIENT_SECRET=your_client_secret
```

---

## Search API

### 지원 카테고리

| 카테고리 | 엔드포인트 | 용도 |
|----------|----------|------|
| 블로그 | `/v1/search/blog.json` | 블로그 검색 |
| 뉴스 | `/v1/search/news.json` | 뉴스 검색 |
| 쇼핑 | `/v1/search/shop.json` | 쇼핑 상품 검색 |
| 이미지 | `/v1/search/image` | 이미지 검색 |
| 카페 | `/v1/search/cafearticle.json` | 카페 글 검색 |
| 지역 | `/v1/search/local.json` | 장소/가게 검색 |
| 지식iN | `/v1/search/kin.json` | 지식iN 검색 |
| 웹문서 | `/v1/search/webkr.json` | 웹문서 검색 |
| 백과사전 | `/v1/search/encyc.json` | 백과사전 검색 |

### 공통 사항

- **일일 한도**: 25,000건 (무료)
- **`start` 파라미터 최대**: 1,000 (1,000건 이상 조회 불가)
- **`display` 최대**: 100건
- 상세 스펙, 전체 리뷰, 판매자 정보는 **미포함**

### 코드 템플릿

```python
import os
import requests

NAVER_CLIENT_ID = os.environ["NAVER_CLIENT_ID"]
NAVER_CLIENT_SECRET = os.environ["NAVER_CLIENT_SECRET"]

NAVER_HEADERS = {
    "X-Naver-Client-Id": NAVER_CLIENT_ID,
    "X-Naver-Client-Secret": NAVER_CLIENT_SECRET,
}


def naver_search(category: str, query: str, display: int = 100, start: int = 1, sort: str = "sim") -> dict:
    """
    네이버 통합 검색 API

    Args:
        category: blog, news, shop, image, cafearticle, local, kin, webkr, encyc
        sort: sim(정확도), date(날짜순). shop은 sim, date, asc(가격오름), dsc(가격내림)
    """
    resp = requests.get(
        f"https://openapi.naver.com/v1/search/{category}.json",
        params={"query": query, "display": display, "start": start, "sort": sort},
        headers=NAVER_HEADERS,
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()


# 사용 예시
blog_results = naver_search("blog", "파이썬 크롤링", display=10)
shop_results = naver_search("shop", "에어팟", display=40, sort="date")
local_results = naver_search("local", "강남 맛집", display=5)
```

### 쇼핑 API 응답 필드

```json
{
    "title": "상품명 (<b>태그 포함</b>)",
    "link": "상품 URL",
    "image": "대표 이미지 URL",
    "lprice": "최저가",
    "hprice": "최고가",
    "mallName": "쇼핑몰명",
    "productId": "네이버 상품 ID",
    "productType": "1=일반 2=가격비교 3=카탈로그",
    "brand": "브랜드",
    "maker": "제조사",
    "category1~4": "카테고리 (대/중/소/세)"
}
```

### 대량 수집 패턴 (start 제한 우회)

`start` 최대 1,000건 제한을 우회하려면 검색어를 세분화:

```python
import time

def collect_shop_all(base_query: str, sub_keywords: list[str]) -> list[dict]:
    """검색어를 세분화하여 1,000건 제한 우회"""
    all_items = []
    seen_ids = set()

    for keyword in sub_keywords:
        query = f"{base_query} {keyword}"
        for start in range(1, 1001, 100):
            data = naver_search("shop", query, display=100, start=start)
            items = data.get("items", [])
            if not items:
                break
            for item in items:
                pid = item.get("productId")
                if pid not in seen_ids:
                    seen_ids.add(pid)
                    all_items.append(item)
            time.sleep(0.1)  # API는 딜레이 짧아도 됨

    return all_items
```

---

## Commerce API (스마트스토어 판매자용)

판매자 계정이 있어야 사용 가능. 상세 내용은 [shopping.md](shopping.md)의 Commerce API 섹션 참조.

### 주요 엔드포인트

| 용도 | 메서드 | 엔드포인트 |
|------|--------|----------|
| 토큰 발급 | POST | `/external/v1/oauth2/token` |
| 상품 조회 | GET | `/external/v2/products/channel-products/{no}` |
| 재고 변경 | PATCH | `/external/v2/products/channel-products/{no}` |
| 주문 조회 | GET | `/external/v2/pay-order/seller/orders` |

### 키 발급 경로

스마트스토어센터 → 판매자정보 → API 관리 → Client ID / Secret 발급

---

## DataLab API (검색 트렌드)

검색 트렌드 분석용:

```python
def get_search_trend(keywords: list[list[str]], start_date: str, end_date: str) -> dict:
    """
    네이버 DataLab 검색어 트렌드 API

    Args:
        keywords: 키워드 그룹 [["에어팟", "에어팟프로"], ["갤럭시버즈"]]
        start_date: "2025-01-01"
        end_date: "2025-12-31"
    """
    keyword_groups = [
        {"groupName": f"Group{i+1}", "keywords": kws}
        for i, kws in enumerate(keywords)
    ]
    resp = requests.post(
        "https://openapi.naver.com/v1/datalab/search",
        headers={
            **NAVER_HEADERS,
            "Content-Type": "application/json",
        },
        json={
            "startDate": start_date,
            "endDate": end_date,
            "timeUnit": "month",  # date, week, month
            "keywordGroups": keyword_groups,
        },
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()

# 사용 예시
trend = get_search_trend(
    keywords=[["에어팟", "에어팟프로"], ["갤럭시버즈"]],
    start_date="2025-01-01",
    end_date="2025-12-31",
)
```

---

## Papago 번역 API

크롤링한 한국어 콘텐츠를 번역할 때:

```python
def translate(text: str, source: str = "ko", target: str = "en") -> str:
    """네이버 Papago 번역 (일 10,000자 무료)"""
    resp = requests.post(
        "https://openapi.naver.com/v1/papago/n2mt",
        headers=NAVER_HEADERS,
        data={"source": source, "target": target, "text": text},
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()["message"]["result"]["translatedText"]
```

---

## API 한도 정리

| API | 일일 한도 | 비고 |
|-----|----------|------|
| Search API | 25,000건 | 모든 카테고리 합산 |
| DataLab | 1,000건 | 검색어 트렌드 |
| Papago | 10,000자 | 문자 수 기준 |
| Commerce API | 합리적 사용 | 판매자 계정 필요 |
