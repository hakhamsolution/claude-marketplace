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
3. **추측으로 점수를 매기지 않는다.** 점수는 `scripts/audit_score.py`가 체크리스트의 배점 규칙(checklist.md 하단)으로 계산한다. 손으로 다시 계산하지 않는다.

## 워크플로우

### Phase 1 — 결정론적 수집 (필수, 가장 먼저)

```bash
# OUTDIR은 스크래치패드 하위 경로 사용 (예: $SCRATCHPAD/seo-<도메인>)
bash SKILL_DIR/scripts/collect.sh "<URL>" "<OUTDIR>"
python3 SKILL_DIR/scripts/parse.py "<OUTDIR>/main.html" | tee "<OUTDIR>/main.json"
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
python3 SKILL_DIR/scripts/parse.py "<OUTDIR>/sub_N.html" | tee "<OUTDIR>/sub_N.json"
```
3. **판정 표** (기계적으로 적용):

| 관찰 | 판정 |
|---|---|
| 하위 페이지 canonical == 홈 URL | T-02 치명 FAIL (사이트 전체 색인 반납) |
| 하위 페이지 title == 홈 title (2개 이상) | O-01 치명 FAIL |
| 하위 description == 홈 description (2개 이상) | O-02 심각 FAIL |
| 하위 페이지가 사이트맵·내부링크 어디에도 없는데 색인됨 | C-02 심각 FAIL (고아 페이지) |

표의 1~3행은 Phase 4의 `audit_score.py`가 `sub_N.json`으로 적용한다. 4행(C-02)은 에이전트 A 결과로 직접 판정한다.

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

`references/checklist.md`의 **전 항목**을 `audit_score.py`로 판정한다. 스크립트는 배점·심각도를 실행 때마다 checklist.md에서 읽고, 측정값으로 확정되는 항목은 판정(PASS / FAIL / 부분 PASS / N/A)과 측정값을 적고, 사람이 봐야 하는 항목은 `unset`으로 남긴다.

① 스크립트를 돌린다.
```bash
python3 SKILL_DIR/scripts/audit_score.py --parse "<OUTDIR>/main.json" --sub-dir "<OUTDIR>" \
  --summary "<OUTDIR>/summary.txt" --industry "<업종>" > "<OUTDIR>/audit.json"
```
- `--industry`: `references/aeo-geo.md` 업종표의 업종명 하나(치과, 병원, 지역 매장/서비스, 커머스/플랫폼, 콘텐츠/미디어, B2B/SaaS). 표에 없는 업종이면 빼고 돌리고, A-01·L 항목은 업종표 기준으로 직접 판정한다.
- 종료 코드: 0 = 점수까지 나옴, 3 = `unset` 항목이 남음, 2 = 입력·체크리스트 오류(메시지를 읽고 고친다).

② `audit.json`의 `unset` 목록에 있는 항목만 직접 확인한다. 항목마다 `todo`에 남은 확인 사항이 적혀 있다. checklist.md 기준과 Phase 1~3 실측 데이터로 판정해 `<OUTDIR>/overrides.json`에 적는다.
```json
{"T-07": {"verdict": "PASS", "evidence": "구 도메인 없음 (에이전트 A 색인 조사)"}}
```
- `verdict`: PASS / FAIL / N/A / 측정불가. 부분 점수가 있는 T-08·C-03·A-01은 PARTIAL(부분 PASS)도 쓸 수 있다.
- `evidence`는 비우지 않는다. 실측 데이터를 인용한다.
- `severity`(선택)는 체크리스트가 FAIL 조건에서 등급 변경을 적은 항목만 받는다. C-05는 "상호 링크마저 없으면" 주의에서 `"심각"`으로 올리고(`{"C-05": {"verdict": "FAIL", "severity": "심각", "evidence": "…"}}`), O-07·P-01은 `"주의"`로 낮춘다. FAIL 판정에만 붙이고, 안 주면 항목 머리말 등급이다. 다른 항목이나 값은 종료 코드 2로 거절한다.
- 스크립트가 이미 확정한 판정은 overrides로 뒤집지 않는다(종료 코드 2). 측정값이 틀렸다고 확인한 경우에만 `--allow-override-auto`를 붙이고, 그 근거를 리포트에 적는다.

③ `--overrides "<OUTDIR>/overrides.json"`를 붙여 다시 돌린다. 종료 코드가 0이 될 때까지 ②~③을 반복한다. `--partial`은 `unset`을 분모에서 뺀 잠정 점수(`provisional: true`)를 내는 중간 확인용이고 리포트에는 쓰지 않는다.

④ 종료 코드 0의 출력을 그대로 쓴다. 점수·등급·상한은 `score`(final, grade, cap), FAIL 목록은 `fail_ids`·`critical_fail_ids`, 심각도는 항목별 `severity`(체크리스트가 FAIL 조건에서 등급을 바꾼다고 적은 O-07·P-01·C-05는 바뀐 값), 부록 A 판정표는 같은 명령에 `--format md`를 붙인 출력이다. 점수를 손으로 다시 계산하거나 고치지 않는다.

업종이 병원·클리닉·지역 서비스업이면 L(로컬) 항목을 반드시 포함한다(지역 업종을 `--industry`로 주면 스크립트가 L 항목을 판정 대상으로 둔다). AEO/GEO 세부 기준은 `references/aeo-geo.md`를 참조한다.

### Phase 5 — 리포트 생성

1. `references/report-template.md`의 골격을 그대로 사용한다 (섹션 추가는 허용, 삭제는 금지).
2. 점수·등급(치명 FAIL 상한 포함)과 부록 A 판정표는 Phase 4 스크립트 출력을 그대로 옮긴다.
3. 리포트 파일 저장: 사용자가 위치를 지정하지 않았으면 프로젝트의 `reports/<도메인>_SEO_진단_<YYYY-MM-DD>.md`
4. 채팅 응답은 리포트 요약(총평 1문장 + 치명/심각 문제 목록 + 점수)으로 마무리하고 파일 경로를 알려준다.

## 다음 단계 연결

- 해결책 요청 시 → **seo-solution** 스킬 (이 리포트의 FAIL ID 목록이 입력)
- 시장 전략 요청 시 → **seo-strategy** 스킬 (이 리포트의 점수 프로필이 입력)
- 고객 전달용 PDF 필요 시 → **report-pdf** 스킬 (마크다운 리포트를 고정 디자인 PDF로 변환)
