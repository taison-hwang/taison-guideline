"""herdr-session이 부르는 쪽과 맺은 계약: 띄우는 명령 줄(--dry-run), 거부 문구와 끝 코드, hc·감시자·보기 패널 호출."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


CORE_BIN = Path(__file__).resolve().parents[1] / "core/bin"
UNSETS = ("CLAUDECODE CLAUDE_CODE_CHILD_SESSION CLAUDE_CODE_SESSION_ID CLAUDE_CODE_SESSION_ATTENDED CLAUDE_CODE_ENTRYPOINT "
          "CLAUDE_CODE_EXECPATH CLAUDE_CODE_MESSAGING_SOCKET CLAUDE_CODE_MESSAGING_TOKEN CLAUDE_CODE_SSE_PORT CLAUDE_PID CLAUDE_EFFORT "
          "HERDR_PANE_ID").split()
FAKE_HC = r'''#!/bin/bash
echo "$*" >>"$HC_DIR/log"
out() { cat "$HC_DIR/$1" 2>/dev/null; exit "$(cat "$HC_DIR/$1.rc" 2>/dev/null || echo 0)"; }
case "$1" in
  run) out run ;;
  ls) case "$*" in *role=commander*) out ls.commander ;; *role=orchestrator*) out ls.orchestrator ;; *kind=verifier*) out ls.verifier ;; *) out ls.all ;; esac ;;
esac
'''
LOGGER = '#!/bin/bash\necho "$(basename "$0") $*" >>"$HC_DIR/log"\necho "$(basename "$0") 출력"\n'
FAR = 4102444800  # 2100-01-01T00:00:00Z


class SessionCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.root = self.tmp / "demo"
        self.bin = self.root / ".agents/bin"
        self.bin.mkdir(parents=True)
        for name in ("herdr-session", "herdr_lib.py"):
            os.symlink(CORE_BIN / name, self.bin / name)
        self.session = str(self.bin / "herdr-session")
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.hc_dir = self.tmp / "hc"
        self.hc_dir.mkdir()
        self.stub = self.tmp / "stub"
        self.stub.mkdir()
        self.path = "%s:/usr/bin:/bin" % self.stub
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.set_env()

    def set_env(self, **values):
        lines = ["HERDR_TMP_ON_DISK=0"] + ["%s=%s" % kv for kv in values.items()]
        (self.root / ".agents/harness.env").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def script(self, path, text):
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def fake_hc(self, **files):
        self.script(self.stub / "hc", FAKE_HC)
        empty = '{"terminals":[]}'
        for name in ("ls.all", "ls.commander", "ls.orchestrator", "ls.verifier"):
            (self.hc_dir / name).write_text(empty)
        (self.hc_dir / "run").write_text('{"address":"t9"}\n')
        for name, text in files.items():
            (self.hc_dir / name.replace("_", ".")).write_text(text)
        for name in ("herdr-watch", "herdr-view"):
            self.script(self.bin / name, LOGGER)

    def log(self):
        f = self.hc_dir / "log"
        return f.read_text(encoding="utf-8").splitlines() if f.exists() else []

    def run_session(self, *args, env=None, cwd=None):
        base = {"PATH": self.path, "HOME": str(self.home), "TZ": "UTC", "HC_DIR": str(self.hc_dir), "LANG": "C.UTF-8",
                "TERM": "xterm-256color", "COLORTERM": "truecolor"}
        base.update(env or {})
        return subprocess.run([self.session, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=base,
                              cwd=cwd or str(self.root))

    def dry(self, *args, env=None):
        p = self.run_session("--dry-run", *args, env=env)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p

    def scoped(self, role, tool, envs=(), agent=(), requested=("", ""), unsets=UNSETS, color=()):
        words = [str(self.bin / "herdr-scope"), "demo-" + role, "30%", "--", "env"]
        for v in unsets:
            words += ["-u", v]
        words += [*color, "HERDR_ROLE=" + role, "HERDR_TOOL=" + tool, "HERDR_PROJECT=demo", "HERDR_HOME=%s" % self.root,
                  "HERDR_REQUESTED_MODEL=" + requested[0], "HERDR_REQUESTED_EFFORT=" + requested[1],
                  "PATH=%s/.agents/bin:%s" % (self.root, self.path), "HERDR_SOFT_SIGNAL_TOKENS=300000", "HERDR_CTX_GUARD_OFF=1"]
        return " ".join(words + list(envs) + list(agent))

    def bg(self, role, kind, tool, **kw):
        return ("hc run --bg --json --outlive-parent --label role=%s --label project=demo --label kind=%s --cwd %s -- %s\n"
                % (role, kind, self.root, self.scoped(role, tool, unsets=UNSETS + ["NO_COLOR"], **kw)))

    def codex(self, model, effort, *tail, perm=("--yolo", "--dangerously-bypass-hook-trust")):
        return ["codex", "--no-daemon", *perm, "-m", model, "-c", 'model_reasoning_effort="%s"' % effort,
                "-c", "model_auto_compact_token_limit=400000", *tail]

    def claude(self, model, effort, *tail, slim=True, perm=("--dangerously-skip-permissions",)):
        words = ["claude", *perm, "--model", model, "--effort", effort]
        if slim:
            words += ["--no-chrome", "--settings", "%s/.agents/config/claude-slim-settings.json" % self.root]
        return words + list(tail)

    COMPACT = "CLAUDE_CODE_AUTO_COMPACT_WINDOW=400000"
    SLIM = "ENABLE_CLAUDEAI_MCP_SERVERS=false"


class DryRunTest(SessionCase):
    def test_설정이_비면_도구와_역할의_기본_모델과_effort로_띄운다(self):
        table = {("codex", "commander"): ("gpt-6.1-sol", "high"), ("codex", "orchestrator"): ("gpt-6.2-astra", "medium"),
                 ("codex", "worker-1"): ("gpt-6.1-sol", "high"), ("claude", "commander"): ("sonnet", "medium"),
                 ("claude", "orchestrator"): ("fable", "medium"), ("claude", "worker-1"): ("opus", "medium")}
        for (tool, role), (model, effort) in table.items():
            kind = "worker" if role == "worker-1" else role
            p = self.dry(role, tool)
            if tool == "codex":
                want = self.bg(role, kind, tool, agent=self.codex(model, effort))
            else:
                slim = kind != "commander"
                want = self.bg(role, kind, tool, envs=[self.COMPACT] + ([self.SLIM] if slim else []), agent=self.claude(model, effort, slim=slim))
            self.assertEqual((p.stdout, p.stderr), (want, ""), (tool, role))

    def test_임무와_모델과_effort_인자는_요청값으로_남기고_full은_Claude_맥락을_줄이지_않는다(self):
        p = self.dry("--task", "[배정] A-01", "--model", "sonnet", "--full", "--outlive-parent", "worker-1", "claude", "high")
        self.assertEqual(p.stdout, self.bg("worker-1", "worker", "claude", requested=("sonnet", "high"), envs=[self.COMPACT],
                                           agent=self.claude("sonnet", "high", "[배정] A-01", slim=False)))
        p = self.dry("--task", "t", "--model", "gpt-x", "worker-2", "codex", "low")
        self.assertEqual(p.stdout, self.bg("worker-2", "worker", "codex", requested=("gpt-x", "low"), agent=self.codex("gpt-x", "low", "t")))

    def test_뒤에서_띄우는_세션은_색을_끈_호출자의_환경을_물려받지_않는다(self):
        # Codex는 명령을 NO_COLOR=1, TERM=dumb, 빈 COLORTERM으로 실행한다. 그 안에서 띄운 워커의 화면에서 색이 빠졌다
        worker = dict(envs=[self.COMPACT, self.SLIM], agent=self.claude("opus", "medium"))
        for term in ("dumb", ""):
            with self.subTest(term=term):
                out = self.dry("worker-1", "claude", env={"NO_COLOR": "1", "TERM": term, "COLORTERM": ""}).stdout
                self.assertEqual(out, self.bg("worker-1", "worker", "claude", color=["TERM=xterm-256color", "COLORTERM=truecolor"], **worker))

    def test_사용자_터미널에서_그_자리에_여는_세션은_사용자의_색_설정을_따른다(self):
        out = self.dry("--here", "commander", "claude", env={"NO_COLOR": "1", "TERM": "dumb", "COLORTERM": ""}).stdout
        for word in ("NO_COLOR", "TERM="):
            self.assertNotIn(word, out)

    def test_자율_모드를_끄면_권한_우회_없이_띄운다(self):
        self.set_env(HERDR_AUTONOMOUS=0)
        self.assertEqual(self.dry("worker-1", "claude").stdout,
                         self.bg("worker-1", "worker", "claude", envs=[self.COMPACT, self.SLIM], agent=self.claude("opus", "medium", perm=())))
        self.assertEqual(self.dry("worker-1", "codex").stdout, self.bg("worker-1", "worker", "codex", agent=self.codex(
            "gpt-6.1-sol", "high", perm=("--sandbox", "danger-full-access", "--ask-for-approval", "on-request"))))

    def test_설정한_도구의_모델과_effort를_쓰고_다른_도구에는_모델을_넘기지_않는다(self):
        self.set_env(HERDR_WORKER_TOOL="codex", HERDR_WORKER_MODEL="gpt-6.1-terra", HERDR_WORKER_EFFORT="xhigh",
                     HERDR_ORCHESTRATOR_TOOL="claude", HERDR_ORCHESTRATOR_MODEL="opus", HERDR_ORCHESTRATOR_EFFORT="high")
        self.assertEqual(self.dry("worker-1").stdout, self.bg("worker-1", "worker", "codex", requested=("gpt-6.1-terra", "xhigh"),
                                                              agent=self.codex("gpt-6.1-terra", "xhigh")))
        self.assertEqual(self.dry("--model", "gpt-6.1-terra", "worker-1", "xhigh").stdout, self.dry("worker-1").stdout)
        self.assertEqual(self.dry("worker-1", "claude").stdout,
                         self.bg("worker-1", "worker", "claude", envs=[self.COMPACT, self.SLIM], agent=self.claude("opus", "medium")))
        # Orchestrator의 effort는 도구를 바꿔도 남는다
        self.assertEqual(self.dry("orchestrator", "codex").stdout, self.bg("orchestrator", "orchestrator", "codex", requested=("", "high"),
                                                                            agent=self.codex("gpt-6.2-astra", "high")))

    def test_설정과_다른_모델이나_effort_인자는_2로_거부한다(self):
        self.set_env(HERDR_WORKER_TOOL="codex", HERDR_WORKER_MODEL="gpt-6.1-terra", HERDR_WORKER_EFFORT="xhigh")
        p = self.run_session("--dry-run", "--model", "gpt-6.1-sol", "worker-1")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (2, "", (
            "거부: .agents/harness.env가 worker-1의 모델을 gpt-6.1-terra로 정했다(사용자 설정). 인자 --model gpt-6.1-sol을 받지 않는다.\n"
            "인자 없이 다시 띄운다. 이 값을 바꾸는 것은 사용자다: harness.env의 HERDR_WORKER_MODEL를 고치거나 비운다.\n")))
        p = self.run_session("--dry-run", "worker-1", "low")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (2, "", (
            "거부: .agents/harness.env가 worker-1의 effort을 xhigh로 정했다(사용자 설정). 인자 low을 받지 않는다.\n"
            "인자 없이 다시 띄운다. 이 값을 바꾸는 것은 사용자다: harness.env의 HERDR_WORKER_EFFORT를 고치거나 비운다.\n")))

    def test_Orchestrator_기본_모델은_한도가_차면_한_단계_내려_high로_띄우고_요청값은_비워_둔다(self):
        usage = self.home / ".claude/herdr/claude-usage.json"
        usage.parent.mkdir(parents=True)
        usage.write_text(json.dumps({"rate_limits": {"five_hour": {"used_percentage": 96, "resets_at": FAR}}}))
        p = self.dry("orchestrator", "claude")
        self.assertEqual(p.stderr, "claude 한도 96%(재설정 01-01 00:00) ≥ 95%라 Orchestrator를 fable 대신 opus/high로 띄운다.\n")
        self.assertEqual(p.stdout, self.bg("orchestrator", "orchestrator", "claude", envs=[self.COMPACT, self.SLIM], agent=self.claude("opus", "high")))
        self.assertEqual(self.dry("--model", "fable", "orchestrator", "claude").stderr, "")
        self.assertEqual(self.dry("worker-1", "claude").stderr, "")

        rollout = self.home / ".codex/sessions/2026/11/09/rollout-x.jsonl"
        rollout.parent.mkdir(parents=True)
        rollout.write_text('{"payload":{"rate_limits":{"primary":{"used_percent":97,"resets_at":%d}}}}\n' % FAR)
        p = self.dry("orchestrator", "codex", "xhigh")
        self.assertEqual(p.stderr, "codex 한도 97%(재설정 01-01 00:00) ≥ 95%라 Orchestrator를 gpt-6.2-astra 대신 gpt-6.2-sol/xhigh로 띄운다.\n")
        self.assertEqual(p.stdout, self.bg("orchestrator", "orchestrator", "codex", requested=("", "xhigh"), agent=self.codex("gpt-6.2-sol", "xhigh")))
        self.set_env(HERDR_ORCHESTRATOR_LIMIT_PCT=98)
        self.assertEqual(self.dry("orchestrator", "codex").stderr, "")

    def test_Orchestrator_하한_미달_모델은_4로_차단한다(self):
        for tool, model in (("claude", "sonnet"), ("codex", "gpt-6.1-terra")):
            p = self.run_session("--dry-run", "--model", model, "orchestrator", tool)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (4, "", (
                "[차단] Orchestrator 모델 %s/%s 거부: Claude는 Opus 이상, Codex는 Sol 이상이어야 한다.\n"
                "사용 가능한 상위 모델의 한도를 확인하고 .agents/harness.env 또는 명시 인자로 지정한다. 하한 미달 모델로 자동 대체하지 않는다.\n"
                % (tool, model))), tool)
        for tool, model in (("claude", "claude-opus-5-5"), ("claude", "claude-fable-5-2"), ("codex", "gpt-7-sol"), ("codex", "gpt-6.2-astra")):
            self.dry("--model", model, "orchestrator", tool)

    def test_틀린_인자는_2로_거부한다(self):
        self.set_env(HERDR_COMMANDER_TOOL="gemini")
        cases = [
            ([], "사용법: herdr-session"), (["--nope", "worker-1", "codex"], "사용법: herdr-session"),
            (["--task"], "사용법: herdr-session"), (["worker-1", "codex", "high", "extra"], "사용법: herdr-session"),
            (["Worker 1", "codex"], "role은 소문자·숫자·-·_ 만 쓴다: Worker 1\n"),
            (["verifier-1", "codex"], "검증 세션은 띄우지 않는다. 독립 검증은 작업한 워커가 herdr-verify로 검증 서브에이전트를 띄워 맡긴다.\n"),
            (["worker-1"], "도구를 정하지 못했다. 인자로 codex|claude를 주거나 .agents/harness.env에 HERDR_WORKER_TOOL를 둔다\n"),
            (["commander"], "알 수 없는 도구: gemini\n사용법: herdr-session"),
        ]
        for args, head in cases:
            p = self.run_session("--dry-run", *args)
            self.assertEqual((p.returncode, p.stdout), (2, ""), args)
            self.assertTrue(p.stderr.startswith(head), (args, p.stderr))

    def test_here는_hc_터미널_밖이면_새_터미널을_열고_안이면_그_터미널에_라벨을_붙인다(self):
        p = self.dry("--here", "commander", "codex", env={"HERDR_PANE_ID": "w9:p1"})
        self.assertEqual(p.stdout, "hc run --bg --json --label role=commander --label project=demo --cwd %s -- %s && hc attach <새 터미널>\n" % (
            self.root, self.scoped("commander", "codex", envs=["HERDR_VIEW_ANCHOR=w9:p1"], agent=self.codex("gpt-6.1-sol", "high"))))
        p = self.dry("--here", "commander", "codex", env={"HERDR_PANE_ID": "w0:p0", "HC_TERMINAL_ID": "t5"})
        self.assertEqual(p.stdout, "hc label t5 role=commander project=demo && %s\n"
                         % self.scoped("commander", "codex", agent=self.codex("gpt-6.1-sol", "high")))
        p = self.dry("worker-1", "codex", env={"HERDR_PANE_ID": "w0:p0", "HERDR_VIEW_ANCHOR": "w9:p1"})
        self.assertEqual(p.stdout, self.bg("worker-1", "worker", "codex", envs=["HERDR_VIEW_ANCHOR=w9:p1"], agent=self.codex("gpt-6.1-sol", "high")))


class LaunchTest(SessionCase):
    def test_워커는_주소를_내고_보기_패널을_열며_감시자는_띄우지_않는다(self):
        self.fake_hc()
        p = self.run_session("worker-1", "codex", env={"HERDR_VIEW_ANCHOR": "w9:p1"})
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "t9\n", "herdr-view 출력\n"))
        self.assertEqual(self.log(), [
            "ls --json --label project=demo", "ls --json --label project=demo --label role=commander",
            "ls --json --label project=demo --label role=orchestrator", "ls --json --label project=demo --label kind=verifier",
            self.bg("worker-1", "worker", "codex", envs=["HERDR_VIEW_ANCHOR=w9:p1"], agent=self.codex("gpt-6.1-sol", "high"))[3:-1],
            "herdr-view w9:p1 t9 worker-1"])

    def test_Commander는_감시자를_띄우고_보기_패널_설정을_끄면_열지_않는다(self):
        self.fake_hc()
        self.set_env(HERDR_VIEW_PANES=0)
        p = self.run_session("commander", "codex", env={"HERDR_VIEW_ANCHOR": "w9:p1"})
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "t9\n", "herdr-watch 출력\n"))
        self.assertEqual(self.log()[-1], "herdr-watch --ensure")

    def test_Commander가_없으면_Orchestrator를_2로_거부하고_no_commander면_띄운다(self):
        self.fake_hc()
        p = self.run_session("orchestrator", "codex")
        self.assertEqual((p.returncode, p.stdout), (2, ""))
        self.assertEqual(p.stderr.split("\n")[:2], [
            "Orchestrator 시작 요청: codex/gpt-6.2-astra, effort=medium (실제 세션 화면 미확인)",
            "거부: demo에 Commander(role=commander 라벨)가 없다. 이대로 띄우면 Orchestrator의 보고와 결정 요청이 사용자에게 닿지 않는다."])
        self.assertEqual(self.log(), ["ls --json --label project=demo --label role=commander"])
        p = self.run_session("--no-commander", "orchestrator", "codex")
        self.assertEqual((p.returncode, p.stdout), (0, "t9\n"))
        (self.hc_dir / "ls.commander").write_text('{"terminals":[{"address":"t1"}]}')
        self.assertEqual(self.run_session("orchestrator", "codex").returncode, 0)

    def test_워커_수는_전체에서_Commander와_Orchestrator와_옛_검증_세션을_빼고_정원이면_1로_거부한다(self):
        four = '{"terminals":[{"address":"t1"},{"address":"t2"},{"address":"t3"},{"address":"t4"}]}'
        one = '{"terminals":[{"address":"t1"}]}'
        self.fake_hc(ls_all=four, ls_orchestrator=one, ls_verifier=one)
        self.set_env(HERDR_MAX_WORKERS=2)
        p = self.run_session("worker-3", "codex")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (1, "", "워커가 이미 2개다(HERDR_MAX_WORKERS=2). 쉬는 세션을 정리해 재사용한다.\n"))
        self.set_env(HERDR_MAX_WORKERS=3)
        self.assertEqual(self.run_session("worker-3", "codex").stdout, "t9\n")

    def test_hc가_틀린_출력을_내면_셸_판과_같은_문구와_끝_코드를_낸다(self):
        self.fake_hc(ls_all="not json")
        p = self.run_session("worker-1", "codex")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "t9\n", "jq: parse error: hc 출력이 JSON이 아니다\n"))
        self.fake_hc(ls_all="[1]\n")
        p = self.run_session("worker-1", "codex")
        self.assertEqual((p.returncode, p.stdout, p.stderr),
                         (0, "t9\n", 'jq: error (at <stdin>:1): Cannot index array with string "terminals"\n'))
        self.fake_hc(ls_verifier='{"terminals":true}')
        p = self.run_session("worker-1", "codex")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "t9\n", (
            "jq: error (at <stdin>:0): boolean (true) has no length\n"
            "%s: 0 - 0 - 0 - : syntax error: operand expected (error token is \" \")\n" % self.session)))
        self.fake_hc(ls_verifier='{"terminals":[]}')
        (self.hc_dir / "ls.verifier.rc").write_text("3")
        p = self.run_session("worker-1", "codex")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (3, "", ""))
        self.fake_hc(ls_commander='{"terminals":2.5}')
        (self.hc_dir / "ls.verifier.rc").unlink()
        p = self.run_session("orchestrator", "codex")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("%s: [[: 2.5: syntax error: invalid arithmetic operator (error token is \".5\")\n" % self.session, p.stderr)

    def test_hc_run이_주소를_주지_않으면_실패한다(self):
        self.fake_hc(run="{}")
        p = self.run_session("worker-1", "codex")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (1, "", "hc 터미널을 열지 못했다\n"))
        self.fake_hc(run='"x"')
        p = self.run_session("worker-1", "codex")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (5, "", 'jq: error (at <stdin>:0): Cannot index string with string "address"\n'))
        self.fake_hc(run='{"address":"t9"}')
        (self.hc_dir / "run.rc").write_text("7")
        self.assertEqual(self.run_session("worker-1", "codex").returncode, 7)

    def test_hc가_없으면_127로_끝난다(self):
        p = self.run_session("worker-1", "codex")
        self.assertEqual((p.returncode, p.stdout), (127, ""))
        self.assertEqual(p.stderr.split("\n")[-2], "%s: hc: command not found" % self.session)
        p = self.run_session("--here", "commander", "codex")
        self.assertEqual((p.returncode, p.stdout, p.stderr),
                         (1, "", "hc(herdr-core)가 없다. 설치: curl -fsSL https://releases.herdr.dev/core/install.sh | sh\n"))

    def test_here는_터미널_밖에서_연_터미널에_붙고_안에서는_라벨을_붙인_뒤_그_자리에서_실행한다(self):
        self.fake_hc()
        self.script(self.stub / "herdr", LOGGER)
        p = self.run_session("--here", "commander", "codex", env={"HERDR_PANE_ID": "w9:p1"})
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", "herdr-watch 출력\n"))
        self.assertEqual(self.log()[0], "herdr-watch --ensure")
        self.assertEqual(self.log()[2:], ["herdr pane rename w9:p1 commander", "attach t9"])
        (self.hc_dir / "log").unlink()
        self.script(self.bin / "herdr-scope", '#!/bin/bash\necho "scope $PWD $1 $2"\n')
        p = self.run_session("--here", "worker-1", "codex", env={"HC_TERMINAL_ID": "t5"}, cwd=str(self.tmp))
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "scope %s demo-worker-1 30%%\n" % self.root, ""))
        self.assertEqual(self.log(), ["label t5 role=worker-1 project=demo"])


if __name__ == "__main__":
    unittest.main()
