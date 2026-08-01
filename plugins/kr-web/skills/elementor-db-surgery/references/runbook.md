# Elementor `_elementor_data` DB 직접 수술 — 런북

example-client.com에서 실전 검증한 절차(2026-07-11~13). 4개 페이지 성공, 롤백 0회, 데이터 손상 0건. **이 문서는 실행 스크립트가 아니라 절차서다** — 매번 서브에이전트 프롬프트를 이 순서대로 새로 작성해서 진행한다. 사이트마다 DB 구조·위젯 ID·잔재 패턴이 달라 범용 스크립트로 만들면 오히려 위험하다.

## 언제 이 경로를 쓰나

Elementor 페이지가 다음 증상을 보일 때만:
- REST `wp/v2/pages/<id>` PATCH가 502/타임아웃 (`_elementor_data`가 수 MB로 비대)
- Elementor 편집기가 열리지 않거나 극도로 느림
- 브라우저 자동화(Aside 등)도 편집기에서 CDP 크래시

이 셋 중 하나도 없으면 정상 경로(REST PATCH 또는 편집기 수동)로 충분하다 — DB 직접 수정은 최후 수단.

## 필요 조건

- SSH 접근 (mysql·mysqldump·php CLI 최소 필요, wp-cli 있으면 더 좋지만 없어도 됨)
- 대상 postmeta 행의 `meta_id`(post_id 아님 — meta_id로 UPDATE 타겟팅)

## 전체 순서

### 1. Pre-flight (전부 읽기 전용, 실패 시 중단)

1. **영속 오브젝트 캐시 확인**: `ls ~/www/wp-content/object-cache.php`. **존재하면 진행 금지** — DB만 고쳐도 캐시가 옛 값을 계속 서빙하고, 제한 셸로는 오브젝트 캐시를 플러시할 수 없는 경우가 많다.
2. `SHOW VARIABLES LIKE 'max_allowed_packet'` — 원본 데이터(수 MB)를 hex로 왕복하면 2배 이상 부풀므로 서버값이 충분한지 확인. 클라이언트는 `--max-allowed-packet=64M`로 여유 있게.
3. 대상 `meta_id`·`post_id`·`LENGTH(meta_value)`를 재조회해 **작업 시작 직전 상태**를 기록(동시 편집 감지).
4. **롤백 SQL을 쓰기 전에 먼저 만들어 둔다**: `UPDATE wp_postmeta SET meta_value = CONVERT(UNHEX('<원본hex>') USING utf8mb4) WHERE meta_id = <id>;` — 실패 시 이 문장 하나로 즉시 원복.

### 2. 읽기 (바이트 정확)

```sql
SELECT HEX(meta_value) FROM wp_postmeta WHERE meta_id = <id>;
```
`SELECT meta_value`(비-HEX)로 읽지 말 것 — 클라이언트/터미널의 문자셋 변환이 바이트를 훼손할 수 있다. HEX로 받아 로컬에서 디코드해야 왕복 무결성이 보장된다.

### 3. 로컬 편집 (JSON 재직렬화 절대 금지)

`_elementor_data`는 `wp_json_encode()`로 저장된 문자열이다. **JSON을 파싱해서 다시 `json.dumps`로 쓰지 마라** — 키 순서·이스케이프 방식(`\/`, `\uXXXX`)이 원본과 달라지고, Elementor가 그 미묘한 차이로 깨지는 사례가 있다. 대신:

- **문자열 그대로 놓고 정규식/문자열 치환**만 한다.
- 실제 DB 바이트를 먼저 눈으로 봐서(`\"`, `\/` 등 이스케이프 형태) 정규식을 확정한다 — 개념적으로 짠 정규식은 이스케이프 형태를 놓쳐 실패하거나 JSON을 깬다(실측: `data-buffer="..."` 속성이 DB엔 ` data-buffer=\"...\"`로 저장돼 있어 순진한 패턴이 종결 따옴표를 못 찾음).
- 치환 후 **`json.loads()`로 유효성만 검증**(재직렬화는 안 함).
- 각 치환이 **정확히 의도한 횟수**만큼 일어났는지 카운트로 확인(`s.count(old) == 1` 같은 식).
- **보이는 텍스트 손실 0**을 확인: HTML 태그를 벗겨낸 텍스트를 치환 전후로 비교.

### 4. 쓰기

```sql
SET NAMES utf8mb4;
UPDATE wp_postmeta SET meta_value = CONVERT(UNHEX('<편집본hex>') USING utf8mb4) WHERE meta_id = <id>;
```
`UNHEX`는 바이너리를 반환하므로 `CONVERT(... USING utf8mb4)`로 명시 재해석해야 컬럼 문자셋과 맞는다. 쓰기 직후 `SELECT LENGTH(meta_value), SHA2(meta_value,256)`로 로컬 편집본과 **바이트 단위 일치**를 확인한다.

### 5. 캐시 무효화 (이거 빠뜨리면 수술이 무의미해짐)

DB만 고치고 아래를 안 지우면 **낡은 렌더가 계속 서빙된다** — 실제로 이 단계를 빠뜨렸다가 발견한 사례 있음(작업 완료라고 보고했는데 라이브에 반영 안 됨):

```sql
DELETE FROM wp_postmeta WHERE post_id = <pid> AND meta_key IN
  ('_elementor_css', '_elementor_element_cache', '_elementor_element_cache_unique_id', '_elementor_page_assets');
```
- `_elementor_version`은 **절대 건드리지 마라**(스키마 업그레이드 트리거).
- `rm ~/www/wp-content/uploads/elementor/css/post-<pid>.css` (실패해도 위 DELETE로 재생성되므로 계속 진행).
- 페이지 캐시 플러그인(WP-Optimize·WP Fastest Cache 등)이 있으면 해당 페이지의 캐시 파일도 삭제(`find`로 슬러그 매칭 디렉토리 찾아 index.html/.gz만 rm, 전체 캐시 삭제는 지양).

### 6. 렌더 검증 (캐시 우회 URL로)

`https://.../<slug>/?nocache=<timestamp>` 접속해:
- HTTP 200
- h1 개수·텍스트가 의도대로(예: 정확히 1개)
- 원본에 있던 핵심 문구 2~3개가 그대로 있는지(텍스트 손실 확인)
- 렌더 크기가 예상대로 줄었는지(또는 의도한 변경만 반영됐는지)
- 이미지/요소 개수가 원본과 같은지

실패하면 **즉시 1번에서 준비한 롤백 SQL 실행 → 재검증 → 중단·보고.** 여러 페이지를 한 번에 처리하지 말고 **한 페이지씩** 이 전체 사이클을 완주한 뒤 다음으로 넘어간다.

## 실전에서 만난 구체적 함정

| 함정 | 증상 | 대응 |
|---|---|---|
| Figma 붙여넣기 잔여물 | 텍스트 위젯에 `data-buffer`/`data-metadata` 속성으로 base64 Figma 씬 데이터가 박혀 있어 렌더 HTML의 80~98%를 차지 | 해당 속성만 문자열 치환으로 제거. 시각 영향 0(브라우저가 미지의 data-* 속성은 렌더에 안 씀) |
| 가짜 SVG 아이콘 | `.svg` 확장자 파일인데 내부에 `<image href="data:image/png;base64,...">`로 대형 래스터가 박혀 있음. Elementor `Icons_Manager`가 `library:"svg"` 아이콘을 파일째 인라인하는 특성 때문에 렌더 시 수 MB가 주입됨 | 원본 PNG를 표시 크기(예: 160px)로 축소해 같은 SVG 구조로 재조립 → REST로 신규 미디어 업로드 → `_elementor_data`의 `selected_icon.value.url`/`.id`를 신규 값으로 치환 |
| 리비전 메타 비대 | `_elementor_data` 리비전 행이 수백 개·수백 MB 쌓여 있음(에디터 자동저장 누적). 리비전 "복원" 시 수술 전 비대 데이터가 되살아나는 지뢰 | `DELETE pm FROM wp_postmeta pm JOIN wp_posts p ON pm.post_id=p.ID WHERE pm.meta_key='_elementor_data' AND p.post_type='revision'` — 리비전 글 자체(다른 메타)는 남기고 이 메타만 삭제. 부모 행 LENGTH 무변 확인 |
| heading 위젯 태그 키 부재 | `header_size`(H1/H2 태그) 설정이 기본값이면 애초에 저장 안 돼 있을 수 있다 — "치환"이 아니라 **삽입**이 필요 | 위젯 실제 타입(`widgetType`)과 현재 `header_size` 존재 여부를 먼저 확인 후 분기. 애드온 위젯은 키 이름이 다를 수 있음(`title_tag` 등) |

## 백업 필수 3종

1. `mysqldump --single-transaction --no-create-info --where="meta_id IN (...)" --hex-blob --max-allowed-packet=64M <db> wp_postmeta > backup.sql`
2. HEX 왕복 원본 사본(로컬 JSON, SHA256 기록)
3. 롤백 SQL(위 1번 "Pre-flight" 4단계에서 미리 작성한 것)

## 이 절차를 쓰지 말아야 할 때

- 대상 페이지가 정상적으로 REST/편집기로 수정 가능하면 (이 절차는 최후 수단)
- object-cache.php가 존재해 캐시 플러시 경로가 없을 때 (Pre-flight 1번에서 걸러짐)
- SSH/DB 접근이 없을 때 → `wp-seo-rest`(REST, 가벼운 수정) 또는 `aside-handoff`(브라우저 편집기, 페이지가 가벼울 때)로 대체
