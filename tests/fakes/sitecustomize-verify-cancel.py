import ctypes
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import time

root = Path(__file__).parent
owner = os.getpid()
point = os.environ.pop("CANCEL_AT", "")
fork, kill, start = os.fork, os.kill, subprocess.Popen.__init__


def cancel():
    if point in ("pid", "tool"):
        deadline = time.monotonic() + 5
        while not (root / "agent/cancel.child").exists():
            if time.monotonic() > deadline:
                raise RuntimeError("검증 도구가 시작하지 않았다")
            time.sleep(0.01)
    os.write(2, b"ready\n")
    kill(owner, signal.SIGTERM)


def after_fork():
    global launcher
    os.fork = fork
    if point == "fork":
        if ctypes.CDLL(str(root / "fork.so")).arm(reader):
            raise RuntimeError("pthread_atfork")
    pid = fork()
    launcher = pid
    if pid and point == "pid":
        cancel()
    return pid


def after_signal(pid, sig):
    kill(pid, sig)
    if sig == signal.SIGTERM and os.getpid() == owner and pid == launcher:
        os.write(writer, b"x")


def after_start(self, args, *a, **kw):
    start(self, args, *a, **kw)
    if point in ("cleanup", "twice") and args[:3] == ["git", "worktree", "remove"]:
        cancel()
    if point == "tool" and args[0].endswith("/herdr-scope"):
        cancel()
        select.select([reader], [], [], 5)


if point in ("lock", "worktree", "twice", "ledger"):
    sys.path.insert(0, os.path.dirname(sys.argv[0]))
    import herdr_lib as h
    write, append = h.write, h.ledger_append

    def after_write(path, data):
        write(path, data)
        if path.endswith(".lockd/pid" if point == "lock" else "/.herdr-owner"):
            cancel()

    def after_append(folder, name, row):
        append(folder, name, row)
        cancel()

    if point == "ledger":
        h.ledger_append = after_append
    else:
        h.write = after_write
elif point in ("fork", "pid", "tool"):
    launcher = None
    reader, writer = os.pipe()
    os.fork = after_fork
    os.kill = after_signal
if point in ("cleanup", "tool", "twice"):
    subprocess.Popen.__init__ = after_start
