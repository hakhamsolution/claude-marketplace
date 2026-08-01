# Rank Math REST API 실측 함정 모음

example-edu.co.kr(신버전 Rank Math)·example-client.com(1.0.273) 두 사이트에서 실전 적용하며 확인한 내용. 새 사이트에 적용하기 전 `check` 명령으로 라우트 존재를 먼저 확인하고, 파괴적이지 않은 명령(noindex 1건 등)으로 소규모 검증 후 본작업에 들어갈 것.

## `updateRedirection` — objectID와 redirectionSources는 항상 명시할 것

**증상**: `objectID: 0`으로 호출하면 일부 버전은 `400 유효하지 않은 파라미터: objectID`로 즉시 거부한다. 반대로 `objectID`에 실존 ID를 넣고 `redirectionSources`를 생략하면 **200 + "새로운 리디렉션이 생성되었습니다"를 반환하면서 실제로는 빈 소스로 무효 저장**된다 — 응답만 보면 성공한 것처럼 보이지만 실제 URL은 리다이렉트되지 않는다.

**정정된 규칙(양쪽 버전에서 공통 확인)**:
1. `objectID`는 반드시 실존하는 post/page ID (0 금지)
2. `redirectionSources[]`는 항상 명시적으로 전달 — 슬래시 없는 슬러그/패턴 문자열
3. **적용 후 반드시 HEAD 요청으로 301+Location을 재확인**한다. 이 스크립트의 `redirect` 명령은 이 검증을 자동으로 수행한다.

```
POST /rankmath/v1/updateRedirection  (form-encoded)
  objectID=<real_id>
  objectType=post
  redirectionUrl=<dest>
  redirectionSources[]=<slug-without-slashes>
  redirectionType=301
  hasRedirect=true
```

과거 한 프로젝트에서 "REST로 리다이렉트 등록 불가"로 오판했던 사례가 있었는데, 재조사 결과 원인은 `objectID=0`이었지 API 자체의 한계가 아니었다. **"안 된다"는 결론을 내리기 전에 위 3규칙을 다 지켰는지 먼저 확인할 것.**

## `.env` 값 뒤 인라인 주석

`WP_APP_PASSWORD=xxxx xxxx xxxx    # 발급 방법 안내` 처럼 값 뒤에 공백 2개 이상 + `#`으로 주석을 다는 관행이 있다. 단순 `split("=", 1)`만 하면 주석까지 비밀번호에 포함돼 **401 인증 실패**로 이어진다. 이 스크립트의 `load_env`는 `re.split(r"\s{2,}#|\t#", v)[0]`로 이를 제거한다 — 직접 파서를 짤 때도 동일하게 처리할 것.

## `requests` 라이브러리 의존 금지

과거 스크립트가 `requests`에 의존했는데, 서브에이전트나 SSH 셸의 Python 환경에 미설치인 경우가 실측됐다(`ModuleNotFoundError: No module named 'requests'`). 이 스킬의 스크립트는 **표준 라이브러리(`urllib`)만 사용**해 어떤 Python 3 환경에서도 그대로 동작한다.

## TLS 검증을 끄지 말 것

`ssl.create_default_context()`에 `CERT_NONE`을 설정해 TLS 검증을 끄는 코드가 과거에 있었다 — MITM 공격에 취약해지므로 절대 금지(보안 훅이 이를 감지해 경고한다). 앱 비밀번호가 오가는 요청이라 특히 중요하다.

## Elementor/WPBakery 등 페이지빌더 콘텐츠

이 스킬은 title/description/alt/redirect/trash/noindex처럼 **메타데이터 레벨**만 다룬다. 본문(H1, 텍스트 구조)이 페이지빌더 숏코드·JSON으로 저장된 경우:
- WPBakery(숏코드 텍스트)는 REST `content` 필드로 직접 문자열 치환이 가능(정확히 1회 매칭 확인 후).
- Elementor(`_elementor_data`, JSON)는 데이터가 크면(수 MB) REST PATCH가 카페24 등에서 502로 실패할 수 있다. 이 경우 `elementor-db-surgery` 스킬(SSH+DB 직접 수정) 참조.

## 사이트별 커스텀 필드 매핑이 다를 수 있음

`rank_math_title`·`rank_math_description`·`rank_math_robots`는 Rank Math 표준 메타 키라 안정적이지만, 다른 SEO 플러그인(Yoast 등)을 쓰는 사이트는 메타 키 자체가 다르다. 이 스크립트는 Rank Math 전용이며, Yoast 등 다른 플러그인 사이트에는 `check` 명령으로 `/rankmath/v1` 라우트가 404인지부터 확인해 조기에 판별할 것.

## Rank Math **SEO 점수**는 REST로 재계산되지 않는다 (example-client.com 실측)

가장 오해하기 쉬운 지점. `updateMeta`로 `rank_math_focus_keyword`·title·description을 넣고 콘텐츠까지 REST로 수정해도, **에디터에 표시되는 SEO 점수(0~100)는 그대로다.** 점수는 **Gutenberg/Classic 에디터의 자바스크립트 분석기**가 계산해 `updateSeoScore`로 저장하는 값이라, REST `save_post`로는 재계산이 트리거되지 않는다.

- `rank_math_seo_score`·`rank_math_focus_keyword`는 **wp/v2 `context=edit` 메타에도 안 뜬다**(show_in_rest 미등록). REST로 점수를 **읽을 수도** 없다.
- **점수 읽기**: `GET /rankmath/v1/links/posts`(Link Counter)가 per-post `seo_score`를 반환하지만 **발행글만 포함**(draft·future 제외). 초안 점수는 REST로 확인 불가.
- **재계산 방법**: 각 글을 **에디터에서 열고 "업데이트" 저장**해야 점수가 재계산·기록된다. 서버측 일괄 재계산 REST 경로는 없다. → 사용자에게 "REST로 재료는 다 넣었지만 점수 숫자는 편집기에서 저장해야 반영된다"를 **명시**할 것(안 그러면 "왜 점수가 안 바뀌냐"로 이어진다).
- **`updateMeta` 자체는 정상** 작동한다(제목/설명/포커스키워드 모두 기존·신규 글에 반영). 검증은 `rank_math_title`에 `%title%` 변수를 넣어 라이브 HTML `<title>`이 확장되는지로 확인(단 캐시 때문에 `?_cb=` 캐시버스터 필요).

## WP Optimize 등 페이지 캐시 — 변경은 저장됐는데 공개 HTML엔 안 보임

title/description/schema를 REST로 바꿔도 공개 페이지가 **캐시된 옛 HTML**을 준다. 검증은 **쿼리스트링 캐시버스터(`?_cb=<ts>`)** 로 우회(캐시는 URL별이라 쿼리 붙으면 생성됨). 공개 반영엔 WP-Optimize/Jetpack 등의 **Purge**가 필요하며, **REST 캐시 퍼지 라우트는 없다**(사용자가 대시보드에서 1클릭, 또는 자연 만료). 표준 글 저장(trash 등)은 해당 URL 캐시를 자동 퍼지하지만 `updateMeta`는 안 한다.

## 전역 설정(`updateSettings`)은 REST로 강제하지 말 것

네이버/구글 인증코드, 소셜 프로필(sameAs), Local SEO(geo) 등 **전역 스키마·설정**은 `rank-math-options-*` 한 덩어리에 들어있다. `updateSettings`로 일부만 보내면 **나머지 설정을 덮어쓸 위험**이 있고(병합 여부 불확실), 전역 옵션은 REST로 **읽을 수 없어 롤백 백업도 불가**하다. LocalBusiness/AccountingService 스키마가 통째로 날아갈 수 있으므로, 인증코드 한 줄 때문에 걸지 말고 **WP-Admin 필드(Rank Math → General Settings → Webmaster Tools / Titles & Meta → Local SEO)에 수동 입력**하게 안내한다.
