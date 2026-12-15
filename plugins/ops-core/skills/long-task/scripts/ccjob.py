#!/usr/bin/env python3
"""오래 걸리는 명령을 백그라운드 작업으로 띄우고 상태를 본다(long-task 셸 템플릿 대체).

    ccjob.py run <이름> [--cwd DIR] [--no-notify] (-- <명령…> | --sh '<셸 문자열>')
    ccjob.py status [<이름>] [--all] [--json] [--tail N]     ccjob.py wait <이름> [--timeout 초]
    ccjob.py tail <이름> [-n N]     ccjob.py stop <이름> [--kill]     ccjob.py clean --days N [--dry-run]
    하위 명령마다 --remote <ssh 대상> 을 붙이면 이 파일을 표준입력으로 넘겨 원격에서 돌린다.

작업 폴더는 $CC_JOBS_DIR, 없으면 /tmp/cc_jobs. 작업 하나는 <이름>.log·.pid·.exit·.meta 이고
.exit 가 종료 코드 한 줄이다. .reported 는 알린 표식 자리로, 만들지 않고 run·clean 이 지우기만 한다.
<이름>.lock 은 run·clean 이 flock 으로 쥐는 이름별 잠금이다. 쥔 프로세스가 죽으면 커널이 풀므로
낡은 파일이 남아도 막지 않는다. --remote 는 원격에서 같은 코드가 돌아 원격의 잠금을 쓴다.
stop 도 검증·신호·대기·대체 .exit 쓰기를 이 잠금 안에서 한다(최대 STOP_GRACE+KILL_GRACE 쯤). 그동안 같은
이름의 run 은 LOCK_WAIT 만큼 기다린 뒤 3 으로 거절되고 clean 은 그 이름을 건너뛴다.
옛 long_task_guard.py 는 *.done 을 Bash 호출마다 다시 알리므로 ccjob 은 .done 을 쓰지 않는다.
완료 확인은 status·wait 로 한다. .meta 가 없는 옛 템플릿 작업의 .done 은 읽기만 한다.
run 은 cmux 안($CMUX_WORKSPACE_ID 가 있고 PATH 에 cmux 가 있음)이면 .exit 를 쓴 뒤 cmux notify 로
완료를 알린다(--no-notify 로 끈다). stop --kill 로 감독자가 함께 죽으면 알림은 가지 않는다.
종료 코드: status·wait 0 성공 1 실패 2 실행 중(wait 는 시간 초과) 3 비정상 종료 4 작업 없음.
status --all 1 실패·비정상 있음 2 실행 중 있음 0 그 밖. run 3 같은 이름 실행 중(동시에 띄우는 중 포함),
1 감독자가 세션 우두머리가 됐다는 신호를 못 보내 띄우지 못함(기록을 남기지 않는다).
tail 4 로그 없음. stop 0 그룹 종료·할 일 없음 1 프로세스 남음 4 작업 없음, 3 시작 시각·그룹을 확인하지
못했거나 이름 잠금을 못 잡아 거절(신호를 보내기 전에 시작 시각 대조가 성공해야 한다). --remote 5 SSH 실패.
인자 오류는 2. 작업 폴더는 내 소유·그룹과 다른 사용자 쓰기 불가·심링크 아님이어야 하고, 아니면
(또는 로그·잠금 자리에 심링크가 있으면) 종료 6. run 은 없으면 0700 으로 만든다. 만드는 파일은 모두 0600.
프로세스 그룹에 좀비만 남았으면 끝난 것으로 본다(ps 로 상태를 읽고, ps 를 못 쓰면 남아 있다고 본다).
원격 서버 호환을 위해 파이썬 3.6 문법과 표준 라이브러리만 쓴다.
"""
import argparse
import errno
import fcntl
import io
import json
import os
import re
import select
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import time
from datetime import datetime

DEFAULT_DIR = "/tmp/cc_jobs"
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
SECRET_RE = re.compile(r"[A-Za-z0-9]{24,}")
SUFFIXES = (".log", ".pid", ".exit", ".meta", ".reported")
SSH_BASE = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8"]
WAIT_DEFAULT = 120.0
WAIT_MAX = 240
STOP_GRACE = 10.0
NOTIFY_TIMEOUT = 10
KILL_GRACE = 5.0
LOCK_WAIT = 5.0  # 같은 이름을 동시에 띄우거나 멈출 때 이름별 잠금을 기다리는 시간(초)
# 감독자가 세션 우두머리가 됐다는 신호를 기다리는 시간(초). setsid 는 마이크로초 일이라 이 시간을 넘기면
# 자식이 멈췄다고 본다. 부모는 신호를 읽을 때까지 이름 잠금을 쥐므로 LOCK_WAIT 와 같게 둬서, 뒤따르는
# 제출이 한 번은 기다릴 수 있게 한다.
READY_WAIT = 5.0
START_SLACK = 2  # ps lstart 는 초 단위로 잘린다
REFUSED = 6  # 작업 폴더나 로그 자리가 안전하지 않다
LAUNCH_FAILED = 1  # 감독자가 준비 신호를 보내지 못해 작업을 띄우지 못했다
EXIT_BY_STATE = {"done_ok": 0, "done_fail": 1, "running": 2, "dead": 3, "missing": 4}
LABEL = {"done_ok": "완료", "done_fail": "실패", "running": "실행 중",
         "dead": "비정상 종료", "missing": "없음"}


def say(msg):
    print(msg, file=sys.stderr)


def use_utf8_stdio():
    """로캘이 C 인 원격(3.6)에서도 한국어 출력이 깨지지 않게 한다."""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if (getattr(stream, "encoding", "") or "").lower().replace("-", "") == "utf8":
            continue
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
        elif hasattr(stream, "buffer"):
            setattr(sys, name, io.TextIOWrapper(stream.detach(), encoding="utf-8",
                                                errors="replace", line_buffering=True))


def jobs_dir():
    return os.path.abspath(os.environ.get("CC_JOBS_DIR") or DEFAULT_DIR)


def job_path(name, suffix):
    return os.path.join(jobs_dir(), name + suffix)


def dir_problem(create):
    """작업 폴더가 안전하면 None, 아니면 고치는 법까지 담은 이유. create 면 없을 때 0700 으로 만든다."""
    d = jobs_dir()
    if create:
        try:
            os.makedirs(d, mode=0o700, exist_ok=True)
        except OSError:
            pass  # 이유는 아래 lstat 이 가려 준다
    try:
        st = os.lstat(d)
    except FileNotFoundError:
        return "작업 폴더를 만들지 못했다: {}.".format(d) if create else None
    except OSError as exc:
        return "작업 폴더를 확인하지 못했다: {} ({}).".format(d, exc.strerror)
    hint = " CC_JOBS_DIR 로 내 소유 폴더를 지정할 수도 있다."
    if not stat.S_ISDIR(st.st_mode):  # lstat 이라 심링크도 여기서 걸린다
        return "작업 폴더 자리가 진짜 폴더가 아니다(심링크 등): {}.{}".format(d, hint)
    if st.st_uid != os.geteuid():
        return "작업 폴더의 소유자가 내가 아니다(uid {}): {}.{}".format(st.st_uid, d, hint)
    if st.st_mode & 0o022:
        return ("작업 폴더를 그룹·다른 사용자가 쓸 수 있다: {}. chmod go-w {} 로 고치거나 "
                "CC_JOBS_DIR 로 내 소유 폴더를 지정한다.".format(d, shlex.quote(d)))
    return None


def write_atomic(path, text):
    """임시 파일(0600)에 쓰고 이름을 바꿔 넣는다. 읽는 쪽이 반쯤 쓰인 파일을 보지 않는다.

    임시 파일은 O_EXCL·O_NOFOLLOW 로 새로 만든다. 그 이름이 이미 있으면(심링크 포함) 지우고
    한 번만 다시 시도한다. unlink 와 rename 은 심링크를 따라가지 않는다.
    """
    tmp = os.path.join(os.path.dirname(path),
                       ".{}.{}.tmp".format(os.path.basename(path), os.getpid()))
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    try:
        fd = os.open(tmp, flags, 0o600)
    except FileExistsError:
        os.unlink(tmp)
        fd = os.open(tmp, flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def remove_quietly(path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def read_int(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def read_meta(name):
    try:
        with open(job_path(name, ".meta"), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def mask_secrets(text):
    return SECRET_RE.sub("<…>", text)


def make_meta(cwd, argv, sh, started, notify=False):
    text = sh if sh is not None else " ".join(shlex.quote(a) for a in argv)
    stamp = datetime.fromtimestamp(started).astimezone().isoformat(timespec="seconds")
    return {"started": stamp, "started_ts": round(started, 3), "cwd": cwd,
            "command": mask_secrets(text)[:80], "mode": "sh" if sh is not None else "argv",
            "notify": bool(notify), "session": os.environ.get("CLAUDE_CODE_SESSION_ID") or None}


def script_path():
    """이 파일의 경로. 표준입력으로 읽혀 실행되면 __file__ 이 '<stdin>' 이라 None."""
    src = globals().get("__file__")
    if src and src != "<stdin>" and os.path.isfile(src):
        return os.path.abspath(src)
    return None


def _probe(send, target):
    if target is None or target <= 1:
        return False
    try:
        send(target, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def pid_exists(pid):
    return _probe(os.kill, pid)


def ps_run(args):
    """ps 를 LC_ALL=C 와 5초 제한으로 돌려 출력 줄들을 낸다. 못 돌렸거나 실패하면 None."""
    env = dict(os.environ, LC_ALL="C", LANG="C")
    try:
        out = subprocess.run(["ps"] + args, env=env, timeout=5, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, universal_newlines=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.splitlines() if out.returncode == 0 else None


def ps_start(pid):
    """ps 가 알려 주는 프로세스 시작 시각(초). 알 수 없으면 None."""
    lines = ps_run(["-o", "lstart=", "-p", str(pid)])
    text = " ".join(" ".join(lines).split()) if lines else ""
    if not text:
        return None
    try:
        return time.mktime(time.strptime(text, "%a %b %d %H:%M:%S %Y"))
    except (ValueError, OverflowError):
        return None


def is_zombie(pid):
    """ps 로 읽은 상태가 좀비(Z)인가. 못 읽으면 False."""
    lines = ps_run(["-o", "stat=", "-p", str(pid)])
    words = " ".join(lines).split() if lines else []
    return bool(words) and words[0].startswith("Z")


def group_states(pgid):
    """pgid 그룹 구성원의 ps 상태 글자들. ps 를 못 쓰거나 구성원이 하나도 안 보이면 None."""
    lines = ps_run(["-A", "-o", "pgid=", "-o", "stat="])
    states = []
    for line in lines or []:
        words = line.split()
        if len(words) == 2 and words[0] == str(pgid):
            states.append(words[1])
    return states or None


def group_alive(pgid):
    """pgid 그룹에 살아 있는 프로세스가 있는가. 구성원이 전부 좀비면 끝난 것으로 본다.

    좀비는 부모가 wait 해야 사라진다. PID 1 이 고아를 거두지 않는 컨테이너에서는 감독자가 좀비로 남고,
    killpg(0) 은 좀비에도 성공하거나(리눅스) EPERM 이다(macOS). 그래서 구성원 상태를 ps 로 읽는다.
    ps 를 못 쓰면 killpg 결과만 믿는다(남아 있다고 본다).
    """
    if not _probe(os.killpg, pgid):
        return False
    states = group_states(pgid)
    return states is None or any(not state.startswith("Z") for state in states)


def session_ok(pid, meta):
    """ccjob 감독자는 setsid 로 세션 우두머리가 된다. 아니면 남의 프로세스다."""
    if meta is None:
        return True
    try:
        return os.getsid(pid) == pid
    except ProcessLookupError:
        return False
    except OSError:
        return True


def check_pid(pid, meta):
    """(살아 있는 이 작업의 프로세스인가, pid_check) 를 낸다.

    pid_check 는 시작 시각을 대조했으면 True, 못 했으면 False, 필요 없었으면 None.
    프로세스가 좀비이고 그 그룹에 살아 있는 구성원도 없으면 끝난 것이다(거두어지지 않았을 뿐이다).
    .meta 시각은 fork 직후에 적으므로 진짜 감독자는 그 시각 직전에 시작했다.
    그보다 몇 초 앞서 시작했으면 엉뚱한 PID, 뒤에 시작했으면 PID 재사용이다.
    """
    if not pid_exists(pid) or (is_zombie(pid) and not group_alive(pid)):
        return False, None
    started = meta.get("started_ts") if meta else None
    proc = ps_start(pid) if isinstance(started, (int, float)) else None
    if proc is None:
        return session_ok(pid, meta), False
    ours = int(started) - START_SLACK <= proc <= started + START_SLACK
    return ours and session_ok(pid, meta), True


def tail_lines(path, n):
    """로그 끝 n 줄. 큰 파일도 끝에서부터 블록 단위로 읽는다."""
    data = b""
    try:
        with open(path, "rb") as f:
            pos = f.seek(0, os.SEEK_END)
            while n > 0 and pos > 0 and data.count(b"\n") <= n:
                step = min(65536, pos)
                pos -= step
                f.seek(pos)
                data = f.read(step) + data
    except OSError:
        return []
    return data.decode("utf-8", "replace").splitlines()[-n:] if n > 0 else []


def classify(name, pid, meta):
    """(상태, 종료 코드, pid_check). .meta 가 없는 옛 템플릿 작업만 .done 을 종료 코드로 읽는다."""
    marks = [job_path(name, ".exit")] + ([] if meta else [job_path(name, ".done")])
    for mark in marks:
        if os.path.exists(mark):
            code = read_int(mark)
            return ("done_ok" if code == 0 else "done_fail"), code, None
    if pid is not None:
        alive, checked = check_pid(pid, meta)
        return ("running" if alive else "dead"), None, checked
    if any(os.path.exists(job_path(name, s)) for s in (".pid", ".meta", ".log")):
        return "dead", None, None
    return "missing", None, None


def job_info(name, tail_n=0):
    meta = read_meta(name) or {}
    pid = read_int(job_path(name, ".pid"))
    pid = pid if pid is not None and pid > 1 else None
    state, code, checked = classify(name, pid, meta or None)
    log = job_path(name, ".log")
    started = meta.get("started_ts")
    info = {"job": name, "state": state, "exit_code": code, "pid": pid, "pid_check": checked,
            "started": meta.get("started"), "log": log,
            "elapsed_sec": max(0, int(time.time() - started))
            if isinstance(started, (int, float)) else None,
            "log_bytes": os.path.getsize(log) if os.path.isfile(log) else None,
            "command": meta.get("command"), "cwd": meta.get("cwd")}
    if tail_n:
        info["tail"] = tail_lines(log, tail_n)
    return info


def list_jobs():
    try:
        names = os.listdir(jobs_dir())
    except OSError:
        return []
    found = set()
    for fn in names:
        for suf in (".pid", ".exit", ".meta"):
            if fn.endswith(suf) and NAME_RE.fullmatch(fn[:-len(suf)]):
                found.add(fn[:-len(suf)])
    return sorted(found)


def fmt_dur(sec):
    if sec is None:
        return "알 수 없음"
    d, rest = divmod(int(sec), 86400)
    h, rest = divmod(rest, 3600)
    m, s = divmod(rest, 60)
    if d or h:
        return "{}일 {}시간".format(d, h) if d else "{}시간 {}분".format(h, m)
    return "{}분 {}초".format(m, s) if m else "{}초".format(s)


def fmt_size(n):
    if n is None:
        return "없음"
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return "{}B".format(n) if unit == "B" else "{:.1f}{}".format(n, unit)
        n /= 1024.0
    return "{:.1f}GB".format(n)


def human_line(info):
    code = "-" if info["exit_code"] is None else str(info["exit_code"])
    line = "{}  {}  종료 코드 {}  시작 뒤 {}  로그 {}".format(
        info["job"], LABEL[info["state"]], code, fmt_dur(info["elapsed_sec"]),
        fmt_size(info["log_bytes"]))
    if info["state"] == "running" and info["pid_check"] is False:
        line += "  (PID 재사용 확인 생략)"
    return "\n".join([line] + ["    " + text for text in info.get("tail", [])])


def cmd_status(ns):
    if ns.name:
        info = job_info(ns.name, ns.tail)
        if ns.json:
            print(json.dumps(info, ensure_ascii=False))
        else:
            print(human_line(info))
        return EXIT_BY_STATE[info["state"]]
    infos = [job_info(n, ns.tail) for n in list_jobs()]
    counts = {k: sum(1 for i in infos if i["state"] == k)
              for k in ("done_ok", "done_fail", "running", "dead")}
    code = 1 if counts["done_fail"] or counts["dead"] else (2 if counts["running"] else 0)
    if ns.json:
        print(json.dumps({"dir": jobs_dir(), "summary": counts, "jobs": infos},
                         ensure_ascii=False))
        return code
    print("완료 {done_ok}건 / 실행 중 {running}건 / 실패 {done_fail}건 / "
          "비정상 종료 {dead}건".format(**counts))
    for info in infos:
        print(human_line(info))
    if not infos:
        print("작업이 없다.")
    return code


def open_fds():
    for d in ("/proc/self/fd", "/dev/fd"):
        try:
            return [int(x) for x in os.listdir(d)]
        except (OSError, ValueError):
            pass
    return range(os.sysconf("SC_OPEN_MAX"))


def redirect_stdio(log_fd):
    """표준입력은 /dev/null, 표준출력·오류는 로그로. 호출한 쪽의 파이프는 모두 놓는다."""
    os.dup2(os.open(os.devnull, os.O_RDONLY), 0)
    os.dup2(log_fd, 1)
    os.dup2(log_fd, 2)
    for fd in open_fds():
        if fd >= 3:
            try:
                os.close(fd)
            except OSError:
                pass


def exec_command(argv, cwd):
    """손자 프로세스: 신호 처리를 기본값으로 돌리고 명령을 실행한다. 돌아오지 않는다."""
    try:
        for sig_name in ("SIGHUP", "SIGTERM", "SIGPIPE", "SIGXFSZ"):
            if hasattr(signal, sig_name):
                signal.signal(getattr(signal, sig_name), signal.SIG_DFL)
        os.chdir(cwd)
        os.execvp(argv[0], argv)
    except OSError as exc:
        try:
            os.write(2, "[ccjob] 실행하지 못했다: {}: {}\n".format(
                argv[0], exc.strerror).encode("utf-8"))
        except OSError:
            pass
        os._exit(127 if exc.errno == errno.ENOENT else 126)
    finally:
        os._exit(127)


def notify_target(disabled):
    """완료 알림에 쓸 cmux 절대 경로. cmux 환경이 아니거나 꺼 두었으면 조용히 None."""
    if disabled or not os.environ.get("CMUX_WORKSPACE_ID"):
        return None
    found = shutil.which("cmux")
    return os.path.abspath(found) if found else None


def send_notify(cmux, name, code, seconds):
    """.exit 를 쓴 뒤에 부른다. 실패·시간 초과는 무시한다."""
    if code == 0:
        title, body = "완료: " + name, "종료 코드 0, " + fmt_dur(seconds)
    else:
        title, body = "실패: " + name, "종료 코드 {}, 로그 {}".format(code, job_path(name, ".log"))
    try:
        subprocess.run([cmux, "notify", "--title", title, "--body", body],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=NOTIFY_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        pass


def supervise(name, argv, cwd, log_fd, cmux, ready_fd):
    """감독자(fork 한 자식): 새 세션을 열고 명령을 기다린 뒤 .exit 를 쓴다. 돌아오지 않는다.

    세션 우두머리가 된 직후 ready_fd 로 한 바이트를 보내고 닫는다. 부모는 그것을 읽은 뒤에야
    .pid·.meta 를 적고 이름 잠금을 푼다. 그 전에는 다른 실행이 이 PID 를 세션 우두머리가 아닌
    남의 프로세스로 볼 수 있기 때문이다. ready_fd 는 명령에 물려주지 않는다.

    SIGTERM 은 처리기를 달아 넘긴다. stop 이 그룹에 SIGTERM 을 보내도 감독자는 남아
    명령의 종료 코드(128+15)를 적는다. 처리기는 exec 때 기본값으로 돌아간다.
    cmux 가 주어지면 .exit 를 쓴 다음에 완료 알림을 보낸다.
    """
    begun = time.monotonic()
    try:
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, lambda signum, frame: None)  # 준비 신호 뒤 stop 이 와도 살아 있도록 먼저
        os.setsid()
        os.write(ready_fd, b"1")
        os.close(ready_fd)
        redirect_stdio(log_fd)
        child = os.fork()
        if child == 0:
            exec_command(argv, cwd)
        _, status = os.waitpid(child, 0)
        code = (128 + os.WTERMSIG(status) if os.WIFSIGNALED(status)
                else os.WEXITSTATUS(status) if os.WIFEXITED(status) else 1)
        write_atomic(job_path(name, ".exit"), "{}\n".format(code))
        if cmux:
            send_notify(cmux, name, code, time.monotonic() - begun)
    except BaseException as exc:  # 감독자는 어떤 경우에도 호출한 쪽 코드로 돌아가면 안 된다
        try:
            os.write(2, "[ccjob] 감독자 오류: {!r}\n".format(exc).encode("utf-8"))
        except OSError:
            pass
    finally:
        os._exit(0)


class LockBusy(Exception):
    """이름별 잠금을 다른 실행이 쥐고 있다."""


def lock_is_current(fd, path):
    """fd 가 가리키는 파일이 지금 path 의 파일인가. clean 이 잠금 파일을 지웠으면 False."""
    try:
        now = os.lstat(path)
    except OSError:
        return False
    held = os.fstat(fd)
    return (held.st_dev, held.st_ino) == (now.st_dev, now.st_ino)


def acquire_name_lock(name, wait):
    """이름별 배타 잠금(flock)을 잡고 fd 를 낸다. wait 초 안에 못 잡으면 LockBusy.

    잠금은 쥔 프로세스가 죽으면 커널이 풀므로 낡은 .lock 파일이 남아도 막지 않는다.
    잡은 뒤 그 파일이 아직 path 의 파일인지 본다. clean 이 지운 파일이면 새 파일로 다시 잡는다.
    잠금 파일이 심링크이거나 파일시스템이 flock 을 못 하면 OSError 를 그대로 올린다.
    """
    path = job_path(name, ".lock")
    deadline = time.monotonic() + wait
    while True:
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            if time.monotonic() >= deadline:
                raise LockBusy(name)
            time.sleep(0.05)
            continue
        except OSError:
            os.close(fd)
            raise
        if lock_is_current(fd, path):
            return fd
        os.close(fd)


def open_log(path):
    """로그를 새로 연다(0600). 그 자리에 심링크가 있으면 O_NOFOLLOW 때문에 OSError 다."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_APPEND | os.O_NOFOLLOW, 0o600)
    os.fchmod(fd, 0o600)  # 전에 있던 로그가 0644 였어도 0600 으로
    return fd


def cmd_run(ns):
    argv = ["/bin/bash", "-c", ns.sh] if ns.sh is not None else list(ns.cmd)
    try:
        cwd = os.path.abspath(ns.cwd) if ns.cwd else os.getcwd()
    except OSError:
        cwd = None
    if cwd is None or not os.path.isdir(cwd):
        say("명령을 돌릴 폴더가 없다: {}".format(ns.cwd or "(현재 폴더)"))
        return 2
    try:
        lock_fd = acquire_name_lock(ns.name, LOCK_WAIT)
    except LockBusy:
        say("다른 실행이 이 이름을 쓰는 중이라 띄우지 않았다: {} (같은 이름을 띄우거나 멈추는 중).".format(ns.name))
        return 3
    except OSError as exc:
        say("이름별 잠금 파일을 열거나 잠그지 못해 띄우지 않았다: {} ({}).".format(
            job_path(ns.name, ".lock"), exc.strerror))
        return REFUSED
    try:
        return launch_job(ns, argv, cwd, lock_fd)
    finally:
        os.close(lock_fd)


def wait_ready(fd, seconds):
    """감독자의 준비 신호를 기다린다. 신호를 받으면 "ready", 신호 없이 파이프가 닫히면 "closed", 시간 초과면 "timeout"."""
    deadline = time.monotonic() + seconds
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            return "timeout"
        readable, _, _ = select.select([fd], [], [], left)
        if readable:
            return "ready" if os.read(fd, 1) else "closed"


def abort_supervisor(pid):
    """띄우지 못한 감독자를 죽이고 거둔다. 우리가 아직 거두지 않은 자식이라 PID 가 재사용될 수 없다."""
    for send in (os.killpg, os.kill):  # 세션 우두머리가 됐다면 그룹째, 아니면 자식만
        try:
            send(pid, signal.SIGKILL)
        except OSError:
            pass
    deadline = time.monotonic() + KILL_GRACE
    while time.monotonic() < deadline:
        try:
            done, _ = os.waitpid(pid, os.WNOHANG)
        except OSError:
            return
        if done:
            return
        time.sleep(0.05)


def spawn_supervisor(name, argv, cwd, log_fd, cmux, lock_fd):
    """감독자를 fork 하고, 세션 우두머리가 됐다는 신호를 읽은 뒤 (pid, 시작 시각, None) 을 낸다.

    신호 없이 끝났거나 READY_WAIT 안에 신호가 없으면 감독자를 정리하고 (None, None, 이유) 를 낸다.
    시작 시각은 fork 직후에 적는다. 신호를 기다린 시간이 ps 의 시작 시각 대조(START_SLACK)에 섞이면 안 된다.
    """
    ready_r, ready_w = os.pipe()
    try:
        pid = os.fork()
    except OSError:
        os.close(ready_r)
        os.close(ready_w)
        raise
    if pid == 0:
        os.close(lock_fd)  # 감독자와 명령이 잠금을 물려받으면 작업이 끝날 때까지 같은 이름을 못 띄운다
        os.close(ready_r)
        supervise(name, argv, cwd, log_fd, cmux, ready_w)
    os.close(ready_w)  # 부모가 쥐고 있으면 자식이 죽어도 EOF 가 오지 않는다
    started = time.time()
    result = wait_ready(ready_r, READY_WAIT)
    os.close(ready_r)
    if result == "ready":
        return pid, started, None
    abort_supervisor(pid)
    if result == "closed":
        return None, None, "감독자가 준비 신호를 보내기 전에 끝났다"
    return None, None, "감독자가 {:g}초 안에 준비 신호를 보내지 않아 정리했다".format(READY_WAIT)


def launch_job(ns, argv, cwd, lock_fd):
    """이름별 잠금을 쥔 채로 부른다. 실행 중 확인부터 .pid·.meta 기록까지가 이 잠금 안이다."""
    info = job_info(ns.name)
    if info["state"] == "running":
        say("같은 이름의 작업이 실행 중이라 띄우지 않았다: {} (PID {}).".format(ns.name, info["pid"]))
        return 3
    log = job_path(ns.name, ".log")
    try:
        log_fd = open_log(log)
    except OSError as exc:
        say("로그 파일을 열지 못해 띄우지 않았다: {} ({}). 심링크라면 지우고 다시 띄운다.".format(
            log, exc.strerror))
        return REFUSED
    for suf in (".exit", ".pid", ".meta", ".reported"):  # 옛 템플릿의 .done 은 두고 간다
        remove_quietly(job_path(ns.name, suf))
    cmux = notify_target(ns.no_notify)
    sys.stdout.flush()
    sys.stderr.flush()
    pid, started, problem = spawn_supervisor(ns.name, argv, cwd, log_fd, cmux, lock_fd)
    os.close(log_fd)
    if problem:
        remove_quietly(log)  # 방금 비운 빈 로그다. 기록을 남기지 않아 status 는 "없음"이 된다
        say("작업을 띄우지 못했다: {} ({}).".format(ns.name, problem))
        return LAUNCH_FAILED
    meta = make_meta(cwd, ns.cmd, ns.sh, started, cmux is not None)
    write_atomic(job_path(ns.name, ".meta"), json.dumps(meta, ensure_ascii=False) + "\n")
    write_atomic(job_path(ns.name, ".pid"), "{}\n".format(pid))
    print(json.dumps({"job": ns.name, "pid": pid, "log": log, "started": meta["started"],
                      "notify": meta["notify"]}, ensure_ascii=False))
    me = "python3 " + shlex.quote(script_path()) if script_path() else "ccjob.py"
    say("상태는 {} status {} 로 확인한다.".format(me, ns.name))
    return 0


def cmd_wait(ns):
    deadline = time.monotonic() + ns.timeout
    while True:
        info = job_info(ns.name)
        if info["state"] != "running":
            print(human_line(info))
            return EXIT_BY_STATE[info["state"]]
        left = deadline - time.monotonic()
        if left <= 0:
            print(human_line(info))
            say("{:g}초 안에 끝나지 않았다.".format(ns.timeout))
            return 2
        time.sleep(min(1.0, left))


def cmd_tail(ns):
    path = job_path(ns.name, ".log")
    if not os.path.isfile(path):
        say("로그가 없다: {}".format(path))
        return 4
    for line in tail_lines(path, ns.n):
        print(line)
    return 0


def stop_refusal(name, pid, checked):
    """신호를 보내면 안 되는 이유. 보내도 되면 None. checked 는 job_info 의 pid_check 다."""
    if read_meta(name) is None:
        return "ccjob 이 띄운 작업이 아니라(.meta 없음) 프로세스 그룹을 확인할 수 없다."
    if checked is not True:  # status 는 확인 생략을 봐 주지만 신호는 되돌릴 수 없다
        return ("PID {} 가 이 작업의 프로세스인지 시작 시각으로 확인하지 못했다"
                "(ps 없음·시간 초과·해석 불가·.meta 에 시작 시각 없음).".format(pid))
    try:
        pgid = os.getpgid(pid)
    except OSError:
        return "PID {} 의 프로세스 그룹을 읽지 못했다.".format(pid)
    if pgid != pid:
        return "PID {} 가 프로세스 그룹 우두머리가 아니다(그룹 {}).".format(pid, pgid)
    if pgid == os.getpgrp():
        return "PID {} 의 그룹이 이 명령 자신의 그룹이다.".format(pid)
    return None


def signal_group(pgid, sig):
    try:
        os.killpg(pgid, sig)
    except ProcessLookupError:
        pass
    except PermissionError:
        say("권한이 없어 프로세스 그룹 {} 에 신호를 보내지 못했다.".format(pgid))
        return False
    return True


def wait_group_gone(pgid, seconds):
    deadline = time.monotonic() + seconds
    while group_alive(pgid):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.1)
    return True


def job_identity(name):
    """(.pid 의 PID, .meta 의 시작 시각). 같은 작업인지 가르는 데 쓴다. 못 읽은 쪽은 None."""
    meta = read_meta(name) or {}
    return read_int(job_path(name, ".pid")), meta.get("started_ts")


def terminate_group(name, pgid, force, seen=None):
    """그룹에 SIGTERM, 남으면(force 일 때) SIGKILL. 이름 잠금을 쥔 채로 부른다.

    seen 은 신호를 보내기로 한 작업의 job_identity 다. 감독자까지 함께 죽어 .exit 가 없을 때 대신 적는데,
    그 직전에 기록이 아직 그 작업의 것인지 한 번 더 본다. seen 이 없으면(None) 대신 적지 않는다.
    """
    if not signal_group(pgid, signal.SIGTERM):
        return 3
    if wait_group_gone(pgid, STOP_GRACE):
        say("SIGTERM 으로 프로세스 그룹 {} 전체가 끝났다. 자식 프로세스도 남지 않았다.".format(pgid))
        return 0
    if not force:
        hint = ("--kill 을 붙여 다시 부르면 SIGKILL 까지 보낸다." if pid_exists(pgid) else
                "주 명령은 끝나 작업이 완료로 바뀌었으니 kill -KILL -- -{} 로 직접 정리한다."
                .format(pgid))
        say("SIGTERM 뒤 {:g}초가 지나도 그룹 {} 에 프로세스가 남아 있다. {}".format(
            STOP_GRACE, pgid, hint))
        return 1
    signal_group(pgid, signal.SIGKILL)
    gone = wait_group_gone(pgid, KILL_GRACE)
    mark = job_path(name, ".exit")
    if gone and not os.path.exists(mark) and job_identity(name) == seen:
        # 감독자도 같은 그룹이라 함께 죽었다. 대신 적는다. 기록이 바뀌었으면 남의 작업이라 적지 않는다
        write_atomic(mark, "{}\n".format(128 + int(signal.SIGKILL)))
    if gone:
        say("SIGKILL 로 프로세스 그룹 {} 전체를 끝냈다. 자식 프로세스도 남지 않았다.".format(pgid))
        return 0
    say("SIGKILL 뒤에도 그룹 {} 에 프로세스가 남아 있다.".format(pgid))
    return 1


def stop_idle(name, info):
    say("실행 중이 아니라 아무것도 하지 않았다: {} ({}).".format(name, LABEL[info["state"]]))
    return 4 if info["state"] == "missing" else 0


def stop_locked(ns, seen):
    """이름 잠금을 쥔 채 부른다. 잠금 전에 본 것(seen)을 믿지 않고 상태를 다시 읽는다."""
    info = job_info(ns.name)
    if info["state"] != "running":
        return stop_idle(ns.name, info)
    if job_identity(ns.name) != seen:
        say("잠금을 기다리는 사이 같은 이름의 작업이 바뀌어 신호를 보내지 않았다: {}.".format(ns.name))
        return 3
    refusal = stop_refusal(ns.name, info["pid"], info["pid_check"])
    if refusal:
        say(refusal + " 신호를 보내지 않았다.")
        return 3
    return terminate_group(ns.name, info["pid"], ns.kill, seen)


def cmd_stop(ns):
    """검증·신호·대기·대체 종료 표시 쓰기를 이름 잠금 안에서 한다. 최대 STOP_GRACE + KILL_GRACE 쯤 쥔다."""
    seen = job_identity(ns.name)
    info = job_info(ns.name)
    if info["state"] != "running":
        return stop_idle(ns.name, info)
    if info["pid"] != seen[0]:  # 두 번 읽는 사이 작업이 바뀌었다
        say("읽는 사이 같은 이름의 작업이 바뀌어 신호를 보내지 않았다: {}.".format(ns.name))
        return 3
    try:
        lock_fd = acquire_name_lock(ns.name, LOCK_WAIT)
    except LockBusy:
        say("다른 실행이 이 이름을 쓰는 중이라 신호를 보내지 않았다: {}.".format(ns.name))
        return 3
    except OSError as exc:
        say("이름별 잠금 파일을 열거나 잠그지 못해 신호를 보내지 않았다: {} ({}).".format(
            job_path(ns.name, ".lock"), exc.strerror))
        return REFUSED
    try:
        return stop_locked(ns, seen)
    finally:
        os.close(lock_fd)


def finished_before(name, cutoff):
    """.exit 가 cutoff 보다 오래된, 끝난 ccjob 작업인가."""
    try:
        if os.path.getmtime(job_path(name, ".exit")) >= cutoff:
            return False
    except OSError:
        return False
    return job_info(name)["state"] in ("done_ok", "done_fail")


def remove_job_files(name, cutoff):
    """이름별 잠금을 잡고 다시 확인한 뒤 지운다. 지웠으면 True, 건너뛰었으면 False.

    run 이 같은 이름을 새로 띄우는 중이면(잠금을 쥐고 있거나, 그새 .exit 가 지워졌으면) 지우지 않는다.
    """
    try:
        lock_fd = acquire_name_lock(name, 0)
    except LockBusy:
        say("같은 이름을 다른 실행이 쓰는 중이라 건너뛴다: {}".format(name))
        return False
    except OSError as exc:
        say("이름별 잠금을 잡지 못해 건너뛴다: {} ({})".format(name, exc.strerror))
        return False
    try:
        if not finished_before(name, cutoff):
            return False
        for suf in SUFFIXES + (".lock",):  # .lock 은 잠금을 쥔 채 지운다(lock_is_current 가 짝)
            remove_quietly(job_path(name, suf))
        return True
    finally:
        os.close(lock_fd)


def cmd_clean(ns):
    cutoff = time.time() - ns.days * 86400
    picked = []
    for name in list_jobs():
        if not finished_before(name, cutoff):
            continue
        if ns.dry_run or remove_job_files(name, cutoff):
            picked.append(name)
            print(name)
    end = "건을 지울 수 있다. --dry-run 이라 지우지 않았다." if ns.dry_run else "건의 파일을 지웠다."
    say("{}일보다 오래된 완료 작업 {}{}".format(ns.days, len(picked), end))
    return 0


def to_argv(ns):
    """원격에 넘길 인자. --remote 는 빼고 파싱된 값에서 다시 만든다."""
    if ns.command == "run":
        head = (["run", ns.name] + (["--cwd", ns.cwd] if ns.cwd else [])
                + (["--no-notify"] if ns.no_notify else []))
        return head + (["--sh", ns.sh] if ns.sh is not None else ["--"] + list(ns.cmd))
    if ns.command == "status":
        return (["status"] + ([ns.name] if ns.name else []) + (["--all"] if ns.all else [])
                + (["--json"] if ns.json else []) + (["--tail", str(ns.tail)] if ns.tail else []))
    if ns.command == "wait":
        return ["wait", ns.name, "--timeout", "{:g}".format(ns.timeout)]
    if ns.command == "tail":
        return ["tail", ns.name, "-n", str(ns.n)]
    if ns.command == "stop":
        return ["stop", ns.name] + (["--kill"] if ns.kill else [])
    return ["clean", "--days", str(ns.days)] + (["--dry-run"] if ns.dry_run else [])


def run_remote(target, args):
    if not target or target.startswith("-"):
        say("SSH 대상이 비었거나 '-' 로 시작해 거절한다: {!r}".format(target))
        return 2
    if script_path() is None:
        say("표준입력으로 실행된 사본이라 --remote 를 쓸 수 없다. 파일로 실행해야 한다.")
        return 2
    with open(script_path(), "rb") as f:
        source = f.read()
    argv = SSH_BASE + [target, "python3", "-"] + [shlex.quote(a) for a in args]
    sys.stdout.flush()
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE)
        proc.communicate(source)
    except OSError as exc:
        say("연결 실패: ssh 를 실행하지 못했다({}).".format(exc))
        return 5
    if proc.returncode == 255:
        say("연결 실패: {} 에 SSH 로 접속하지 못했다(ssh 종료 255).".format(target))
        return 5
    return proc.returncode if proc.returncode >= 0 else 128 - proc.returncode


def job_name(text):
    if not NAME_RE.fullmatch(text):
        raise argparse.ArgumentTypeError(
            "작업 이름은 [A-Za-z0-9][A-Za-z0-9_.-]{0,63} 꼴만 받는다: " + repr(text))
    return text


def bounded(low, high):
    def parse(text):
        try:
            value = int(text)
        except ValueError:
            raise argparse.ArgumentTypeError("정수가 아니다: {!r}".format(text))
        if value < low or (high is not None and value > high):
            span = "{} 이상".format(low) + ("" if high is None else " {} 이하".format(high))
            raise argparse.ArgumentTypeError("{} 정수여야 한다: {}".format(span, value))
        return value
    return parse


def wait_seconds(text):
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError("초 단위 숫자가 아니다: {!r}".format(text))
    if not value >= 0:
        raise argparse.ArgumentTypeError("0 이상이어야 한다: {}".format(text))
    if value > WAIT_MAX:
        raise argparse.ArgumentTypeError(
            "{}초를 넘는 대기는 거절한다. 긴 동기 대기는 금지 규칙이다(long-task). "
            "작업은 백그라운드에 두고 다음 턴에 status 로 확인한다.".format(WAIT_MAX))
    return value


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--remote", metavar="SSH대상", help="같은 하위 명령을 원격에서 돌린다")
    parser = argparse.ArgumentParser(prog="ccjob", description="백그라운드 작업 실행과 상태 확인.")
    sub = parser.add_subparsers(dest="command", metavar="하위명령")
    sub.required = True

    def add(cmd, text, name="name"):
        p = sub.add_parser(cmd, parents=[common], help=text)
        if name:
            p.add_argument(name, nargs="?" if cmd == "status" else None, type=job_name)
        return p
    run = add("run", "작업을 백그라운드로 띄운다")
    run.add_argument("--cwd", metavar="DIR")
    run.add_argument("--sh", metavar="셸문자열", help="/bin/bash -c 로 돌린다")
    run.add_argument("--no-notify", action="store_true", help="cmux 완료 알림을 끈다")
    status = add("status", "작업 상태")
    status.add_argument("--all", action="store_true")
    status.add_argument("--json", action="store_true")
    status.add_argument("--tail", type=bounded(0, 200), default=0, metavar="N")
    add("wait", "끝날 때까지 1초 간격으로 본다").add_argument(
        "--timeout", type=wait_seconds, default=WAIT_DEFAULT, metavar="초")
    add("tail", "로그 끝 N 줄").add_argument("-n", type=bounded(0, 400), default=40, metavar="N")
    add("stop", "프로세스 그룹에 SIGTERM").add_argument(
        "--kill", action="store_true", help="10초 뒤에도 남으면 SIGKILL")
    clean = add("clean", "오래된 완료 작업 파일 삭제", name=None)
    clean.add_argument("--days", type=bounded(1, None), required=True, metavar="N")
    clean.add_argument("--dry-run", action="store_true")
    return parser


def split_command(argv):
    """run 의 '--' 뒤는 argparse 를 거치지 않는다(파이썬 버전마다 '--' 처리가 다르다)."""
    if argv[:1] == ["run"] and "--" in argv:
        i = argv.index("--")
        return argv[:i], argv[i + 1:]
    return argv, []


def check_combos(parser, ns):
    if ns.command == "run":
        if ns.sh is not None and ns.cmd:
            parser.error("--sh 와 '--' 뒤 명령을 함께 쓸 수 없다.")
        if (ns.sh is None and not ns.cmd) or ns.sh == "":
            parser.error("실행할 명령이 없다. '--' 뒤에 명령을 주거나 --sh 를 쓴다.")
    if ns.command == "status" and ns.name and ns.all:
        parser.error("이름과 --all 을 함께 쓸 수 없다.")


HANDLERS = {"run": cmd_run, "status": cmd_status, "wait": cmd_wait, "tail": cmd_tail,
            "stop": cmd_stop, "clean": cmd_clean}


def main(argv=None):
    use_utf8_stdio()
    head, cmd = split_command(list(sys.argv[1:] if argv is None else argv))
    parser = build_parser()
    ns = parser.parse_args(head)
    ns.cmd = cmd
    check_combos(parser, ns)
    if ns.remote is not None:
        return run_remote(ns.remote, to_argv(ns))  # 폴더 검사는 원격에서 돈다
    problem = dir_problem(create=ns.command == "run")
    if problem:
        say(problem)
        return REFUSED
    return HANDLERS[ns.command](ns)


if __name__ == "__main__":
    sys.exit(main())
