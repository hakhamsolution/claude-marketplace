# Search Console 색인 상태 항목 판정 기준 (ID 기반)

전 항목을 순서대로 평가한다. 건수가 0이거나 리포트에 없는 항목도 `해당 없음`으로 기록한다.

각 항목의 구성:

- **공식 설명** — 구글 문서의 서술. 인용문은 원문 그대로다
- **조치 필요** — 필요 / 불필요(역검사) / 조건부
- **실제로 확인할 것** — 진단에서 수행할 검사
- **오해하기 쉬운 지점** — 이 항목에서 반복되는 오독
- **근거** — ABEL 출처 레지스트리(`wiki/seo-open-schema/sources.md`) ID

근거 ID 대응:

| ID | 문서 |
|---|---|
| GN01 | Large site owner's guide to managing your crawl budget |
| GN02 | HTTP status codes, network and DNS errors |
| GN03 | Page Indexing report (Search Console Help, `answer/7440203`) |
| GN19 | URL 검사 도구 (`answer/9012289`) |
| GN20 | Bulk data export 테이블 레퍼런스 (`answer/12917991`) |
| GA09 | Canonicalization |
| GA10 | Consolidate duplicate URLs |
| GA21 | Bulk data export (`answer/12918484`) |
| GA22 | Disavow links (`answer/2648487`) |
| GA23 | 링크 리포트 (`answer/9049606`) |
| GA24 | 크롤링 통계 정보 (`answer/9679690`) |

---

## A. 색인된 페이지

### GSC-01 색인 생성됨 [경미 · 역검사]

- **공식 설명**: "The page has been indexed successfully. However, it might have other issues that should be addressed"(GN03)
- **조치 필요**: 불필요 — 단 **역검사 필수**
- **실제로 확인할 것**: 이 목록의 용도는 색인이 잘 됐는지 확인하는 것이 **아니라, 들어와서는 안 될 페이지가 섞였는지 색출**하는 것이다. 아래를 훑는다.
  - 로그인·마이페이지·관리자 경로
  - 예약·문의·결제 **완료** 페이지 (파라미터에 개인정보가 남는 사고로 이어진다)
  - 내부 검색 결과 URL
  - 테스트·스테이징 URL, 파라미터 변형 URL
  - 이미 종료된 이벤트·기획전
- **오해하기 쉬운 지점**: "색인 생성됨 = 정상이니 넘어가도 되는 목록"으로 읽는 것. 색인 대상이 아닌 페이지가 색인되면 배정된 크롤 예산이 그쪽으로 분산돼 매출을 만드는 페이지가 밀린다(GN01).
- **근거**: GN03, GN01

---

## B. 색인 안 됨 — 조치 불필요(역검사) 항목

이 두 항목은 정상 동작의 결과다. **건수를 문제로 보고하지 않는다.** 대신 지정된 역검사를 한다.

### GSC-04 대체 페이지(적절한 표준 태그 포함) [경미 · 역검사]

- **공식 설명**: "This page is marked as an alternate of another page… This page correctly points to the canonical page, which is indexed, **so there is nothing you need to do**."(GN03)
- **조치 필요**: 불필요 — 단 **역검사 필수**. 페이지 색인 생성 리포트에서 가장 많이 오독되는 자리다
- **실제로 확인할 것**:
  - **색인시키려던 URL이 이 버킷에 들어와 있지 않은가.** 의도와 반대 방향으로 색인이 굳은 상태 — canonical이 없는 옛 URL이 대신 색인되고 신규 URL이 대체 페이지로 밀린 경우 — 가 여기 담긴다
  - 표본 URL의 canonical 선언을 실제 HTML에서 확인하고, 그 대상이 실제로 색인돼 있는지 대조
- **오해하기 쉬운 지점**
  - "조치할 필요가 없습니다"를 그대로 믿고 넘기는 것
  - **hreflang 대체 언어 페이지는 여기 안 잡힌다** — "Alternate language pages are not detected by Search Console"(GN03). 다국어 사이트에서 이 항목을 hreflang 점검 수단으로 쓰면 안 된다
  - 항목 이름과 공식 정의의 범위가 다르다. 공식 정의는 AMP/모바일-데스크톱 **대체 버전(`rel=alternate`)** 맥락인데, 실제 리포트에는 다른 URL로 canonical을 선언해 구글이 수용한 일반 중복 URL도 들어온다. 이름만 읽고 "우린 AMP 안 쓰니 해당 없음"으로 넘기지 않는다
- **근거**: GN03, GA09

### GSC-13 페이지에 리디렉션이 있음 [경미 · 역검사]

- **공식 설명**: "Page with redirect: This is a non-canonical URL that redirects to another page"(GN03)
- **조치 필요**: 불필요 — 리디렉트가 의도대로 작동한 결과다
- **실제로 확인할 것**: 구별해야 할 것은 이 항목이 아니라 **별도 항목인 `리디렉션 오류`(`GSC-12`)**다. 표본에서 체인·루프가 있는지, 목적지가 200인지 확인한다
- **오해하기 쉬운 지점**: 건수 증가를 문제로 보고하는 것. 사이트 개편 후 이 수가 느는 것은 정상이다
- **근거**: GN03

---

## C. 색인 안 됨 — 조건부 판정 항목

판정이 데이터에 따라 정반대로 갈린다. 목록 내용을 보지 않고 결론을 내리면 안 된다.

### GSC-02 크롤링됨 - 현재 색인이 생성되지 않음 [주의]

- **공식 설명**: 크롤은 했으나 색인하지 않았다. **"no need to resubmit this URL for crawling"**(GN03)
- **조치 필요**: 조건부
- **실제로 확인할 것**:
  - 표본 URL의 콘텐츠가 실질적으로 있는지(얇은 페이지, 템플릿만 있는 페이지)
  - 같은 사이트 내 유사 페이지와 내용이 겹치는지
  - 내부 링크가 붙어 있는지 — 고아 페이지는 색인 우선순위가 낮다
- **오해하기 쉬운 지점**: **URL 검사 재요청을 해법으로 제시하는 것.** 공식 문서가 재제출이 필요 없다고 명시한 항목이다. 이 항목에 재요청을 파는 것은 문서와 정면 충돌한다
- **근거**: GN03, GN19

### GSC-03 발견됨 - 현재 색인이 생성되지 않음 [주의]

- **공식 설명**: "The page was found by Google, but not crawled yet. Typically, Google wanted to crawl the URL but **this was expected to overload the site; therefore Google rescheduled the crawl**."(GN03)
- **조치 필요**: 조건부 — 규모에 따라 의미가 다르다
- **실제로 확인할 것**:
  - **작은 사이트에서 이 항목이 보이면 서버 부하나 차단을 의심한다.** 원래 대규모 사이트에서 나타나는 신호다
  - 서버 응답 시간, 5xx·429 발생 여부(`GSC-11`·`GSC-16`과 함께 본다)
  - 호스트 상태(`GSC-17`)
  - 이 항목의 비중이 크면 크롤 예산 가이드의 세 번째 대상 조건에 해당한다(GN01)
- **오해하기 쉬운 지점**: 콘텐츠 품질 문제로만 설명하는 것. 공식 설명은 원인을 **서버 부하 예상**으로 특정한다. 품질로만 설명하면 문서와 어긋나고 서버 문제를 놓친다
- **근거**: GN03, GN01

### GSC-05 중복 - 사용자가 선택한 표준 없음 [심각/정상 · 목록 내용에 따라]

- **공식 설명**: "This page has duplicates, none of which is marked canonical. Google thinks this page is not the canonical one."(GN03) 오류가 아니다
- **조치 필요**: 조건부 — **목록에 무엇이 담겼는지에 따라 판정이 정반대**
- **실제로 확인할 것**:
  - **피드·Atom·RSS URL이면 정상**이다. 애초에 색인 대상이 아니므로 그대로 둔다
  - **색인시켜야 할 콘텐츠 URL이면 조치 대상**이다. canonical을 선언하지 않아 구글이 대신 골라 버린 상태다
- **오해하기 쉬운 지점**: 목록을 열지 않고 건수만 보고 "중복 N건"으로 보고하는 것
- **근거**: GN03, GA09, GA10

### GSC-06 중복 - 구글이 사용자와 다른 표준 페이지 선택 [심각/정상 · 의도 대조 후]

- **공식 설명**: "This page is marked as canonical for a set of pages, but Google thinks another URL makes a better canonical."(GN03)
- **조치 필요**: 조건부
- **실제로 확인할 것**: 판정 기준은 하나다 — **구글이 고른 대표가 우리 의도와 같으면 놔두고, 다르면 되돌린다.** 되돌릴 때는 canonical만 고치지 말고 내부 링크·사이트맵·리디렉트가 같은 URL을 가리키게 함께 정렬한다. canonical은 명령이 아니라 신호라서 다른 신호가 어긋나면 다시 뒤집힌다
- **오해하기 쉬운 지점**
  - "구글이 마음대로 바꿨다"고 읽는 것. 대개 문제가 있는 페이지에서 이 판정이 난다
  - 이 상태의 의미는 **"구글이 이 페이지를 사용자 지정 canonical의 중복으로 보지 않는다"**에 가깝다 — "This error means that Google thinks that the tested page **isn't a duplicate of** the user-declared canonical". 사용자가 잘못된 canonical을 지정했다는 신호로 읽는 편이 실무에 맞는다
- **근거**: GN03, GA09, GA10

### GSC-07 'noindex' 태그에 의해 제외됨 [심각/정상 · 분류 후]

- **공식 설명**: "When Google tried to index the page it encountered a 'noindex' directive"(GN03). 색인을 원하면 제거하라는 조건부 안내
- **조치 필요**: 조건부
- **실제로 확인할 것**: 이 항목은 실패 목록이 아니라 **의도한 제외의 확인 목록**이다. 할 일은 건수를 줄이는 것이 아니라 목록을 두 무더기로 나누는 것이다.
  - **의도한 제외**: 완료 페이지, 관리자, 태그 아카이브, 중복 목록
  - **사고**: 개발 중 걸어 둔 `noindex`가 배포에 딸려 나간 것, 템플릿 전체에 걸린 것, 리뉴얼 후 원상복귀된 것
- **오해하기 쉬운 지점**: 나누지 않고 "제외 N건"으로 통째 보고하는 것. 정상 설정을 문제로 만들고 정작 사고를 놓친다. **`noindex`가 걸린 페이지의 크롤은 열어 두어야 한다** — 크롤이 막히면 구글이 `noindex`를 읽지 못해 색인이 그대로 남는다
- **근거**: GN03

### GSC-09 찾을 수 없음(404) [심각/정상 · 대상에 따라]

- **공식 설명**: 404는 없어진 페이지에 대한 올바른 처리다. "Return a 404 or 410 status code for permanently removed pages"(GN01)
- **조치 필요**: 조건부
- **재크롤링 동작 (2026-07-27 확인)**: "다시는 크롤링하러 오지 않는다"는 **과장**이다. 공식 서술은 "Newly encountered 404 pages aren't processed. The crawling frequency **gradually decreases**."(GN02)이고, 크롤 예산 문서는 "Google **won't forget** a URL that it knows about, but a 404 status code is a **strong signal** not to crawl that URL again."(GN01)이다. 완전 중단이 아니라 **빈도 감소**이며 URL 자체는 기억된다
- **실제로 확인할 것**: 진단 가치는 건수가 아니라 **원래 404가 되어서는 안 될 페이지가 404로 떨어진 사고를 찾는 것**이다. 개발자는 배포를 반복하다 언젠가 URL을 흘리는데 업무량 때문에 스스로 알아채지 못한다. 이걸 찾을 수 있는 사람은 SEO 담당자뿐이다.
  - 외부 링크·검색 유입이 있던 URL이 목록에 있는가
  - 사이트맵에 등재된 URL이 404인가 (자기모순)
  - 내부 링크가 가리키는 URL이 404인가
- **오해하기 쉬운 지점**: 404 건수를 줄이는 것을 목표로 삼는 것. 구글은 "won't forget a URL that it knows about"이지만 **404는 다시 크롤하지 말라는 강한 신호로 작동한다**(GN01)
- **근거**: GN03, GN01, GN02

---

## D. 색인 안 됨 — 조치 필요 항목

### GSC-10 soft 404 [심각]

- **공식 설명**: 요청이 없음을 뜻하는 내용을 반환하는데 HTTP 상태는 404가 아닌 상태(GN03)
- **조치 필요**: 필요
- **실제로 확인할 것**:
  - 표본을 브라우저가 아니라 `curl -sI`로 상태 코드부터 본다. **화면이 멀쩡해 보이는 것이 이 항목의 위험**이다
  - 실제로 없는 페이지면 404/410을 반환하게 고친다
  - 콘텐츠가 있어야 하는데 비어 있으면 CMS 연동·렌더링 문제다
- **오해하기 쉬운 지점**: 404보다 가벼운 문제로 보는 것. 정반대다 — **404는 재크롤을 억제하는데 soft 404는 계속 크롤링하러 오므로 크롤 예산을 그대로 태운다** — "soft 404 pages will continue to be crawled, and waste your budget."(GN01)
- **근거**: GN03, GN01, GN02

### GSC-11 서버 오류(5xx) [치명]

- **공식 설명**: 서버가 5xx를 반환했다(GN02)
- **조치 필요**: 필요 — 최우선
- **실제로 확인할 것**:
  - 발생 시각대와 배포 이력을 대조한다
  - 특정 경로에 몰렸는지, 전체에 퍼졌는지
  - 크롤링 통계의 응답별 분류에서 5xx 비중 추이(`GSC-16`과 함께)
- **오해하기 쉬운 지점**: 개별 페이지 오류로 취급하는 것. 5xx가 다수면 구글이 서버 혼잡으로 판단해 **크롤 속도를 자동으로 낮추고 그 영향이 사이트 전체에 걸린다** — "the limit goes down and Google crawls less"(GN01). 원인 모를 순위 하락·트래픽 감소의 배경이 이것인 경우가 있다. 책임 소재도 분명하다: 구글이 아니라 홈페이지 서버 측 오류다
- **근거**: GN02, GN01

### GSC-12 리디렉션 오류 [주의]

- **공식 설명**: `GSC-13`(정상 리디렉트)과 별개인 실제 오류 항목이다(GN03)
- **조치 필요**: 필요
- **실제로 확인할 것**: 체인 길이, 루프, 목적지 4xx/5xx, 프로토콜·호스트 변형이 섞인 다단 리디렉트
- **오해하기 쉬운 지점**: `GSC-13`과 이름이 비슷해 같은 것으로 묶어 보고하는 것
- **근거**: GN03, GN02

### GSC-08 robots.txt에 의해 차단됨 [조건부]

- **공식 설명**: robots.txt가 크롤을 막았다(GN03)
- **조치 필요**: 조건부
- **실제로 확인할 것**:
  - 의도한 차단인지 — 내부 검색 결과, 파라미터 무한 생성 경로면 정상
  - **색인에서 빼려는 목적이었다면 잘못된 수단이다.** 크롤이 막히면 `noindex`를 읽지 못해 URL이 스니펫 없이 색인될 수 있다. 목적이 색인 제거면 크롤을 열고 `noindex`를 쓴다
  - 반대로 **크롤 자원 보호가 목적이면 robots.txt가 맞다.** 크롤 예산 절약 목적으로 `noindex`를 쓰는 것은 공식 비권장이다 — "**Don't use `noindex`**, as Google will still request, but then drop the page… **wasting crawling time**"(GN01)
- **오해하기 쉬운 지점**: 두 목적을 섞는 것. **`noindex`와 `disallow`를 같은 페이지에 동시에 걸지 않는다**
- **근거**: GN03, GN01

### GSC-14 401/403 차단 [주의]

- **공식 설명**: 승인되지 않음(401) 또는 금지됨(403)으로 크롤이 거부됐다(GN03, GN02)
- **조치 필요**: 조건부
- **실제로 확인할 것**: 의도한 보호 구역인지, 아니면 WAF·보안 플러그인·IP 차단이 Googlebot을 막고 있는지. 후자면 색인 손실로 직결된다. Googlebot 진위는 역방향 DNS로 확인한다
- **오해하기 쉬운 지점**: 보안 설정이라 정상이라고 넘기는 것. 공개해야 할 페이지가 여기 들어와 있는지 대조한다
- **근거**: GN03, GN02

### GSC-15 부적절한 상태 코드로 인해 차단됨 [주의]

- **공식 설명**: 2xx·3xx·404·410이 아닌 예상 밖 상태 코드를 받았다(GN03, GN02)
- **조치 필요**: 필요
- **실제로 확인할 것**: 표본의 실제 상태 코드를 실측한다. 프록시·CDN이 끼어들어 비표준 코드를 반환하는 경우가 있다
- **오해하기 쉬운 지점**: 드문 항목이라 무시하는 것
- **근거**: GN03, GN02

---

## E. 페이지 색인 생성 리포트 밖에서 확인할 것

이 리포트만 보면 구조적으로 놓친다.

### GSC-16 429 요청 제한 [치명 · 화면에서 항목으로 찾지 말 것]

- **공식 설명**: "…or rate-limiting signals (such as `HTTP 429`), the limit goes down and Google crawls less."(GN01)
- **조치 필요**: 발생 시 필요 — `GSC-11`(5xx)과 같은 등급이다. 사이트 전체 크롤 속도가 내려간다
- **실제로 확인할 것** (2026-07-27 공식 문서 재확인 결과 정정)
  - **페이지 색인 생성 리포트에는 429가 없다.** 문서 전체에 429·rate limiting 언급이 한 건도 없다(GN03). 여기서 찾으면 영원히 안 나온다
  - **크롤링 통계 정보의 「응답별」 분류표에도 429 전용 행이 없다.** 일반 페이지 요청의 429는 `기타 클라이언트 오류(4XX)`에 묶인다 — "Other client error (4XX): Another 4XX (client-side) error not specified here."(GA24)
  - 문서가 429를 **명시하는 유일한 자리**는 robots.txt 응답 처리와 호스트 상태 맥락이다 — 실패한 robots.txt 응답으로 "HTTP 429/5XX (connection issue)"를 든다(GA24)
  - 따라서 실무 확인 경로는 셋이다. ① **호스트 상태의 robots.txt 가져오기 항목**(`GSC-17`) ② **`기타 클라이언트 오류(4XX)` 추이** — 429가 여기 섞여 들어온다 ③ **서버 로그** — 어떤 요청에 429를 돌려줬는지 확실히 아는 유일한 경로
- **오해하기 쉬운 지점**
  - 색인 리포트만 훑고 "요청 제한 없음"으로 결론짓는 것
  - **크롤링 통계에서 `429`라는 이름의 항목을 찾으려는 것.** 그런 행은 없다. 이 오해가 ABEL 원자 노트에 한 번 들어갔다가 2026-07-27 재확인으로 정정됐다
  - `기타 클라이언트 오류(4XX)` 증가를 곧바로 429로 단정하는 것. 다른 4xx도 같은 칸에 들어간다. 서버 로그로 확정한다
- **근거**: GN01, GA24, GN03(부재 확인)

### GSC-17 호스트 상태 [치명]

- **공식 설명**: robots.txt 가져오기 · DNS 확인 · 서버 연결 세 하위 항목. 점선 위로 올라가면 문제로 간주(GA24)
- **조치 필요**: 실패 시 최우선
- **실제로 확인할 것**: 여기가 무너지면 색인 문제가 아니라 **접근 문제**다. 서버 연결 실패율이 높으면 크롤 요청 수 자체가 통째로 무너진다
- **오해하기 쉬운 지점**: 색인 항목부터 파고드는 것. 호스트 상태가 먼저다
- **근거**: GA24

### GSC-18 평균 응답 시간 [경미 · 해석 주의]

- **공식 설명**: 크롤링 통계 정보에 표시되는 콘텐츠 요청의 평균 시간(GA24)
- **조치 필요**: 불필요 — 참고 지표
- **실제로 확인할 것**: 추세만 본다. 급증 구간이 5xx·429 발생과 겹치는지
- **오해하기 쉬운 지점**: **이 값을 낮추면 크롤러빌리티가 올라간다는 해석.** 이 수치는 콘텐츠를 가져오는 요청의 응답 시간이고 **리소스 가져오기와 렌더링 시간은 포함하지 않는다.** 이 값만 낮춰도 렌더링 병목은 그대로다. 참고로 강의가 제시한 TTFB 목표 0.2초는 공식 기준이 아니다(공식 권장 임계는 web.dev 기준 0.8초이고, TTFB는 Core Web Vitals가 아니다)
- **근거**: GA24

---

## F. 데이터 한계 — 판정 전에 반드시 인지할 것

### GSC-19 표본과 행 한도 [해석 규칙]

- **공식 설명**: "The list does not necessarily show all URLs with that issue, and is **limited to 1,000 rows**."(GN03)
- **적용**: 건수는 실제값이 아니라 **하한**이다. "문제 N건"이 아니라 "표본에서 N건 확인"으로 적는다
- **오해하기 쉬운 지점**
  - 목록을 전수로 착각해 수치를 과소 산정하고, 고친 뒤 검증이 통과하지 않아 원인을 못 찾는 것
  - **BigQuery로 해결하려는 것.** Search Console 대량 데이터 내보내기가 만드는 테이블은 `searchdata_site_impression`·`searchdata_url_impression`·`ExportLog` 셋뿐이고 전부 **검색 실적 데이터**다. **색인·크롤 데이터는 들어 있지 않다**(GN20, GA21). 색인 전수 확인이 필요하면 사이트 크롤러, 서버 로그, URL Inspection API, 사이트맵 대조를 쓴다
  - "Search Console이 전체의 20~25%만 노출한다"는 비율은 **공식 문서에 없다.** 인용하지 않는다
- **근거**: GN03, GN20, GA21

### GSC-20 수정 결과 확인 절차 [절차 규칙]

- **공식 설명**: 검증이 그 이슈의 남은 인스턴스를 하나라도 발견하면 검증이 종료되고 `실패`로 바뀐다 — "If validation finds a single remaining instance of that issue"(GN03)
- **적용**: 개별 URL 버튼이 아니라 **이슈 유형 전체**를 대상으로 검증을 여는 절차다. 전부 고친 다음에 누른다. 진행은 샘플 확인 → `시작됨` → URL별 `통과`/`기타`/`실패` → 전체 통과 시 `통과`
- **오해하기 쉬운 지점**: 일부만 고치고 눌러서 실패로 끝내고, 그 실패를 "안 고쳐졌다"로 오독하는 것
- **근거**: GN03

### GSC-21 URL 검사 요청 [절차 규칙]

- **공식 설명**: "There is a daily limit of inspection requests for each property that you own." / "Submitting a request does not guarantee that the page will appear in the Google Index." / "If you want many pages indexed, try submitting a sitemap to Google."(GN19)
- **적용**: 네이버 서치어드바이저의 "새 페이지 등록"과 용도가 다르다. **"고쳤으니 다시 확인해 달라"는 재확인 요청**으로 쓴다. 다량 페이지는 사이트맵
- **오해하기 쉬운 지점**
  - **일일 한도의 구체적 숫자를 말하는 것.** 공식 문서에 숫자가 없다. "한도가 있다"까지만 쓴다
  - 여러 번 재요청하면 우선순위가 올라간다고 말하는 것. `multiple times`·`repeatedly`·`priority` 어느 표현도 원문에 없다
  - `GSC-02`의 해법으로 제시하는 것 — 그 항목에는 재제출이 필요 없다고 명시돼 있다
- **근거**: GN19, GN03

### GSC-22 외부 링크 리포트 [참고 · 처방 주의]

- **공식 설명**: 링크 리포트는 전수가 아닌 **표본**이며 표는 1,000행, 내보내기는 최대 100,000행. 사이트는 루트 도메인 기준으로 묶인다(GA23)
- **적용**: 확인할 값은 있지만 **발견한 스팸 링크를 곧바로 거부(disavow)하는 것이 기본 처방이 아니다.** 2026-07-27 공식 문서 직접 확인 결과 권장 수준이 확정됐다(GA22).
  - "In most cases, Google can assess which links to trust without additional guidance, so **most sites will not need to use this tool**."
  - 사용 조건은 **두 가지를 동시에** 만족할 때다 — "You have a considerable number of spammy, artificial, or low-quality links pointing to your site, **AND** The links have caused a manual action, or likely will cause a manual action, on your site."
  - "This is an advanced feature and should only be used with caution. **If used incorrectly, this feature can potentially harm your site's performance** in Google Search results."
- **오해하기 쉬운 지점**
  - 링크 목록을 전수로 보고 "스팸 링크 N건"을 근거로 거부 작업을 파는 것. **대부분의 고객사에 불필요한 작업이고 잘못하면 해롭다**
  - 수동 조치가 없는데 예방 목적으로 거부하는 것. 조건의 후반부(수동 조치)를 빼면 안 된다
- **먼저 확인할 것**: 수동 조치 여부는 Search Console `보안 및 수동 조치 → 수동 조치`에서 본다. 여기가 비어 있으면 disavow를 제안할 근거가 없다
- **근거**: GA23, GA22

---

## G. 판정에 대입하면 안 되는 추론

색인 제외 사유에 **사람이 납득할 만한 이유를 붙이는 것**이 반복되는 함정이다.

전형적 예 — 상품·시술 페이지가 색인에서 빠진 것을 보고 "품절/중단이라서 빠졌겠지"라고 결론짓는 것. 구글이 페이지에 적힌 "품절" 텍스트를 읽고 색인 여부를 판단한다는 공식 근거는 없다. 이 추론을 대입하면 실제 원인(얇은 콘텐츠, 중복, 내부 링크 부재, 서버 응답)을 찾지 않고 넘어간다.

규칙: **원인 서술은 공식 설명이 특정한 범위 안에서만 한다.** 그 밖은 `확인 필요`로 남긴다.

- 근거: 이 항목의 원자(`pitfall-gsc-out-of-stock-inference`)는 `status: 근거 부족`이다. 구글의 재고 상태 처리에 관한 공식 진술을 확인하지 못했다. 따라서 **"구글은 품절 텍스트를 보지 않는다"고 단정하지도 말고**, "품절이라서 빠졌다"고 설명하지도 않는다. 양쪽 다 근거가 없다
