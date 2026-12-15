#!/usr/bin/env python3
"""ccjob.py 회귀 테스트. 표준 라이브러리 unittest 만 쓴다.

    cd plugins/ops-core/skills/long-task/scripts && python3 -m unittest test_ccjob

모든 테스트는 mkdtemp 로 만든 임시 폴더를 CC_JOBS_DIR 로 쓴다. /tmp/cc_jobs 는 건드리지 않는다.
신호는 테스트가 직접 띄운 프로세스(와 그 프로세스 그룹)에만 보낸다.
"""
import contextlib
import fcntl
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from types import SimpleNamespace
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ccjob  # noqa: E402

SCRIPT = os.path.join(HERE, "ccjob.py")
LONG = ["sleep", "30"]
LAUNCH_FAILED = 1  # run 이 감독자 시동 실패로 끝날 때의 종료 코드
PIPE = subprocess.PIPE
DEVNULL = subprocess.DEVNULL

# 동시 제출 테스트의 일꾼: 출발 신호 파일이 생길 때까지 기다렸다가 run 을 부른다.
WORKER = """
import os, sys, time
sys.path.insert(0, sys.argv[1])
import ccjob
ready, gate, name = sys.argv[2:5]
extra = sys.argv[5:]  # 비어 있거나 ["--remote", "<대상>"]
open(ready, "w").close()
while not os.path.exists(gate):
    time.sleep(0.001)
sys.exit(ccjob.main(["run", name, "--no-notify"] + extra + ["--", "sleep", "20"]))
"""

# 테스트용 가짜 ssh: -o 옵션과 대상을 버리고 나머지를 이 기계의 셸에서 실행한다(표준입력은 그대로 넘어간다).
FAKE_SSH = """#!/bin/sh
while [ "$1" = "-o" ]; do shift 2; done
shift
exec sh -c "$*"
"""

# 잠금을 쥐고 있다가 죽임을 당하는 프로세스.
HOLDER = """
import fcntl, os, sys, time
fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o600)
fcntl.flock(fd, fcntl.LOCK_EX)
print("held", flush=True)
time.sleep(60)
"""

# 감독자(fork 한 자식)가 세션 우두머리가 되기 전에 멈추거나 죽게 하는 일꾼. 운영 코드에 시험용 훅을 두지 않고
# 이 프로세스 안에서 ccjob.supervise 를 바꿔 끼운다. 자식은 먼저 marker 에 자기 PID 를 적는다.
# mode: die 면 즉시 종료, 숫자면 그 초만큼 멈춘 뒤 진짜 감독자를 부른다.
STALL_WORKER = """
import os, sys, time
sys.path.insert(0, sys.argv[1])
import ccjob
mode, marker, name, ready_wait = sys.argv[2:6]
real = ccjob.supervise

def stalled(*args):
    with open(marker, "w") as f:
        f.write(str(os.getpid()))
    if mode == "die":
        os._exit(0)
    time.sleep(float(mode))
    real(*args)

ccjob.supervise = stalled
ccjob.READY_WAIT = float(ready_wait)
sys.exit(ccjob.main(["run", name, "--no-notify", "--", "sleep", "20"]))
"""

# stop --kill 을 STOP_GRACE 3초로 돌리는 일꾼(운영 코드의 10초를 기다리지 않으려고 이 프로세스 안에서만 바꾼다).
STOP_WORKER = """
import sys
sys.path.insert(0, sys.argv[1])
import ccjob
ccjob.STOP_GRACE = float(sys.argv[3])
sys.exit(ccjob.main(["stop", sys.argv[2], "--kill"]))
"""

# SIGTERM 을 무시하는 자손을 거느린 명령. 부모는 SIGTERM 으로 죽고, 자손(같은 그룹)은 남는다.
STUBBORN_CHILD = (
    "import os, signal, sys, time\n"
    "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
    "open(sys.argv[1], 'w').write(str(os.getpid()))\n"
    "time.sleep(60)\n")
STUBBORN_PARENT = (
    "import subprocess, sys\n"
    "subprocess.Popen([sys.executable, '-c', sys.argv[3], sys.argv[1], sys.argv[2]]).wait()\n")

# 좀비 그룹: 우두머리가 sleep 하나를 남기고 끝난다. 시험이 wait 하지 않으므로 우두머리는 좀비로 남는다.
LEADER_WITH_MEMBER = """
import subprocess
p = subprocess.Popen(["sleep", "30"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)
print(p.pid, flush=True)
"""


class JobsDirCase(unittest.TestCase):
    """임시 작업 폴더와, 테스트가 띄운 프로세스의 뒷정리를 맡는 바탕 클래스."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="ccjob_test_")
        self.aux = tempfile.mkdtemp(prefix="ccjob_aux_")  # 작업 폴더 밖의 보조 파일
        self.name = "cct_" + uuid.uuid4().hex[:10]
        env = mock.patch.dict(os.environ, {"CC_JOBS_DIR": self.dir})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CMUX_WORKSPACE_ID", None)
        self.assertNotEqual(ccjob.jobs_dir(), ccjob.DEFAULT_DIR)
        self.groups = []    # (그룹 우두머리 pid, 명령줄에 있어야 할 이름)
        self.loose = []     # (pid, 명령줄에 있어야 할 글자): 그룹이 아닌 낱개 프로세스
        self.children = []  # 테스트가 직접 띄운 Popen
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(shutil.rmtree, self.aux, True)
        self.addCleanup(self.stop_processes)

    def stop_processes(self):
        for pid, token in self.groups:
            if self.cmdline_has(pid, token):  # 이미 끝나 PID 가 재사용됐다면 건드리지 않는다
                try:
                    os.killpg(pid, signal.SIGKILL)
                except OSError:
                    pass
        for pid, token in self.loose:
            if self.cmdline_has(pid, token):
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
        for child in self.children:
            child.kill()
            child.wait()
            if child.stdout:
                child.stdout.close()

    @staticmethod
    def cmdline_has(pid, token):
        out = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], stdout=PIPE,
                             stderr=DEVNULL, universal_newlines=True).stdout
        return token in out

    def path(self, suffix, name=None):
        return ccjob.job_path(name or self.name, suffix)

    def cli(self, *args):
        return subprocess.run([sys.executable, SCRIPT] + list(args), stdout=PIPE, stderr=PIPE,
                              universal_newlines=True, timeout=60)

    def track(self, out):
        """run 이 찍은 JSON 한 줄의 pid 를 뒷정리 대상에 올린다. 아무것도 안 찍었으면 None."""
        lines = out.splitlines()
        if not lines:
            return None
        pid = json.loads(lines[0])["pid"]
        self.groups.append((pid, self.name))
        return pid

    def launch(self, name, *cmd):
        proc = self.cli("run", name, "--no-notify", "--", *cmd)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return self.track(proc.stdout)

    def wait_zombie(self, pid):
        deadline = time.monotonic() + 10
        while True:
            out = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], stdout=PIPE,
                                 stderr=DEVNULL, universal_newlines=True).stdout
            if out.strip().startswith("Z"):
                return
            self.assertLess(time.monotonic(), deadline, "프로세스 {} 가 좀비가 되지 않았다".format(pid))
            time.sleep(0.02)

    def spawn_zombie_leader(self):
        """자기 그룹의 우두머리로 떠서 곧 끝나고 아무도 wait 하지 않는 프로세스. 그룹에 좀비만 남는다."""
        child = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True,
                                 stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL)
        self.children.append(child)
        self.wait_zombie(child.pid)
        return child.pid

    def spawn_zombie_leader_with_member(self):
        """우두머리는 좀비이고 같은 그룹에 살아 있는 sleep 이 하나 있다. (우두머리 pid, sleep pid)."""
        leader = subprocess.Popen([sys.executable, "-c", LEADER_WITH_MEMBER],
                                  start_new_session=True, stdin=DEVNULL, stdout=PIPE,
                                  stderr=DEVNULL, universal_newlines=True)
        self.children.append(leader)
        member = int(leader.stdout.readline())
        self.loose.append((member, "sleep"))
        self.wait_zombie(leader.pid)
        return leader.pid, member

    def spawn_leader(self):
        """자기 세션·그룹의 우두머리인 sleep. 재사용된 PID 를 흉내 내는 표적이다."""
        child = subprocess.Popen(LONG, start_new_session=True, stdin=DEVNULL,
                                 stdout=DEVNULL, stderr=DEVNULL)
        self.children.append(child)
        return child.pid

    def write_record(self, pid, started_ts):
        meta = ccjob.make_meta(os.getcwd(), LONG, None, started_ts)
        ccjob.write_atomic(self.path(".meta"), json.dumps(meta) + "\n")
        ccjob.write_atomic(self.path(".pid"), "{}\n".format(pid))

    def fake_ssh_env(self):
        bin_dir = tempfile.mkdtemp(dir=self.aux)
        ssh = os.path.join(bin_dir, "ssh")
        with open(ssh, "w") as f:
            f.write(FAKE_SSH)
        os.chmod(ssh, 0o755)
        return dict(os.environ, PATH=bin_dir + os.pathsep + os.environ.get("PATH", ""))

    def hold_lock(self, name):
        """이름별 잠금 파일을 직접 flock 으로 쥔다(ccjob 코드를 거치지 않는다)."""
        fd = os.open(self.path(".lock", name), os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.addCleanup(os.close, fd)


class StopNeedsVerifiedStart(JobsDirCase):
    """지적 1: 시작 시각을 확인하지 못하면 stop 은 신호를 보내지 않는다."""

    def no_ps(self):
        empty = tempfile.mkdtemp(dir=self.aux)
        return mock.patch.dict(os.environ, {"PATH": empty})

    def unverifiable(self):
        return {
            "ps 없음": self.no_ps(),
            "ps 시간 초과": mock.patch.object(
                ccjob.subprocess, "run", side_effect=subprocess.TimeoutExpired("ps", 5)),
            "시작 시각 해석 불가": mock.patch.object(
                ccjob.subprocess, "run",
                return_value=SimpleNamespace(returncode=0, stdout="알 수 없는 출력")),
        }

    def stop(self, patch):
        err = io.StringIO()
        with contextlib.ExitStack() as stack:
            sent = stack.enter_context(mock.patch.object(ccjob, "signal_group", return_value=True))
            stack.enter_context(mock.patch.object(ccjob, "STOP_GRACE", 0.2))
            stack.enter_context(patch)
            stack.enter_context(contextlib.redirect_stderr(err))
            code = ccjob.main(["stop", self.name])
        return code, sent, err.getvalue()

    def test_reused_pid_with_stale_record_is_refused(self):
        target = self.spawn_leader()
        for label, patch in self.unverifiable().items():
            with self.subTest(label):
                self.write_record(target, time.time() - 3600)
                code, sent, err = self.stop(patch)
                self.assertEqual(code, 3, err)
                sent.assert_not_called()
                self.assertIn("신호를 보내지 않았다", err)

    def test_genuine_job_is_refused_while_ps_is_unusable(self):
        pid = self.launch(self.name, *LONG)
        code, sent, err = self.stop(self.no_ps())
        self.assertEqual(code, 3, err)
        sent.assert_not_called()
        self.assertTrue(ccjob.group_alive(pid))

    def test_stale_record_is_not_running_when_ps_works(self):
        target = self.spawn_leader()
        self.write_record(target, time.time() - 3600)
        code, sent, err = self.stop(mock.patch.dict(os.environ, {}))
        self.assertEqual(code, 0, err)
        sent.assert_not_called()

    def test_status_still_reports_running_without_ps(self):
        self.launch(self.name, *LONG)
        with self.no_ps():
            info = ccjob.job_info(self.name)
        self.assertEqual((info["state"], info["pid_check"]), ("running", False))

    def test_verified_job_still_stops(self):
        self.launch(self.name, *LONG)
        proc = self.cli("stop", self.name)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(ccjob.read_int(self.path(".exit")), 128 + int(signal.SIGTERM))


class StopHoldsNameLock(JobsDirCase):
    """stop 은 이름 잠금을 쥔 채 검증·신호·대기·대체 종료 표시 쓰기를 한다. 그 사이 run·clean 은 끼어들지 못한다."""

    def start_stubborn_job(self):
        marker = os.path.join(self.aux, "stubborn.pid")
        self.launch(self.name, sys.executable, "-c", STUBBORN_PARENT, marker, self.name,
                    STUBBORN_CHILD)
        deadline = time.monotonic() + 30
        while True:
            try:
                with open(marker) as f:
                    child = int(f.read())
                break
            except (OSError, ValueError):
                self.assertLess(time.monotonic(), deadline, "자손이 SIGTERM 무시를 설정하지 않았다")
                time.sleep(0.01)
        self.loose.append((child, self.name))

    def start_stop(self):
        """stop --kill 을 띄우고, SIGTERM 으로 주 명령이 죽어 감독자가 .exit 를 쓴 때(자손은 남음)에 돌려준다."""
        proc = subprocess.Popen([sys.executable, "-c", STOP_WORKER, HERE, self.name, "3"],
                                stdout=PIPE, stderr=PIPE, universal_newlines=True)
        self.children.append(proc)
        deadline = time.monotonic() + 30
        while not os.path.exists(self.path(".exit")):
            self.assertLess(time.monotonic(), deadline, "감독자가 .exit 를 쓰지 않았다")
            time.sleep(0.01)
        return proc

    def run_during_stop(self, *extra, env=None):
        self.start_stubborn_job()
        stopper = self.start_stop()
        second = subprocess.run([sys.executable, SCRIPT, "run", self.name, "--no-notify"]
                                + list(extra) + ["--"] + LONG, stdout=PIPE, stderr=PIPE,
                                universal_newlines=True, timeout=60, env=env)
        _, err = stopper.communicate(timeout=60)
        self.track(second.stdout)
        self.assertEqual(stopper.returncode, 0, err)
        return second

    def assert_new_job_untouched(self, second):
        if second.returncode == 3:  # 잠금을 못 잡고 거절됐다. 옛 작업의 .exit 가 그대로 있어야 한다
            self.assertEqual(ccjob.job_info(self.name)["state"], "done_fail")
            return
        self.assertEqual(second.returncode, 0, second.stderr)
        info = ccjob.job_info(self.name)
        self.assertEqual(info["state"], "running", info)  # 수정 전: done_fail (종료 코드 137)
        self.assertFalse(os.path.exists(self.path(".exit")))

    def test_run_during_stop_does_not_get_its_exit_marker_overwritten(self):
        self.assert_new_job_untouched(self.run_during_stop())

    def test_remote_run_during_stop_is_protected_too(self):
        second = self.run_during_stop("--remote", "fake-host", env=self.fake_ssh_env())
        self.assert_new_job_untouched(second)

    def test_clean_skips_the_name_while_stop_runs(self):
        self.start_stubborn_job()
        stopper = self.start_stop()
        old = time.time() - 30 * 86400
        os.utime(self.path(".exit"), (old, old))
        proc = self.cli("clean", "--days", "1")
        stopper.communicate(timeout=60)
        self.assertNotIn(self.name, proc.stdout)
        for suffix in (".pid", ".meta", ".exit"):
            self.assertTrue(os.path.exists(self.path(suffix)), suffix)

    def test_stop_refuses_when_the_name_lock_is_busy(self):
        self.launch(self.name, *LONG)
        self.hold_lock(self.name)
        err = io.StringIO()
        with mock.patch.object(ccjob, "signal_group", return_value=True) as sent, \
                mock.patch.object(ccjob, "STOP_GRACE", 0.2), \
                mock.patch.object(ccjob, "LOCK_WAIT", 0.3), contextlib.redirect_stderr(err):
            code = ccjob.main(["stop", self.name])
        self.assertEqual(code, 3, err.getvalue())
        sent.assert_not_called()
        self.assertIn("신호를 보내지 않았다", err.getvalue())

    def test_stop_does_not_signal_a_job_replaced_while_waiting_for_the_lock(self):
        self.launch(self.name, *LONG)
        err = io.StringIO()
        with mock.patch.object(ccjob, "signal_group", return_value=True) as sent, \
                contextlib.redirect_stderr(err):
            code = ccjob.stop_locked(SimpleNamespace(name=self.name, kill=False), (999999, 1.0))
        self.assertEqual(code, 3, err.getvalue())
        sent.assert_not_called()

    def test_exit_marker_is_not_written_for_a_replaced_record(self):
        target = self.spawn_leader()
        self.write_record(target, 1000.0)
        seen = ccjob.job_identity(self.name)
        self.write_record(target + 1, 2000.0)  # 그 사이 같은 이름의 새 작업이 기록됐다
        with mock.patch.object(ccjob, "signal_group", return_value=True), \
                mock.patch.object(ccjob, "wait_group_gone", side_effect=[False, True]), \
                contextlib.redirect_stderr(io.StringIO()):
            code = ccjob.terminate_group(self.name, target, True, seen)
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.path(".exit")))

    def test_exit_marker_is_written_for_the_same_record(self):
        target = self.spawn_leader()
        self.write_record(target, 1000.0)
        seen = ccjob.job_identity(self.name)
        with mock.patch.object(ccjob, "signal_group", return_value=True), \
                mock.patch.object(ccjob, "wait_group_gone", side_effect=[False, True]), \
                contextlib.redirect_stderr(io.StringIO()):
            code = ccjob.terminate_group(self.name, target, True, seen)
        self.assertEqual((code, ccjob.read_int(self.path(".exit"))), (0, 137))


class SupervisorReadiness(JobsDirCase):
    """감독자가 세션 우두머리가 되기 전에는 작업을 확정하지도, 잠금을 풀지도 않는다."""

    def start_first(self, mode, ready_wait="5"):
        """STALL_WORKER 로 첫 제출을 띄우고 감독자(자식)가 떴을 때 (Popen, 자식 pid)를 돌려준다."""
        marker = os.path.join(self.aux, "first.marker")
        proc = subprocess.Popen(
            [sys.executable, "-c", STALL_WORKER, HERE, mode, marker, self.name, ready_wait],
            stdout=PIPE, stderr=PIPE, universal_newlines=True)
        self.children.append(proc)
        deadline = time.monotonic() + 30
        while True:
            try:
                with open(marker) as f:
                    child = int(f.read())
                break
            except (OSError, ValueError):
                self.assertLess(time.monotonic(), deadline, "감독자가 뜨지 않았다")
                time.sleep(0.01)
        self.loose.append((child, self.name))
        return proc, child

    def test_second_submission_while_supervisor_is_unready_is_refused(self):
        first, _ = self.start_first("1.5")
        second = self.cli("run", self.name, "--no-notify", "--", *LONG)
        out, err = first.communicate(timeout=60)
        pids = [self.track(out), self.track(second.stdout)]
        self.assertEqual((first.returncode, second.returncode), (0, 3), (err, second.stderr))
        info = ccjob.job_info(self.name)
        self.assertEqual((info["state"], info["pid"]), ("running", pids[0]))

    def test_supervisor_dying_before_ready_is_reported_as_failure(self):
        first, _ = self.start_first("die")
        _, err = first.communicate(timeout=60)
        self.assertEqual(first.returncode, LAUNCH_FAILED, err)
        self.assertIn("준비 신호", err)
        for suffix in (".pid", ".meta", ".exit", ".log"):
            self.assertFalse(os.path.exists(self.path(suffix)), suffix)
        self.assertEqual(ccjob.job_info(self.name)["state"], "missing")
        self.launch(self.name, "true")  # 같은 이름을 다시 띄울 수 있다

    def test_supervisor_that_never_signals_is_killed_and_reported(self):
        first, child = self.start_first("60", ready_wait="0.5")
        _, err = first.communicate(timeout=60)
        self.assertEqual(first.returncode, LAUNCH_FAILED, err)
        self.assertIn("준비 신호", err)
        self.assertFalse(ccjob.pid_exists(child), "멈춘 감독자가 남아 있다")
        self.assertFalse(os.path.exists(self.path(".pid")))
        self.assertFalse(os.path.exists(self.path(".meta")))

    def test_command_inherits_no_extra_fds(self):
        code = "import os; print(sorted(int(x) for x in os.listdir('/dev/fd')))"
        self.launch(self.name, sys.executable, "-c", code)
        self.assertEqual(self.cli("wait", self.name, "--timeout", "20").returncode, 0)
        with open(self.path(".log")) as f:
            fds = json.loads(f.read().strip())
        self.assertTrue(set(fds) <= {0, 1, 2, 3}, fds)  # 3 은 listdir 자신의 fd


class ZombieGroups(JobsDirCase):
    """좀비만 남은 그룹은 끝난 것이다. PID 1 이 고아를 거두지 않는 컨테이너에서 stop 이 실패하던 경우다."""

    def no_ps(self):
        return mock.patch.dict(os.environ, {"PATH": tempfile.mkdtemp(dir=self.aux)})

    def test_group_with_only_zombies_is_gone(self):
        pgid = self.spawn_zombie_leader()
        self.assertFalse(ccjob.group_alive(pgid))

    def test_group_with_a_live_member_is_alive_until_it_dies(self):
        pgid, member = self.spawn_zombie_leader_with_member()
        self.assertTrue(ccjob.group_alive(pgid))
        os.kill(member, signal.SIGKILL)  # 이 시험이 띄운 sleep
        deadline = time.monotonic() + 10
        while ccjob.group_alive(pgid):
            self.assertLess(time.monotonic(), deadline, "sleep 이 죽었는데 그룹이 남아 있다")
            time.sleep(0.05)

    def test_zombie_only_group_counts_as_alive_when_ps_is_unusable(self):
        pgid = self.spawn_zombie_leader()
        with self.no_ps():
            self.assertTrue(ccjob.group_alive(pgid))

    def test_stop_finishes_when_only_zombies_remain(self):
        pgid = self.spawn_zombie_leader()
        err = io.StringIO()
        with mock.patch.object(ccjob, "signal_group", return_value=True), \
                mock.patch.object(ccjob, "STOP_GRACE", 1.0), contextlib.redirect_stderr(err):
            code = ccjob.terminate_group(self.name, pgid, False)
        self.assertEqual(code, 0, err.getvalue())

    def linux_like_getsid(self):
        """리눅스는 좀비에도 getsid 가 되지만 macOS 는 ESRCH 라서, 리눅스처럼 동작하게 맞춘다."""
        return mock.patch.object(ccjob.os, "getsid", side_effect=lambda pid: pid)

    def test_zombie_supervisor_without_exit_is_not_running(self):
        pgid = self.spawn_zombie_leader()
        self.write_record(pgid, ccjob.ps_start(pgid))
        with self.linux_like_getsid():
            self.assertEqual(ccjob.job_info(self.name)["state"], "dead")
        self.launch(self.name, "true")  # 좀비 기록이 같은 이름의 새 작업을 막지 않는다

    def test_zombie_supervisor_with_live_command_is_still_running(self):
        pgid, member = self.spawn_zombie_leader_with_member()
        self.write_record(pgid, ccjob.ps_start(pgid))
        with self.linux_like_getsid():
            self.assertEqual(ccjob.job_info(self.name)["state"], "running")


class SameNameRace(JobsDirCase):
    """지적 2: 같은 이름을 동시에 제출하면 하나만 뜨고 나머지는 종료 3 으로 끝난다."""

    def wait_for(self, files):
        deadline = time.monotonic() + 30
        while not all(os.path.exists(f) for f in files):
            self.assertLess(time.monotonic(), deadline, "일꾼이 준비되지 않았다")
            time.sleep(0.01)

    def race(self, name, workers=12, remote=False):
        gate = os.path.join(self.aux, name + ".gate")
        env = self.fake_ssh_env() if remote else None
        extra = ["--remote", "fake-host"] if remote else []
        readies, procs = [], []
        for i in range(workers):
            ready = os.path.join(self.aux, "{}.{}.ready".format(name, i))
            procs.append(subprocess.Popen(
                [sys.executable, "-c", WORKER, HERE, ready, gate, name] + extra,
                stdout=PIPE, stderr=PIPE, universal_newlines=True, env=env))
            readies.append(ready)
        self.children.extend(procs)
        self.wait_for(readies)
        open(gate, "w").close()
        winners, codes = [], []
        for proc in procs:
            out, _ = proc.communicate(timeout=60)
            codes.append(proc.returncode)
            if proc.returncode == 0:
                winners.append(json.loads(out.splitlines()[0])["pid"])
        self.groups.extend((pid, self.name) for pid in winners)
        return sorted(codes), winners

    def test_exactly_one_submission_wins(self):
        for rnd in range(3):
            name = "{}_{}".format(self.name, rnd)
            codes, winners = self.race(name)
            self.assertEqual(codes, [0] + [3] * 11, "라운드 {}: 종료 코드 {}".format(rnd, codes))
            info = ccjob.job_info(name)
            self.assertEqual((info["state"], info["pid"]), ("running", winners[0]))

    def test_remote_submissions_share_one_lock(self):
        """--remote 는 같은 코드를 원격에서 돌리므로 원격의 잠금이 쓰인다(가짜 ssh 로 확인)."""
        codes, winners = self.race(self.name + "_remote", remote=True)
        self.assertEqual(codes, [0] + [3] * 11, "종료 코드 {}".format(codes))


class NameLock(JobsDirCase):
    """이름별 잠금: 낡은 잠금 파일·죽은 보유자는 막지 않고, 보유 중이면 띄우지 않는다."""

    def test_leftover_lock_file_does_not_block(self):
        open(self.path(".lock"), "w").close()
        self.launch(self.name, "true")

    def test_lock_is_released_when_holder_dies(self):
        holder = subprocess.Popen([sys.executable, "-c", HOLDER, self.path(".lock")],
                                  stdout=PIPE, universal_newlines=True)
        self.children.append(holder)
        self.assertEqual(holder.stdout.readline().strip(), "held")
        holder.kill()
        holder.wait()
        self.launch(self.name, "true")

    def test_busy_lock_refuses_run_without_launching(self):
        self.hold_lock(self.name)
        err = io.StringIO()
        with mock.patch.object(ccjob, "LOCK_WAIT", 0.3, create=True), \
                contextlib.redirect_stderr(err):
            code = ccjob.main(["run", self.name, "--no-notify", "--", "true"])
        self.assertEqual(code, 3, err.getvalue())
        self.assertIn("이 이름을 쓰는 중", err.getvalue())  # 띄우는 중인지 멈추는 중인지 모르므로 중립 문구
        self.assertFalse(os.path.exists(self.path(".pid")))
        self.assertFalse(os.path.exists(self.path(".meta")))

    def test_running_job_does_not_keep_the_lock(self):
        self.launch(self.name, *LONG)
        fd = os.open(self.path(".lock"), os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)  # 감독자·명령이 쥐고 있으면 여기서 실패

    def test_finished_name_can_be_run_again(self):
        self.launch(self.name, "true")
        self.assertEqual(self.cli("wait", self.name, "--timeout", "20").returncode, 0)
        self.launch(self.name, "true")

    def test_symlinked_lock_file_is_refused(self):
        victim = os.path.join(self.aux, "victim")
        open(victim, "w").close()
        os.symlink(victim, self.path(".lock"))
        proc = self.cli("run", self.name, "--no-notify", "--", "true")
        self.assertEqual(proc.returncode, ccjob.REFUSED, proc.stderr)
        self.assertFalse(os.path.exists(self.path(".pid")))

    def test_lock_is_current_detects_a_replaced_file(self):
        path = self.path(".lock")
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, fd)
        self.assertTrue(ccjob.lock_is_current(fd, path))
        os.unlink(path)
        self.assertFalse(ccjob.lock_is_current(fd, path))
        open(path, "w").close()
        self.assertFalse(ccjob.lock_is_current(fd, path))


class CleanTakesNameLock(JobsDirCase):
    """clean 은 같은 이름을 띄우는 중인 작업의 파일을 지우지 않는다."""

    def finished_job(self, name, age_days=30):
        meta = ccjob.make_meta(os.getcwd(), ["true"], None, time.time() - age_days * 86400)
        texts = {".log": "x\n", ".exit": "0\n", ".pid": "999999\n", ".lock": "",
                 ".meta": json.dumps(meta) + "\n"}
        for suffix, text in texts.items():
            with open(self.path(suffix, name), "w") as f:
                f.write(text)
        old = time.time() - age_days * 86400
        os.utime(self.path(".exit", name), (old, old))

    def leftovers(self, name):
        return sorted(f for f in os.listdir(self.dir) if f.startswith(name + "."))

    def test_unlocked_old_job_is_removed_with_its_lock_file(self):
        self.finished_job(self.name)
        proc = self.cli("clean", "--days", "1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(self.name, proc.stdout)
        self.assertEqual(self.leftovers(self.name), [])

    def test_locked_name_is_skipped(self):
        self.finished_job(self.name)
        self.hold_lock(self.name)
        proc = self.cli("clean", "--days", "1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn(self.name, proc.stdout)
        self.assertEqual(len(self.leftovers(self.name)), 5)

    def test_dry_run_keeps_everything(self):
        self.finished_job(self.name)
        proc = self.cli("clean", "--days", "1", "--dry-run")
        self.assertIn(self.name, proc.stdout)
        self.assertEqual(len(self.leftovers(self.name)), 5)

    def test_recent_job_is_kept(self):
        self.finished_job(self.name, age_days=0)
        self.cli("clean", "--days", "1")
        self.assertEqual(len(self.leftovers(self.name)), 5)


if __name__ == "__main__":
    unittest.main()
