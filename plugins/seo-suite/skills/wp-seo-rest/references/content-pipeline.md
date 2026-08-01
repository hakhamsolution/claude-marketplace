# 콘텐츠 발행 파이프라인 확장 (bulk create · 대표이미지 · 카테고리 · 드립 스케줄)

`wp-seo-rest`의 메타 수정(meta/alt/trash/redirect)을 넘어, **블로그 글을 대량 생성·발행**하는 작업의 REST 패턴 모음. example-client.com에서 30편 초안 생성 → 대표이미지 → 카테고리 → 포커스키워드 → 드립 예약까지 실전 적용한 결과를 일반화했다. 참고 구현: `<프로젝트-루트>/scripts/`(create_post·batch_create·set_featured·assign_categories·schedule_drafts·serp_research).

전 과정 공통 원칙: **초안(draft)으로 만들고 검수 → 발행**. 대량 쓰기는 **순차**로(사이트 부하·502 방지). 모든 글에 target 키워드 1개(카니발라이제이션 방지).

## 1. 글 대량 생성

```
POST /wp/v2/posts   {"title","content"(HTML),"status":"draft","slug","excerpt"}
→ 생성된 id로  POST /rankmath/v1/updateMeta {objectID:id,objectType:"post",
                 meta:{rank_math_title, rank_math_description, rank_math_focus_keyword}}
```
- 본문은 **AEO 구조** 권장: 질문형 `<h2>` + 1~3문장 직답, `<h2>자주 묻는 질문</h2>` FAQ, 마무리 CTA, 서비스페이지 **내부링크** + **외부 authority 링크**(국세청 등 — Rank Math "external link" 항목).
- SEO 제목을 비워두면 Rank Math가 `{글 제목} - {사이트명}`으로 자동 생성하므로, **글 제목에 키워드를 넣으면** rank_math_title을 굳이 안 넣어도 된다.
- N편은 **manifest(JSON) → 순차 생성** 스크립트로. 병렬 REST 다발은 카페24에서 튕길 수 있다.

## 2. 대표이미지 — codex `$image_gen`으로 생성 후 REST 업로드

이미지 생성은 **codex의 image_gen 도구**를 헤드리스로:
```bash
codex exec --full-auto "Use your image_gen tool to generate ... save to <abs>.png ..."
```
- 프롬프트에 **"absolutely NO text/letters/numbers/names/logos/watermarks; human figures faceless/abstract"** 를 강제 → 세무사·인물 이름이 이미지에 박히거나 깨진 글자가 나오는 사고를 막는다(실측 요구사항).
- 여러 장은 **배치 프롬프트 파일 여러 개 → `codex exec --full-auto < batch_N.txt` 병렬**(배치당 5~6장). 스타일 문장을 공유해 한 세트로 통일.
- 업로드·설정(REST):
  ```
  POST /wp/v2/media   (바이너리 body, 헤더: Content-Type: image/png,
                       Content-Disposition: attachment; filename="...")   → media id
  POST /wp/v2/posts/{id}  {"featured_media": media_id}
  POST /wp/v2/media/{media_id}  {"alt_text": "브랜드+주제(이름 없이)"}
  ```

## 3. 카테고리

```
POST /wp/v2/categories  {"name":"상속·증여세"}          → cat id (있으면 재사용: 이름으로 조회)
POST /wp/v2/posts/{id}  {"categories":[cat_id]}
```
주의: 카테고리 `count`는 **발행글만** 집계 → 초안에 배분하면 count=0으로 보인다(정상).

## 4. 드립 예약 발행 (`status=future`)

```
POST /wp/v2/posts/{id}  {"status":"future",
                         "date":"YYYY-MM-DDThh:mm:ss",        # 사이트 현지시각
                         "date_gmt":"YYYY-MM-DDThh:mm:ss"}    # UTC
```
- **현지시각 계산**: 사이트 응답 HTTP `Date` 헤더(UTC) + `GET /wp/v2/settings`의 `gmt_offset`. `timezone_string`이 빈값이면 gmt_offset으로 판단.
- `date`는 반드시 **미래**여야 예약된다(과거면 즉시 발행/누락). 검증: `GET /wp/v2/posts?status=future`.
- **WP-Cron은 방문 트래픽에 발동** → 저트래픽 사이트는 예약 시각보다 늦게 올라올 수 있다(정상). 정시성이 중요하면 실서버 cron 안내.

## 5. 경쟁 분석 (SerpApi)

`GET https://serpapi.com/search.json`:
- `engine=google` + `google_domain=google.co.kr` + `hl=ko` + `gl=kr` (한국 SERP). 로컬 지식패널(GBP)은 **`location=South Korea`** 를 줘야 조회됨(기본 US 위치면 오탐).
- `engine=naver` + `query=` + `where=nexearch` (네이버).
- **Free플랜은 `google_maps` 엔진 불가**("Invalid API key"로 오탐) — `google` 엔진의 `knowledge_graph`로 GBP 존재/place_id 확인.
- 잔여 검색수: `GET /account.json`. 남용 말고 핵심 키워드 5~10개만.

## 이 확장이 못 하는 것 / 넘길 곳
- Rank Math **점수 재계산**: REST 불가 → `known-quirks.md`("점수는 REST로 안 바뀐다") 참조, 사용자가 에디터 저장.
- Elementor 본문(H1) 대량 수정: `_elementor_data` 대용량이면 502 → `elementor-db-surgery`.
- 로그인 필요한 wp-admin 화면 작업(GBP·서치콘솔 등록·전역설정): `aside-handoff`.
