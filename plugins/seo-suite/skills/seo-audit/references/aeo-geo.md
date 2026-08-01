# AEO/GEO 평가 기준 (AI 검색 대응)

## 핵심 전제

AI 검색(ChatGPT, Perplexity, Claude, 구글 AI Overview)은 자체 크롤링 + 기존 검색엔진(구글·빙) 색인을 출처 후보로 사용한다.
따라서 **전통 SEO 색인 신호(canonical, title, 사이트맵)가 깨져 있으면 AEO 투자도 함께 무효화된다.**
리포트에서 A 항목 점수가 높은데 T 항목이 낮으면 반드시 이 관계를 서술할 것.

## AI 크롤러 목록 (A-02 판정용)

robots.txt에서 아래 봇의 허용/차단을 확인한다.

| 분류 | User-agent | 용도 |
|---|---|---|
| OpenAI | GPTBot | 학습 수집 |
| OpenAI | OAI-SearchBot | ChatGPT 검색 색인 |
| OpenAI | ChatGPT-User | 사용자 대행 실시간 조회 |
| Anthropic | ClaudeBot / Claude-SearchBot / Claude-User | 학습 / 검색 / 실시간 |
| Perplexity | PerplexityBot / Perplexity-User | 색인 / 실시간 |
| Google | Google-Extended | Gemini 학습 (검색 순위와 무관) |
| Meta | Meta-ExternalAgent / Meta-ExternalFetcher | AI 학습 / 조회 |
| Apple | Applebot / Applebot-Extended | Siri·Spotlight 검색 / AI 학습 |
| 기타 | Amazonbot, Bytespider, DeepSeekBot, YouBot | 각사 AI |

판정 기준:
- 검색형 봇(OAI-SearchBot, Perplexity, Claude-SearchBot, Applebot) 허용 = GEO 노출 의사 있음 → PASS
- 학습형 봇(GPTBot, Google-Extended 등)만 차단 = 정책적 선택으로 인정, 감점하지 않음
- 검색형 봇까지 차단 = A-02 FAIL (의도적이면 리포트에 "정책적 선택"으로 병기)

## 소셜·미리보기 봇 (A-03 판정용)

robots.txt가 `User-agent: * → Disallow: /` 화이트리스트 방식일 때, 아래 봇이 허용 목록에 없으면 FAIL:
- `facebookexternalhit` (페이스북·인스타·**카카오톡 공유 미리보기**)
- `kakaotalk-scrap` (카카오톡)
- `Twitterbot` (X 카드)

영향 서술: "카카오톡으로 링크 공유 시 미리보기 카드가 생성되지 않을 수 있음"

## 업종별 필수 JSON-LD (A-01 판정표)

| 업종 | 필수 (없으면 FAIL) | 권장 (있으면 가산 서술) |
|---|---|---|
| 치과 | Dentist 또는 MedicalClinic + LocalBusiness 정보 | Person(의료진), FAQPage, MedicalProcedure |
| 병원 | Hospital 또는 MedicalClinic | Person, Service, FAQPage |
| 지역 매장/서비스 | LocalBusiness (하위 타입 권장) | FAQPage, Review/AggregateRating |
| 커머스/플랫폼 | Organization + WebSite | Product, Review/AggregateRating, BreadcrumbList |
| 콘텐츠/미디어 | Organization + Article | Person(저자), FAQPage |
| B2B/SaaS | Organization + WebSite | Product/Service, FAQPage |

주의: 리뷰 콘텐츠가 대량으로 있는데 Review/AggregateRating 스키마가 없으면 "리치 결과(별점) 기회 방치"로 별도 서술한다.

## LocalBusiness 상세 필드 (L-02 판정용)

JSON-LD 내에 다음 필드 존재 여부를 확인:
- `address` (PostalAddress 형식)
- `telephone`
- `openingHours` 또는 `openingHoursSpecification`
- `geo` (GeoCoordinates)
- 가산: `hasMap`, `priceRange`, `image`, `sameAs`(네이버 플레이스·인스타 등)

## llms.txt (A-05)

- `https://<도메인>/llms.txt` 200 응답 여부만 확인
- 아직 표준화 초기 단계이므로 없어도 1점 감점에 그침. 있으면 "AI 대응 선도 신호"로 서술

## AEO 콘텐츠 신호 (A-04 보조 기준)

FAQPage 스키마가 없어도 아래가 있으면 PASS 처리 가능:
- 본문에 질문형 헤딩(H2/H3가 "~인가요?", "~하는 방법") + 직답 구조
- 표·목록 등 추출 친화적 포맷으로 핵심 정보 제공
- 정의형 첫 문단 (주제를 1~2문장으로 직접 정의)
