---
name: seo-audit
description: 웹사이트 SEO/AEO/GEO 종합 진단. URL을 받아 결정론적 스크립트로 크롤러 관점의 데이터를 수집하고, ID 기반 체크리스트(40여 항목)로 평가한 뒤 점수화된 진단 리포트를 생성한다. 사용 시점 - (1) "SEO 분석/진단/평가해줘", (2) "이 사이트 검색 노출 왜 안 되지", (3) "AEO/GEO 대응 상태 확인", (4) URL을 주며 홈페이지 품질 분석을 요청할 때. 진단 결과는 seo-solution(솔루션), seo-strategy(전략) 스킬의 입력으로 사용된다.
---

# SEO/AEO/GEO 종합 진단 (seo-audit)

URL 하나를 입력받아 검색엔진·AI 크롤러 관점의 진단 리포트를 생성한다.

`SKILL_DIR` = 이 SKILL.md가 있는 폴더. 플러그인 설치·심링크·직접 복사 어느 경우든 이 파일 위치가 기준이다(`~/.claude/skills/`로 가정하지 않는다). 아래 명령과 경로의 `SKILL_DIR`은 그 폴더의 절대 경로로 바꿔 쓴다.

## 절대 원칙

1. **측정하지 않은 것을 말하지 않는다.** 모든 판정은 스크립트 출력 또는 실제 HTTP 응답을 근거로 한다. 근거 없는 항목은 "측정불가"로 표기한다.
2. **체크리스트를 건너뛰지 않는다.** `references/checklist.md`의 모든 항목을 순서대로 평가하고, 각 항목에 측정값과 PASS/FAIL/N/A를 기록한다.
3. **추측으로 점수를 매기지 않는다.** 점수는 체크리스트의 배점 규칙(checklist.md 하단)을 기계적으로 합산한다.

## 워크플로우

### Phase 1 — 결정론적 수집 (필수, 가장 먼저)

```bash
# OUTDIR은 스크래치패드 하위 경로 사용 (예: $SCRATCHPAD/seo-<도메인>)
bash SKILL_DIR/scripts/collect.sh "<URL>" "<OUTDIR>"
python3 SKILL_DIR/scripts/parse.py "<OUTDIR>/main.html"
```

- `collect.sh` 산출물: `summary.txt`(핵심 측정값), `main.html`, `headers.txt`, `robots.txt`, `sitemap.xml`, `redirects.txt`, `notfound.txt`, `mobile.txt`, `perf.txt`
- `parse.py` 산출물: title/meta/canonical/헤딩/JSON-LD/이미지/링크/텍스트 측정값 JSON
- 두 출력 전체를 확인한 후 다음 단계로 진행한다.

### Phase 2 — 하위 페이지 샘플링 (필수)

메인 페이지만 보고 사이트를 판정하지 않는다. 하위 페이지 3~5개를 반드시 샘플링한다.

1. URL 선정 우선순위: ① 사이트맵의 콘텐츠 URL(홈·약관·로그인 제외) ② parse.py의 `sample_page_links` ③ 검색 색인에서 발견된 URL
2. 각 URL을 수집·파싱:
```bash
curl -s --max-time 25 -A "Mozilla/5.0 (compatible; Googlebot/2.1)" "<하위URL>" -o "<OUTDIR>/sub_N.html" -w "status: %{http_code}\n"
python3 SKILL_DIR/scripts/parse.py "<OUTDIR>/sub_N.html"
```
3. **판정 표** (기계적으로 적용):

| 관찰 | 판정 |
|---|---|
| 하위 페이지 canonical == 홈 URL | T-02 치명 FAIL (사이트 전체 색인 반납) |
| 하위 페이지 title == 홈 title (2개 이상) | O-01 치명 FAIL |
| 하위 description == 홈 description (2개 이상) | O-02 심각 FAIL |
| 하위 페이지가 사이트맵·내부링크 어디에도 없는데 색인됨 | C-02 심각 FAIL (고아 페이지) |

### Phase 3 — 병렬 조사 (서브에이전트 활용)

아래 2개 조사를 **하나의 메시지에서 병렬 Agent(Explore 또는 general-purpose)로 동시 실행**한다. Agent 도구를 쓸 수 없는 환경이면 WebSearch/curl로 직접 순차 수행한다.

**에이전트 A — 색인·도메인 조사** (프롬프트에 반드시 포함할 것):
- WebSearch로 `"<도메인> <브랜드명>"` 검색 → 색인된 URL 목록 수집
- 확인 사항: ① 색인된 하위 페이지·서브도메인 목록(m., blog., admin., news. 등) ② 로그인/마이페이지/관리자 페이지 색인 여부 ③ 구 도메인·유사 도메인 존재 여부 ④ 색인된 title이 원본과 다른지(구글 재작성 여부)
- 발견된 서브도메인·구 도메인은 각각 `curl -sI`로 상태코드와 리다이렉트를 실측해서 보고할 것

**에이전트 B — 사이트맵·robots 심층 검증** (프롬프트에 반드시 포함할 것):
- 사이트맵 인덱스의 하위 사이트맵 각각: URL 수, 빈 파일 여부, 샘플 URL 3개의 실제 상태코드·canonical
- robots.txt: 차단 규칙이 정상 콘텐츠를 막는지, 소셜 미리보기 봇(facebookexternalhit, kakaotalk-scrap, Twitterbot) 차단 여부, AI 크롤러 정책(허용/차단 목록)
- 사이트맵 등재 URL의 canonical이 홈을 가리키는 모순(S-03) 여부

### Phase 4 — 체크리스트 평가

`references/checklist.md`를 읽고 **전 항목**을 평가한다. 각 항목마다:
- 측정값 (Phase 1~3의 실측 데이터 인용)
- 판정 (PASS / FAIL / N/A / 측정불가)
- FAIL 시 심각도 (체크리스트에 정의된 값 그대로)

업종이 병원·클리닉·지역 서비스업이면 L(로컬) 항목을 반드시 포함한다. AEO/GEO 세부 기준은 `references/aeo-geo.md`를 참조한다.

### Phase 5 — 리포트 생성

1. `references/report-template.md`의 골격을 그대로 사용한다 (섹션 추가는 허용, 삭제는 금지).
2. 점수는 checklist.md 하단의 배점 규칙으로 산출한다 (치명 FAIL 존재 시 상한 적용 포함).
3. 리포트 파일 저장: 사용자가 위치를 지정하지 않았으면 프로젝트의 `reports/<도메인>_SEO_진단_<YYYY-MM-DD>.md`
4. 채팅 응답은 리포트 요약(총평 1문장 + 치명/심각 문제 목록 + 점수)으로 마무리하고 파일 경로를 알려준다.

## 다음 단계 연결

- 해결책 요청 시 → **seo-solution** 스킬 (이 리포트의 FAIL ID 목록이 입력)
- 시장 전략 요청 시 → **seo-strategy** 스킬 (이 리포트의 점수 프로필이 입력)
- 고객 전달용 PDF 필요 시 → **report-pdf** 스킬 (마크다운 리포트를 고정 디자인 PDF로 변환)
