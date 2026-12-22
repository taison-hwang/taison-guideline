"""여러 시험이 함께 쓰는 설치본을 고른다. 시험이 아니라 모듈이라 이름이 test_로 시작하지 않는다.

HERDR_TEST_PROJECT가 있으면 그 설치본을 쓰고(tests/smoke.sh), 없으면 임시 폴더에 새로 깐다.
쓰는 쪽은 `setUpModule = installed.setUpModule`을 두고, 시험 안에서 `installed.project`로 읽는다.
설치·갱신 자체를 보는 시험은 HarnessCase로 자기 임시 폴더에 깐 프로젝트를 쓴다.
설정을 바꿔 가며 herdr-session을 부르는 시험은 LauncherCase로 설치본의 사본을 쓴다.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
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


def fake_hc(folder, log):
    """받은 인자를 log에 적고 Orchestrator(t9)만 있다고 답하는 hc를 folder에 둔다. 내용은 tests/smoke.sh의 stub2/hc와 같은 파일이다"""
    path = Path(folder) / "hc"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(read(ROOT / "tests/fakes/hc").replace("@LOG@", str(log)), encoding="utf-8")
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
