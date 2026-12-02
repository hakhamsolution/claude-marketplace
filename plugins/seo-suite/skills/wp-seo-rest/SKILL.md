---
name: wp-seo-rest
description: WordPress + Rank Math SEO 플러그인 사이트에 title/description/이미지alt/301리다이렉트/휴지통/noindex를 REST API(앱 비밀번호)로 안전하게 적용한다. example-edu.co.kr·example-client.com 실전 경험을 일반화한 도구. 트리거 - (1) "SEO 진단/솔루션에서 나온 FAIL 항목을 실제로 적용해줘", (2) "title·description·alt 반영해줘", (3) "이 페이지들 리다이렉트 걸어줘", (4) seo-solution 리포트의 처방을 실행 단계로 옮길 때. Elementor 등 페이지빌더의 본문(H1 등)을 대용량 JSON에서 직접 고쳐야 하면 이 스킬이 아니라 elementor-db-surgery를 본다.
---

# WordPress SEO REST 자동화 (wp-seo-rest)

`seo-audit`/`seo-solution`이 만든 처방을 실제로 사이트에 반영하는 실행 단계. WP 앱 비밀번호 + REST API만으로 동작하며, `requests` 등 외부 라이브러리 없이 표준 라이브러리만 쓴다.

`SKILL_DIR` = 이 SKILL.md가 있는 폴더. 플러그인 설치·심링크·직접 복사 어느 경우든 이 파일 위치가 기준이다(`~/.claude/skills/`로 가정하지 않는다). 아래 명령과 경로의 `SKILL_DIR`은 그 폴더의 절대 경로로 바꿔 쓴다.

## 언제 쓰나

seo-solution 리포트에서 나온 FAIL 항목 중 아래에 해당하면 이 스킬:
- title/description 재작성 (O-01, O-02)
- 이미지 alt 보강 (O-07)
- 저가치 페이지 삭제(휴지통)/noindex (T-09)
- 301 리다이렉트 등록
- 게시글/페이지 휴지통·복구

해당하지 않으면(성능·서버 설정·페이지빌더 본문 구조):
- H1 등 페이지빌더 본문 구조 → `elementor-db-surgery`(Elementor 대용량인 경우) 또는 REST `content` 직접 문자열 치환(WPBakery처럼 가벼운 경우, 이 스킬 범위 밖 — 직접 처리)
- 캐시·HSTS·HTTP/2 등 서버 설정 → SSH로 mu-plugin 배치 또는 `aside-handoff`로 wp-admin 화면 작업

## 준비물

1. 대상 사이트에 **WP 관리자 계정 → 앱 비밀번호** 발급 (사용자 → 프로필 → Application Passwords)
2. 프로젝트 작업 폴더에 `.env` 생성 (아래 중 한 세트):
   ```
   WP_BASE=https://example.com
   WP_USER=admin@example.com
   WP_APP_PASSWORD=xxxx xxxx xxxx xxxx xxxx xxxx
   ```
   (`WP_SITE_URL`/`WP_USERNAME`도 별칭으로 인식됨 — 기존 프로젝트와 혼용 가능)
3. `.gitignore`에 `.env`가 걸려 있는지 확인 — 이 저장소는 이미 전역으로 걸려 있다.

## 절차

### 1. 인증·라우트 확인 (항상 먼저)
```bash
python3 SKILL_DIR/scripts/wp_seo_apply.py check
```
`rankmath/v1` 라우트가 안 잡히면 Rank Math가 아닌 다른 SEO 플러그인일 수 있다 — 그 경우 이 스킬은 meta/redirect/noindex에 쓸 수 없다(alt/trash는 WP 표준 API라 여전히 가능).

### 2. 변경 전 백업
```bash
python3 SKILL_DIR/scripts/wp_seo_apply.py backup --type page --ids 12,34 --out backup_$(date +%Y%m%d).json
```

### 3. 입력 파일 준비
`meta`/`alt`/`redirect`는 JSON 파일을 입력으로 받는다. seo-solution 리포트에서 이미 문안이 확정돼 있으면 그대로 이 형식으로 옮긴다:

```json
// meta용
[{"id": 12, "type": "post", "title": "...", "description": "..."}]
// alt용
[{"media_id": 34, "alt": "..."}]
// redirect용
[{"object_id": 12, "source_path": "old-slug", "dest_url": "https://.../new/"}]
// comment용
[{"post_id": 12, "content": "..."}]
```

### 4. dry-run → 검토 → apply
모든 쓰기 명령(`meta`/`alt`/`trash`/`noindex`/`redirect`/`comment`)은 `--apply` 없이 실행하면 dry-run이다. 출력을 사용자에게 보여주고 승인받은 뒤 `--apply`를 붙여 재실행한다.

```bash
python3 SKILL_DIR/scripts/wp_seo_apply.py meta --file final_copy.json          # dry-run
python3 SKILL_DIR/scripts/wp_seo_apply.py meta --file final_copy.json --apply  # 실제 적용
```

### 5. 검증
- `meta`/`alt`: 적용 응답이 200이어도 캐시 플러그인이 있으면 공개 페이지 반영이 늦을 수 있다. `curl -s <URL>?nocache=1`로 재확인.
- `redirect`: **자동으로 HEAD 검증까지 수행**한다(⚠️ 표시가 뜨면 무효 저장 가능성 — `references/known-quirks.md` 참조). 나중에 재확인하려면 `verify-redirect` 명령.
- `trash`: 영구삭제가 아니라 휴지통이라 실수해도 wp-admin에서 복구 가능. `restore <id> <type>`으로도 복구.

## 커맨드 요약

| 명령 | 용도 | 되돌리기 |
|---|---|---|
| `check` | 인증·라우트 확인 | — |
| `backup --type --ids --out` | 변경 전 스냅샷 | — |
| `meta --file [--apply]` | title/description | backup으로 원복 |
| `alt --file [--apply]` | 이미지 alt | backup으로 원복 |
| `trash --type --ids [--apply]` | 휴지통 이동 | `restore` |
| `restore <id> <type>` | 휴지통 복구 | — |
| `noindex --type --ids [--apply]` | robots noindex | 같은 명령으로 재적용해 값 교체 |
| `redirect --file [--apply]` | 301 등록 + 자동검증 | Rank Math Redirections 화면에서 삭제 |
| `verify-redirect <url> <expect>` | 기존 리다이렉트 재확인 | — |
| `comment --file [--apply]` | 댓글 작성(관리자 계정) | wp-admin에서 삭제 |

## 알려진 함정

`references/known-quirks.md` 필독 — `updateRedirection`의 objectID/redirectionSources 규칙(무효 저장이 조용히 "성공"처럼 보이는 사고 방지), `.env` 인라인 주석 파싱, 그리고 **Rank Math SEO 점수는 REST로 재계산되지 않음**(에디터 저장 필요·draft 점수 조회 불가)·**WP Optimize 캐시로 변경이 공개 HTML에 지연**(캐시버스터 검증)·**전역 `updateSettings` 덮어쓰기 위험**.

## 콘텐츠 대량 발행 (확장)

meta 수정을 넘어 **블로그 글을 대량 생성·발행**(초안 → 대표이미지 → 카테고리 → 포커스키워드 → 드립 예약)하는 REST 패턴은 `references/content-pipeline.md` 참조. 대표이미지는 codex `$image_gen`(`codex exec --full-auto`, "텍스트·이름 없는 이미지" 강제) → `POST /wp/v2/media` → `featured_media`. 드립 예약은 `status=future` + `date`/`date_gmt`. 경쟁분석은 SerpApi.

## 이 스킬이 못 하는 것

- 페이지빌더 본문(H1, 텍스트 구조) 대량 수정 — Elementor면 `elementor-db-surgery` 참조
- 서버 레벨 설정(캐시, HSTS, HTTP/2) — SSH mu-plugin 또는 `aside-handoff`
- Yoast 등 Rank Math가 아닌 SEO 플러그인의 메타 적용 — meta/redirect/noindex 명령 불가(alt/trash는 가능)
