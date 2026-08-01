# 공개 CTR 연구 — 원문 검증본

`--ctr` 값의 출처로 쓸 수 있는 공개 연구다. **2026-07-27에 4종 전부 원문을 직접 열어 확인했다.**

인용할 때는 반드시 **표본·방법·시점**을 함께 적는다. 숫자만 옮기면 근거 표기가 되지 않는다.

---

## 1. 먼저 알아야 할 한계 — 넷 다 같은 원천이다

| 연구 | 데이터 원천 |
| --- | --- |
| Backlinko | Semrush 경유 Search Console |
| SISTRIX | 파트너 제공 Search Console + SERP 레이아웃 |
| GrowthSRC | 자사 고객사 30여 곳의 Search Console + Ahrefs |
| Ahrefs | 집계된 Search Console |

**넷 모두 Search Console 데이터다.** 독립적인 클릭스트림 측정이 아니므로 **서로를 교차검증하지 못한다.** 값이 비슷하게 나오는 것은 같은 원천을 봤기 때문일 수 있다.

독립 원천으로 확인된 것은 `PN18`(Pew Research 2025) 하나뿐이다 — 브라우징 추적 앱으로 실제 클릭을 관측했고, AI 요약이 있으면 8% / 없으면 15%였다.

---

## 2. 연구별 상세

### Backlinko — Google Organic CTR Stats

- **URL**: https://backlinko.com/google-ctr-stats
- **표본**: 검색결과 400만 건 / 페이지 1,312,881개 / 쿼리 12,166,560개
- **방법**: "Thanks to data provided from Semrush, we were able to get CTR data from several different Google Search Console accounts." **클릭스트림이 아니라 GSC 집계 데이터**다
- **시점**: 2025-04-16 갱신
- **순위별 CTR**: 1위 27.6% · 2위 15.1% · 3위 10.1% · 4위 7.4% · **5위 5.8%**

> 강의의 "5위 9.8%"와 비교하면 이 연구의 5위는 **5.8%**다. 강의값이 약 1.7배 높다.

### SISTRIX — Why (almost) everything you knew about Google CTR is no longer valid

- **URL**: https://www.sistrix.com/blog/why-almost-everything-you-knew-about-google-ctr-is-no-longer-valid/
- **표본**: 키워드 8,000만 개 이상, 검색결과 수십억 건
- **방법**: "we take data provided by partners for impressions and clicks from the Google Search Console, combine them with our information on SERP layouts and evaluate the combined results." **모바일 데이터만** 쓴다 — 전체 검색의 과반이 스마트폰이라는 이유
- **시점**: 2020-07-14 게시 / 2025-07-07 수정. **원 게시가 오래됐다**
- **순위별 CTR**: 1위 28.5% · 2위 15.7% · 3위 11% · 10위 2.5%
- **가장 중요한 단서**:

  > "Global CTRs across all types aren't very useful because depending on the search intention, and therefore SERP layout, the CTR for position #1 will vary between **13.7% and 46.9%**"

  **1위 CTR이 검색 의도에 따라 13.7%~46.9%로 3.4배 갈린다.** 단일 평균값을 제안 산정에 그대로 넣으면 안 되는 결정적 근거다.

- 저자들이 GSC 데이터에 "intensive cleanup"이 필요했다고 밝힌다 — 수집 방식 불일치와 개인정보 보호 때문

### GrowthSRC — Google Organic CTR Study 2025

- **URL**: https://example-agency.com/google-organic-ctr-study/
- **표본**: 키워드 20만 개 이상 추적, 그중 상위 10위 진입 약 7.4만 개
- **방법**: "We extracted Google Search Console data for multiple clients across Ecommerce, SaaS, and B2B industries covering the same time period compared year after year for both 2024 and 2025." 고객사 30여 곳
- **시점**: 2025. AI Overviews·Product Widgets 도입 전후 비교
- **핵심 수치**: 1위 **28%(2024) → 19%(2025)**, 32% 하락. 2위 20.83% → 12.60%, 39% 하락
- **한계**: 원자료 비공개. 자사 고객사 표본이라 업종 편향(이커머스·SaaS·B2B)이 있다. **의료·병원 업종이 표본에 없다**

### Ahrefs — AI Overviews Reduce Clicks (업데이트판)

- **URL**: https://ahrefs.com/blog/ai-overviews-reduce-clicks-update/
- **표본**: 키워드 30만 개 — AI Overview 있는 것 15만, 없는 것 15만
- **방법**: 집계된 Search Console 데이터로 두 집단의 CTR 비교
- **시점**: 2025년 12월 데이터
- **핵심 수치**: AI Overview 없음 CTR **0.039** vs 있음 **0.016**

  > "the presence of an AI Overview now correlates with a **58% lower average clickthrough rate**"
  > "For every 100 clicks you could historically earn for a top-ranking page, Google now 'keeps' 58."

- **주의**: 이 연구는 **제로클릭 비율을 보고하지 않는다.** CTR 감소율이다. 상관(correlates)이라고 쓴 표현을 인과로 바꾸지 않는다

---

## 3. 이 표를 산정에 쓰는 법

**하나를 골라 고정값으로 쓰지 않는다.** 다음 순서로 판단한다.

1. **대상 키워드에 AI Overview가 붙는지 먼저 확인한다.** 실제로 검색해 본다. 붙으면 Ahrefs·Pew 기준으로 보수 시나리오를 기본값으로 삼는다
2. **검색 의도를 본다.** SISTRIX가 밝힌 대로 1위 CTR이 13.7%~46.9%로 갈린다. 거래형·정보형·지역형이 다르다
3. **모바일 비중을 본다.** SISTRIX는 모바일만, Backlinko는 구분하지 않는다
4. **연도를 본다.** 2024년 이전 값은 AI Overviews 이전 SERP다. GrowthSRC가 1년 사이 32% 하락을 보고한다
5. **범위로 넣는다.** `--ctr-low`/`--ctr-high`에 서로 다른 연구값을 넣어 대역을 만든다

### 대역 구성 예시

목표 5위, 정보형 키워드, AI Overview 붙음인 경우:

```bash
--ctr 5.8 --ctr-source "Backlinko 2025-04-16, 5위 5.8% (Semrush 경유 GSC 400만 검색결과)" \
--ctr-low 2.4 --ctr-high 5.8
```

하한 2.4는 Backlinko 5.8%에 Ahrefs의 58% 감소를 적용한 값이다. 이렇게 **감소율을 적용한 근거를 출처 문자열에 남긴다.**

---

## 4. 쓰면 안 되는 것

- **강의의 "5위 9.8%"** — 출처가 없고, 원문 검증된 연구 중 가장 높은 Backlinko 5위 값(5.8%)보다도 크게 높다
- **넷을 평균 내는 것** — 같은 원천(GSC)이라 독립 표본이 아니다. 평균이 정밀도를 올려 주지 않는다
- **SISTRIX 2020년 값을 현재값으로 쓰는 것** — 수정일이 2025년이어도 원 조사는 AI Overviews 이전이다
- **Ahrefs의 58%를 "제로클릭 58%"로 읽는 것** — CTR 감소율이지 제로클릭 비율이 아니다
- **한국 시장에 그대로 적용하는 것** — 넷 다 구글 기준이고 주로 영어권 표본이다. 네이버는 다루지 않는다

---

## 5. 더 강한 근거

**ABEL이 관리하는 사이트의 서치콘솔 실측**이 위 어느 연구보다 강하다. 같은 업종·같은 지역·같은 기기의 평균 게재순위 대 CTR을 뽑으면 표본 편향이 없다.

확보되면 이 문서 위에 놓고, 공개 연구는 대조용으로만 쓴다.
