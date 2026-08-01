---
name: long-task
description: >-
  3분 이상 걸리는 작업을 동기 대기 대신 background 실행으로 전환하는 절차.
  빌드·컴파일·테스트, 패키지 설치(pip/npm/cargo), 파일 다운로드·업로드,
  SSH 원격 실행처럼 한 턴 안에서 기다리면 컨텍스트 손실이나 세션 타임아웃을
  유발하는 명령에 적용한다. nohup + /tmp/cc_jobs/ 로그 패턴과 상태 확인 방법을 담는다.
---

# SKILL: 장기 작업 실행 (Long-Task Execution)

적용: 로컬(macOS + cmux) 및 OpenClaw 원격 작업 모두.
이 스킬의 규칙은 같은 플러그인의 PostToolUse 가드(scripts/long_task_guard.py)가 기계로 강제한다.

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

## Background 실행 표준 패턴

```bash
# 1. 작업 디렉토리 생성 (없으면 자동 생성)
mkdir -p /tmp/cc_jobs

# 2. JOB_NAME 지정 — 알아볼 수 있는 영문 snake_case (예: build_runway_mcp)
JOB_NAME="<작업명>"
LOG="/tmp/cc_jobs/${JOB_NAME}.log"
PID_FILE="/tmp/cc_jobs/${JOB_NAME}.pid"
DONE_FILE="/tmp/cc_jobs/${JOB_NAME}.done"

# 3. 기존 완료 마커 제거 (재실행 시 오염 방지)
rm -f "$DONE_FILE"

# 4. background 실행 + 완료 마커 자동 생성
nohup bash -c "
  <실제 명령어> > '${LOG}' 2>&1
  echo \$? > '${DONE_FILE}'
" &
echo $! > "$PID_FILE"

# 5. 즉시 반환 — 다음 작업 수행 가능
echo "🚀 백그라운드 시작: ${JOB_NAME}"
echo "   PID:  $(cat ${PID_FILE})"
echo "   로그: ${LOG}"
```

---

## Polling 패턴 — 매 turn 호출

**금지:** `while ! [ -f done ]; do sleep 30; done` 형태의 단일 turn 내 블로킹 루프

**올바른 방식:** 매 turn마다 아래 함수를 호출하여 상태 확인 후 반환

```bash
check_job() {
  local job="$1"
  local pid_file="/tmp/cc_jobs/${job}.pid"
  local log_file="/tmp/cc_jobs/${job}.log"
  local done_file="/tmp/cc_jobs/${job}.done"

  if [ ! -f "$pid_file" ]; then
    echo "❓ PID 파일 없음: $job"
    return 1
  fi

  local pid
  pid=$(cat "$pid_file")

  if [ -f "$done_file" ]; then
    local exit_code
    exit_code=$(cat "$done_file")
    if [ "$exit_code" = "0" ]; then
      echo "✅ 완료: $job"
    else
      echo "❌ 실패 (종료코드 ${exit_code}): $job"
    fi
    echo "--- 마지막 10줄 ---"
    tail -10 "$log_file"
    return 0
  fi

  if kill -0 "$pid" 2>/dev/null; then
    echo "🔄 실행중: $job (PID $pid)"
    echo "--- 최근 로그 (tail -5) ---"
    tail -5 "$log_file"
    return 2
  else
    echo "⚠️ 프로세스 없음 (비정상 종료 가능성): $job"
    echo "--- 마지막 10줄 ---"
    tail -10 "$log_file"
    return 3
  fi
}

# 사용 예시
check_job "build_runway_mcp"
```

---

## cmux notify 연동 (로컬 macOS 전용)

cmux 환경이 감지된 경우 (`$CMUX_WORKSPACE_ID`가 설정됨), background 작업 완료 시 자동 알림 발송:

```bash
# cmux 환경 감지
if [ -n "$CMUX_WORKSPACE_ID" ]; then
  CMUX_AVAILABLE=true
else
  CMUX_AVAILABLE=false
fi

# notify 포함 완료 처리 템플릿
nohup bash -c "
  <실제 명령어> > '${LOG}' 2>&1
  EXIT_CODE=\$?
  echo \$EXIT_CODE > '${DONE_FILE}'
  if [ \$EXIT_CODE -eq 0 ]; then
    cmux notify --title '✅ 완료: ${JOB_NAME}' --body '작업이 성공적으로 완료됐습니다'
  else
    cmux notify --title '❌ 실패: ${JOB_NAME}' --body \"종료코드: \$EXIT_CODE — 로그: ${LOG}\"
  fi
" &
echo $! > "$PID_FILE"
```

---

## OpenClaw 원격 작업 시 패턴

원격 서버에서 장기 작업 제출 후 로컬에서 완료 감지:

```bash
# 원격 제출
ssh root@<SERVER_IP> "
  mkdir -p /tmp/cc_jobs &&
  JOB='<작업명>' &&
  LOG=\"/tmp/cc_jobs/\${JOB}.log\" &&
  DONE=\"/tmp/cc_jobs/\${JOB}.done\" &&
  rm -f \"\$DONE\" &&
  nohup bash -c \"<실제 명령어> > '\${LOG}' 2>&1; echo \\\$? > '\${DONE}'\" & &&
  echo \$! > \"/tmp/cc_jobs/\${JOB}.pid\" &&
  echo \"PID: \$(cat /tmp/cc_jobs/\${JOB}.pid)\"
"

# 원격 상태 polling (매 turn 호출)
ssh root@<SERVER_IP> "
  DONE='/tmp/cc_jobs/<작업명>.done'
  LOG='/tmp/cc_jobs/<작업명>.log'
  PID=\$(cat /tmp/cc_jobs/<작업명>.pid 2>/dev/null)
  if [ -f \"\$DONE\" ]; then
    CODE=\$(cat \"\$DONE\")
    [ \"\$CODE\" = '0' ] && echo '✅ 완료' || echo \"❌ 실패(코드 \$CODE)\"
    tail -10 \"\$LOG\"
  elif kill -0 \"\$PID\" 2>/dev/null; then
    echo '🔄 실행중'
    tail -5 \"\$LOG\"
  else
    echo '⚠️ 비정상 종료'
    tail -10 \"\$LOG\"
  fi
" | { read STATUS; echo "$STATUS"; [ "$STATUS" = "✅ 완료" ] && cmux notify --title "✅ OpenClaw 완료" --body "<작업명> 작업이 완료됐습니다"; }
```

---

## 로그 관리

```bash
# 오래된 작업 로그 정리 (7일 이상)
find /tmp/cc_jobs/ -mtime +7 -delete

# 전체 작업 현황 확인
ls -la /tmp/cc_jobs/
```

---

## 금지 사항

- `sleep` 명령으로 5분 이상 대기하는 단일 Bash turn
- 완료 시간 불명확한 명령을 동기적으로 실행
- 원격 서버에서 SSH 연결 유지에 의존하는 장기 작업
- 로그 파일 없는 background 실행 (디버깅 불가)
- `.done` 마커 없는 background 실행 (완료 감지 불가)
