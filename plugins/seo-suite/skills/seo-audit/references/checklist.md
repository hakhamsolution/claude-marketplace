# SEO/AEO/GEO 진단 체크리스트 (ID 기반)

모든 항목을 순서대로 평가한다. 각 항목의 "측정" 필드는 collect.sh / parse.py 출력의 어느 값을 보는지 지정한다.
판정은 반드시 명시된 기준을 기계적으로 적용한다. 해석이 필요한 예외 상황만 별도 서술한다.

심각도: **치명**(색인·사업에 직접 타격) > **심각**(순위에 실질 영향) > **주의**(기회 손실) > **경미**

## 목차
- T: 기술 기반 (T-01 ~ T-11)
- O: 온페이지 (O-01 ~ O-08)
- C: 콘텐츠·구조 (C-01 ~ C-05)
- P: 성능 (P-01 ~ P-05)
- A: AEO/GEO (A-01 ~ A-05)
- L: 로컬 (지역 업종만) (L-01 ~ L-04)
- S: 스팸 리스크 (S-01 ~ S-04)
- 배점 규칙

---

## T. 기술 기반

**T-01 도메인 통합 리다이렉트** [치명] (5점)
- 측정: `redirects.txt` — 4가지 변형(http/https × www/비www)의 응답
- PASS: 4개 변형 모두 하나의 대표 URL로 **301** 수렴
- FAIL 조건: ① 어느 변형이 200으로 별도 응답(중복 사이트) ② 302 사용 ③ 리다이렉트 없음

**T-02 canonical 정합성** [치명] (8점)
- 측정: parse.py `canonical` — 메인 + 하위 페이지 전부
- PASS: 모든 페이지가 자기 자신 URL을 canonical로 선언 (대표 도메인 기준)
- FAIL 조건: ① 하위 페이지 canonical이 홈을 가리킴 ② canonical 부재 ③ www/비www 각자 자기참조(분열)

**T-03 404 처리** [심각] (3점)
- 측정: `notfound.txt` — status 값
- PASS: status=404 (또는 410)
- FAIL 조건: ① status=200 (soft-404) ② 302/301로 홈 리다이렉트

**T-04 사이트맵** [심각] (4점)
- 측정: `summary.txt`의 [sitemap] 줄 + 에이전트 B 결과
- PASS: 존재 + 실제 콘텐츠 페이지 수와 대략 일치 + lastmod가 실제 수정일 반영
- FAIL 조건: ① 없음/404 ② URL 수가 실제 페이지의 절반 미만 ③ lastmod 전체 동일 날짜(가짜 신호) ④ 빈 하위 사이트맵 ⑤ 1년 이상 미갱신

**T-05 robots.txt 유효성** [심각] (3점)
- 측정: `robots.txt` 파일 + `summary.txt`의 [robots] 줄
- PASS: 존재, 512,000 bytes 이하, 정상 콘텐츠 미차단, Sitemap 지시어 존재
- FAIL 조건: ① 500KB 초과(구글이 초과분 무시) ② `User-agent: * Disallow: /` (전체 차단) ③ 정상 콘텐츠 경로 차단 ④ 내부 초안·비공개 정보가 경로명으로 노출

**T-06 서브도메인 중복** [심각] (3점)
- 측정: `mobile.txt` + 에이전트 A 결과
- PASS: m./www 등 변형 서브도메인이 대표 도메인으로 301 되거나 존재하지 않음
- FAIL 조건: ① m.이 리다이렉트 없이 200 ② 서브도메인 HTTPS 불가인데 HTTP로 서빙 ③ 색인에 변형 서브도메인 혼재

**T-07 구 도메인/유사 도메인** [심각] (2점)
- 측정: 에이전트 A 결과
- PASS: 구 도메인이 없거나, 있으면 대표 도메인으로 301
- FAIL 조건: 색인에 남은 구 도메인이 403/404/방치 상태

**T-08 HTTPS/HSTS** [주의] (2점)
- 측정: `perf.txt` — hsts 줄, redirects.txt의 http 처리
- PASS: 전면 HTTPS + HSTS 헤더 존재
- 부분 PASS(1점): HTTPS만 되고 HSTS 없음

**T-09 저가치 페이지 색인 관리** [주의] (2점)
- 측정: 에이전트 A(색인 조사) + 사이트맵 URL 목록
- PASS: login/register/mypage/약관/admin이 noindex이거나 색인에 없음
- FAIL 조건: ① 관리자 페이지 색인 노출 ② 저가치 페이지가 사이트맵에 포함 ③ index 상태로 색인됨

**T-10 URL 구조** [주의] (2점)
- 측정: 사이트맵 URL 샘플 + 내부 링크
- PASS: 의미 있는 슬러그 (`/implant/`, `/about/`)
- FAIL 조건: 쿼리스트링 기반 (`/page/?M2_IDX=123`) 또는 무의미한 숫자 경로가 주요 콘텐츠 URL

**T-11 robots 메타/스니펫 설정** [경미] (1점)
- 측정: parse.py `meta_robots`
- PASS: 없거나(기본 index) `index, follow` 계열. `max-snippet:-1, max-image-preview:large`면 가산 서술
- FAIL 조건: 공개 페이지에 noindex

## O. 온페이지

**O-01 title 품질·고유성** [치명] (6점)
- 측정: parse.py `title`, `title_length` — 메인 + 하위 전부
- PASS: ① 페이지마다 고유 ② 15~60자 ③ 핵심 키워드 포함 ④ 검색어 나열이 아닌 문장/구 형태
- FAIL 조건: ① 전 페이지 동일 title(치명) ② 브랜드명만 존재 ③ 키워드 나열 스터핑(S-02와 함께 기록)

**O-02 meta description 품질·고유성** [심각] (4점)
- 측정: parse.py `meta_description`, `meta_description_length`
- PASS: ① 페이지별 고유 ② 70~160자 ③ 자연 문장 ④ USP/지역/연락처 등 클릭 유도 요소
- FAIL 조건: ① 전 페이지 동일 ② 부재 ③ 키워드 콤마 나열

**O-03 H1** [심각] (4점)
- 측정: parse.py `h1_count`, `h1_is_text`, `h1_texts`
- PASS: 페이지당 텍스트 H1 정확히 1개 + 핵심 키워드 포함
- FAIL 조건: ① h1_count=0 ② h1_is_text=false(이미지/빈 H1) ③ 2개 이상 ④ 브랜드명만

**O-04 헤딩 구조** [주의] (2점)
- 측정: parse.py `h2_count`, `h3_count`
- PASS: 본문에 H2 3개 이상으로 주제 구조화
- FAIL 조건: h2_count=0 또는 헤딩이 푸터에만 존재

**O-05 meta keywords 스터핑** [주의] (1점)
- 측정: parse.py `meta_keywords_comma_count`
- PASS: keywords 태그 없음 또는 5개 이하
- FAIL 조건: 콤마 6개 이상 (검색엔진 무시 + 스팸 인상)

**O-06 OG/소셜 카드** [주의] (2점)
- 측정: parse.py `og_title/og_description/og_image/og_url`, `twitter_card`
- PASS: og:title/description/image 존재 + 이미지 규격 명시(1200×630 권장)
- FAIL 조건: og:image 부재(카톡/페북 공유 시 미리보기 없음)

**O-07 이미지 alt** [심각] (3점)
- 측정: parse.py `img_total`, `img_meaningful_alt`
- PASS: 유효 alt 비율 80% 이상
- FAIL 조건: 유효 alt 비율 50% 미만 (심각) / 50~80% (주의로 강등)

**O-08 lang 속성** [경미] (1점)
- 측정: parse.py `lang`
- PASS: `ko` 또는 `ko-KR` (한국어 사이트 기준)

## C. 콘텐츠·구조

**C-01 페이지 아키텍처 (원페이지 여부)** [치명] (6점)
- 측정: parse.py `onepage_suspect`, `page_link_unique`, 사이트맵 URL 수
- PASS: 핵심 서비스/시술/제품마다 독립 URL 존재 + 내비게이션에서 텍스트 링크로 도달 가능
- FAIL 조건: onepage_suspect=true (메뉴가 전부 앵커) — 검색 노출 면적이 1페이지

**C-02 고아 페이지** [심각] (3점)
- 측정: 에이전트 A 색인 목록 vs 사이트맵 + 내부 링크 대조
- PASS: 색인된 콘텐츠 페이지가 모두 내부 링크·사이트맵으로 연결됨
- FAIL 조건: 색인은 됐는데 어디에서도 링크되지 않는 페이지 존재

**C-03 본문 텍스트 분량** [심각] (4점)
- 측정: parse.py `text_length` — 메인 + 하위
- PASS: 메인 3,000자 이상 AND 핵심 하위 페이지 2,000자 이상
- 부분(2점): 메인만 3,000자 이상
- FAIL 조건: 메인 3,000자 미만 (내비·푸터 포함 수치임을 감안)

**C-04 이미지 내 텍스트** [심각] (3점)
- 측정: text_length가 낮은데 img_total이 많고 개별 이미지가 200KB 이상이면 의심 → 대형 이미지 2~3개를 직접 확인
- PASS: 핵심 정보(가격·진료시간·서비스 설명)가 HTML 텍스트로 존재
- FAIL 조건: 핵심 정보가 이미지 파일 안에만 존재

**C-05 콘텐츠 허브 위치** [주의] (2점)
- 측정: 에이전트 A — blog./news. 서브도메인 존재 여부
- PASS: 블로그가 `/blog/` 하위 디렉터리이거나 없음
- FAIL 조건: 콘텐츠 허브가 서브도메인(권위 분산) — 상호 링크마저 없으면 심각으로 승격

## P. 성능

**P-01 이미지 최적화** [심각] (3점)
- 측정: parse.py `webp_references`, `img_lazy`, `img_srcset` + summary의 대형 이미지
- PASS: WebP(또는 AVIF) 사용 + lazy loading 적용 + 200KB 초과 이미지가 예외적
- FAIL 조건: webp=0 AND lazy=0 (심각) / 둘 중 하나만 0 (주의)

**P-02 캐싱** [주의] (2점)
- 측정: `perf.txt` cache_control
- PASS: 정적 콘텐츠에 캐시 허용 (max-age 등)
- FAIL 조건: `no-store, no-cache` 전면 적용

**P-03 HTML·리소스 크기** [주의] (2점)
- 측정: summary [main] size_bytes, [perf] gzip_transfer_bytes, parse.py css/js_files
- PASS: gzip 전송 100KB 이하 AND CSS+JS 파일 합계 30개 이하
- FAIL 조건: gzip 전송 150KB 초과 또는 원본 HTML 300KB 초과

**P-04 압축·프로토콜** [경미] (1점)
- 측정: perf.txt — gzip_transfer < size_bytes 여부, http_version
- PASS: gzip/brotli 작동 + HTTP/2 이상

**P-05 모바일 뷰포트** [경미] (1점)
- 측정: parse.py `viewport`, `viewport_blocks_zoom`
- PASS: viewport 존재 + 확대 차단 없음
- FAIL 조건: `maximum-scale=1` 또는 `user-scalable=no`

## A. AEO/GEO (AI 검색 대응)

세부 기준과 업종별 필수 스키마는 `aeo-geo.md` 참조.

**A-01 구조화 데이터 (JSON-LD)** [심각] (5점)
- 측정: parse.py `jsonld_types`
- PASS: 업종 필수 스키마 존재 (aeo-geo.md의 업종표 기준)
- 부분(2점): Organization/WebSite만 존재
- FAIL 조건: jsonld_block_count=0

**A-02 AI 크롤러 접근 정책** [주의] (3점)
- 측정: robots.txt — GPTBot, ClaudeBot, PerplexityBot, OAI-SearchBot 등의 허용 여부 (aeo-geo.md 봇 목록)
- PASS: 주요 AI 검색 크롤러 허용 (전체 허용 포함)
- FAIL 조건: AI 크롤러 차단 (의도적 차단이면 "정책적 선택"으로 서술하되 GEO 관점 감점)

**A-03 소셜·미리보기 봇** [주의] (2점)
- 측정: robots.txt — 기본 차단 방식일 때 facebookexternalhit/kakaotalk-scrap/Twitterbot 허용 여부
- PASS: 차단하지 않음
- FAIL 조건: 화이트리스트 방식인데 미리보기 봇 누락 (카톡 공유 미리보기 파손 위험)

**A-04 질문-답변 구조** [주의] (2점)
- 측정: jsonld_types에 FAQPage 여부 + 본문에 Q&A 형식 콘텐츠 존재 여부
- PASS: FAQPage 스키마 또는 명확한 Q&A 섹션 존재

**A-05 llms.txt** [경미] (1점)
- 측정: summary [aeo] llms.txt_status
- PASS: 200 (가산 요소, 없어도 감점은 1점뿐)

## L. 로컬 (병원·클리닉·매장 등 지역 업종만 — 아니면 전체 N/A, 배점 제외)

**L-01 NAP 텍스트 존재** [심각] (3점)
- 측정: main.html에서 상호/주소/전화가 HTML 텍스트로 존재하는지 grep
- PASS: 3요소 모두 텍스트 존재 (이미지 안에만 있으면 FAIL)

**L-02 LocalBusiness 상세 스키마** [심각] (3점)
- 측정: JSON-LD에 address, telephone, openingHours(또는 openingHoursSpecification), geo 포함 여부
- PASS: 4개 중 3개 이상 포함

**L-03 지도·예약 연동** [주의] (2점)
- 측정: 네이버 지도/플레이스/예약, 카카오맵 링크 존재 여부
- PASS: 1개 이상 연동. **연결된 계정이 자사 것인지 반드시 확인** (타 업체 링크 발견 시 치명 이슈로 별도 보고)

**L-04 검색엔진 인증** [주의] (2점)
- 측정: parse.py `google_site_verification`, `naver_site_verification`
- PASS: 둘 다 true (DNS 인증 가능성이 있으므로 false여도 "확인 필요"로 서술)

## S. 스팸 리스크 (감점 전용 — 발견 시 점수 차감)

**S-01 도어웨이 페이지** [치명] (-10점)
- 측정: 사이트맵/색인에서 지역명·키워드만 치환된 동일 구조 페이지 다수 발견
- 판정: 5개 이상 발견 + 페이지별 고유 콘텐츠 없음 → FAIL. 구글 스팸 정책 위반으로 수동 조치 리스크 명시

**S-02 키워드 스터핑** [심각] (-5점)
- 측정: title이 조사·서술어 없는 키워드 나열 / description이 무공백 검색어로 시작 / keywords 6개 이상
- 판정: 2개 이상 해당 시 FAIL

**S-03 사이트맵-canonical 모순** [심각] (-5점)
- 측정: 사이트맵 등재 URL의 canonical이 홈(또는 타 URL)을 가리킴
- 판정: 발견 즉시 FAIL ("색인해줘"와 "색인하지 마"의 동시 선언)

**S-04 타사 자산 오염** [치명] (-10점)
- 측정: 배너·전화번호·예약 링크가 타 업체 계정으로 연결 (파일명·전화번호 지역번호·계정 ID 대조)
- 판정: 발견 즉시 FAIL. SEO 이전의 사업 손실 사고로 최우선 보고

---

## 배점 규칙 (기계적으로 적용)

1. 기본 점수 = 각 항목 PASS 시 배점 획득, FAIL 시 0점, 부분 PASS는 명시된 부분 점수
   - 총점 구성: T=35, O=23, C=18, P=9, A=13, 로컬 업종은 L=10 추가 후 100점 만점으로 환산: `점수 = 획득점 / 적용가능 총점 × 100`
2. S 항목은 환산 후 점수에서 차감
3. **상한 규칙**: 치명 FAIL이 1개라도 있으면 최종 점수는 60점을 넘을 수 없다. 치명 FAIL 3개 이상이면 45점 상한.
4. N/A·측정불가 항목은 분모에서 제외
5. 소수점은 반올림해 정수로 보고

## 등급 해석 (리포트 총평에 사용)

| 점수 | 등급 문구 |
|---|---|
| 85~100 | 모범 수준 — 미세 최적화 단계 |
| 70~84 | 양호 — 명확한 개선 포인트 존재 |
| 55~69 | 미흡 — 구조적 문제가 성과를 제한 |
| 40~54 | 심각 — 색인·평가 기반이 훼손됨 |
| 0~39 | 위험 — 검색 유입 구조 자체가 부재하거나 사고 상태 |
