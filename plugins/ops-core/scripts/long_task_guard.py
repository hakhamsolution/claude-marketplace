#!/usr/bin/env python3
"""
long_task_guard.py
위치: ~/.claude/hooks/post_tool_use/long_task_guard.py

역할:
  1. 기존 policy_guard.py의 block/warn rules 실행 (rules/ 디렉토리 기반)
  2. Bash tool 완료 시 /tmp/cc_jobs/ 작업 상태 자동 스캔
  3. cmux 환경 감지 후 완료/실패 알림 자동 발송
  4. lore 기록 (block/warn 발생 시)

Claude Code hooks 공식 형식:
  stdin  → JSON { tool_name, tool_input, tool_response }
  stdout → JSON { decision, reason?, additionalContext? }
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

# ── 경로 설정 ────────────────────────────────────────────────
CLAUDE_DIR = Path.home() / ".claude"
_PLUGIN_ROOT = os.environ.get("CLAUDE_PLUGIN_ROOT")
# 플러그인으로 설치되면 규칙은 플러그인 루트에서, 아니면 기존 ~/.claude/rules 에서 읽는다.
RULE_DIR   = Path(_PLUGIN_ROOT) / "rules" if _PLUGIN_ROOT else CLAUDE_DIR / "rules"
LORE_DIR   = CLAUDE_DIR / "lore"
BLOCK_DIR  = RULE_DIR / "block"
WARN_DIR   = RULE_DIR / "warn"
JOBS_DIR   = Path("/tmp/cc_jobs")

# ── Rule 로더 ─────────────────────────────────────────────────

def load_rules(dir_path: Path) -> list[dict]:
    rules = []
    if not dir_path.exists():
        return rules
    for path in sorted(dir_path.glob("*.json")):
        try:
            rules.append(json.loads(path.read_text(encoding="utf-8")))
        except Exception as e:
            print(f"[long_task_guard] rule 로드 실패 {path}: {e}", file=sys.stderr)
    return rules

# ── Lore 기록 ─────────────────────────────────────────────────

def save_lore(tool_name: str, command_text: str, event_type: str, matched_rule: dict):
    LORE_DIR.mkdir(parents=True, exist_ok=True)
    lore_subdir = LORE_DIR / "long-task"
    lore_subdir.mkdir(parents=True, exist_ok=True)
    event = {
        "tool_name":    tool_name,
        "command_text": command_text,
        "event_type":   event_type,
        "rule_id":      matched_rule.get("id"),
        "title":        matched_rule.get("title"),
        "reason":       matched_rule.get("reason"),
    }
    out = lore_subdir / f"{event_type.lower()}_{matched_rule.get('id', 'unknown')}.jsonl"
    with out.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")

# ── cmux notify ────────────────────────────────────────────────

def cmux_available() -> bool:
    """CMUX_WORKSPACE_ID 환경변수로 cmux 실행 환경 감지."""
    return bool(os.environ.get("CMUX_WORKSPACE_ID"))

def cmux_notify(title: str, body: str):
    """cmux notify CLI 호출. cmux 없으면 무시."""
    if not cmux_available():
        return
    try:
        subprocess.run(
            ["cmux", "notify", "--title", title, "--body", body],
            timeout=5,
            capture_output=True,
        )
    except Exception as e:
        print(f"[long_task_guard] cmux notify 실패: {e}", file=sys.stderr)

# ── /tmp/cc_jobs/ 완료 감지 ────────────────────────────────────

def scan_completed_jobs() -> list[dict]:
    """
    방금 완료된 작업(.done 파일이 새로 생성됨)을 탐지.
    완료된 작업 목록 반환.
    """
    if not JOBS_DIR.exists():
        return []

    completed = []
    for done_file in JOBS_DIR.glob("*.done"):
        job_name = done_file.stem
        pid_file = JOBS_DIR / f"{job_name}.pid"
        log_file = JOBS_DIR / f"{job_name}.log"

        try:
            exit_code = int(done_file.read_text().strip())
        except Exception:
            continue

        log_tail = ""
        if log_file.exists():
            try:
                lines = log_file.read_text(errors="replace").splitlines()
                log_tail = "\n".join(lines[-5:])
            except Exception:
                pass

        completed.append({
            "job":       job_name,
            "exit_code": exit_code,
            "log_tail":  log_tail,
        })

    return completed

# ── 메인 ────────────────────────────────────────────────────────

def main():
    payload      = json.load(sys.stdin)
    tool_name    = payload.get("tool_name", "")
    tool_input   = payload.get("tool_input", {})
    tool_response = payload.get("tool_response", {})

    # 명령어 텍스트 추출
    command_text = json.dumps(tool_input, ensure_ascii=False)
    if isinstance(tool_input, dict):
        if "command" in tool_input:
            command_text = str(tool_input["command"])
        elif "cmd" in tool_input:
            cmd = tool_input["cmd"]
            command_text = " ".join(map(str, cmd)) if isinstance(cmd, list) else str(cmd)

    # ── Block rules 검사 ─────────────────────────
    block_rules = load_rules(BLOCK_DIR)
    for rule in block_rules:
        pattern = rule.get("pattern")
        if pattern and re.search(pattern, command_text, flags=re.IGNORECASE):
            save_lore(tool_name, command_text, "BLOCK", rule)
            result = {
                "decision": "block",
                "reason":   rule.get("reason", "정책에 의해 차단됨"),
                "hookSpecificOutput": {
                    "hookEventName": "PostToolUse",
                    "additionalContext": rule.get(
                        "additionalContext",
                        "이 작업은 프로젝트 정책에 의해 차단됩니다. lore와 승인된 대안을 확인하세요."
                    ),
                },
            }
            print(json.dumps(result, ensure_ascii=False))
            return

    # ── Warn rules 검사 ──────────────────────────
    warn_rules = load_rules(WARN_DIR)
    warnings = []
    for rule in warn_rules:
        pattern = rule.get("pattern")
        if pattern and re.search(pattern, command_text, flags=re.IGNORECASE):
            save_lore(tool_name, command_text, "WARN", rule)
            warnings.append(
                rule.get("additionalContext") or rule.get("reason") or "경고: 프로젝트 정책 확인 필요."
            )

    # ── Bash tool 완료 후: /tmp/cc_jobs/ 스캔 ────
    additional_contexts = list(warnings)

    if tool_name in ("Bash", "bash", "Shell"):
        completed_jobs = scan_completed_jobs()
        for job_info in completed_jobs:
            job      = job_info["job"]
            code     = job_info["exit_code"]
            log_tail = job_info["log_tail"]

            if code == 0:
                cmux_notify(f"✅ 완료: {job}", f"작업이 성공적으로 완료됐습니다.")
                additional_contexts.append(
                    f"[장기 작업 완료] {job} — 성공 (종료코드 0)\n최근 로그:\n{log_tail}"
                )
            else:
                cmux_notify(f"❌ 실패: {job}", f"종료코드: {code}")
                additional_contexts.append(
                    f"[장기 작업 실패] {job} — 종료코드 {code}\n최근 로그:\n{log_tail}"
                )

    # ── 최종 응답 ────────────────────────────────
    # PostToolUse에서 정상(non-block) 시에는 decision을 생략한다.
    # 추가 컨텍스트는 hookSpecificOutput.additionalContext 로 전달한다.
    if additional_contexts:
        result = {
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "additionalContext": "\n\n".join(additional_contexts),
            }
        }
        print(json.dumps(result, ensure_ascii=False))
    # 전달할 것이 없으면 stdout을 비운다 (빈 출력 = 정상 통과).


if __name__ == "__main__":
    main()
