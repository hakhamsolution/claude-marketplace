---
name: long-task
description: >-
  3분 이상 걸리는 작업을 동기 대기 대신 background 실행으로 전환하는 절차.
  빌드·컴파일·테스트, 패키지 설치(pip/npm/cargo), 파일 다운로드·업로드,
  SSH 원격 실행처럼 한 턴 안에서 기다리면 컨텍스트 손실이나 세션 타임아웃을
  유발하는 명령에 적용한다. 실행·상태 확인·중지·정리는 scripts/ccjob.py 가 하고
  로그와 종료 코드는 /tmp/cc_jobs/ 에 남는다.
---

# SKILL: 장기 작업 실행 (Long-Task Execution)

적용: 로컬(macOS + cmux) 및 OpenClaw 원격 작업 모두.
이 스킬의 규칙은 같은 플러그인의 PostToolUse 가드(scripts/long_task_guard.py)가 기계로 강제한다.

실행·상태 확인·중지·정리는 `scripts/ccjob.py` 가 한다. 이 문서는 판단이 필요한 것만 다룬다:
무엇을 background 로 보낼지, 작업 이름을 어떻게 지을지, 상태를 읽고 다음에 무엇을 할지.

`SKILL_DIR` = 이 SKILL.md가 있는 폴더. 플러그인 설치·심링크·직접 복사 어느 경우든 이 파일 위치가 기준이다(`~/.claude/skills/`로 가정하지 않는다). 아래 명령과 경로의 `SKILL_DIR`은 그 폴더의 절대 경로로 바꿔 쓴다.

---

## 판단 기준 — 아래 중 하나라도 해당하면 background 전환 필수

- 빌드 / 컴파일 / 테스트 실행
- `pip install`, `npm install`, `cargo build` 등 패키지 설치
- 파일 다운로드 / 업로드
- SSH 원격 서버(OpenClaw)에서의 실행
- 크롤링 / 스크래핑
- AI 모델 추론 / 학습
- 대용량 파일 처리
- **예상 소요 시간 3분 초과 — 이유 불문하고 background 전환**

---

## Cache TTL 제약

Claude Code의 prompt cache TTL이 현재 5분으로 운영 중이다.
단일 Bash tool 대기가 4분 30초를 초과하면 다음 턴에서 컨텍스트 재구성 비용이 발생한다.

**규칙:** Bash 명령 단일 실행 시간이 4분 30초를 초과할 것으로 예상되면
반드시 background 패턴으로 전환한다. `sleep` 루프 포함 동기 대기 전체 금지.

---

## 실행

```bash
python3 SKILL_DIR/scripts/ccjob.py run <작업명> -- <명령> [인자…]
python3 SKILL_DIR/scripts/ccjob.py run <작업명> --sh '<셸 문자열>'      # 파이프·리다이렉트·&& 가 있을 때
python3 SKILL_DIR/scripts/ccjob.py run <작업명> --cwd <폴더> -- <명령>
```

- 작업명은 알아볼 수 있는 영문 snake_case 로 짓는다(예: `build_runway_mcp`). 영문·숫자·`_`·`.`·`-` 만 쓰고 64자까지다.
- `run` 은 기다리지 않고 돌아온다. 표준 출력에 JSON 한 줄(`job`, `pid`, `log`, `started`, `notify`)을 찍는다.
- 로그·PID·종료 코드는 `/tmp/cc_jobs/<작업명>.log`·`.pid`·`.exit` 에 남는다. 종료 표식은 `.exit` 다(`.done` 이 아니다).
- 파일은 소유자만 읽고 쓴다(0600). 작업 폴더가 없으면 `run` 이 0700 으로 만든다.
- 같은 이름의 작업이 실행 중이면 띄우지 않고 종료 3 으로 끝난다. 다른 실행이 그 이름을 띄우거나 `stop` 으로 멈추는 중이면 5초까지 기다리고, 그래도 끝나지 않으면(멈추는 데는 최대 15초쯤 걸린다) 종료 3 으로 거절한다. 끝난 작업과 같은 이름으로 다시 띄우면 로그를 새로 쓴다.
- 감독자 프로세스가 시작 신호를 보내지 못해 작업을 띄우지 못하면 기록을 남기지 않고 종료 1 로 끝난다(`status` 는 4).

---

## 상태 확인 — 매 turn 호출

**금지:** `while ! [ -f done ]; do sleep 30; done` 형태의 단일 turn 내 블로킹 루프

**올바른 방식:** 매 turn마다 상태를 한 번 확인하고 돌아온다.

```bash
python3 SKILL_DIR/scripts/ccjob.py status <작업명> --tail 10     # 상태 한 줄과 로그 끝 10줄
python3 SKILL_DIR/scripts/ccjob.py status --all                  # 전체 작업 현황
python3 SKILL_DIR/scripts/ccjob.py wait <작업명> --timeout 120   # 끝나면 그때 돌아온다. 240초를 넘는 대기는 거절한다
python3 SKILL_DIR/scripts/ccjob.py tail <작업명> -n 50
```

| `status`·`wait` 종료 코드 | 뜻 | 다음 행동 |
|------|------|-----------|
| 0 | 완료(명령이 0 으로 끝남) | 결과물을 확인하고 다음 단계로 간다 |
| 1 | 실패(명령이 0 이 아닌 코드로 끝남) | `tail` 로 로그를 읽고 원인을 찾는다 |
| 2 | 실행 중(`wait` 는 시간 초과) | 다른 일을 하고 다음 turn 에 다시 확인한다 |
| 3 | 비정상 종료(종료 코드를 남기지 못하고 사라짐) | 로그 끝을 읽고 재부팅·강제 종료가 있었는지 본다 |
| 4 | 그런 작업 없음 | `status --all` 로 이름을 확인한다 |

종료 6 은 어느 하위 명령에서든 "작업 폴더를 믿을 수 없어 아무것도 하지 않았다"는 뜻이다. 작업 폴더는 내 소유이고,
그룹·다른 사용자가 쓸 수 없고, 심링크가 아니어야 한다(로그 자리에 심링크가 있어도 종료 6 이다). 오류 문구대로
폴더 권한을 고치거나 `CC_JOBS_DIR` 로 내 소유 폴더를 지정한다. 그 폴더에 `nohup` 템플릿으로 직접 쓰는 것으로 우회하지 않는다.

`--json` 을 붙이면 같은 내용에 명령·작업 폴더·시작 시각이 더해진 JSON 을 받는다.
`nohup` 템플릿으로 띄운 예전 작업(`.pid`·`.log`·`.done`)도 `status` 로 읽을 수 있다.

---

## 중지와 정리

```bash
python3 SKILL_DIR/scripts/ccjob.py stop <작업명>              # 프로세스 그룹에 SIGTERM, 10초 기다린다
python3 SKILL_DIR/scripts/ccjob.py stop <작업명> --kill       # 10초 뒤에도 남으면 SIGKILL
python3 SKILL_DIR/scripts/ccjob.py clean --days 7 --dry-run   # 지울 작업 목록만 본다
python3 SKILL_DIR/scripts/ccjob.py clean --days 7             # 끝난 지 7일 넘은 작업 파일을 지운다
```

- `/tmp/cc_jobs/` 는 세션들이 함께 쓴다. 멈추기 전에 `status <작업명> --json` 으로 명령과 시작 시각을 보고 내가 띄운 작업인지 확인한다.
- `stop` 은 ccjob 이 띄운 작업에만 신호를 보낸다. 기록된 시작 시각과 PID 가 맞지 않거나, `ps` 가 없거나 시간 초과·해석 불가라 시작 시각을 확인하지 못해도 거절한다(종료 3). `status` 는 확인을 생략하고 실행 중으로 보여 주지만 `stop` 은 확인이 끝나야만 신호를 보낸다. 그때는 PID 를 직접 죽이지 말고 `ps` 로 무엇인지 먼저 확인한다.
- `stop` 은 검증부터 신호·대기·`.exit` 대신 쓰기까지 그 이름의 잠금을 쥔다. 그동안 같은 이름의 `run` 은 끼어들지 못하고 `clean` 은 그 이름을 건너뛴다. 5초 안에 잠금을 못 잡으면 신호를 보내지 않고 종료 3 으로 끝난다.
- `clean` 은 ccjob 이 끝낸 작업만 지운다. 예전 템플릿 파일과 하위 폴더는 건드리지 않는다.

---

## cmux 알림 (로컬 macOS 전용)

cmux 안에서(`$CMUX_WORKSPACE_ID` 가 있고 PATH 에 `cmux` 가 있을 때) `run` 하면 작업이 끝날 때
`cmux notify` 로 완료·실패를 한 번 알린다. 끄려면 `--no-notify` 를 붙인다.
알림이 켜졌는지는 `run` 출력의 `notify` 값으로 본다.

---

## 원격 작업 (OpenClaw 등)

하위 명령 뒤에 `--remote <ssh 대상>` 을 붙이면 같은 명령을 원격에서 돌린다.
스크립트를 SSH 표준입력으로 넘기므로 원격에 설치할 것은 없다(원격에 python3 3.6 이상이 있어야 한다).

```bash
python3 SKILL_DIR/scripts/ccjob.py run <작업명> --remote root@<SERVER_IP> --sh '<실제 명령어>'
python3 SKILL_DIR/scripts/ccjob.py status <작업명> --remote root@<SERVER_IP> --tail 10
python3 SKILL_DIR/scripts/ccjob.py stop <작업명> --remote root@<SERVER_IP>
```

- 작업은 SSH 연결이 끊긴 뒤에도 계속 돈다. 로그와 종료 코드는 원격의 `/tmp/cc_jobs/` 에 남는다.
- SSH 접속 자체가 실패하면 종료 5 다. 작업 상태(0~4)와 구분해서 읽는다.
- 원격 작업에는 cmux 알림이 붙지 않는다. 사람에게 알려야 하면 `status` 가 0 이나 1 을 돌려준 turn 에
  `cmux notify --title "<제목>" --body "<본문>"` 을 한 번 부른다.

---

## 금지 사항

- `sleep` 명령으로 5분 이상 대기하는 단일 Bash turn
- 완료 시간 불명확한 명령을 동기적으로 실행
- 원격 서버에서 SSH 연결 유지에 의존하는 장기 작업
- 로그 파일 없는 background 실행 (디버깅 불가)
- 종료 코드를 남기지 않는 background 실행 (완료 감지 불가)

`ccjob.py run` 으로 띄우면 로그와 종료 코드가 함께 남는다.
