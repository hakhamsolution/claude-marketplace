# eungu 개인 스킬 마켓플레이스

로컬 터미널, Claude Cowork, Claude Code 클라우드 세션이 같은 스킬을 보게 하는 배포 리포다.

`~/.claude/skills/`는 로컬 머신에만 존재한다. 클라우드 세션은 GitHub 리포를 clone해서
시작하므로 user scope 자산이 전부 빠진다. 여기 담긴 스킬은 마켓플레이스 경유로 설치되어
세 곳 모두에서 동작한다.

## 담긴 것

| 플러그인 | 스킬 | 내용 |
| --- | --- | --- |
| `seo-suite` | 8 | SEO/AEO/GEO 진단 → 솔루션 → 전략 → 제안 산정 |
| `kr-web` | 3 | 네이버 크롤링, 카카오 OAuth, Elementor DB 수술 |
| `doc-output` | 2 | 마크다운 → 고객 전달용 PDF |
| `ops-core` | 1 + 훅 | 장기 작업 실행 도구(`ccjob.py`)·규칙과 이를 강제하는 PostToolUse 가드 |
| `notion-kit` | 1 + 에이전트 | Notion DB 설계·감사 |
| `biz-ops` | 7 | 1인사업자 법무·세무·재무 (mini 에서 흡수) |

`ops-core`는 스킬 문서와 기계 강제를 한 묶음으로 배포한다. `scripts/long_task_guard.py`가
`rules/block/`·`rules/warn/`을 읽어 3분 이상 동기 대기 같은 패턴을 차단한다. 규칙 경로는
`CLAUDE_PLUGIN_ROOT`가 있으면 플러그인 루트에서, 없으면 `~/.claude/rules/`에서 읽으므로
플러그인 설치와 기존 로컬 설치 양쪽에서 같은 스크립트가 동작한다.
장기 작업을 띄우고 상태를 보고 멈추고 정리하는 일은 `skills/long-task/scripts/ccjob.py`가 한다
(표준 라이브러리만 쓰는 단일 파일, `--remote`로 SSH 대상에서도 같은 명령). 종료 표식을 `.exit`로
쓰므로 가드가 `*.done`을 보고 보내는 완료 알림과 겹치지 않는다.

## 이 리포가 SSOT다 — 옮기면 Codex가 깨진다

로컬 정리 후 각 실행 표면은 이렇게 연결돼 있다.

| 표면 | 연결 방식 |
| --- | --- |
| Claude Code (로컬) | 마켓플레이스 플러그인 설치본 (`~/.claude/plugins/cache/`) |
| Claude Code (클라우드) | 리포 `.claude/settings.json` 선언 → 세션 시작 시 설치 |
| Cowork / Desktop | Add from a repository 로 동기화 |
| Codex | `~/.codex/skills/<name>` → 이 리포의 `plugins/*/skills/<name>` 심링크 |
| Hermes | 해당 스킬 없음. 영향 없음 |

Codex는 스킬을 절대경로로 직접 읽기 때문에(`sed -n '1,120p' .../SKILL.md` 형태) 플러그인
캐시를 보지 못한다. 그래서 `~/.codex/skills`에서 이 리포로 심링크를 건다.

**리포를 이동하거나 삭제하면 Codex 쪽 15개가 깨진 링크가 된다.** 옮길 경우 심링크를 다시 만든다.

```bash
find -L ~/.codex/skills -maxdepth 1 -type l   # 깨진 링크 점검
```

## 설치

### 로컬 터미널

```
/plugin marketplace add hakhamsolution/claude-marketplace
/plugin install seo-suite@eungu
/reload-plugins
```

리포를 클론해 두었다면 경로로도 등록된다: `/plugin marketplace add ./claude-marketplace`

### Claude Cowork / Claude Desktop

Customize > Plugins > Browse plugins > Add from a repository 에서 이 리포 URL을 넣는다.

### Claude Code 클라우드 세션

작업 리포의 `.claude/settings.json`에 선언하면 세션 시작 시 자동 설치된다.

```json
{
  "extraKnownMarketplaces": {
    "eungu": {
      "source": { "source": "github", "repo": "hakhamsolution/claude-marketplace" }
    }
  },
  "enabledPlugins": {
    "seo-suite@eungu": true,
    "ops-core@eungu": true
  }
}
```

프로젝트 성격에 맞는 플러그인만 켜면 된다. 전부 켤 이유는 없다.

## 클라우드에서의 제약

클라우드 세션의 기본 네트워크 등급은 **Trusted**로, 패키지 레지스트리와 GitHub만 열려 있다.
아래 스킬은 환경 설정에서 **Custom** 등급으로 대상 도메인을 열어야 동작한다.

| 스킬 | 필요한 것 |
| --- | --- |
| `seo-audit`, `wp-seo-rest` | 진단 대상 사이트 도메인 |
| `naver-crawling` | `naver.com` 및 하위 도메인 |
| `elementor-db-surgery` | SSH 대상 호스트 |
| `report-pdf`, `pdf-export` | setup script에서 Chrome 설치 |

`notion-kit`은 MCP 커넥터가 Anthropic 서버를 경유하므로 네트워크 등급과 무관하다.

## 여기 없는 것

로컬 하드웨어·앱·파일시스템에 묶여 클라우드에서 실행할 수 없는 스킬은 제외했다.
사용 빈도가 높다고 옮긴 것이 아니라, 옮겨서 동작하는 것만 담았다.

| 제외 | 이유 |
| --- | --- |
| `aside-browser`, `browser-harness`, `browser-router`, `aside-handoff`, `connect-chrome`, `computer-use` | 로컬 브라우저·데스크탑 필요 |
| `smart-handoff`, `session-recovery`, `cc-rules-pack`, `cmux-integration` | 로컬 세션 아카이브와 cmux 대상 |
| `hwp-template-fill` | `~/rhwp` 러스트 바이너리 의존 |
| gstack 번들 55개 | 자체 배포 체계(`gstack-upgrade`) 보유, node_modules 725MB |
| Paperthin 계열 | 업스트림 설치 경로 보유. 복제하면 업데이트가 갈라진다 |
| Cloudflare·shadcn·antfu 등 벤더 스킬 | 공개 마켓플레이스를 직접 선언하는 편이 낫다 |

## 선정 근거

`~/.agent-sessions` 아카이브(3,832세션 / 688,972 메시지)에서 실사용을 집계했다.
스킬 목록이 매 세션 시스템 프롬프트로 주입되므로 이름 grep은 무효다. 유효 신호는
`Skill` 도구 호출, `<command-name>` 태그, 카탈로그가 아닌 `SKILL.md` 경로 참조,
Bash·exec 명령 내 경로다.

배제한 오염은 두 가지다. 경로가 4개 이상 나열된 카탈로그 줄 3,144건, 그리고 CLAUDE.md
본문 주입 452건이다. 후자를 걷어내자 `claude-design-system-prompt`가 397세션에서
44세션으로 떨어졌다. CLAUDE.md가 그 스킬의 경로를 직접 적어 두어 매 세션 주입된 결과였다.

전체 172개 중 사용 흔적이 있는 것은 86개였고, 그중 자작이면서 클라우드에서 동작하는
15개를 담았다.

이후 기기 인벤토리를 대조해 다른 맥(mini)에만 있던 `biz-*` 7개를 흡수했다. 18~24세션씩
쓰이는 자작 자산인데 한 기기에만 있었다. 기기마다 스킬 세트가 갈라져 있어 로컬에 없는
자산이 112개(mini)·39개(Petrus) 있었다.
