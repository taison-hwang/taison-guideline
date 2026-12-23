"""여러 시험이 함께 쓰는 설치본을 고른다. 시험이 아니라 모듈이라 이름이 test_로 시작하지 않는다.

HERDR_TEST_PROJECT가 있으면 그 설치본을 쓰고(tests/smoke.sh), 없으면 임시 폴더에 새로 깐다.
쓰는 쪽은 `setUpModule = installed.setUpModule`을 두고, 시험 안에서 `installed.project`로 읽는다.
설치·갱신 자체를 보는 시험은 HarnessCase로 자기 임시 폴더에 깐 프로젝트를 쓴다.
설정을 바꿔 가며 herdr-session을 부르는 시험은 LauncherCase로 설치본의 사본을 쓴다.
검사·대기열·보고 명령을 부르는 시험은 CheckCase로 설치본의 사본과 커밋이 있는 저장소를 쓴다.
"""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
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
        return subprocess.run([str(program or self.project / ".agents/bin/herdr-session"), *args], cwd=str(cwd or self.tmp),
                              env=dict(self.env, **env), stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")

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
    폴더에만 남고 hc 자리에는 fake_hc를 둔다. 코드 변경의 독립 검증은 끈다. 쓰는 쪽은 `setUpModule = installed.setUpModule`을 둔다"""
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
        self.settings(HERDR_VERIFY_CODE="0", HERDR_HEAVY_MIN_MEM_GB="0.001", HERDR_HEAVY_MAX_LOAD="100000", HERDR_CHECK_CMD="",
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
        run = Running(self.tmp / "runs" / str(len(self.runs)), [str(word) for word in command], stdin, cwd=str(cwd or self.repo),
                      env=dict(self.env, **{k: str(v) for k, v in env.items()}))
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


def isolated_env(home, **extra):
    """이 시험을 돌린 세션의 역할·프로젝트·저장소를 물려받지 않고, 기록·캐시·보고함·알림이 home 밖으로 나가지 않는 환경"""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HERDR_", "HC_", "GIT_", "XDG_", "HARNESS_"))}
    Path(home).mkdir(exist_ok=True)
    env.update(HOME=str(home), HERDR_SCOPE="0", HERDR_NOTIFY="0", HERDR_WATCH="0", HERDR_TESTING="1",
               HERDR_HARNESS_INBOX=str(Path(home) / "inbox"), HERDR_CLEAN_TMP=str(Path(home) / "tmp"))
    env.update((k, str(v)) for k, v in extra.items())
    return env


def path_without(folder, *commands):
    """지금 PATH에서 그 명령만 가린 PATH. 그 명령이 있는 폴더는 나머지 실행 파일을 링크한 폴더로 바꾼다"""
    kept = []
    for n, place in enumerate(filter(None, os.environ["PATH"].split(os.pathsep))):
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
