"""고정한 worktree에서 헤드리스 에이전트 세션(codex exec | claude -p)을 돌려 판정을 받는 공통 부분(import 해서 쓴다). 실행 파일이 아니다.

herdr-verify(독립 검증)와 herdr-review(PR 리뷰)가 함께 쓴다. 세션은 자기 systemd scope(herdr-scope)와 자기 프로세스 묶음에서 돌고,
끝날 때 묶음째 거둔다. 세션 실행기와 감시 프로세스는 부른 명령의 자식 프로세스(fork)다.
시간 제한: HERDR_VERIFY_TIMEOUT은 실행 시간이다. 세션이 herdr-queue로 넣은 명령이 대기열·시작 가드에서 기다린 시간(겹치면 한 번)은
세지 않는다. 대기열이 움직이지 않은 채(herdr-queue 머리 주석) 기다린 시간이 HERDR_VERIFY_WAIT_MAX를 넘어도 끊는다. 움직이는 동안은
대기 합계가 길어도 끊지 않는다. 둘 다 끝 코드 124로 본다. 감시 프로세스가 상한을 재어 묶음째 끊는다. 감시 프로세스가 죽으면 상한 없이
돌지 않게 세션도 끝낸다.
"""
import collections
import contextlib
import os
import re
import shutil
import signal
import subprocess
import sys
import time

import herdr_lib as h

LIMITS = {"HERDR_VERIFY_TIMEOUT": "3600", "HERDR_VERIFY_WAIT_MAX": "7200", "HERDR_VERIFY_POLL": "5", "HERDR_VERIFY_MAX_ROUNDS": "3",
          "HERDR_VERIFY_MAX_ERRORS": "2", "HERDR_HEAVY_MEM_MAX": "50%"}
# 세션이 부른 세션의 hook(보고 강제, 받은 지시 기록)을 타지 않게 역할을 지운다. 바깥 Claude 세션의 표지도 지운다
UNSETS = ["HERDR_ROLE", "HC_TERMINAL_ID", "HERDR_VERIFY_NOTIFY", "HERDR_VERIFY_DETACHED", "CLAUDECODE", "CLAUDE_CODE_CHILD_SESSION",
          "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_SESSION_ATTENDED", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_EXECPATH",
          "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDE_CODE_SSE_PORT", "CLAUDE_PID", "CLAUDE_EFFORT"]
SPEC_CUT = "<작성자 worktree: 쓰지 않는다>"
BLOCKING_RULE = ("차단 기준: 재현 명령과 출력으로 증명한 것만 막는다. 사용자가 겪을 버그, 실패한 검사, 이번 변경으로 틀려진 문서가 해당한다. "
                 "이미 있던 문제, 스타일, 가능성만 있는 위험은 막지 않고 후속 제안으로 적으며, 그것으로 작업 범위를 넓히지 않는다. 다시 검증할 때는 "
                 "이미 확인한 범위를 다시 훑지 않고 새 수정과 아직 풀리지 않은 위험만 본다. 찾은 문제를 사소하다고 넘기지 말고 이 기준으로 나눈다.")


def err(msg):
    h.say(msg, err=True)


def nap(secs):
    time.sleep(secs)


def now_f():
    """지금(epoch, 소수 초). 대기 기록(herdr-queue)과 같은 정밀도로 잰다"""
    return "%.6f" % time.time()


def rm_rf(path):
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path, ignore_errors=True)
    else:
        try:
            os.unlink(path)
        except OSError:
            pass


def which(name):
    return shutil.which(name, path=os.environ.get("PATH", ""))


def max_age(env):
    """내장 Agent 요청의 수명(초): 실행 제한 + 대기 상한. 대기열이 움직이는 동안 기다린 시간은 빼고 잰다(herdr_lib.request_alive)"""
    return h.bash_int(env["HERDR_VERIFY_TIMEOUT"]) + h.bash_int(env["HERDR_VERIFY_WAIT_MAX"])


def queue_base():
    """세션이 부르는 herdr-queue의 기록 위치. 대기 기록 폴더의 .queue에 적는다(herdr-queue 머리 주석)"""
    return os.environ.get("HERDR_HEAVY_DIR") or os.path.expanduser("~/.claude/herdr/heavy")


def cancelled(text):
    h.say(text)
    sys.exit(143)


@contextlib.contextmanager
def term_held():
    """이 안에서 온 취소(TERM)는 나올 때 받는다: 반쯤 만든 worktree가 거두는 사람 없이 남지 않게"""
    mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, mask)


# --- 무엇을 보는가: 패치, [배정] 원문, 회차


def patch_id(base, sha):
    # diff-tree는 diff.external·color 설정을 타지 않는다. --verbatim은 공백 변경(들여쓰기)도 다른 패치로 본다
    h.flush()
    try:
        d = subprocess.Popen(["git", "diff-tree", "-p", base, sha], stdout=subprocess.PIPE)
        p = subprocess.run(["git", "patch-id", "--verbatim"], stdin=d.stdout, stdout=subprocess.PIPE)
        d.stdout.close()
        d.wait()
    except OSError:
        return ""
    lines = p.stdout.decode("utf-8", "surrogateescape").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return h.chomp("\n".join(x.split(" ")[0] for x in lines))


def assignment(path):
    """[배정] 원문. 작성자의 worktree 경로는 지운다(세션이 그곳에서 실행하지 않게)"""
    top = h.capture_git("rev-parse", "--show-toplevel") or ""
    # macOS의 /var·/tmp는 /private/…의 링크라 git은 /private/…로, [배정]은 /var/…로 적을 수 있다. 긴 쪽부터 둘 다 지운다
    alt = top[len("/private"):] if top.startswith("/private/") else ""
    rows = h.awk_rows(path) or []
    p, q = h.awk_v(top), h.awk_v(alt)
    rows = [r.replace(p, SPEC_CUT) if p else r for r in rows]
    return h.chomp("\n".join(r.replace(q, SPEC_CUT) if q else r for r in rows))


def assigned_at(folder, task):
    """이 작업의 마지막 [배정]을 받은 때(epoch). 받은 기록이 없으면 0"""
    rows = h.awk_rows(folder + "/received.tsv")
    if rows is None:
        return h.awk_num("0")
    at = ""
    for r in rows:
        f = r.split("\t")
        if h.col(f, 5) == "배정" and h.awk_eq(h.col(f, 6), task):
            at = h.col(f, 1)
    return h.awk_num(h.awk_fmt(h.awk_num(at)) or "0")


def ledger_rows(folder, name):
    """장부의 머리 줄 밖 줄들. 줄에 없는 칸은 빈 값이다. 열지 못하면 빈 목록"""
    Row = collections.namedtuple("Row", h.LEDGERS[name])
    blank = [""] * len(Row._fields)
    return [Row(*(r.split("\t") + blank)[:len(blank)]) for r in (h.awk_rows("%s/%s.tsv" % (folder, name)) or [])[1:]]


# --- 프롬프트에 함께 넣는 글


def project_guides(main, *names):
    """메인 체크아웃에 있는 프로젝트 지침을 읽으라는 줄들. worktree의 사본은 보고 있는 변경이 고쳤을 수 있다"""
    said = {"instructions.md": "- 프로젝트 공통 지침: %s 를 읽고 그 규약·검사 명령을 기준으로 삼는다. 이 위치 안의 사본이 아니라 그 경로의 파일을 본다.\n",
            "verifier.md": "- 프로젝트 검증 지침: %s 를 읽고 그 항목도 확인한다. 이 위치 안의 사본이 아니라 그 경로의 파일을 본다.\n"}
    paths = ((name, "%s/.agents/project/%s" % (main, name)) for name in names)
    return "".join(said[name] % path for name, path in paths if h.nonempty(path))


def judged_before(result, old, record, sha, again="다시 검증"):
    """앞 판정(결과, 커밋, 기록)이 있을 때 지적한 항목과 고친 부분만 보게 하는 글"""
    out = "\n[%s] 같은 작업의 앞 판정은 %s(%s)이고 기록은 아래에 있다. 이번에는 그 차단 지적이 고쳐졌는지와, 고친 부분이 새 문제를 만들지 않았는지만 본다.\n" % (again, result, old[:12])
    if h.call(["git", "merge-base", "--is-ancestor", old, sha], quiet_err=True) == 0:
        out += "고친 부분: git diff %s %s\n" % (old, sha)
    else:
        out += "앞 판정의 커밋이 이 커밋의 조상이 아니다(rebase). 전체 범위에서 지적 항목을 다시 본다.\n"
    out += "--- 앞 판정 기록(%s). 아래는 앞부분이다. 더 필요하면 그 파일을 직접 읽는다\n" % record
    # 바이트로 자르면 한글 중간이 끊겨 도구가 프롬프트를 거절한다(ohmystock 2026-11-12, 3회). 깨진 끝 글자를 버린다
    try:
        with open(record, "rb") as fh:
            out += h.utf8_clean(fh.read(8000))
    except OSError:
        pass
    return out


# --- 판정과 기록


def verdict_in(path, words):
    """grep -m1 -oE '판정:[[:space:]]*(words)': 판정 줄이 처음 나온 줄의 판정들"""
    line_re = re.compile("판정:".encode() + rb"[ \t\n\v\f\r]*(" + "|".join(words).encode() + rb")")
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        return ""
    for line in data.split(b"\n"):
        found = [m.group(1).decode() for m in line_re.finditer(line)]
        if found:
            return "\n".join(found)
    return ""


def unused(record):
    """그 이름의 기록이 이미 있으면(ERROR는 횟수에 세지 않아 다음 시도가 같은 번호를 받는다) 시각을 붙인 이름"""
    return "%s-%d.md" % (record[:-3], int(time.time())) if os.path.exists(record) else record


def wrap_record(record, before=b"", after=b""):
    """기록의 앞뒤에 덧붙인다. 다 쓴 파일로 한 번에 바꾼다"""
    with open(record, "rb") as fh:
        body = fh.read()
    with open(record + ".tmp", "wb") as fh:
        fh.write(before + body + after)
    os.rename(record + ".tmp", record)


# --- 고정한 worktree


class Pinned:
    """커밋 하나에 고정한 전용 worktree. 부른 쪽이 그 경로의 잠금(herdr_lib.lock)을 쥔 채 만든다"""

    def __init__(self, path, sha):
        self.path, self.sha = path, sha
        self.out_file, self.last_msg, self.waitdir = path + "/.herdr-verdict.md", path + "/.herdr-last-message.md", path + ".queue-wait"
        self.owner = "%d-%d-%d" % (os.getpid(), int(time.time()), int.from_bytes(os.urandom(2), "big") % 32768)

    def remove(self):
        if h.call(["git", "worktree", "remove", "--force", self.path], quiet_err=True) != 0:
            rm_rf(self.path)

    def create(self):
        """만들었으면 참. 잠금을 쥐었으니 남은 폴더는 끝난 실행의 것이다. 정리(ExitTrap)를 걸 때까지 term_held 안에서 부른다"""
        h.call(["git", "worktree", "prune"], quiet_err=True)
        if os.path.exists(self.path):
            self.remove()
        if h.call(["git", "worktree", "add", "-q", "--detach", self.path, self.sha]) != 0:
            return False
        self.mark()
        return True

    def mark(self):
        h.write(self.path + "/.herdr-owner", self.owner + "\n")

    def cleanup(self):
        """끝낼 때 부른다. 이 실행이 만든 폴더만 지운다. 같은 경로에 다른 실행이 새로 만든 폴더면 남긴다.
        취소가 또 와도 뒤이은 잠금 풀기까지 마치게 TERM을 막은 채로 둔다"""
        signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
        if h.cat(self.path + "/.herdr-owner") == self.owner:
            self.remove()
            rm_rf(self.waitdir)
        h.call(["git", "worktree", "prune"], quiet_err=True)

    def restore(self):
        """앞 실행이 남긴 변경을 지운다. clean이 지운 소유 표를 다시 넣는다: 보류로 끝나도 이 실행이 worktree를 거둔다"""
        with term_held():
            h.call(["git", "-C", self.path, "reset", "-q", "--hard", self.sha], quiet_err=True)
            h.call(["git", "-C", self.path, "clean", "-qfdx"], quiet_err=True)
            self.mark()


# --- 자식 프로세스


def fork(body):
    """셸의 ( … ) & : 같은 프로그램의 자식 프로세스로 body를 돌리고 그 끝 코드로 끝낸다"""
    h.flush()
    pid = os.fork()
    if pid:
        return pid
    code = 1
    try:
        h.ExitTrap.func = None
        h.bg_signals()
        code = body()
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 1
    except BaseException:  # noqa: B902 — 자식은 어떤 경우에도 부모의 정리를 돌지 않고 끝난다
        code = 1
    finally:
        h.flush()
        os._exit(code if isinstance(code, int) else 0)


def wait_rc(pid):
    """wait pid 의 $? (신호로 죽으면 128+신호). 이미 거둔 것이면 127"""
    try:
        return exit_code(os.waitpid(pid, 0)[1])
    except ChildProcessError:
        return 127


def exit_code(status):
    return os.waitstatus_to_exitcode(status) if hasattr(os, "waitstatus_to_exitcode") else \
        (os.WEXITSTATUS(status) if os.WIFEXITED(status) else -os.WTERMSIG(status))


def wait_sh(pid):
    return h.rc_of(wait_rc(pid))


Ran = collections.namedtuple("Ran", "result rc secs wait_s why")


class Session:
    """고정한 worktree에서 도는 헤드리스 세션 하나.
    scope: herdr-scope에 줄 이름, short: 기록에 쓸 이름("검증"), cancelled: 취소했을 때 알릴 글, words: 판정으로 읽을 낱말,
    unsets: UNSETS 밖에 더 지울 환경 변수"""

    def __init__(self, pinned, env, scope, short, cancelled, words, unsets=()):
        self.at, self.env, self.scope, self.short, self.cancelled, self.words = pinned, env, scope, short, cancelled, words
        self.unsets = UNSETS + list(unsets)

    def queue_waited(self, now):
        """지금(epoch) → 이 세션의 herdr-queue가 (기다린 초, 대기열이 움직이지 않은 채 가장 오래 기다린 초).
        .queue가 적은 그대로가 아니면 다른 대기열의 움직임이 섞였을 수 있어 모두 움직이지 않은 것으로 본다"""
        waited, still = h.queue_wait(self.at.waitdir, float(now))
        return "%.3f" % waited, "%.3f" % (still if h.cat(self.at.waitdir + "/.queue") == queue_base() else waited)

    def over(self, used, still):
        """실행 초, 대기열이 움직이지 않은 채 기다린 초 → 넘은 상한(run|wait). 넘지 않았으면 빈 값"""
        if h.awk_num(used) >= h.awk_num(self.env["HERDR_VERIFY_TIMEOUT"]):
            return "run"
        if h.awk_num(still) >= h.awk_num(self.env["HERDR_VERIFY_WAIT_MAX"]):
            return "wait"
        return ""

    def watchdog(self, apid, start, mask):
        """세션 실행기 PID, 세션을 띄운 때, fork 전의 신호 마스크. 실행 시간(경과 - 대기)이나 움직이지 않은 대기가 상한을 넘으면 끊고 이유를 남긴다"""
        signal.signal(signal.SIGTERM, lambda *_: os._exit(143))
        signal.pthread_sigmask(signal.SIG_SETMASK, mask)
        waitdir = self.at.waitdir
        still, used = "0", "0"
        while h.alive(apid) and not os.path.exists(waitdir + "/.end"):  # 세션이 끝났으면(정리·회수 중) 더 재지 않는다
            # 감시 주기와 남은 실행·대기 예산 중 짧은 만큼 잔다(상한을 넘긴 채 주기만큼 더 돌지 않게)
            m = h.awk_num(self.env["HERDR_VERIFY_POLL"])
            m = min(m, h.bash_int(self.env["HERDR_VERIFY_TIMEOUT"]) - h.awk_num(used), h.awk_num(self.env["HERDR_VERIFY_WAIT_MAX"]) - h.awk_num(still))
            nap(float("%.2f" % max(m, 0.2)))
            if os.path.exists(waitdir + "/.end"):
                return 0
            now = now_f()
            waited, still = self.queue_waited(now)
            used = "%.3f" % (float(now) - float(start) - float(waited))
            why = self.over(used, still)
            if not why:
                continue
            # 잰 때(now)를 함께 적는다. 끝난 뒤에 잰 사유는 stopped_by가 버린다
            h.write(waitdir + "/.reason", "%s %s %s %s\n" % (why, used, waited, now))
            try:
                os.kill(apid, signal.SIGTERM)  # 실행기가 세션 묶음에 넘기고, 30초 뒤에도 남으면 KILL한다
            except OSError:
                pass
            for _ in range(40):
                if not h.alive(apid):
                    return 0
                nap(1)
            c = h.cat(waitdir + "/.child")
            for kill, target in ((os.killpg, c), (os.kill, apid)):  # 세션의 프로세스 묶음째
                try:
                    kill(int(target), signal.SIGKILL)
                except (OSError, ValueError):
                    pass
            return 0
        return 0

    def runner(self, agent_argv, mask):
        """세션 실행기(따로 도는 자식 프로세스): 세션을 자기 프로세스 묶음에서 띄우고, 끝난 때를 적고, 남은 묶음을 거둔다"""
        wt, waitdir = self.at.path, self.at.waitdir
        try:
            os.chdir(wt)
        except OSError as e:
            err("%s: cd: %s: %s" % (sys.argv[0], wt, e.strerror))
            return 2
        os.environ["PWD"] = wt
        args = [h.BIN + "/herdr-scope", self.scope, self.env["HERDR_HEAVY_MEM_MAX"], "--", "env"] + \
            [a for v in self.unsets for a in ("-u", v)] + \
            ["ENABLE_CLAUDEAI_MCP_SERVERS=false", "HERDR_VERIFY_RECORD=" + self.at.out_file, "HERDR_QUEUE_WAIT_DIR=" + waitdir] + agent_argv

        def prepare_tool():
            os.setpgid(0, 0)
            for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGQUIT):
                signal.signal(sig, signal.SIG_DFL)
            signal.pthread_sigmask(signal.SIG_SETMASK, mask)

        try:
            fin = open(wt + "/.herdr-prompt.md", "rb")
            fout = open(wt + "/.herdr-stdout", "wb")
            ferr = open(wt + "/.herdr-stderr", "wb")
            p = subprocess.Popen(args, stdin=fin, stdout=fout, stderr=ferr, preexec_fn=prepare_tool)
        except OSError as e:
            err("%s: %s" % (args[0], e.strerror))
            h.write(waitdir + "/.end", now_f() + "\n")
            return 126 if isinstance(e, PermissionError) else 127
        c = p.pid
        h.write(waitdir + "/.child", "%d\n" % c)

        def signal_group(sig):
            try:
                os.killpg(c, sig)
            except OSError:
                pass

        def pass_term(*_):
            signal_group(signal.SIGTERM)
            signal.alarm(30)
        signal.signal(signal.SIGTERM, pass_term)
        signal.signal(signal.SIGINT, pass_term)
        signal.signal(signal.SIGALRM, lambda *_: signal_group(signal.SIGKILL))
        signal.pthread_sigmask(signal.SIG_SETMASK, mask)
        r = h.rc_of(p.wait())
        signal.alarm(0)
        h.write(waitdir + "/.end", now_f() + "\n")

        # 세션의 프로세스 묶음(그 PID)에 아직 산 것이 있으면(세션이 띄운 대기열 명령 등) 끝내고 빌 때까지 기다린다
        def group_alive():
            _rc, o = h.capture(["ps", "-eo", "pgid=,stat="], quiet_err=True)
            return any(len(x.split()) >= 2 and x.split()[0] == str(c) and not x.split()[1].startswith("Z") for x in o.split("\n"))
        if group_alive():
            signal_group(signal.SIGTERM)
            for _ in range(50):
                if not group_alive():
                    break
                nap(0.1)
            if group_alive():
                signal_group(signal.SIGKILL)
        return r

    def launch(self, agent_argv, start):
        """세션 실행기와 감시 프로세스를 띄우고 세션이 끝나기를 기다린다 → (세션의 끝 코드, 끝난 때)"""
        # 세션을 띄우고 끝난 때를 그 자리에서 적는다(실행기가 늦게 깨어나도 그 지연을 실행 시간에 세지 않게).
        # 이 명령이 TERM을 받으면(취소) 실행기에 넘겨 그 세션도 끝낸다
        pids = {"a": 0, "w": 0}
        waitdir = self.at.waitdir
        rm_rf(waitdir)
        os.makedirs(waitdir, exist_ok=True)
        h.write(waitdir + "/.queue", queue_base() + "\n")

        def stop(pid):
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
            wait_rc(pid)

        def cancel(*_):
            signal.pthread_sigmask(signal.SIG_BLOCK, old)
            if pids["w"]:
                stop(pids["w"])
            stop(pids["a"])
            cancelled(self.cancelled)

        old = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
        # fork 직후 Python이 자식의 신호 상태를 초기화한다. 각 프로세스가 PID와
        # 처리기를 갖출 때까지 커널에 신호를 보류한다.
        mask = signal.pthread_sigmask(signal.SIG_BLOCK, old)
        pids["a"] = fork(lambda: self.runner(agent_argv, mask))
        pids["w"] = fork(lambda: self.watchdog(pids["a"], start, mask))
        for s in old:
            if old[s] is not signal.SIG_IGN:
                signal.signal(s, cancel)
        signal.pthread_sigmask(signal.SIG_SETMASK, mask)
        ended, status = os.waitpid(-1, 0)
        if ended == pids["w"]:
            pids["w"] = 0
            if status:  # 감시 프로세스가 끊는 일을 마치지 못하고 죽었다
                h.write(waitdir + "/.reason", "watch 0 0 %s\n" % now_f())
                os.kill(pids["a"], signal.SIGTERM)
            rc = wait_sh(pids["a"])
        else:
            rc = h.rc_of(exit_code(status))
        end = h.cat(waitdir + "/.end")
        if not re.fullmatch(r"[0-9]+(\.[0-9]+)?", end):
            end = now_f()
        if pids["w"]:
            stop(pids["w"])
        for s in old:
            if old[s] is not signal.SIG_IGN:
                signal.signal(s, old[s])
        return rc, end

    def stopped_by(self, end, used, still):
        """끝난 때, 실행 초, 움직이지 않은 대기 초 → 시간 초과로 끝났으면 넘긴 상한(run|wait)이나 감시 프로세스를 잃음(watch), 아니면 빈 값"""
        # 감시 프로세스가 세션이 끝나기 전에 상한을 넘었다고 잰 사유, 아니면 끝난 때 잰 실행·대기.
        # (감시 프로세스의 사유는 대기열 프로세스가 끝 시각을 남기지 못하고 죽어 끝난 때 대기를 덜 세는 경우를 막는다)
        path = self.at.waitdir + "/.reason"
        reason = h.cat(path).split("\n")[0] if os.path.isfile(path) else ""
        if reason:
            f = re.split(r"[ \t]+", reason.strip(" \t"), 3)
            r_why, r_at = (f[0] if f else ""), (f[3].rstrip(" \t") if len(f) > 3 else "")
            if r_why and re.fullmatch(r"[0-9]+(\.[0-9]+)?", r_at) and float(r_at) <= float(end):
                return r_why
        return self.over(used, still)

    def keep_record(self, record, timed_out, spent):
        """세션이 남긴 것을 기록 파일로 옮기고 그 판정을 낸다. 채택할 판정이 없으면 기록 앞에 ERROR 머리(spent: 끝 코드와 걸린 시간)를 붙이고 ERROR"""
        # 기록: 세션이 쓴 파일, 없으면 마지막 메시지
        at = self.at
        src = at.out_file if h.nonempty(at.out_file) else at.last_msg if h.nonempty(at.last_msg) else at.path + "/.herdr-stdout"
        try:
            shutil.copyfile(src, record)
        except OSError:
            h.write(record, "")
        result = verdict_in(record, self.words)
        # 시간 초과(실행·대기 상한)로 끝났으면 기록에 판정 줄이 있어도 채택하지 않는다.
        # 상한 뒤에 쓴 판정이거나, 먼저 써 두고 확인을 끝내지 못한 판정이다
        if result and not timed_out:
            return result
        # 판정 줄 없이 끝났다: 도구 거절, 즉시 종료, 시간 초과. 세션의 판단이 아니므로 ERROR로 적고 횟수에 세지 않는다
        what = "%s 세션이 시간 상한을 넘겨 끝나 기록의 판정(%s)을 채택하지 않았다" % (self.short, result) if result else \
            "%s 세션이 판정 줄을 남기지 않았다" % self.short
        self.disown(record, "%s(%s)." % (what, spent))
        return "ERROR"

    def disown(self, record, what):
        """기록 앞에 판정으로 치지 않는 까닭과 세션의 stderr 끝부분을 붙인다"""
        head = "판정 없음(ERROR, %s 횟수에 세지 않음)\n\n%s\n--- stderr 끝부분\n" % (self.short, what)
        try:
            with open(self.at.path + "/.herdr-stderr", "rb") as fh:
                tail = h.tail_bytes(fh.read(), 30)
        except OSError:
            tail = b""
        wrap_record(record, before=head.encode("utf-8", "surrogateescape") + tail + "--- 남긴 내용\n".encode())

    def run(self, agent_argv, prompt, record):
        """세션을 돌리고 기록을 남긴다 → Ran(판정 또는 ERROR, 끝 코드, 걸린 초, 대기 초, 시간 초과 이유)"""
        E = self.env
        start = now_f()
        h.write(self.at.path + "/.herdr-prompt.md", prompt + "\n")
        rc, end = self.launch(agent_argv, start)
        # 끝난 때로 다시 잰다. 감시 프로세스가 자는 사이에 상한을 넘기고 끝났어도 시간 초과다
        waited, still = self.queue_waited(end)
        used = "%.3f" % (float(end) - float(start) - float(waited))
        secs = "%d" % (float(end) - float(start) + 0.5)
        wait_s, run_s = "%d" % (float(waited) + 0.5), "%d" % (float(used) + 0.5)
        stopped = self.stopped_by(end, used, still)
        if stopped:
            rc = 124
        if stopped == "run":
            why = "실행 시간 제한 HERDR_VERIFY_TIMEOUT=%s초를 넘었다(실행 %s초, 대기열 대기 %s초는 세지 않음)" % (E["HERDR_VERIFY_TIMEOUT"], used, waited)
        elif stopped == "wait":
            why = "대기열 대기가 상한 HERDR_VERIFY_WAIT_MAX=%s초를 넘었다(대기열이 움직이지 않은 채 %s초, 대기 합계 %s초, 실행 %s초)" % (E["HERDR_VERIFY_WAIT_MAX"], still, waited, used)
        elif stopped == "watch":
            why = "상한을 재는 감시 프로세스가 죽어 세션을 끝냈다"
        elif rc == 124:
            why = "끝 코드 124: 도구가 124로 끝났다"
        else:
            why = ""
        result = self.keep_record(record, rc == 124, "끝 코드 %s, %s초 중 대기열 대기 %s초·실행 %s초%s" % (rc, secs, wait_s, run_s, ". " + why if why else ""))
        return Ran(result, rc, secs, wait_s, why)
