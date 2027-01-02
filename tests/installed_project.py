"""여러 시험이 함께 쓰는 설치본을 고른다. 시험이 아니라 모듈이라 이름이 test_로 시작하지 않는다.

HERDR_TEST_PROJECT가 있으면 그 설치본을 쓰고(tests/smoke.sh), 없으면 임시 폴더에 새로 깐다.
쓰는 쪽은 `setUpModule = installed.setUpModule`을 두고, 시험 안에서 `installed.project`로 읽는다.
설치·갱신 자체를 보는 시험은 HarnessCase로 자기 임시 폴더에 깐 프로젝트를 쓴다.
설정을 바꿔 가며 herdr-session을 부르는 시험은 LauncherCase로 설치본의 사본을 쓴다.
검사·대기열·보고 명령을 부르는 시험은 CheckCase로 설치본의 사본과 커밋이 있는 저장소를 쓴다.
독립 검증을 부르는 시험은 CheckCase에 가짜 검증 도구를 둔 VerifyCase를 쓴다.
"""
import copy
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from typing import NamedTuple
import unittest

ROOT = Path(__file__).resolve().parents[1]
WAIT_SECONDS = 120  # 조건을 기다리는 한도. 부하가 걸린 기계에서도 넉넉해야 하므로, 넘기면 끝나지 않는 고장으로 본다
project = None


def setUpModule():
    global project
    given = os.environ.get("HERDR_TEST_PROJECT")
    if given:
        project = Path(given)
        return
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    os.environ["HERDR_HARNESS_INBOX"] = str(Path(tmp.name) / "inbox")  # 고장 보고가 실제 보고함에 가지 않게
    project = Path(tmp.name) / "demo"
    subprocess.run([sys.executable, "-B", str(ROOT / "bin/harness"), "init", str(project)], check=True,
                   stdout=subprocess.DEVNULL)
    set_setting(project, "HERDR_MERGE_MODE", "")  # smoke가 주는 설치본과 같게. 새 프로젝트의 기본값(pr)은 메인 체크아웃의 보고를 받지 않는다


class HarnessCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def run_harness(self, command, folder, source, **options):
        return subprocess.run([str(source / "bin/harness"), command, str(folder)], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, encoding="utf-8", **options)

    def harness(self, command, folder, source=ROOT, **options):
        """성공해야 하는 init·sync를 부르고 알린 글을 낸다"""
        done = self.run_harness(command, folder, source, **options)
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        return done.stdout

    def assert_refused(self, reason, command, folder, source=ROOT):
        done = self.run_harness(command, folder, source)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn(reason, done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def installed(self, name="demo"):
        folder = self.tmp / name
        self.harness("init", folder)
        return folder

    def write(self, name, text):
        """임시 폴더 아래에 파일을 쓴다(없는 폴더도 만든다)"""
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def harness_copy(self):
        copy = self.tmp / "harness"
        for top in ("bin", "core", "templates"):
            shutil.copytree(str(ROOT / top), str(copy / top), symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
        return copy


class AdoptCase(HarnessCase):
    """sync --adopt가 부르는 LLM 자리에, 받은 글을 prompt에 적고 정해 둔 답을 내는 명령을 둔다"""

    def setUp(self):
        super().setUp()
        self.prompt, self.reply = self.tmp / "prompt.txt", self.tmp / "answer.json"
        self.llm = self.write("fake-llm", '#!/usr/bin/env bash\ncat >"$ADOPT_PROMPT"; cat "$ADOPT_ANSWER"\n')
        self.llm.chmod(0o755)

    def answer(self, files):
        self.reply.write_text(json.dumps({"files": files, "report": "## 옮긴 것\n| 원문 | 옮긴 곳 |"}), encoding="utf-8")

    def run_adopt(self, *command):
        """명령의 끝 코드와, 표준 출력·오류를 합친 글"""
        env = isolated_env(self.tmp / "home", ADOPT_PROMPT=self.prompt, ADOPT_ANSWER=self.reply, HARNESS_ADOPT_CMD=self.llm)
        done = subprocess.run([str(part) for part in command], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              encoding="utf-8")
        return done.returncode, done.stdout


# 정해 둔 터미널(terminals.json: 주소 → 라벨)을 --label로 걸러 주소만 내고(실제 hc ls도 라벨을 내지 않는다), run에는 새 주소를 낸다
LISTING_HC = '''#!/usr/bin/env python3
import json, os, sys
here, args = os.path.dirname(os.path.abspath(__file__)), sys.argv[1:]
with open(os.path.join(here, "hc.log"), "a", encoding="utf-8") as log:
    log.write(" ".join(args) + "\\n")
if args[0] == "run":
    print(json.dumps({"address": "t99"}))
elif args[0] == "ls":
    wanted = [args[i + 1].split("=", 1) for i, arg in enumerate(args) if arg == "--label"]
    with open(os.path.join(here, "terminals.json"), encoding="utf-8") as terminals:
        found = [a for a, labels in json.load(terminals).items() if all(labels.get(k) == v for k, v in wanted)]
    print(json.dumps({"terminals": [{"address": a} for a in found]}))
else:
    sys.exit("쓰지 말아야 할 hc 명령: " + args[0])
'''


class LauncherCase(HarnessCase):
    """설치본의 .agents를 옮긴, 역할 설정이 빈 프로젝트 demo에서 herdr-session을 부른다. hc 자리에는 LISTING_HC를 두고,
    codex(CODEX_HOME은 임시 폴더의 codex)·claude 한도 기록은 없는 상태에서 시작한다. 쓰는 쪽은 `setUpModule = installed.setUpModule`을 둔다"""

    def setUp(self):
        super().setUp()
        self.project = self.tmp / "demo"
        shutil.copytree(str(project / ".agents"), str(self.project / ".agents"), symlinks=True)
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)  # 없으면 임시 폴더를 품은 저장소를 프로젝트로 본다
        self.clear_roles()
        self.hc = self.write("stub/hc", LISTING_HC)
        self.hc.chmod(0o755)
        self.terminals()
        self.env = isolated_env(self.tmp / "home", CODEX_HOME=self.tmp / "codex",
                                PATH="%s:%s" % (self.hc.parent, os.environ["PATH"]))

    def clear_roles(self):
        env = self.project / ".agents/harness.env"
        env.write_text(re.sub(r"(?m)^(HERDR_[A-Z_]*_(?:TOOL|MODEL|EFFORT))=.*$", r"\1=", read(env)), encoding="utf-8")

    def settings(self, **values):
        """harness.env의 칸을 바꾼다. 뒤의 줄이 이기므로 같은 칸이 여러 줄이면(smoke의 설치 절이 $P에 한 줄 덧붙인다) 모두 바꾼다"""
        env = self.project / ".agents/harness.env"
        text = read(env)
        for name, value in values.items():
            text, changed = re.subn(r"(?m)^%s=.*$" % name, "%s=%s" % (name, value), text)
            self.assertGreater(changed, 0, name)
        env.write_text(text, encoding="utf-8")

    def terminals(self, *roles):
        """떠 있는 세션을 그 역할들로 정한다. 주소는 t1부터다"""
        kinds = {role: "verifier" if role.startswith("verifier") else "worker" for role in roles}
        kinds.update(orchestrator="orchestrator", commander="commander")
        labels = {"t%d" % n: {"project": "demo", "role": role, "kind": kinds[role]} for n, role in enumerate(roles, 1)}
        (self.hc.parent / "terminals.json").write_text(json.dumps(labels), encoding="utf-8")

    def launches(self):
        """가짜 hc가 받은 run"""
        log = self.hc.parent / "hc.log"
        return [line for line in lines(log) if line.startswith("run ")] if log.exists() else []

    def session(self, *args, program=None, cwd=None, **env):
        folder = str(cwd or self.tmp)  # 셸의 cd처럼 PWD도 맞춰야 herdr_lib.pwd()가 실제로 쓰일 때의 길로 간다
        return subprocess.run([str(program or self.project / ".agents/bin/herdr-session"), *args], cwd=folder,
                              env=dict(self.env, PWD=folder, **env), stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")

    def dry_run(self, *args, **options):
        """성공해야 하는 --dry-run이 낸 명령 줄과 알린 글"""
        done = self.session("--dry-run", *args, **options)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.launches(), [])
        return done.stdout, done.stderr

    def assert_refused_launch(self, code, reason, *args, **options):
        """까닭을 알리고 그 끝 코드로 끝나며, 명령 줄을 내지도 세션을 띄우지도 않는다"""
        done = self.session(*args, **options)
        self.assertEqual((done.returncode, done.stdout), (code, ""), done.stderr)
        self.assertRegex(done.stderr, reason)
        self.assertNotIn("Traceback", done.stderr)
        self.assertEqual(self.launches(), [])

    def assert_agent(self, tool, model, effort, *args, **options):
        """그 도구·모델·effort로 띄우는 명령을 낸다. 명령 줄과 알린 글을 돌려준다"""
        command, said = self.dry_run(*args, **options)
        words = command.split()
        agent = words[min(words.index(name) for name in ("codex", "claude") if name in words):]
        flags = ("-m", "-c") if agent[0] == "codex" else ("--model", "--effort")
        found = [agent[agent.index(flag) + 1] for flag in flags]
        self.assertEqual([agent[0], *found], [tool, model, 'model_reasoning_effort="%s"' % effort if tool == "codex" else effort])
        return command, said


class Running:
    """뒤에서 도는 명령. 출력은 파일로 받는다(파이프면 뒤에 남은 자식이 쥐고 있어 끝난 것을 알 수 없다)"""

    def __init__(self, folder, command, stdin="", **options):
        folder.mkdir(parents=True)
        self.command, self._out, self._err = command, folder / "out", folder / "err"
        (folder / "in").write_text(stdin, encoding="utf-8")
        with open(str(folder / "in")) as given, open(str(self._out), "w") as out, open(str(self._err), "w") as err:
            self.process = subprocess.Popen(command, stdin=given, stdout=out, stderr=err, **options)

    @property
    def out(self):
        return read(self._out)

    @property
    def err(self):
        return read(self._err)

    def finish(self):
        """끝나기를 기다려 끝 코드를 낸다"""
        try:
            return self.process.wait(timeout=WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            raise AssertionError("%d초 안에 끝나지 않았다: %s\n%s%s" % (WAIT_SECONDS, self.command, self.out, self.err))


class CheckCase(HarnessCase):
    """설치본의 .agents를 옮긴 프로젝트 demo의 명령을, 하네스가 없는 저장소 repo에서 역할 ROLE로 부른다. 기록·캐시·대기열은 임시
    폴더에만 남고 hc 자리에는 fake_hc를 둔다. 코드 변경의 독립 검증은 끄고 병합 방식은 비운다(auto). 쓰는 쪽은 `setUpModule = installed.setUpModule`을 둔다"""
    ROLE = "worker-1"
    TERMINAL = CACHE = None  # HC_TERMINAL_ID와, XDG_CACHE_HOME으로 줄 임시 폴더의 이름. None이면 그 변수를 주지 않는다

    def setUp(self):
        super().setUp()
        self.runs = []
        self.addCleanup(self.stop_background)
        self.project = self.tmp / "demo"
        shutil.copytree(str(project / ".agents"), str(self.project / ".agents"), symlinks=True)
        git(self.tmp, "init", "-q", str(self.project))  # 없으면 임시 폴더를 품은 저장소를 프로젝트로 본다
        # 시작 가드는 켜 두되 기계의 부하·메모리에 걸리지 않게 한다. auto면 다른 일로 바쁜 기계에서 시험이 끝나지 않는다
        self.settings(HERDR_MERGE_MODE="", HERDR_VERIFY_CODE="0", HERDR_HEAVY_MIN_MEM_GB="0.001", HERDR_HEAVY_MAX_LOAD="100000", HERDR_CHECK_CMD="",
                      HERDR_CHECK_HEAVY_CMD="", HERDR_CHECK_FILE_CMD="", HERDR_CHECK_AFFECTED_CMD="", HERDR_CHECK_SKIP_PATHS="")
        self.hc_log = self.write("hc.log", "")
        self.env = isolated_env(self.tmp / "home", HERDR_ROLE=self.ROLE, HERDR_PROJECT="demo",
                                PATH="%s:%s" % (fake_hc(self.tmp / "stub", self.hc_log).parent, os.environ["PATH"]))
        if self.TERMINAL:
            self.env["HC_TERMINAL_ID"] = self.TERMINAL
        if self.CACHE:
            self.env["XDG_CACHE_HOME"] = str(self.tmp / self.CACHE)
        self.handoff = self.tmp / "home/.claude/herdr/handoff/demo"
        self.repo = self.repository("repo/main")

    def settings(self, **values):
        for name, value in values.items():
            set_setting(self.project, name, value)

    def repository(self, name):
        folder = self.tmp / name
        git(self.tmp, "init", "-q", "-b", "main", str(folder))
        git(folder, "commit", "-q", "--allow-empty", "-m", "init")
        return folder

    def worktree(self, name, start="main"):
        """repo 옆에 브랜치 name의 worktree를 만든다"""
        folder = self.repo.parent / name
        git(self.repo, "worktree", "add", "-q", str(folder), "-b", name, start)
        return folder

    def commit(self, folder, files):
        """파일(이름 → 내용. None이면 지운다)을 고치고 커밋되지 않은 것을 모두 커밋해 그 SHA를 낸다"""
        for name, text in files.items():
            path = folder / name
            if text is None:
                path.unlink()
            else:
                path.parent.mkdir(exist_ok=True)
                path.write_text(text, encoding="utf-8")
        git(folder, "add", "-A")
        git(folder, "commit", "-q", "-m", "change")
        return git(folder, "rev-parse", "HEAD").strip()

    def start(self, command, *args, **options):
        """설치본의 명령(.agents 아래 경로)을 뒤에서 띄운다"""
        return self.spawn(self.project / ".agents" / command, *args, **options)

    def spawn(self, *command, cwd=None, stdin="", **env):
        """명령을 뒤에서 띄운다. 시험이 끝날 때 남아 있으면 끝낸다"""
        folder = str(cwd or self.repo)  # 셸의 cd처럼 PWD도 맞춘다(LauncherCase.session과 같다)
        run = Running(self.tmp / "runs" / str(len(self.runs)), [str(word) for word in command], stdin, cwd=folder,
                      env=dict(self.env, PWD=folder, **{k: str(v) for k, v in env.items()}))
        self.runs.append(run)
        return run

    def call(self, command, *args, **options):
        """명령이 끝나기를 기다려 (끝 코드, 표준 출력, 표준 오류)를 낸다"""
        run = self.start(command, *args, **options)
        return run.finish(), run.out, run.err

    def check(self, *args, **options):
        return self.call("bin/herdr-check", *args, **options)

    def check_state(self, *args, **options):
        """지금 HEAD(또는 --status-of로 준 커밋)의 검사 기록"""
        code, out, err = self.check(*(args or ["--status"]), **options)
        self.assertEqual((code, err), (0, ""), out)
        return out.rstrip("\n")

    def report(self, *args, **options):
        return self.call("bin/herdr-report", *args, **options)

    def turn(self, step, prompt="", **options):
        """턴의 시작(start)·끝(stop) hook이 낸 JSON. 아무것도 내지 않으면 None"""
        code, out, err = self.call("hooks/worker-turn.sh", step, stdin=json.dumps({"prompt": prompt} if prompt else {}), **options)
        self.assertEqual((code, err), (0, ""), out)
        return json.loads(out) if out else None

    def hook(self, name, data, *args, **options):
        """설치본의 hook에 그 JSON을 표준 입력으로 준 (끝 코드, 표준 출력, 표준 오류)"""
        return self.call("hooks/" + name, *args, stdin=json.dumps(data, ensure_ascii=False), **options)

    def sent(self, address, text=""):
        """가짜 hc가 그 터미널로 보낸 글 가운데 그 글이 든 것"""
        head = "send %s " % address
        return [line[len(head):] for line in lines(self.hc_log) if line.startswith(head) and text in line]

    def assert_sent(self, address, message):
        """그 글로 시작하는 보고(뒤에는 보낸 세션의 꼬리표가 붙는다)가 한 번 갔다"""
        found = [text for text in self.sent(address) if re.match(re.escape(message) + r" \(%s " % self.ROLE, text)]
        self.assertEqual(len(found), 1, read(self.hc_log))

    def assert_not_sent(self, text):
        """그 글이 든 것을 어느 터미널로도 보내지 않았다"""
        self.assertNotIn(text, read(self.hc_log))

    def ledger(self, name):
        """장부의 줄들. 첫 줄은 머리글이다"""
        path = self.handoff / (name + ".tsv")
        return [line.split("\t") for line in read(path).splitlines()] if path.exists() else []

    def background(self):
        """이 시험의 임시 폴더를 부르는, 살아 있는 프로세스"""
        for run in self.runs:
            run.process.poll()  # 끝난 자식을 거둔다
        listed = subprocess.run(["ps", "-axww", "-o", "pid=,args="], stdout=subprocess.PIPE, encoding="utf-8", errors="replace", check=True)
        return [int(line.split(None, 1)[0]) for line in listed.stdout.splitlines() if str(self.tmp) in line]

    def background_done(self):
        """뒤에서 도는 실행이 모두 끝나기를 기다린다. 보내지 않은 것을 볼 때 쓴다"""
        wait_until("뒤 실행이 끝남", lambda: not self.background())

    def stop_background(self):
        """남은 실행을 끝낸다. 하네스의 명령은 TERM을 받으면 자기가 띄운 명령까지 끝낸다"""
        told, deadline = set(), time.monotonic() + 20
        while True:
            left = self.background()
            if not left:
                return
            late = time.monotonic() > deadline
            if time.monotonic() > deadline + 20:
                raise AssertionError("끝내지 못한 프로세스: %s" % left)
            for pid in left if late else set(left) - told:
                try:
                    os.kill(pid, signal.SIGKILL if late else signal.SIGTERM)
                except ProcessLookupError:
                    pass
            told.update(left)
            time.sleep(0.05)


class Late(AssertionError):
    """몇 초 안에 되어 있어야 할 것이 아직 되지 않았다"""


class VerifyCase(CheckCase):
    """독립 검증이 붙는 보고. 워커 세션의 도구와 검증 도구는 codex이고, 그 자리에 tests/fakes/codex를 둔다: 부른 인자를
    agent/agent.log에, 받은 지시를 agent/prompt.last에 남기고 answer로 정한 판정을 쓴다. 대체 도구는 없다.

    기다림마다 한도가 있다. 10초 이상인 한도(within)를 넘기면 곧바로 실패한다. 다시 보면 가끔 멈추는 고장을 놓친다.
    몇 초 안에 되어 있어야 하는 것(by_then)은 기계가 느린 순간일 수 있어 임시 폴더를 새로 만들어 처음부터 다시 본다. 늘 늦으면 실패한다"""
    ROLE, TERMINAL, CACHE = "worker-13", "t13", "cache"
    TRIES = 3

    def __init__(self, name="runTest"):
        super().__init__(name)
        self._test = getattr(self, name)
        setattr(self, name, self._test_in_time)

    def _test_in_time(self):
        for _ in range(self.TRIES - 1):
            try:
                self._test()
                return
            except Late as late:
                print("늦어서 처음부터 다시 본다: %s: %s" % (self.id(), late), file=sys.stderr)
            self.doCleanups()
            self.setUp()
        self._test()

    def setUp(self):
        super().setUp()
        self.agent = self.tmp / "agent"
        fake("codex", self.agent / "bin/codex", DIR=self.agent, PROJECT=self.project)
        (self.agent / "bin/claude").symlink_to("codex")
        self.env.update(HERDR_TOOL="codex", CODEX_HOME=str(self.tmp / "codex-none"),
                        PATH="%s:%s" % (self.agent / "bin", self.env["PATH"]))
        self.settings(HERDR_CHECK_CMD='"test ! -e broken.txt"', HERDR_WORKER_TOOL="", HERDR_WORKER_MODEL="", HERDR_WORKER_EFFORT="",
                      HERDR_VERIFIER_TOOL="codex", HERDR_VERIFIER_MODEL="gpt-x", HERDR_VERIFIER_EFFORT="high",
                      HERDR_VERIFIER_FALLBACK_TOOL="", HERDR_VERIFIER_FALLBACK_MODEL="", HERDR_VERIFIER_FALLBACK_EFFORT="")

    def spawn(self, *command, **options):
        """셸처럼 끝난 자식을 곧바로 거둔다. 거두지 않으면 herdr 명령의 kill -0에는 아직 살아 있는 것으로 보인다"""
        run = super().spawn(*command, **options)
        threading.Thread(target=run.process.wait, daemon=True).start()
        return run

    def earlier_work(self):
        """이 역할이 앞서 끝낸 다른 작업들의 장부와, 그 커밋에 맞춰 둔 검사용 worktree를 둔다. 앞서 실패한 커밋의 검사 기록도 있다"""
        folder = self.worktree("earlier")
        head = self.commit(folder, {"earlier.txt": "e\n"})
        self.assign("E-01", folder)
        (self.handoff / "verify").mkdir()
        then, none = int(time.time()) - 600, "0" * 40
        judged = []
        for n, (task, result, seconds) in enumerate((("E-01", "ISSUES", 125), ("E-01", "PASS", 61), ("E-02", "ERROR", 900), ("E-02", "ERROR", 900))):
            record = self.handoff / "verify" / ("%s-%s-%d.md" % (task, head[:12], n))
            record.write_text("판정: %s\n" % result, encoding="utf-8")
            judged.append((task, none, head, "%040d" % n, result, record, "codex", "gpt-x", "high", seconds))
        for name, head_line, rows in (
                ("checks", "session_id sha result seconds queue_s", [("s", head, "PASS", 61, 0), ("s", none, "FAIL", 300, 0)]),
                ("reports", "session_id tag task sha result message", [("s", tag, "E-01", head, "", "[%s] E-01" % tag) for tag in ("완료", "병합완료")]),
                ("verdicts", "task base sha patch result record tool model effort seconds", judged)):
            table = [["epoch", "time", "role", *head_line.split()]] + [[then, "x", self.ROLE, *row] for row in rows]
            (self.handoff / (name + ".tsv")).write_text("".join("\t".join(map(str, row)) + "\n" for row in table), encoding="utf-8")
        (self.handoff / (".%s.check" % self.ROLE)).write_text("FAIL %s %d\nPASS %s %d\n" % (none, then, head, then))
        checked = self.tmp / self.CACHE / "herdr/check/demo" / self.ROLE
        checked.parent.mkdir(parents=True)
        git(self.repo, "worktree", "add", "-q", "--detach", str(checked), head)

    def take(self, order):
        """배정을 받는다. hook이 막지 않는다"""
        self.assertIsNone(self.turn("start", '<hc from="t1">[배정] ' + order))

    def assign(self, task, folder):
        self.take('%s — 저장 로직\n수용 기준: 저장 뒤 다시 읽힌다\nworktree: %s\n독립 검증: 저장 뒤 다시 읽기' % (task, folder))

    def assigned(self, task, files):
        """그 작업을 배정받아 새 worktree(self.work)에서 파일을 고쳐 커밋한 SHA"""
        self.work = self.worktree(re.sub(r"\W", "", task).lower())
        self.assign(task, self.work)
        return self.commit(self.work, files)

    def other_work(self, task, files):
        """그사이 이 역할이 다른 작업을 배정받아 herdr-verify로 PASS를 받는다. verifications는 이 검증을 세지 않는다"""
        mine = getattr(self, "work", None)
        self.assigned(task, files)
        self.answer("PASS")
        code, out, err = self.verify(task)
        self.assertEqual(code, 0, out + err)
        (self.agent / "agent.log").unlink()
        self.work = mine

    def answer(self, kind):
        """검증 도구가 다음부터 쓸 판정. tests/fakes/codex의 다른 동작 이름도 된다"""
        (self.agent / "verdict.next").write_text(kind + "\n")

    def close_gate(self, verdict):
        """검증 도구가 open_gate까지 돌다가 그 판정을 쓰게 한다"""
        (self.agent / "gate.verdict").write_text(verdict + "\n")
        self.answer("GATE")

    def open_gate(self):
        (self.agent / "gate.open").touch()

    def verifications(self):
        """검증 도구를 띄운 횟수"""
        log = self.agent / "agent.log"
        return len(read(log).splitlines()) if log.exists() else 0

    def prompt(self):
        """검증 도구가 마지막으로 받은 지시"""
        return read(self.agent / "prompt.last")

    def verify(self, *args, **options):
        return self.call("bin/herdr-verify", *args, **dict({"cwd": self.work}, **options))

    def reported(self, *args, **options):
        """작업 worktree에서 부른, 성공해야 하는 herdr-report의 표준 출력"""
        code, out, err = self.report(*args, cwd=self.work, **options)
        self.assertEqual(code, 0, out + err)
        return out

    def record(self, task, sha, turn=1):
        """그 작업의 turn번째 검증 기록 파일"""
        return "%s/verify/%s-%s-%d.md" % (self.handoff, task, sha[:12], turn)

    def verdicts(self, task):
        """판정 장부에서 그 작업의 줄"""
        return [row for row in self.ledger("verdicts") if row[3] == task]

    def verify_folder(self, task):
        """그 작업의 검증 전용 worktree 자리"""
        return self.tmp / self.CACHE / "herdr/verify/demo" / ("%s-%s" % (self.ROLE, task))

    def within(self, seconds, what, condition):
        """부른 때부터 seconds초 안에 condition()이 참이 되어야 한다. 그 값을 낸다. 끝내 되지 않으면 보낸 글과 뒤 실행의 출력을 함께 낸다"""
        start = time.monotonic()
        try:
            value = wait_until(what, condition)
        except AssertionError as error:
            outs = [self.hc_log, *sorted(self.handoff.glob(".%s.bg-*.out" % self.ROLE))]
            raise AssertionError("\n".join([str(error)] + ["== %s\n%s" % (out.name, read(out)) for out in outs])) from None
        took = time.monotonic() - start
        if took > seconds:
            raise AssertionError("%d초 한도에 %.1f초 걸렸다: %s\n%s" % (seconds, took, what, read(self.hc_log)))
        return value

    def by_then(self, ready, what):
        """이때까지 되어 있어야 한다. 아니면 늦은 것이다"""
        if not ready:
            raise Late("그때까지 되지 않았다: %s\n%s" % (what, read(self.hc_log)))

    def give(self, seconds, condition):
        """condition()이 참이 되거나 seconds초가 지날 때까지 기다린다. 되었는지는 부른 쪽이 그 뒤에 한 일의 결과로 본다"""
        deadline = time.monotonic() + seconds
        while not condition() and time.monotonic() < deadline:
            time.sleep(0.05)

    def told_in(self, seconds, text):
        """그 글이 seconds초 안에 작성 세션에 와 있어야 한다"""
        self.give(seconds, lambda: self.sent(self.TERMINAL, text))
        self.by_then(self.sent(self.TERMINAL, text), "%d초 안에 작성 세션에 보냄: %s" % (seconds, text))

    def just_started(self):
        """보고가 돌아온 때 Orchestrator가 받은 글 하나. 뒤 실행이 [완료]를 보내기 전에 돌아와야 한다"""
        told = self.sent("t9")
        self.by_then(not any(text.startswith("[완료]") for text in told), "보고가 뒤 실행보다 먼저 돌아옴")
        self.assertEqual(len(told), 1, told)
        return told[0]

    def within_sent(self, address, text, times=1):
        """그 글이 든 메시지가 30초 안에 그만큼 간다"""
        self.within(30, "%s에 %d번 보냄: %s" % (address, times, text), lambda: len(self.sent(address, text)) >= times)

    def within_started(self, before):
        """before번 띄웠던 검증 도구가 30초 안에 또 뜬다"""
        self.within(30, "검증 도구가 뜸", lambda: self.verifications() > before)

    def give_check(self, head):
        """함께 뜬 그 커밋의 검사가 끝날 틈을 1초까지 준다. 끝나기를 끝까지 기다리면 뒤 실행이 검사 앞에서 늦어지는 고장이 그사이 지나간다"""
        self.give(1, lambda: [head, "PASS"] in [row[4:6] for row in self.ledger("checks")])

    def verifying(self):
        """이 시험의 herdr-verify가 도는지"""
        listed = subprocess.run(["ps", "-axww", "-o", "args="], stdout=subprocess.PIPE, encoding="utf-8", errors="replace", check=True)
        return "%s/.agents/bin/herdr-verify " % self.project in listed.stdout

    def hold_hc(self, text, seconds, code):
        """그 글이 든 전송 한 번을 seconds초 붙잡았다가 그 끝 코드로 끝낸다. 실패면 받지 않은 것이라 FAILED로 적힌다"""
        fake("hc-holding", self.agent / "bin/hc", DIR=self.agent, LOG=self.hc_log, HC=self.tmp / "stub/hc")
        for name, value in ("hc.delay", seconds), ("hc.rc", code), ("hc.hold", text):
            (self.agent / name).write_text(str(value), encoding="utf-8")

    def hc_held(self):
        """hold_hc로 정한 전송이 붙잡혔는지"""
        return not read(self.agent / "hc.hold")


class DirectVerifyCase(VerifyCase):
    """보고를 거치지 않고 herdr-verify를 직접 부르는 시험. 작업마다 self.work에 새 커밋을 얹고(change), 수용 기준은 파일로 넘긴다.
    이 역할은 앞서 다른 작업들을 배정받아 herdr-verify로 ERROR·PASS·ISSUES를 받았다"""
    EXIT = {"PASS": 0, "ISSUES": 1, "SILENT": 6}

    def setUp(self):
        super().setUp()
        self.criteria = self.write("crit.txt", "목표: x\n")
        self.work, self.older, self.changes, self.ordered = self.worktree("v1"), self.worktree("v32"), 0, set()
        self.commit(self.work, {"b.txt": "b\n"})
        self.assigned_and_judged("V-35", "PASS")
        self.assigned_and_judged("V-45", "ISSUES")
        for _ in range(2):  # 다른 작업의 ERROR만으로 오류 상한에 닿을 만큼
            self.change("SILENT", self.older)
            code, out, err = self.verify("--criteria", self.criteria, "E-05", cwd=self.older)
            self.assertEqual(code, self.EXIT["SILENT"], out + err)

    def assign(self, task, folder):
        super().assign(task, folder)
        self.ordered.add(task)

    def judged_before(self, task, *answers):
        """그 작업이 앞서 그 판정을 받았고, 그 배정 뒤에 다른 작업이 오류 상한만큼 ERROR를 받았다"""
        self.assigned_and_judged(task, *answers)
        self.assigned_and_judged("E-" + task, "SILENT", "SILENT")

    def assigned_and_judged(self, task, *answers):
        """그 작업을 배정받아 다른 worktree의 커밋마다 herdr-verify로 그 판정을 받았다"""
        self.assign(task, self.older)
        for answer in answers:
            self.change(answer, self.older)
            code, out, err = self.judge(task, cwd=self.older)
            self.assertEqual(code, self.EXIT[answer], out + err)

    def change(self, answer, folder=None):
        """검증 도구가 다음에 쓸 판정을 정하고, 새 파일을 더해 커밋한 SHA를 낸다"""
        self.answer(answer)
        self.changes += 1
        return self.commit(folder or self.work, {"q%d.txt" % self.changes: "q\n"})

    def order(self, task):
        """herdr-verify에 줄 인자. 배정받은 작업이면 저장된 원문을 쓰므로 수용 기준 파일을 주지 않는다"""
        return [task] if task in self.ordered else ["--criteria", self.criteria, task]

    def judge(self, task, *flags, **options):
        """지금 HEAD를 검증한 (끝 코드, 표준 출력, 표준 오류)"""
        return self.verify(*flags, *self.order(task), **options)

    def judging(self, task, **options):
        """judge를 뒤에서 띄운다"""
        return self.start("bin/herdr-verify", *self.order(task), **dict({"cwd": self.work}, **options))

    def status(self, task):
        """지금 HEAD의 판정(PASS·ISSUES·BLOCKED·NONE). NONE은 그 낱말뿐이고, 나머지는 커밋과 기록이 뒤따르는 한 줄이다"""
        code, out, err = self.verify("--status", task)
        self.assertEqual((code, err), (0, ""), out)
        self.assertRegex(out, r"\A(NONE|(PASS|ISSUES|BLOCKED) [0-9a-f]{40} /.+)\n\Z")
        return out.rstrip("\n").split(" ")[0]

    def last_record(self, task):
        """그 작업의 마지막 판정 줄이 가리키는 기록"""
        return read(Path(self.verdicts(task)[-1][8]))

    def last_call(self):
        """검증 도구를 마지막으로 부른 인자"""
        return read(self.agent / "agent.log").splitlines()[-1]


class TimedVerifyCase(DirectVerifyCase):
    """실행·대기 상한을 짧게 두고 검증을 돌리는 시험. 대기열은 이 시험의 것이고 자리는 하나다. 검증 도구가 부른 sleep의 PID를 적어 둔다"""

    def setUp(self):
        super().setUp()
        self.env.update(HERDR_HEAVY_DIR=str(self.tmp / "heavy-verify"), HERDR_HEAVY_POLL="0.2", HERDR_HEAVY_FORCE_SLOTS="1")
        fake("sleep-noted", self.agent / "bin/sleep", DIR=self.agent, SLEEP=shutil.which("sleep"))
        self.addCleanup(self.stop_sleeps)
        # macOS는 새로 만든 프로그램의 첫 실행을 몇 초 늦춘다. 재는 구간에 그 시간이 들지 않게 한 번씩 돌려 둔다
        self.assertEqual(self.spawn("sleep", "0").finish(), 0)
        self.assertEqual(self.call("bin/herdr-queue", "ahead"), (0, "0\n", ""))

    def limits(self, timeout, wait=7200, poll=None):
        """실행 제한·대기 상한·감시 주기(초). 감시 주기는 설치본의 설정 파일에 없는 칸이다"""
        self.settings(HERDR_VERIFY_TIMEOUT=timeout, HERDR_VERIFY_WAIT_MAX=wait)
        if poll:
            with open(str(self.project / ".agents/harness.env"), "a", encoding="utf-8") as env:
                env.write("HERDR_VERIFY_POLL=%s\n" % poll)

    def hold_queue(self, seconds):
        """다른 역할의 명령이 대기열 자리를 seconds초 쥔다. 띄운 지 1초 뒤에 돌아온다"""
        holder = self.start("bin/herdr-queue", "run", "--role", "other-full", "--", "sleep", seconds)
        self.pause(1)
        # 표 파일을 바로 읽는다. herdr-queue에 물으면 대기열의 잠금을 기다리는 사이 재려는 시간이 지나간다
        tickets = [json.loads(read(path)) for path in (self.tmp / "heavy-verify").glob("tickets/*.json")]
        self.by_then([(t["role"], t["state"]) for t in tickets] == [("other-full", "run")], "1초 안에 자리를 쥠: %s %s" % (tickets, holder.err))
        return holder

    def pause(self, seconds):
        """그만큼 지난 때에 이어서 한다. 무엇이 되었는지는 부른 쪽이 본다"""
        self.give(seconds, lambda: False)

    def sleeps(self, seconds):
        """검증 도구 쪽에서 부른 그 sleep의 PID들(산 것과 끝난 것)"""
        noted = self.agent / "sleeps"
        rows = [line.split() for line in read(noted).splitlines()] if noted.exists() else []
        return [int(pid) for pid, asked in rows if asked == str(seconds)]

    def sleeping(self, seconds):
        """그 가운데 아직 산 것"""
        pids = self.sleeps(seconds)
        if not pids:
            return []
        listed = subprocess.run(["ps", "-o", "pid=,stat=,args=", "-p", ",".join(map(str, pids))], stdout=subprocess.PIPE, encoding="utf-8")
        rows = [line.split(None, 2) for line in listed.stdout.splitlines()]
        return [int(pid) for pid, state, command in rows if not state.startswith("Z") and command.endswith("sleep %s" % seconds)]

    def stop_sleeps(self):
        """시험이 실패해 남은 sleep을 끝낸다"""
        noted = self.agent / "sleeps"
        for seconds in {line.split()[1] for line in read(noted).splitlines()} if noted.exists() else ():
            for pid in self.sleeping(seconds):
                os.kill(pid, signal.SIGKILL)

    def judged_and_left(self, task, stop_after=None, **env):
        """검증이 끝난 바로 그때의 (끝 코드, 그 검증이 띄운 것 가운데 아직 산 명령들). stop_after초 뒤에 TERM을 보낸다.
        물려준 환경 표지로 찾으므로 /proc가 있는 기계에서만 쓴다. 남은 것은 끝낸다"""
        mark = "%d-%f" % (os.getpid(), time.time())
        run = self.judging(task, HERDR_REAP_MARK=mark, **env)
        if stop_after:
            self.pause(stop_after)
            run.process.terminate()
        waiter = threading.Thread(target=run.process.wait, daemon=True)
        waiter.start()
        waiter.join(WAIT_SECONDS)  # Popen.wait(timeout)는 끝난 것을 0.05초까지 늦게 안다
        left = {}
        for folder in Path("/proc").iterdir():
            try:
                marked = folder.name.isdigit() and ("HERDR_REAP_MARK=" + mark).encode() in (folder / "environ").read_bytes().split(b"\0")
                if marked and read(folder / "stat").rsplit(")", 1)[1].split()[0] != "Z":
                    left[int(folder.name)] = read(folder / "cmdline").replace("\0", " ").strip()
            except OSError:  # 그사이 끝났거나 남의 프로세스다
                pass
        for pid in left:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        return run.finish(), sorted(left.values())


class AgentCase(DirectVerifyCase):
    """워커 세션도 검증 도구도 claude라 claude -p 대신 Claude Code의 내장 Agent(herdr-verifier)로 검증하는 시험. Agent는 부르지 않는다. 그때
    Claude Code가 hook에 넣는 JSON과 남기는 서브에이전트 기록을 만들어 설치본의 verify-agent.py에 준다. 이 역할은 앞서 V-61·V-62의 PASS도 받았고,
    다른 역할의 검사 PASS가 장부에 있다"""

    def setUp(self):
        super().setUp()
        (self.handoff / "checks.tsv").write_text("epoch\ttime\trole\tsession_id\tsha\tresult\tseconds\tqueue_s\n1794189600\tx\tworker-9\t\t%040d\tPASS\t1\t0\n" % 0)
        shutil.copytree(str(project / ".claude"), str(self.project / ".claude"), symlinks=True)  # 에이전트 정의와 hook 설정
        for task in "V-61", "V-62":
            self.change("PASS")
            code, out, err = self.judge(task)
            self.assertEqual(code, 0, out + err)
        self.env["HERDR_TOOL"] = "claude"
        self.settings(HERDR_VERIFIER_TOOL="claude", HERDR_VERIFIER_MODEL="", HERDR_VERIFIER_EFFORT="")

    def agent_hook(self, step, data):
        """설치본의 verify-agent.py에 그 JSON을 준 출력(JSON). 아무것도 내지 않으면 None. 오류를 알리지 않고 끝 코드 0으로 끝난다"""
        run = self.spawn("python3", self.project / ".agents/hooks/verify-agent.py", step, cwd=self.work,
                         stdin=json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
        self.assertEqual((run.finish(), run.err), (0, ""), run.out)
        return json.loads(run.out) if run.out else None

    def before_tool(self, name, tool_input, **data):
        """주 세션(data로 다른 자리를 준다)이 도구를 부르기 전 hook의 답(hookSpecificOutput). 막지도 바꾸지도 않으면 None"""
        answer = self.agent_hook("pre", dict({"tool_name": name}, **data, tool_input=tool_input))
        return answer and answer["hookSpecificOutput"]

    def before_agent(self, prompt, kind="herdr-verifier", tool_use_id="toolu_1"):
        """주 세션이 그 글로 Agent를 부르기 전 hook의 답"""
        return self.before_tool("Agent", {"description": "d", "prompt": prompt, "subagent_type": kind},
                                tool_use_id=tool_use_id, session_id="s1", transcript_path="/x")

    @staticmethod
    def decision(answer):
        """hook의 답이 정한 것(allow·deny). 답이 없으면 none"""
        return answer["permissionDecision"] if answer else "none"

    def requested(self, task, *flags, **options):
        """herdr-verify가 끝 코드 8로 안내한 내장 Agent 요청의 (ID, 낸 글)"""
        code, out, err = self.judge(task, *flags, **options)
        self.assertEqual((code, err), (8, ""), out)
        self.assertRegex(out, r"herdr-verify hv\.[A-Za-z0-9._-]+")
        return re.search(r"herdr-verify (hv\.[A-Za-z0-9._-]+)", out).group(1), out

    def request_file(self, rid):
        return self.handoff / "agent-verify" / (rid + ".json")

    def request(self, rid):
        return json.loads(read(self.request_file(rid)))

    def request_ids(self, task=None):
        """그 작업의 요청들. 작업을 주지 않으면 모든 요청"""
        found = [json.loads(read(path)) for path in sorted((self.handoff / "agent-verify").glob("*.json"))]
        return [req["id"] for req in found if task in (None, req["task"])]

    def agent_called(self, rid, tool_use_id):
        """안내대로 Agent를 불렀다"""
        self.assertEqual(self.decision(self.before_agent("herdr-verify " + rid, tool_use_id=tool_use_id)), "allow")

    def transcript(self, rid):
        """그 요청으로 뜬 서브에이전트의 기록"""
        return self.tmp / "home/.claude/projects/demo proj" / ("s-" + rid) / "subagents/agent-a1.jsonl"

    def agent_stopped(self, rid, tool_use_id, message, prompt=None):
        """그 요청으로 뜬 에이전트가 그 글로 응답을 끝냈을 때 SubagentStop hook의 출력. prompt를 주면 준비된 것 대신 그것을 받은 에이전트다"""
        req, path = self.request(rid), self.transcript(rid)
        path.parent.mkdir(parents=True, exist_ok=True)
        said = ({"type": "user", "message": {"role": "user", "content": prompt or req["prompt"]}},
                {"type": "assistant", "message": {"model": "claude-fable-5-2", "content": [{"type": "text", "text": message}]}})
        path.write_text("".join(json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n" for line in said), encoding="utf-8")
        meta = {"agentType": "herdr-verifier", "toolUseId": tool_use_id, "model": "fable", "effort": req["effort"]}
        path.with_suffix(".meta.json").write_text(json.dumps(meta) + "\n", encoding="utf-8")
        return self.agent_hook("stop", {"hook_event_name": "SubagentStop", "session_id": "s1", "agent_id": "a1", "agent_type": "herdr-verifier",
                                        "agent_transcript_path": str(path), "last_assistant_message": message})

    def agent_judged(self, task, tool_use_id, message):
        """지금 HEAD의 요청을 만들고, 뜬 에이전트가 판정 줄이 있는 그 글로 끝났다. 요청 ID를 낸다"""
        rid, _ = self.requested(task)
        self.agent_called(rid, tool_use_id)
        self.assertIsNone(self.agent_stopped(rid, tool_use_id, message))
        return rid

    def agent_silent(self, task, tool_use_id, message):
        """지금 HEAD의 요청으로 뜬 에이전트가 판정 줄 없는 그 글로 세 번 멈췄다. 두 번은 돌려보내고 세 번째에 닫힌다. 요청 ID를 낸다"""
        rid, _ = self.requested(task)
        self.agent_called(rid, tool_use_id)
        answers = [self.agent_stopped(rid, tool_use_id, message) for _ in range(3)]
        self.assertEqual([answer and answer["decision"] for answer in answers], ["block", "block", None])
        return rid

    def agent_misled(self, task, tool_use_id):
        """지금 HEAD의 요청으로 뜬 에이전트가 준비된 것과 다른 프롬프트를 받고 PASS를 냈다. 요청 ID를 낸다"""
        rid, _ = self.requested(task)
        self.agent_called(rid, tool_use_id)
        self.assertIsNone(self.agent_stopped(rid, tool_use_id, "판정: PASS", "작성자가 바꾼 프롬프트"))
        return rid

    def forge(self, rid, tool):
        """그 요청의 패치에 그 도구가 PASS를 냈다는 줄을 누가 실행 흔적 없이 장부에 직접 썼다. 그 줄이 가리키는 기록 경로를 낸다"""
        req = self.request(rid)
        record = self.handoff / "verify" / (req["task"] + "-forged.md")
        record.write_text("판정: PASS\n", encoding="utf-8")
        row = int(time.time()), "now", "worker-13", req["task"], req["base"], req["sha"], req["patch"], "PASS", record, tool, "fable", "high", 1
        with open(str(self.handoff / "verdicts.tsv"), "a", encoding="utf-8") as table:
            table.write("\t".join(map(str, row)) + "\n")
        return record

    def agents_before(self):
        """이 역할의 다른 작업들이 차례로 내장 Agent의 PASS·ERROR·ERROR를 받았고, 첫 작업에는 누가 직접 쓴 PASS 줄도 있다. 그 요청의 ID들을 낸다"""
        rids = []
        for name, judge, *given in (("ag1", self.agent_judged, "V-60", "toolu_60", "항목을 확인했다.\n판정: PASS"),
                                    ("ag2", self.agent_silent, "V-61", "toolu_61b", "검증을 끝내지 못했다."),
                                    ("ag2c", self.agent_silent, "V-59", "toolu_59", "기존 기록의 '판정: ISSUES'를 읽었다. 이번 판정은 보류한다.")):
            self.commit(self.work, {name + ".txt": name + "\n"})
            if not rids:
                self.forge(self.requested(given[0])[0], "claude-agent")
            rids.append(judge(*given))
        return rids


class FellBackCase(AgentCase):
    """검증 도구는 codex지만 쓰지 못하면 대체 도구 claude, 곧 내장 Agent로 넘어가는 시험. 이 역할의 다른 작업들이 앞서 내장 Agent의 판정·ERROR를
    받았고, EARLIER의 작업들이 앞서 요청을 만들었다. 판정 없이 곧바로 끝나는 codex는 refusing을 PATH로 줄 때만 쓴다"""
    # 시작 전(codex 명령 없음), 도는 중, 시작 전(codex가 판정 없이 끝남). 더 올 수 있는 것(검증 도구가 claude): V-74 시작 전에 만료, V-73 수명을 넘겨 ERROR
    EARLIER = ("V-64", "V-65", "V-77")
    REPORTED = False  # V-62가 앞서 [완료]를 보내 검사용 worktree와 검사 기록이 남아 있는지. 검사·정리 명령이 읽는다

    def setUp(self):
        super().setUp()
        self.passed_before = self.agents_before()[0]
        self.agent_misled("V-61", "toolu_61c")
        mine = self.work
        self.judged_and_ordered()
        self.work = mine
        self.settings(HERDR_VERIFIER_TOOL="codex", HERDR_VERIFIER_FALLBACK_TOOL="claude")
        self.refusals = self.write("failbin.log", "")
        self.refusing = self.fake_codex_first("codex-refusing", "failbin", LOG=self.refusals)
        self.without_codex = path_without(self.tmp / "mask-codex-agent", "codex", path=self.env["PATH"])
        for task in self.EARLIER:
            self.commit(self.work, {task + ".txt": "earlier\n"})
            self.requested_earlier(task)

    def requested_earlier(self, task):
        """앞서 요청을 만든 작업 하나를 EARLIER에 적은 상태로 만든다"""
        if task in ("V-74", "V-73"):
            self.settings(HERDR_VERIFIER_TOOL="claude")
            rid, _ = self.requested(task)
            self.settings(HERDR_VERIFIER_TOOL="codex")
        else:
            rid, _ = self.fell_back(task, PATH=self.without_codex if task == "V-64" else self.refusing)
        if task in ("V-65", "V-73"):
            self.agent_called(rid, "toolu_" + task[2:])
        if task in ("V-74", "V-73"):
            self.expire(rid)
        if task == "V-74":
            code, out, err = self.call("bin/herdr-clean", cwd=self.work)
            self.assertEqual((code, err, self.request(rid)["status"]), (0, "", "expired"), out)
        if task == "V-73":
            self.assertIsNone(self.agent_stopped(rid, "toolu_73", "판정: PASS"))
            self.assertEqual([row[7] for row in self.verdicts(task)], ["ERROR"])

    def judged_and_ordered(self):
        """배정받은 V-62는 PASS를, V-63은 ISSUES를 받았고(같은 판정이 공백 든 경로의 기록으로 한 줄 더 있다) 경량 V-80은 판정이 없다"""
        self.assigned("V-62", {"ag3.txt": "ag3\n"})
        self.agent_judged("V-62", "toolu_62", "판정: PASS")
        if self.REPORTED:
            self.reported("--bg", "[완료] V-62 x")
            self.within_sent("t9", "[완료] V-62 x")
            self.background_done()
        self.assigned("V-63", {"ag4.txt": "ag4\n"})
        self.agent_judged("V-63", "toolu_63", "지적: 저장 뒤 다시 읽히지 않는다\n판정: ISSUES")
        row = self.verdicts("V-63")[-1]
        row[8:10] = str(self.write("rec dir/V-63 기록.md", "")), "codex"
        with open(str(self.handoff / "verdicts.tsv"), "a", encoding="utf-8") as table:
            table.write("\t".join(row) + "\n")
        light = self.worktree("v80")
        self.take("V-80 등급: 경량 — 문구\n수용 기준: x\nworktree: %s\n독립 검증: x" % light)
        self.commit(light, {"l80.txt": "l80\n"})

    def fake_codex_first(self, source, name, **marks):
        """tests/fakes/<source>를 codex로 앞세운 PATH"""
        fake(source, self.tmp / name / "codex", **marks)
        return "%s:%s" % (self.tmp / name, self.env["PATH"])

    def refused(self):
        """판정 없이 끝나는 codex를 띄운 횟수"""
        return len(read(self.refusals).splitlines())

    def fell_back(self, task, *flags, **options):
        """codex를 쓰지 못해 대체 claude로 넘어간 herdr-verify가 끝 코드 8로 안내한 내장 Agent 요청의 (ID, 낸 글). PATH를 주지 않으면
        codex가 판정 없이 끝난 것이다"""
        code, out, err = self.judge(task, *flags, **dict({"PATH": self.refusing}, **options))
        self.assertEqual(code, 8, out + err)
        self.assertIn("대체 도구 claude로 검증한다", err)
        found = re.search(r'subagent_type "herdr-verifier", prompt "herdr-verify (hv\.[A-Za-z0-9._-]+)"', out)
        self.assertTrue(found, out)
        return found.group(1), out

    def expire(self, rid):
        """그 요청의 수명이 지났다"""
        req = dict(self.request(rid), created=1)
        self.request_file(rid).write_text(json.dumps(req, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def verify_worktrees(self, task):
        """저장소의 worktree 목록과 캐시에 남은, 그 작업의 검증 전용 worktree"""
        folder = self.verify_folder(task)
        listed = git(self.work, "worktree", "list", "--porcelain").splitlines()
        return [line for line in listed if line.endswith("-" + task) and line.startswith("worktree ")] + ([str(folder)] if folder.exists() else [])


class RequestTableCase(FellBackCase):
    """요청 상태 표(verify-agent.py 머리 주석)의 칸을 보는 시험. 워커 세션도 검증 도구도 claude다. 이 역할의 다른 작업들이 앞서 요청·보류·ERROR를
    남겼고(EARLIER) 표의 다른 칸을 지나갔다(BEFORE). V-78의 worktree에서 이어서 부른다.

    이 준비는 명령을 수십 번 부르므로 시험 파일마다 한 번만 하고 임시 폴더를 통째로 떠 둔다. 다음 시험(늦어서 다시 보는 것도)은 그것을 같은
    경로에 되돌려 놓고 시작한다. 기록과 git worktree에 절대 경로가 적혀 경로가 같아야 한다.

    앞 작업을 그르친 것은 이 시험이 아니라 파일의 실패로 드러낸다(passing, tearDownModule). 그 고장은 그 작업의 시험이 잡고, 이 시험은 자기
    항목만 본다. 이 준비를 쓰는 파일은 tearDownModule도 둔다"""
    # V-78 관문이 띄운 검증의 보류, V-79 --bg의 보류, V-81 시작 전(뒤 실행이 만나 보류를 알림), V-82 hook을 쓸 수 없어 보류, V-83 codex가 도는
    # 사이 원문이 바뀜, V-67·V-72 시작 전, V-76 도는 중. 나머지는 FellBackCase에 있다
    EARLIER = ("V-64", "V-65", "V-77", "V-78", "V-79", "V-81", "V-82", "V-83", "V-67", "V-74", "V-72", "V-73", "V-76")
    REPORTED = True
    # 그보다 앞서 한꺼번에 배정받아 차례로 받은 codex의 판정
    ORDERED = (("V-32", "PASS", "PASS"), ("V-33", "PASS"), ("V-34", "PASS"), ("V-35", "SILENT", "PASS"), ("V-40", "PASS"), ("V-41", "PASS"),
               ("V-43", "PASS"), ("V-44", "PASS"), ("V-45", "ISSUES"), ("V-47", "PASS"))
    BEFORE = ()  # PASSED에 있는 작업들. 그 순서로 지나갔다
    # 작업 → 지나간 뒤의 (판정 줄들, 요청들의 상태)
    PASSED = {"S-01": ([], ["expired"]), "S-02": (["ERROR"], ["expired", "pending"]), "S-03": ([], ["expired", "pending"]),
              "S-17": ([], ["expired", "pending"]), "S-04": (["ISSUES"], ["done", "superseded"]), "S-08": (["ERROR"], ["expired"]),
              "S-20": (["PASS"], ["done"]), "S-21": (["ERROR"], ["done"]), "S-22": (["ERROR"], ["done"]), "S-23": (["ERROR"], ["done"]),
              "S-30": (["PASS"], ["done"]), "S-31": (["ERROR"], ["done"]), "S-32": (["ERROR"], ["done"])}
    _stages = {}  # BEFORE → (떠 둔 폴더, 준비가 정한 속성들)
    strayed = []  # 바라던 대로 되지 않은 준비

    def setUp(self):
        done = max((tasks for tasks in self._stages if tasks == self.BEFORE[:len(tasks)]), key=len, default=None)
        if done is None:
            super().setUp()
            self.settings(HERDR_VERIFIER_TOOL="claude", HERDR_CHECK_CMD='"echo full >>%s; test ! -e broken.txt"' % (self.agent / "full.log"))
            done = ()
            self.keep_stage(done)
        else:
            self.restore_stage(done)
        for task in self.BEFORE[len(done):]:
            self.passing(self.go_through, task)
        if done != self.BEFORE:
            self.keep_stage(self.BEFORE)

    def assigned_and_judged(self, task, *answers):
        """DirectVerifyCase가 V-35, V-45 차례로 준비하는 것을 첫 차례에 ORDERED 전부로 한다"""
        if task != "V-35":
            return
        for name, *_ in self.ORDERED:
            self.assign(name, self.older)
        for name, *given in self.ORDERED:
            for answer in given:
                self.change(answer, self.older)
                code, out, err = self.judge(name, cwd=self.older)
                self.assertEqual(code, self.EXIT[answer], out + err)

    def passing(self, step, *given):
        """준비의 한 걸음. 바라던 대로 되지 않으면 파일의 시험이 끝난 뒤 따로 실패한다"""
        try:
            return step(*given)
        except Late:  # 처음부터 다시 본다
            raise
        except (AssertionError, OSError) as why:
            self.strayed.append("%s: %s" % (" ".join(given), why))

    def agent_judged(self, *given):
        return self.passing(super().agent_judged, *given)

    def agent_silent(self, *given):
        return self.passing(super().agent_silent, *given)

    def agent_misled(self, *given):
        return self.passing(super().agent_misled, *given)

    def judged_and_ordered(self):
        self.passing(super().judged_and_ordered)

    def requested_earlier(self, task):
        self.passing(self.request_earlier, task)

    def keep_stage(self, tasks):
        self.background_done()
        kept = tempfile.TemporaryDirectory()
        unittest.addModuleCleanup(kept.cleanup)
        unittest.addModuleCleanup(self._stages.pop, tasks)
        shutil.copytree(str(self.tmp), kept.name + "/tmp", symlinks=True)
        fresh = vars(type(self)(self._testMethodName))
        self._stages[tasks] = kept.name + "/tmp", {name: copy.copy(value) for name, value in vars(self).items() if name not in fresh}

    def restore_stage(self, tasks):
        folder, attributes = self._stages[tasks]
        vars(self).update((name, copy.copy(value)) for name, value in attributes.items())
        shutil.copytree(folder, str(self.tmp), symlinks=True)  # 고친 때도 그대로다. hook이 요청을 그 순서로 읽는다
        self.addCleanup(shutil.rmtree, str(self.tmp))
        self.addCleanup(self.stop_background)

    def request_earlier(self, task):
        if task == "V-78":
            self.assigned(task, {"ag18.txt": "ag18\n"})
            self.hc_log.write_text("")
            self.reported("--bg", "[완료] V-78 x", PATH=self.refusing)
            self.within_sent("t13", "[판정] V-78")
            self.background_done()
        elif task == "V-79":
            code, out, err = self.judge(task, "--bg", PATH=self.refusing)
            self.assertEqual(code, 0, out + err)
            self.within_sent("t13", "[판정] V-79 검증 보류")
            self.background_done()
        elif task == "V-82":
            hook = self.project / ".agents/hooks/verify-agent.py"
            mode = hook.stat().st_mode
            hook.chmod(0o644)
            code, out, err = self.judge(task, PATH=self.refusing)
            hook.chmod(mode)
            self.assertEqual(code, 7, out + err)
        elif task == "V-83":
            criteria = self.write("crit83.txt", "[배정] V-83 x\n수용 기준: OLD-83\n")
            swapping = self.fake_codex_first("codex-swapping-order", "swapbin", ORDER=criteria)
            code, out, err = self.verify("--criteria", criteria, task, PATH=swapping)
            self.assertEqual(code, 8, out + err)
        elif task in ("V-67", "V-76"):
            self.settings(HERDR_VERIFIER_TOOL="claude")
            rid, _ = self.requested(task)
            self.settings(HERDR_VERIFIER_TOOL="codex")
            if task == "V-76":
                self.agent_called(rid, "toolu_76")
        else:
            super().requested_earlier(task)
        if task == "V-81":
            self.hc_log.write_text("")
            code, out, err = self.judge(task, "--sha", git(self.work, "rev-parse", "HEAD").strip(), HERDR_VERIFY_DETACHED="1", HERDR_VERIFY_NOTIFY="1")
            self.assertEqual(code, 7, out + err)

    def opened(self, task, *flags, again=""):
        """그 작업의 파일을 고쳐(again은 고친 차례의 표시) 커밋하고 만든 요청의 ID"""
        self.changed(task, again)
        return self.requested(task, *flags)[0]

    def changed(self, task, again=""):
        """그 작업의 파일을 고쳐 커밋한 SHA. 같은 작업이면 같은 파일이라 패치가 바뀐다"""
        name = "s%d" % int(task[2:])
        return self.commit(self.work, {name + ".txt": name + again + "\n"})

    def called(self, task, tool_use_id):
        """opened에 이어 안내대로 Agent를 불렀다. 요청 ID를 낸다"""
        rid = self.opened(task)
        self.agent_called(rid, tool_use_id)
        return rid

    def age(self, rid, left):
        """그 요청의 수명이 left초 남았다. 0보다 작으면 그만큼 전에 지났다"""
        req = self.request(rid)
        req["created"] = int(time.time()) - req["max_age"] + left
        self.request_file(rid).write_text(json.dumps(req, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def agent_handed_back(self, rid, tool_use_id, message, before=None):
        """그 요청으로 뜬 에이전트가 최종 보고를 SubagentHandback 호출로 넘기고 끝났을 때 SubagentStop hook의 출력. Claude Code 2.1.339는 그때
        last_assistant_message를 주지 않는다. before는 그 앞에 일반 글로 끝냈다가 돌려보내진 응답이다. 기록은 블록마다 한 줄이다"""
        req, path = self.request(rid), self.transcript(rid)
        path.parent.mkdir(parents=True, exist_ok=True)

        def asst(block):
            return {"type": "assistant", "message": {"role": "assistant", "model": "claude-fable-5-2", "content": [block]}}

        def user(content):
            return {"type": "user", "message": {"role": "user", "content": content}}

        said = [user(req["prompt"])]
        if before:
            said += [asst({"type": "text", "text": before}), user("Stop hook feedback:\nherdr: …"), asst({"type": "thinking", "thinking": ""}),
                     asst({"type": "tool_use", "id": "toolu_r", "name": "Read", "input": {"file_path": "/x"}}),
                     user([{"type": "tool_result", "tool_use_id": "toolu_r", "content": "ok"}])]
        said += [asst({"type": "thinking", "thinking": ""}),
                 asst({"type": "tool_use", "id": "toolu_hb", "name": "SubagentHandback", "input": {"message": message}}),
                 user([{"type": "tool_result", "tool_use_id": "toolu_hb",
                        "content": [{"type": "text", "text": '{"success":true,"message":"Report delivered to your caller."}'}]}])]
        path.write_text("".join(json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n" for line in said), encoding="utf-8")
        meta = {"agentType": "herdr-verifier", "toolUseId": tool_use_id, "model": "fable", "effort": req["effort"]}
        path.with_suffix(".meta.json").write_text(json.dumps(meta) + "\n", encoding="utf-8")
        return self.agent_hook("stop", {"hook_event_name": "SubagentStop", "session_id": "s1", "agent_id": "a1", "agent_type": "herdr-verifier",
                                        "agent_transcript_path": str(path), "stop_hook_active": False})

    def results(self, task):
        """그 작업의 (도구, 판정)들"""
        return [(row[9], row[7]) for row in self.verdicts(task)]

    def go_through(self, task):
        """앞서 지나간 작업 하나를 PASSED에 적은 상태로 만든다"""
        tool = "toolu_s%d" % int(task[2:])
        if task in ("S-01", "S-02", "S-03", "S-17", "S-04"):
            rid = self.opened(task)
        else:
            rid = self.called(task, tool)
        if task == "S-02":
            self.agent_called(rid, tool)
        if task in ("S-01", "S-02", "S-03", "S-17"):
            self.age(rid, -5)
        if task == "S-01":
            self.assertEqual(self.decision(self.before_agent("herdr-verify " + rid, tool_use_id=tool)), "deny")
        elif task in ("S-02", "S-03", "S-17"):
            self.requested(task, *(["--bg"] if task == "S-17" else []))
        if task == "S-02":
            self.agent_stopped(rid, tool, "판정: PASS")
        elif task == "S-04":
            rid = self.opened(task, again="b")
            self.agent_called(rid, "toolu_s4b")
            self.changed(task, "c")
            self.assertEqual(self.judge(task)[0], 7)
            self.agent_stopped(rid, "toolu_s4b", "지적\n판정: ISSUES")
        elif task == "S-08":
            self.age(rid, -5)
            self.assertEqual(self.call("bin/herdr-clean", cwd=self.work)[0], 0)
        elif task == "S-20":
            self.agent_stopped(rid, tool, "I'll wait for the queued job notification.")
            self.agent_stopped(rid, tool, "대기열 실행이 끝나 확인했다.\n판정: PASS")
        elif task == "S-21":
            for message in "대기열을 기다린다.", "아직 기다린다.", "아직도 기다린다.":
                self.agent_stopped(rid, tool, message)
        elif task == "S-22":
            self.agent_stopped(rid, tool, "대기열을 기다린다.", "작성자가 바꾼 프롬프트")
        elif task == "S-23":
            self.age(rid, -5)
            self.agent_stopped(rid, tool, "대기열을 기다린다.")
        elif task in ("S-30", "S-31", "S-32"):
            self.agent_handed_back(rid, tool, *{"S-30": ["항목을 확인했다.\n판정: PASS"], "S-31": ["WAITING"], "S-32": ["보고를 마친다.", "판정: PASS"]}[task])
        statuses = sorted(self.request(rid)["status"] for rid in self.request_ids(task))
        self.assertEqual(([row[7] for row in self.verdicts(task)], statuses), self.PASSED[task], task)


class ErroredCallCase(RequestTableCase):
    """실패 이벤트 없이 Agent 호출이 끝나 도는 채로 남은 요청(표 S-M)과, 그 뒤에 이어지는 겹친 호출을 보는 시험. 표의 앞쪽 칸(TABLE)은 모두
    지나갔다. 호출의 결과는 주 세션 기록(main_transcript)에만 남는다"""
    TABLE = ("S-01", "S-02", "S-03", "S-17", "S-04", "S-08", "S-20", "S-21", "S-22", "S-23", "S-30", "S-31", "S-32", "S-33")
    BEFORE = TABLE
    PASSED = dict(RequestTableCase.PASSED, **{
        "S-33": (["PASS"], ["done"]), "S-24": (["ERROR"], ["done", "pending"]), "S-25": (["ERROR"], ["done", "pending"]),
        "S-26": (["ERROR", "ERROR"], ["done", "done"]), "S-27": (["ERROR"], ["done", "pending"])})

    def main_transcript(self, task):
        return self.tmp / ("main%s.jsonl" % task[2:])

    def called_in_session(self, task, rid, tool_use_id):
        """그 기록을 쓰는 주 세션이 안내대로 Agent를 불렀다"""
        answer = self.before_tool("Agent", {"description": "d", "prompt": "herdr-verify " + rid, "subagent_type": "herdr-verifier"},
                                  tool_use_id=tool_use_id, session_id="s1", transcript_path=str(self.main_transcript(task)))
        self.assertEqual(self.decision(answer), "allow")

    def agent_running(self, task):
        """그 작업의 파일을 고쳐 커밋하고 만든 요청으로 Agent를 불렀다. 요청 ID를 낸다"""
        rid = self.opened(task)
        self.called_in_session(task, rid, "toolu_s" + task[2:])
        return rid

    def tool_result(self, task, tool_use_id, content, **is_error):
        """주 세션 기록에 그 호출의 결과 한 줄이 남았다"""
        block = dict({"type": "tool_result", "tool_use_id": tool_use_id, "content": content}, **is_error)
        self.noted(task, json.dumps({"type": "user", "message": {"role": "user", "content": [block]}}, ensure_ascii=False, separators=(",", ":")))

    def noted(self, task, line):
        with open(str(self.main_transcript(task)), "a", encoding="utf-8") as main:
            main.write(line + "\n")

    def judged_by(self, hook, task):
        """설치본의 verify-agent.py 자리에 tests/fakes/<hook>을 두고 부른 judge. 원래 것은 .real로 옆에 있다"""
        installed_hook = self.project / ".agents/hooks/verify-agent.py"
        real = installed_hook.with_name(installed_hook.name + ".real")
        installed_hook.rename(real)
        try:
            fake(hook, installed_hook)
            return self.judge(task)
        finally:
            real.replace(installed_hook)

    def only_request(self, task, *besides):
        """그 작업의 요청 가운데 besides를 뺀 하나뿐인 것의 ID"""
        rids = set(self.request_ids(task)) - set(besides)
        self.assertEqual(len(rids), 1, rids)
        return rids.pop()

    def judged_without_here_strings(self, task):
        """here-string의 임시 파일만 만들 수 없는 샌드박스에서 띄운 judge"""
        return self.spawn("sandbox-exec", "-p", NO_HERE_STRING_FILES, self.project / ".agents/bin/herdr-verify", *self.order(task), cwd=self.work)

    def open_check_disturbed(self, task):
        """열린 요청을 확인하는 자리가 다른 환경에서 두 번 불렸다: 그 샌드박스(만들 수 있는 기계에서만)와, 읽을 수 없는 답을 내는 hook. 끝 코드들을 낸다"""
        codes = [self.judged_without_here_strings(task).finish()] if sandboxed() else []
        return codes + [self.judged_by("verify-agent-what.py", task)[0]]

    def judged_beside_broken(self, task):
        """요청 폴더에 읽을 수 없는 요청이 있는 채로 부른 judge"""
        broken = self.request_file("broken")
        broken.write_text("[1]\n")
        try:
            return self.judge(task)
        finally:
            broken.unlink()

    def results_unlike_error(self, task="S-24"):
        """그 호출의 오류로 읽으면 안 되는 줄들이 주 세션 기록에 남았다"""
        self.noted(task, '{"type":"assistant","message":{"content":[{"type":"tool_use","id":"toolu_s24","name":"Agent","input":{}}]}}')
        self.noted(task, '{"깨진 줄 toolu_s24')
        self.tool_result(task, "toolu_other", "요청의 tool_use_id toolu_s24 를 조회했다", is_error=True)
        self.tool_result(task, "toolu_s24", "Async agent is waiting on its own background work; the result below may be interim", is_error=False)

    def limit_reached(self, task="S-24"):
        """그 호출이 모델의 사용 한도로 끝났다"""
        self.tool_result(task, "toolu_s24", "You've hit your Fable limit · resets Dec 6, 4pm (error type rate_limit, HTTP 429)", is_error=True)

    def terminated_early(self, task="S-25"):
        """그 호출이 API 오류로 끝났다. 결과의 내용은 목록이고 is_error가 없다"""
        self.tool_result(task, "toolu_s25", [{"type": "text", "text": "Agent terminated early due to an API error: 429"}])

    def model_limits(self):
        """한도에 닿은 모델을 적어 두는 폴더"""
        return self.tmp / "home/.claude/herdr/model-limits"

    def go_through(self, task):
        if task in RequestTableCase.PASSED:
            super().go_through(task)
            return
        if task == "S-33":
            rid = self.called(task, "toolu_s33")
            self.agent_stopped(rid, "toolu_s33", "WAITING")
            self.agent_handed_back(rid, "toolu_s33", "DONE-AFTER-WAIT\n판정: PASS", before="WAITING")
        else:
            rid, codes = self.agent_running(task), []
        if task == "S-24":
            codes.append(self.judge(task)[0])
            self.results_unlike_error()
            codes.append(self.judge(task)[0])
            self.limit_reached()
            codes.append(self.judge(task)[0])
            shutil.rmtree(str(self.model_limits()))
            self.assertEqual(codes, [8, 8, 8])
        elif task == "S-25":
            self.terminated_early()
            self.changed(task, "b")
            self.assertEqual(self.judge(task)[0], 8)
        elif task == "S-26":
            codes.append(self.judged_beside_broken(task)[0])
            self.tool_result(task, "toolu_s26", [{"type": "text", "text": None}], is_error=True)
            codes.append(self.judge(task)[0])
            again = self.only_request(task, rid)
            self.called_in_session(task, again, "toolu_s26b")
            self.tool_result(task, "toolu_s26b", "HTTP 429", is_error=True)
            codes.append(self.judge(task)[0])
            self.assertEqual(codes, [2, 8, 7])
        elif task == "S-27":
            codes += self.open_check_disturbed(task)
            self.noted(task, SURROGATE_RESULT)
            codes.append(self.judge(task)[0])
            self.assertEqual(codes[-2:], [2, 8])
        statuses = sorted(self.request(rid)["status"] for rid in self.request_ids(task))
        self.assertEqual(([row[7] for row in self.verdicts(task)], statuses), self.PASSED[task], task)


# 단독 대리 문자는 UTF-8로 쓸 수 없어 JSON 이스케이프 그대로 적힌다
SURROGATE_RESULT = r'''{"type":"user","message":{"content":[{"type":"tool_result","tool_use_id":"toolu_s27","is_error":true,"content":"\ud800 quota"}]}}'''
# bash 3.2의 here-string은 임시 파일(sh-thd-…)을 쓴다. 그것만 막는다(bash 5.1부터는 작은 here-string에 임시 파일을 쓰지 않는다)
NO_HERE_STRING_FILES = '(version 1)(allow default)(deny file-write* (regex #"/sh-thd-[^/]*$"))'


def sandboxed():
    """그 임시 파일만 막는 샌드박스를 만들 수 있는 기계인지. macOS뿐이다"""
    return bool(shutil.which("sandbox-exec")) and subprocess.run(["sandbox-exec", "-p", NO_HERE_STRING_FILES, "/usr/bin/true"],
                                                                 stderr=subprocess.DEVNULL).returncode == 0


def tearDownModule():
    if RequestTableCase.strayed:
        raise AssertionError("준비가 다르다:\n" + "\n".join(RequestTableCase.strayed))


needs_proc =unittest.skipUnless(os.access("/proc/self/task", os.R_OK), "/proc가 없는 기계에서는 자손을 환경 표지로 찾지 못한다")


class Moment(NamedTuple):
    """감시자 이야기(Watching)의 한 걸음이 끝난 때. 글은 모두 푼 값이 아니라 적힌 그대로다"""
    hc: str  # 이 걸음에서 가짜 hc가 받은 인자
    notified: str  # 이야기가 시작된 뒤 불린 사용자 알림 명령(herdr, notify-send)
    files: dict  # 인계 폴더의 파일(경로 → 글)
    runs: list  # 이 걸음에서 부른 명령의 (끝 코드, 표준 출력, 표준 오류)
    loop: str  # pid 파일이 가리키는 프로세스의 명령 줄. 그런 프로세스가 없으면 빈 글
    old_loop: str  # 앞 걸음의 pid 파일이 가리키던 프로세스의 명령 줄


class Watching:
    """프로젝트 demo를 한 감시자가 지키는 이야기 하나. 걸음마다 가짜 hc(tests/fakes/hc-watched)가 답할 세션을 바꾸고 감시자를 부른다.
    재기동 횟수, 처리한 종료의 표시, 알림 기록이 앞 걸음에서 뒤 걸음으로 이어지므로 걸음의 차례를 바꾸지 않는다"""
    background, stop_background = CheckCase.background, CheckCase.stop_background
    TIMES_OUT = 5  # --ensure가 돌아올 때까지 기다리는 초

    def __init__(self, folder):
        self.tmp, self.runs, self.calls, self.moments = Path(folder), [], [], {}
        self.project, self.stub, self.world = self.tmp / "demo", self.tmp / "stub", self.tmp / "world"
        self.hc_log, self.notified, self.codex = self.tmp / "hc.log", self.tmp / "notified.log", self.tmp / "codex"
        self.handoff = self.tmp / "home/.claude/herdr/handoff/demo"
        # 명령은 늘 tmp에서 부른다. 셸의 cd처럼 PWD도 맞춰야 herdr_lib.pwd()가 실제로 쓰일 때의 길로 간다
        self.env = isolated_env(self.tmp / "home", WD=self.world, WLOG=self.hc_log, WNL=self.notified, PWD=self.tmp)
        self.env.pop("CODEX_HOME", None)
        self.released, self.stuck = False, None
        self.prepare()
        self.steps = self.story()

    def prepare(self):
        """역할 설정이 비어 있고 커밋·worktree 뒤에 검증 도구도 비운 프로젝트, 앞서 끝난 세션·보고·검사가 적힌 장부, 비어 있는 가짜들"""
        shutil.copytree(str(project), str(self.project), symlinks=True, ignore=shutil.ignore_patterns(".git", ".worktrees"))
        env = self.project / ".agents/harness.env"
        env.write_text(re.sub(r"(?m)^(HERDR_[A-Z_]*_(?:TOOL|MODEL|EFFORT))=.*$", r"\1=", read(env)), encoding="utf-8")
        for name, value in ("HERDR_VERIFIER_TOOL", "claude"), ("HERDR_VERIFY_CODE", "0"):
            set_setting(self.project, name, value)
        git(self.tmp, "init", "-q", "-b", "main", str(self.project))
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "-m", "init")
        git(self.project, "worktree", "add", "-q", "docs/.worktrees/w", "-b", "w")
        set_setting(self.project, "HERDR_VERIFIER_TOOL", "")
        for source, name in ("herdr-noted", "herdr"), ("notify-send-noted", "notify-send"), ("hc-watched", "hc"):
            fake(source, self.stub / name)
        self.world.mkdir()
        self.handoff.mkdir(parents=True)
        self.notified.write_text("")
        then = int(time.time()) - 60
        self.note("sessions.tsv", "epoch\ttime\trole\ttool\tmodel\tsession_id\tsource\ttranscript\tterminal\n" + "".join(
            "\t".join((str(then), time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(then)), *row)) + "\n" for row in (
                ("worker-1", "claude", "m", "s-claude", "startup", "%s/cl/s-claude.jsonl" % self.tmp, "t5"),
                ("worker-1", "claude", "m", "s-claude", "compact", "%s/cl/s-claude.jsonl" % self.tmp, "t5"),
                ("verifier-1", "codex", "m", "cx1", "startup", "", ""),
                ("orchestrator", "claude", "m", "s-gone", "startup", "%s/none.jsonl" % self.tmp, "t5"))))
        for role, session in ("worker-1", "s-claude"), ("verifier-1", "cx1"), ("orchestrator", "s-gone"):
            self.note(".%s.session" % role, session + "\n")
        self.note(".worker-1.compacts", "1\n")
        self.note("reports.tsv", "epoch\ttime\trole\tsession_id\ttag\ttask\tsha\n1794189600\tx\tworker-1\ts-claude\t완료\tA-01\t\n")
        self.note("checks.tsv", "epoch\ttime\trole\tsession_id\tsha\tresult\tseconds\tqueue_s\n1794189600\tx\tworker-9\t\t%040d\tPASS\t1\t0\n" % 0)

    def note(self, name, text, add=False):
        """인계 폴더의 파일을 쓴다. watch 폴더는 감시자가 만들어야 하므로 없으면 실패한다"""
        with open(str(self.handoff / name), "a" if add else "w", encoding="utf-8") as file:
            file.write(text)

    def forget(self, *names):
        """인계 폴더의 파일·폴더를 지운다. 없어도 된다"""
        for name in names:
            path = self.handoff / name
            if path.is_dir():
                shutil.rmtree(str(path))
            elif path.exists():
                path.unlink()

    def answer(self, name, text):
        """가짜 hc가 답할 글: <역할>.all·<역할>.live는 ls가, get.json은 get이 더해 내는 것"""
        (self.world / name).write_text(text + "\n", encoding="utf-8")

    def ended(self, address, created, how, argv=None):
        """마지막 Orchestrator가 이 이야기가 시작된 때 그렇게 끝났다. argv를 주면 그 명령으로 뜬 세션이다"""
        self.answer("orch.all", '{"terminals":[{"address":"%s","state":"finished",%s,"created_ms":%d,"finished_ms":%d}]}' % (address, how, created, self.now_ms))
        if argv:
            self.answer("get.json", json.dumps({"argv": ["env", *argv]}, separators=(",", ":")))

    def codex_used(self, percent, resets_at):
        """codex가 마지막으로 남긴 한도 기록"""
        path = self.codex / "sessions/2026/12/03/rollout-o.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"type":"event_msg","payload":{"type":"token_count","rate_limits":{"limit_id":"codex","primary":{"used_percent":%d,'
                        '"window_minutes":10080,"resets_at":%d},"secondary":null,"credits":{"has_credits":false,"balance":"0"}}}}\n' % (percent, resets_at))

    def with_fakes(self, **env):
        """가짜 명령을 앞세우고 감시자를 켠 환경"""
        return dict({"PATH": "%s:%s" % (self.stub, self.env["PATH"]), "HERDR_WATCH": "1", "HERDR_PROJECT": "demo"}, **env)

    def call(self, command, *args, stdin="", **env):
        """설치본의 명령(.agents 아래 경로)이 끝나기를 기다린다"""
        run = Running(self.tmp / "runs" / str(len(self.runs)), [str(self.project / ".agents" / command), *args], stdin, cwd=str(self.tmp),
                      env=dict(self.env, **env))
        self.runs.append(run)
        self.calls.append((run.finish(), run.out, run.err))

    def once(self, **env):
        """감시자가 한 번 살핀다"""
        self.call("bin/herdr-watch", "--once", **self.with_fakes(**env))

    def ensure(self):
        """감시자가 없으면 띄운다. systemd는 없는 기계로 본다"""
        self.call("bin/herdr-watch", "--ensure", **self.with_fakes(XDG_RUNTIME_DIR="/nonexistent"))

    def ensure_piped(self):
        """--ensure의 출력을 파이프로 읽는다. released는 읽는 쪽이 TIMES_OUT초 안에 끝을 보았는지다"""
        command = [str(self.project / ".agents/bin/herdr-watch"), "--ensure"]
        piped = subprocess.Popen(command, cwd=str(self.tmp), env=dict(self.env, **self.with_fakes(XDG_RUNTIME_DIR="/nonexistent")),
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        said = []

        def read_all():
            with piped.stdout:
                said.append(piped.stdout.read())

        reader = threading.Thread(target=read_all, daemon=True)
        reader.start()
        reader.join(self.TIMES_OUT)
        self.released = not reader.is_alive()
        try:
            code = piped.wait(timeout=WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            code = None
        self.calls.append((code, said[0].decode("utf-8", "replace") if said else "", ""))

    def pid(self):
        """감시자의 pid 파일에 적힌 것"""
        path = self.handoff / "watch/pid"
        return read(path).strip() if path.exists() else ""

    def written(self):
        """인계 폴더의 모든 파일(경로 → 글). 감시 루프가 도는 동안에도 부르므로, 훑는 사이에 사라진 파일은 없는 것으로 본다"""
        files = {}
        for folder, _, names in os.walk(str(self.handoff)):
            for name in names:
                path = Path(folder) / name
                try:
                    files[path.relative_to(self.handoff).as_posix()] = path.read_bytes().decode("utf-8", "surrogateescape")
                except FileNotFoundError:
                    pass
        return files

    def until(self, step):
        """그 걸음까지 지나가 그때의 Moment를 낸다. 가다가 막혔으면 그 뒤의 걸음은 모두 같은 까닭으로 실패한다"""
        while step not in self.moments:
            if self.stuck:
                raise AssertionError("앞 걸음에서 막혔다: %s" % self.stuck)
            self.hc_log.write_text("")
            self.calls, old = [], self.pid()
            try:
                passed = next(self.steps)
            except Exception as error:
                self.stuck = error
                raise
            self.moments[passed] = Moment(self.hc_log.read_bytes().decode("utf-8", "surrogateescape"), read(self.notified), self.written(),
                                          self.calls, command_line(self.pid()), command_line(old))
        return self.moments[step]

    def story(self):
        """걸음을 하나씩 지나가며 그 이름을 낸다"""
        nobody = '{"terminals":[]}'
        self.call("bin/herdr-notify", "격리 시험", "실제 알림 없음", HERDR_NOTIFY="1", PATH="%s:%s" % (self.stub, self.env["PATH"]))
        yield "notify"

        self.now_ms = int(time.time()) * 1000
        for name in "orch.live", "cmd.live", "cmd.all":
            self.answer(name, nobody)
        # 두 시간 전에 끝난 t49와 방금 끝난 t50. 같은 때 worker-1(t51)도 끝났다
        self.answer("orch.all", '{"terminals":[{"address":"t49","state":"finished","reason":"holder_lost","created_ms":1,"finished_ms":%d},'
                    '{"address":"t50","state":"finished","reason":"holder_lost","created_ms":2,"finished_ms":%d}]}' % (self.now_ms - 7200000, self.now_ms))
        self.answer("all", '{"terminals":[{"address":"t50","state":"finished","reason":"holder_lost","finished_ms":%d,"labels":{"role":"orchestrator"}},'
                    '{"address":"t51","state":"finished","reason":"holder_lost","finished_ms":%d,"labels":{"role":"worker-1"}}]}' % (self.now_ms, self.now_ms))
        self.answer("get.json", '{"argv":["env","HERDR_TOOL=claude","claude"]}')
        self.forget("watch", "watch.log", "pending-decisions.md", ".orchestrator.clear-request", "notify.log")
        self.notified.write_text("")
        self.note(".orchestrator.clear-request", "%d\n" % time.time())  # 죽은 Orchestrator가 남긴 정리 요청
        self.once()
        yield "holder_lost"

        self.ended("t55", 3, '"reason":"holder_lost"', ["HERDR_TOOL=codex", "codex", "-m", "gpt-6.2-astra", "-c", 'model_reasoning_effort="xhigh"'])
        self.once()
        yield "codex"

        kept = read(self.handoff / "watch/restarts") if (self.handoff / "watch/restarts").exists() else ""
        self.note("watch/restarts", "")  # 아래 두 재기동이 시간당 상한에 걸리지 않게
        default = ["HERDR_TOOL=codex", "HERDR_REQUESTED_MODEL=", "HERDR_REQUESTED_EFFORT=", "codex"]
        self.ended("t58", 4, '"reason":"holder_lost"', [*default, "-m", "gpt-6.2-sol", "-c", 'model_reasoning_effort="high"'])
        self.once(CODEX_HOME=str(self.tmp / "none"))
        yield "limit over"

        self.ended("t59", 4, '"reason":"holder_lost"', [*default, "-m", "gpt-6.2-astra", "-c", 'model_reasoning_effort="medium"'])
        self.codex_used(97, int(time.time()) + 3600)
        self.once(CODEX_HOME=str(self.codex))
        yield "limit reached"

        self.note("watch/restarts", kept)
        self.ended("t56", 4, '"reason":"holder_lost"', ["HERDR_TOOL=codex", "codex", "-m", "gpt-6.1-terra", "-c", 'model_reasoning_effort="medium"'])
        self.once()
        yield "weak model"

        self.forget("pending-decisions.md", "watch/notified")
        self.ended("t57", 5, '"reason":"exited","exit_code":7')
        self.once()
        yield "failed start"

        self.forget("pending-decisions.md", "watch/notified")
        self.once()
        yield "failed start again"

        self.ended("t52", 3, '"reason":"killed","signal":9')
        self.once()
        yield "killed"

        self.answer("orch.all", '{"terminals":[{"address":"t54","state":"live","created_ms":5}]}')
        self.once()
        yield "live"

        self.note("watch/restarts", "%d\n" % time.time() * 3, add=True)
        self.ended("t53", 4, '"reason":"exited","signal":9')
        self.once()
        yield "too many"

        self.forget("watch/notified")
        self.note("pending-decisions.md", "- 11-13 10:00 [승인요청] D-09 배포 승인 필요 (orchestrator)\n")
        self.once()
        yield "approval"

        self.once()
        yield "approval again"

        self.answer("orch.live", '{"terminals":[{"address":"t61","state":"live","status":"done","created_ms":9}]}')
        self.answer("get.json", '{"status":{"app":"claude-code","state":"done"}}')
        asked = int(time.time()) - 4000
        self.note(".orchestrator.clear-request", "%d\n" % asked)
        # 요청 앞의 clear, 요청 뒤의 compact, 다른 역할의 clear는 처리로 세지 않는다
        self.note("sessions.tsv", "epoch\ttime\trole\ttool\tmodel\tsession_id\tsource\ttranscript\n"
                  "%d\tt\torchestrator\tclaude\tm\ts1\tclear\t\n%d\tt\torchestrator\tclaude\tm\ts1\tcompact\t\n"
                  "%d\tt\tworker-1\tclaude\tm\ts2\tclear\t\n" % (asked - 60, asked + 60, asked + 60))
        self.once()
        yield "clear request"

        # Commander가 herdr-clear 없이 직접 /clear를 쳐 표시만 남았다
        self.note(".orchestrator.clear-request", "%d\n" % asked)
        self.note("sessions.tsv", "%d\tt\torchestrator\tclaude\tm\ts3\tclear\t\n" % (asked + 30), add=True)
        self.once()
        yield "already cleared"

        self.forget("sessions.tsv")
        self.note(".orchestrator.clear-request", "%d\n" % time.time())
        self.answer("cmd.live", '{"terminals":[{"address":"t7","state":"live"}]}')
        self.once()
        yield "commander in time"

        self.call("bin/herdr-watch", "--ensure", HERDR_WATCH="0")
        yield "off"

        self.call("hooks/session-start.sh", stdin='{"source":"startup"}\n', HERDR_ROLE="commander", HERDR_PROJECT="demo")
        yield "commander starts"

        self.ensure_piped()
        yield "ensure"

        version, deadline = self.handoff / "watch/loop.version", time.monotonic() + 30
        while not (version.exists() and read(version).strip()) and time.monotonic() < deadline:
            time.sleep(0.05)
        yield "loop"

        self.ensure()
        yield "ensure again"

        self.note("watch/loop.version", "0\n")
        self.ensure()
        yield "ensure new code"

        self.call("bin/herdr-watch", "--stop", XDG_RUNTIME_DIR="/nonexistent", HERDR_WATCH="1", HERDR_PROJECT="demo")
        yield "stop"


class WatchedCase(unittest.TestCase):
    """감시자 이야기의 한 걸음을 보는 시험. 이야기는 시험 파일마다 하나이고, 시험은 떠 둔 Moment만 읽어 서로 영향을 주지 않는다.
    쓰는 쪽은 `setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule`을 둔다. Python 3.9는 tearDownModule이 있는
    모듈에서만 addModuleCleanup에 넣은 정리(감시 루프 끝내기)를 부른다"""
    TRIES = 3
    _watching = []  # 지금 이야기(없으면 빈 목록)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not hasattr(sys.modules[cls.__module__], "tearDownModule"):
            raise AssertionError("tearDownModule이 없으면 감시 루프가 남는다: %s" % cls.__module__)

    @classmethod
    def told(cls):
        if not cls._watching:
            folder = tempfile.TemporaryDirectory()
            unittest.addModuleCleanup(folder.cleanup)
            watching = Watching(folder.name)
            unittest.addModuleCleanup(watching.stop_background)
            unittest.addModuleCleanup(cls._watching.clear)
            cls._watching.append(watching)
        return cls._watching[0]

    def after(self, step):
        """그 걸음이 끝난 때"""
        return self.told().until(step)

    def after_in_time(self, step, in_time):
        """몇 초 안에 되어 있어야 하는 걸음. 기계가 느린 순간일 수 있어, 늦었으면 이야기를 처음부터 다시 한다. 늘 늦으면 늦은 대로 낸다"""
        for left in reversed(range(self.TRIES)):
            moment = self.after(step)
            if in_time(self.told()) or not left:
                return moment
            print("늦어서 처음부터 다시 본다: %s" % self.id(), file=sys.stderr)
            self._watching.pop().stop_background()

    def assert_ran(self, moment, *outputs):
        """그 걸음의 명령이 모두 성공했고 오류를 내지 않았다. outputs는 명령마다의 표준 출력이다(감시자의 --once는 아무것도 내지 않는다)"""
        self.assertEqual(moment.runs, [(0, out, "") for out in outputs or [""]])

    def assert_not_launched(self, moment, address):
        """그 터미널이 어떻게 끝났는지 읽고도 세션을 띄우지 않았다"""
        self.assert_ran(moment)
        self.assertRegex(moment.hc, "(?m)^get %s --json$" % address)
        self.assertNotRegex(moment.hc, "(?m)^run")


class Polling(Watching):
    """감시자가 지키는 프로젝트 demo에서 상태 주기 조회(--poll)를 켜고 끝낼 때까지의 이야기 하나. Commander(t7)와 worker-1(t9)이 떠 있고
    가짜 hc(tests/fakes/hc-polled)는 보낸 메시지만 적는다. 마지막 입력·조회의 시각과 보낸 수가 앞 걸음에서 뒤 걸음으로 이어진다"""

    def prepare(self):
        super().prepare()
        fake("hc-polled", self.stub / "hc")
        self.env.update(PD=str(self.world), PLOG=str(self.hc_log))
        self.forget("sessions.tsv", "reports.tsv")
        self.answer("t7", "done")
        self.answer("t9", "working")

    def call(self, command, *args, stdin="", **env):
        """설치본의 명령을 저장소 루트에서 부른다(session-start.sh는 지금 폴더의 프로젝트 지침도 알린다). 낸 글은 깨졌어도 그대로 읽는다"""
        run = Running(self.tmp / "runs" / str(len(self.runs)), [str(self.project / ".agents" / command), *args], stdin, cwd=str(ROOT),
                      env=dict(self.env, PWD=str(ROOT), **env))
        self.runs.append(run)
        self.calls.append((run.finish(), *(path.read_bytes().decode("utf-8", "surrogateescape") for path in (run._out, run._err))))

    def poll(self, *args, **env):
        self.call("bin/herdr-watch", "--poll", *args, **self.with_fakes(**env))

    def turn_on(self, *args):
        """감시 루프는 띄우지 않는다"""
        self.poll("on", *args, HERDR_WATCH="0")

    def prompted(self, role, text):
        """그 역할의 세션에 글이 들어왔다"""
        self.call("hooks/commander-input.sh", stdin=json.dumps({"prompt": text}, ensure_ascii=False, separators=(",", ":")) + "\n",
                  HERDR_ROLE=role, HERDR_PROJECT="demo")

    def typed(self, ago):
        """Commander의 마지막 사용자 입력이 그 초만큼 앞이라고 적는다"""
        self.note(".commander.input", "%d\n" % (time.time() - ago))

    def transcript(self, tool, *records):
        """Commander가 그 도구로 떠 있고 대화 기록은 records다"""
        path = self.tmp / "cmd-transcript.jsonl"
        self.note("sessions.tsv", "epoch\ttime\trole\ttool\tmodel\tsession_id\tsource\ttranscript\n1\tt\tcommander\t%s\tm\ts\tstartup\t%s\n" % (tool, path))
        path.write_text("".join(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n" for record in records), encoding="utf-8")

    def story(self):
        """걸음을 하나씩 지나가며 그 이름을 낸다"""
        def at(epoch):
            return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(epoch))

        def claude(epoch, content):
            return {"type": "user", "timestamp": at(epoch), "message": {"content": content}}

        def codex(epoch, text):
            return {"type": "response_item", "timestamp": at(epoch),
                    "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]}}

        self.poll("status")
        yield "off"

        self.turn_on("--idle", "600", "--every", "0", "목표 A 전체")
        self.turn_on("--idle", "600", "--every", "0", "목표 A 전체")
        self.poll("status")
        yield "on"

        self.turn_on("--every", "5m")
        yield "bad interval"

        settings = self.handoff / "watch/poll"
        text, changed = re.subn("(?m)^p_started=.*", "p_started=%d" % (time.time() - 4000), read(settings))
        if changed != 1:
            raise AssertionError("p_started가 %d줄이다" % changed)
        settings.write_text(text, encoding="utf-8")
        self.prompted("commander", "이제 B도 해 주세요")
        yield "typed"

        self.note(".commander.input", "1\n")
        for role, text in (("commander", '<hc from="t101">[완료] A-1 끝 (orchestrator t101 · 11-22 10:00)'), ("commander", "[상태 조회] 사용자 입력 없이 5분"),
                           ("worker-1", "아무 글"), ("commander", "[차단] B-1 결정 필요 (orchestrator  · compact 0 · 11-22 10:00)"),
                           ("commander", "이전 결정은 A (commander 2026-11-22 10:00 보냄)")):
            self.prompted(role, text)
        yield "relayed"

        self.typed(0)
        self.once()
        yield "just typed"

        self.typed(700)
        self.once()
        yield "idle"

        self.once()
        yield "unchanged"

        self.note("reports.tsv", "epoch\ttime\trole\tsession_id\ttag\ttask\tsha\tresult\n1\tt\tworker-1\ts\t완료\tA-1\tabc\t\n")
        self.answer("t9", "done")
        self.once()
        yield "changed"

        self.answer("t7", "working")
        self.note("reports.tsv", "2\tt\torchestrator\ts\t차단\tB-1\t\t\n", add=True)
        self.once()
        self.once()
        yield "commander busy"

        self.answer("t7", "done")
        self.once()
        yield "commander rests"

        self.typed(0)
        self.note("reports.tsv", "3\tt\tworker-1\ts\t완료\tA-2\tabd\t\n", add=True)
        self.once()
        yield "typed again"

        self.typed(4000)
        self.once()
        self.note("watch/poll.last", "%d\n" % (time.time() - 2000))
        self.once()
        yield "stalled"

        self.answer("t9", "working")
        self.note("pending-decisions.md", "")
        self.once()
        yield "decision waits"

        self.forget("pending-decisions.md")
        for locale in {}, {"LC_ALL": "en_US.ISO8859-1"}:
            self.call("hooks/session-start.sh", stdin='{"source":"clear"}\n', HERDR_ROLE="commander", HERDR_PROJECT="demo", **locale)
        yield "cleared"

        now = int(time.time())
        self.note(".commander.input", "%d\n" % (now - 9000))
        self.note("reports.tsv", "9\tt\tworker-1\ts\t완료\tA-3\tabe\t\n", add=True)
        self.transcript("claude", claude(now - 10, "그거 말고 C부터"), claude(now - 5, '<hc from="t101">[완료] A-3'),
                        claude(now - 3, [{"type": "tool_result", "content": "x"}]))
        self.once()
        yield "claude typed"

        self.transcript("claude", claude(now - 700, "그거 말고 C부터"), claude(now - 5, "[상태 조회] 사용자 입력 없이 5분"))
        self.once()
        yield "claude idle"

        self.transcript("codex", codex(now - 20, "진행상황은?"), codex(now - 5, "[차단] B-2 결정 (orchestrator t101 · compact 0 · 11-22 10:00)"))
        self.note("reports.tsv", "10\tt\tworker-1\ts\t완료\tA-4\tabf\t\n", add=True)
        self.once()
        yield "codex typed"

        self.forget("sessions.tsv")
        self.poll("done")
        yield "no reason"

        self.poll("done", "최종 [완료] 확인: 조건 3/3, main 1a2b3c PASS")
        self.typed(9000)
        self.answer("t9", "working")
        self.once()
        self.poll("status")
        yield "done"


class PolledCase(WatchedCase):
    """상태 주기 조회 이야기(Polling)의 한 걸음을 보는 시험"""
    _watching = []

    @classmethod
    def told(cls):
        if not cls._watching:
            folder = tempfile.TemporaryDirectory()
            unittest.addModuleCleanup(folder.cleanup)
            polling = Polling(folder.name)
            unittest.addModuleCleanup(polling.stop_background)
            unittest.addModuleCleanup(cls._watching.clear)
            cls._watching.append(polling)
        return cls._watching[0]

    def sent(self, step):
        """이야기가 시작된 뒤 그 걸음까지 hc로 보낸 메시지("받는 터미널<탭>글", 적힌 그대로)"""
        self.after(step)
        steps = list(self.told().moments)
        return "".join(self.told().moments[name].hc for name in steps[:steps.index(step) + 1]).split("\n")[:-1]


class Look(NamedTuple):
    """보기 패널 장면(Viewing)의 한 걸음이 끝난 때의 herdr 화면"""
    runs: list  # 이 걸음에서 본 herdr-view의 (끝 코드, 표준 출력, 표준 오류)
    unprepared: list  # 이 걸음의 준비로 부른 것 가운데 실패한 것
    forbidden: str  # 이 걸음에서 쓰지 말아야 할 명령(pane move·pane close·tab)을 부른 줄
    log: str  # 비운 뒤로 가짜 herdr·kill이 받은 줄, 적힌 그대로
    state: dict  # 가짜 herdr의 상태. run은 패널마다의 앞쪽 프로세스다
    panes: list  # pane list
    layout: list  # 기준 탭의 pane layout. 패널마다 자리·크기와 포커스

    def labelled(self, prefix):
        return [p for p in self.panes if p.get("label", "").startswith(prefix)]

    def rect(self, pane):
        (found,) = [p["rect"] for p in self.layout if p["pane_id"] == pane]
        return found

    def outside(self):
        """모든 탭에서 보기 패널(hc:w-…)이 아닌 패널과, 기준 탭에 있는 그것의 자리·크기·포커스"""
        views = [p["pane_id"] for p in self.labelled("hc:w-")]
        return [p for p in self.panes if p["pane_id"] not in views], self.beside()

    def beside(self):
        """기준 탭에서 보기 패널(hc:w-…)이 아닌 패널의 자리·크기·포커스"""
        views = [p["pane_id"] for p in self.labelled("hc:w-")]
        return [p for p in self.layout if p["pane_id"] not in views]

    def grid(self):
        """기준 탭의 보기 패널을 행별 칸 수로 적은 것("2 2 1"). 크기나 자리가 바둑판이 아니면 bad"""
        ids = [p["pane_id"] for p in self.labelled("hc:") if p["tab_id"] == "w1:t1"]
        rows = {}
        for r in sorted((p["rect"] for p in self.layout if p["pane_id"] in ids), key=lambda r: (r["y"], r["x"])):
            rows.setdefault(r["y"], []).append(r)
        ends = [top + row[0]["height"] for top, row in rows.items()]
        heights = [row[0]["height"] for row in rows.values()]
        fits = (list(rows)[1:] == ends[:-1]
                and all(len({r["height"] for r in row}) == 1 for row in rows.values())
                and all(a["x"] + a["width"] == b["x"] for row in rows.values() for a, b in zip(row, row[1:]))
                and all(max(r["width"] for r in row) - min(r["width"] for r in row) <= 2 for row in rows.values())
                and (not rows or max(heights) - min(heights) <= 2)
                and len({(row[0]["x"], row[-1]["x"] + row[-1]["width"]) for row in rows.values()}) <= 1)
        return " ".join(str(len(row)) for row in rows.values()) if fits else "bad"


class Viewing:
    """가짜 herdr(tests/fakes/herdr-panes) 화면에서 herdr-view로 보기 패널을 여는 장면들. 기준 패널은 탭 w1:t1의 w1:p1이고, 다른 탭 w1:t2에
    남의 hc:worker-9가 있으며, 새 패널은 w1:p9부터다. 장면마다 화면을 새로 시작하고, HOME(시작 파일과 잠금이 있는 곳)은 첫 보기를 연 뒤의 것을 이어 쓴다"""
    ANCHOR = "w1:p1"

    def __init__(self, folder):
        before = Polling(folder)  # 상태 주기 조회까지 지나온 프로젝트
        self.project, self.tmp = before.project, before.tmp
        self.env = isolated_env(self.tmp / "home", PWD=ROOT)
        self.screen, self.numbered = self.tmp / "hstub", self.tmp / "hcall2"
        for name in "herdr", "ps", "kill":
            fake(name + "-panes", self.screen / name)
        fake("hc-numbered", self.numbered / "hc")
        self.log, self.state, self.bad = (self.tmp / name for name in ("herdr.log", "herdr.json", "herdr.bad"))
        self.screen_env = dict(self.env, HLOG=str(self.log), HSTATE=str(self.state), HBAD=str(self.bad), HOME=str(self.tmp / "view-home"))
        self.runs, self.unprepared = [], []
        self.looks, self.stuck = {}, {}

    def run(self, command, env):
        """끝나기를 기다려 (끝 코드, 표준 출력, 표준 오류)를 낸다. 한도를 넘기면 그 프로세스를 끝내고 실패한다"""
        done = subprocess.run([str(part) for part in command], cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=WAIT_SECONDS)
        return (done.returncode, *(text.decode("utf-8", "surrogateescape") for text in (done.stdout, done.stderr)))

    def launch(self, *args, **env):
        """설치본의 herdr-session --dry-run"""
        return self.run([self.project / ".agents/bin/herdr-session", "--dry-run", *args], dict(self.env, **env))

    def view(self, *args, hc=None, **env):
        """설치본의 herdr-view. hc를 주면 그 폴더의 가짜 hc도 앞세운다"""
        path = ":".join(str(place) for place in (hc, self.screen, self.env["PATH"]) if place)
        return self.run([self.project / ".agents/bin/herdr-view", *args], dict(self.screen_env, PATH=path, **env))

    def seen(self, *args, **options):
        self.runs.append(self.view(*args, **options))

    def prepared(self, what, done):
        """준비로 부른 것의 표준 출력. 실패하면 적어 둬 그 걸음을 보는 시험이 실패하게 한다"""
        if done[0]:
            self.unprepared.append((what, done))
        return done[1]

    def herdr(self, *args):
        """시험이 herdr 화면을 직접 읽거나 바꾼다. 기록에 남지 않고, 이름을 붙인 패널은 hc attach가 돈다. 실패하면 None"""
        out = self.prepared(args, self.run([self.screen / "herdr", "pane", *args], dict(self.screen_env, HLOG="/dev/null", HATT="1", HFAIL="")))
        return json.loads(out)["result"] if out else None

    def new_screen(self):
        self.state.write_text("")
        self.clear_log()

    def clear_log(self):
        self.log.write_text("")

    def open_views(self, count):
        """w-1부터 차례로 연다. 하나라도 실패하면 거기서 멈춘다"""
        for n in range(1, count + 1):
            done = self.view(self.ANCHOR, "t%d" % n, "w-%d" % n)
            self.prepared("w-%d 열기" % n, done)
            if done[0]:
                break

    def pane_of(self, role):
        """그 역할의 보기 패널. 없으면 빈 글"""
        listed = self.herdr("list")
        return "\n".join(p["pane_id"] for p in listed["panes"] if p.get("label") == "hc:" + role) if listed else ""

    def split(self, pane, direction):
        done = self.herdr("split", pane, "--direction", direction)
        return done["pane"]["pane_id"] if done else ""

    def add_view(self, pane, direction, role):
        """그 패널을 나눠, 실행기가 연 것과 같은 표지로 붙은 보기 패널을 둔다"""
        new = self.split(pane, direction)
        self.herdr("rename", new, "hc:" + role)
        state = json.loads(read(self.state))
        state["np"] = state.get("np", 5000) + 1
        state["run"][new] = ["herdr-view:%s/hc" % role, "attach", "t" + role[len("w-"):]]
        state.setdefault("pid", {})[new] = state["np"]
        self.state.write_text(json.dumps(state), encoding="utf-8")
        return new

    def look(self):
        listed, laid = self.herdr("list"), self.herdr("layout", "--pane", self.ANCHOR)
        forbidden = read(self.bad) if self.bad.exists() else ""
        self.bad.write_text("")
        runs, unprepared, self.runs, self.unprepared = self.runs, self.unprepared, [], []
        return Look(runs, unprepared, forbidden, self.log.read_bytes().decode("utf-8", "surrogateescape"),
                    json.loads(read(self.state) or "{}"), listed["panes"] if listed else [], laid["layout"]["panes"] if laid else [])

    def play(self, scene):
        """장면을 끝까지 지나가며 걸음마다의 Look을 남긴다. 가다가 막히면 그 장면의 남은 걸음만 없다"""
        looks = self.looks[scene] = {}
        try:
            for step in getattr(self, "scene_" + scene)():
                looks[step] = self.look()
        except Exception as error:
            self.stuck[scene] = error

    def until(self, step):
        """(장면, 걸음)이 끝난 때의 Look"""
        scene, step = step
        for needed in "first", scene:
            if needed not in self.looks:
                self.play(needed)
        if step not in self.looks[scene]:
            raise AssertionError("%s 장면이 막혔다: %r" % (scene, self.stuck[scene]))
        return self.looks[scene][step]

    def scene_first(self):
        self.new_screen()
        self.seen(self.ANCHOR, "t7", "orchestrator")
        yield "opened"

    def scene_grid(self):
        self.new_screen()
        for n in range(1, 10):
            self.seen(self.ANCHOR, "t%d" % n, "w-%d" % n)
            yield n

    def scene_same_role(self):
        self.new_screen()
        self.open_views(4)
        self.clear_log()
        self.seen(self.ANCHOR, "t3", "w-3")
        yield "asked again"

    def scene_reopened(self):
        """2x2에서 하나를 닫고 다섯째를 연다"""
        for n in range(1, 5):
            self.new_screen()
            self.open_views(4)
            self.herdr("close", self.pane_of("w-%d" % n))
            self.seen(self.ANCHOR, "t5", "w-5")
            yield n

    def scene_shell_outside(self):
        """보기 넷 밖에 일반 셸이 있다"""
        self.new_screen()
        self.open_views(4)
        self.split(self.ANCHOR, "down")
        yield "before"
        self.seen(self.ANCHOR, "t5", "w-5")
        yield "after"

    def scene_shell_between(self):
        """보기 넷 사이에 일반 셸이 끼어 있다"""
        self.new_screen()
        self.open_views(4)
        self.split(self.pane_of("w-2"), "down")
        self.clear_log()
        yield "before"
        self.seen(self.ANCHOR, "t5", "w-5")
        yield "after"

    def scene_shells_interleaved(self):
        """세로로 놓인 보기 셋의 오른쪽을 일반 셸들이 채워 나누기가 섞여 있다"""
        self.new_screen()
        self.open_views(1)
        below = self.add_view(self.pane_of("w-1"), "down", "w-2")
        self.split(self.pane_of("w-1"), "right")
        self.split(below, "right")
        self.add_view(below, "down", "w-3")
        yield "before"
        self.seen(self.ANCHOR, "t4", "w-4")
        yield "after"

    def scene_labelled_anchor(self):
        """보기 패널 w-2를 기준으로 삼는다"""
        self.new_screen()
        self.open_views(4)
        anchor = self.pane_of("w-2")
        self.clear_log()
        yield "before"
        self.seen(anchor, "t9", "w-9")
        self.seen(anchor, "t8", "w-8")
        yield "others opened"
        self.clear_log()
        self.seen(anchor, "t2", "w-2")
        yield "own role"

    def scene_stacked(self):
        """세로로만 쌓인 보기 넷. 다섯째를 열려면 닫고 다시 나눠야 한다. 기준이 아닌 herdr 패널 안에서 부를 때도 본다"""
        for place, inherited in ("", {}), (" in another pane", {"HERDR_PANE_ID": "w5:p5"}):
            self.new_screen()
            self.open_views(1)
            for role in "w-2", "w-3", "w-4":
                self.add_view(self.pane_of("w-1"), "down", role)
            self.clear_log()
            yield "before" + place
            self.seen("--all", hc=self.numbered, HCN="5", HERDR_PROJECT="demo", HERDR_VIEW_ANCHOR=self.ANCHOR, **inherited)
            yield "after" + place


class ViewedCase(WatchedCase):
    """보기 패널 장면(Viewing)의 한 걸음을 보는 시험. 걸음은 (장면, 걸음)으로 적는다"""
    _watching = []

    @classmethod
    def told(cls):
        if not cls._watching:
            folder = tempfile.TemporaryDirectory()
            unittest.addModuleCleanup(folder.cleanup)
            unittest.addModuleCleanup(cls._watching.clear)
            cls._watching.append(Viewing(folder.name))
        return cls._watching[0]

    def after(self, step):
        """그 걸음이 끝난 때. 준비가 모두 되었고, 쓰지 말아야 할 herdr 명령을 부르지 않았다"""
        look = super().after(step)
        self.assertEqual((look.unprepared, look.forbidden), ([], ""))
        return look

    def viewed(self, step):
        """herdr-view가 모두 성공한 걸음"""
        look = self.after(step)
        self.assertEqual([(code, out) for code, out, _ in look.runs], [(0, "")] * len(look.runs), look.runs)
        self.assertTrue(look.runs)
        return look


def command_line(pid):
    """그 번호로 도는 프로세스의 명령 줄. 없으면 빈 글"""
    return subprocess.run(["ps", "-o", "command=", "-p", pid], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8",
                          errors="replace").stdout if pid else ""


def wait_until(what, condition):
    """condition()이 참이 되기를 기다려 그 값을 낸다. 한도를 넘기면 what을 알리며 실패한다"""
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        value = condition()
        if value:
            return value
        if time.monotonic() > deadline:
            raise AssertionError("%d초 안에 되지 않았다: %s" % (WAIT_SECONDS, what))
        time.sleep(0.05)


def next_second():
    """초가 바뀔 때까지 기다린다. 초 단위로 적는 두 기록의 앞뒤가 갈리게 할 때 쓴다"""
    now = int(time.time())
    wait_until("다음 초", lambda: int(time.time()) > now)


def until_exists(path):
    """그 파일이 생길 때까지 도는 셸 명령. 시험이 도중에 죽어도 끝나게 한도를 둔다"""
    return "for _ in $(seq %d); do [ ! -e '%s' ] || break; sleep 0.1; done" % (WAIT_SECONDS * 20, path)


def git(folder, *args):
    """성공해야 하는 git 명령의 출력"""
    identity = ["-c", "user.email=t@example.invalid", "-c", "user.name=t"]
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(["git", "-C", str(folder), *identity, *args], check=True, env=env, stdout=subprocess.PIPE, encoding="utf-8").stdout


def fake_hc(folder, log, source="hc"):
    """받은 인자를 log에 적는 hc를 folder에 둔다. 내용은 tests/fakes/<source>다. 기본은 Orchestrator(t9)만 있다고 답하는
    tests/smoke.sh의 stub2/hc와 같은 파일이다"""
    path = Path(folder) / "hc"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(read(ROOT / "tests/fakes" / source).replace("@LOG@", str(log)), encoding="utf-8")
    path.chmod(0o755)
    return path


def fake(source, path, **marks):
    """tests/fakes/<source>의 자리표(@이름@)를 채워 path에 실행 파일로 둔다. codex는 tests/smoke.sh도 같은 파일을 쓴다"""
    text = read(ROOT / "tests/fakes" / source)
    for name, value in marks.items():
        text = text.replace("@%s@" % name, str(value))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def isolated_env(home, **extra):
    """이 시험을 돌린 세션의 역할·프로젝트·저장소를 물려받지 않고, 기록·캐시·보고함·알림이 home 밖으로 나가지 않는 환경"""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HERDR_", "HC_", "GIT_", "XDG_", "HARNESS_"))}
    Path(home).mkdir(exist_ok=True)
    env.update(HOME=str(home), HERDR_SCOPE="0", HERDR_NOTIFY="0", HERDR_WATCH="0", HERDR_TESTING="1",
               HERDR_HARNESS_INBOX=str(Path(home) / "inbox"), HERDR_CLEAN_TMP=str(Path(home) / "tmp"))
    env.update((k, str(v)) for k, v in extra.items())
    return env


def path_without(folder, *commands, path=None):
    """그 PATH(없으면 지금 PATH)에서 그 명령만 가린 PATH. 그 명령이 있는 폴더는 나머지 실행 파일을 링크한 폴더로 바꾼다"""
    kept = []
    for n, place in enumerate(filter(None, (path or os.environ["PATH"]).split(os.pathsep))):
        if any(os.path.lexists(os.path.join(place, c)) for c in commands):
            links = Path(folder) / str(n)
            links.mkdir(parents=True)
            for name in set(os.listdir(place)) - set(commands):
                (links / name).symlink_to(os.path.join(place, name))
            place = str(links)
        kept.append(place)
    path = os.pathsep.join(kept)
    left = [c for c in commands if shutil.which(c, path=path)]
    if left:
        raise AssertionError("가리지 못한 명령: %s" % left)
    return path


def set_setting(project, name, value):
    """harness.env에 이미 있는 칸의 값을 바꾼다. value는 셸이 읽는 그대로 쓴다"""
    env = project / ".agents/harness.env"
    text, changed = re.subn(r"(?m)^%s=.*$" % name, lambda _: "%s=%s" % (name, value), read(env))
    if changed != 1:
        raise AssertionError("%s 칸이 %d개다" % (name, changed))
    env.write_text(text, encoding="utf-8")


def tree(folder, skip=()):
    """폴더 아래 모든 것의 내용(링크는 가리키는 곳, 폴더는 None). .git과 skip에 적은 경로는 뺀다"""
    found = {}
    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder).as_posix()
        if any(name == s or name.startswith(s + "/") for s in (".git", *skip)):
            continue
        found[name] = os.readlink(str(path)) if path.is_symlink() else path.read_bytes() if path.is_file() else None
    return found


def read(path):
    return path.read_text(encoding="utf-8")


def lines(path):
    return read(path).split("\n")


def count(text, path):
    """그 글이 든 줄의 수"""
    return sum(text in line for line in lines(path))
