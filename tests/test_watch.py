"""herdr-watch가 한 번 살필 때 하는 일(재기동, 알림, 대신 정리, 상태 조회)과 --poll·--status·--stop의 출력·끝 코드·파일."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest


CORE = Path(__file__).resolve().parents[1] / "core"
# hc ls는 실제처럼 주소와 상태만 주고, 시각·라벨·argv는 hc get이 준다
FAKE_HC = r'''#!/usr/bin/env python3
import json, os, sys
d, a = os.environ["HC_DIR"], sys.argv[1:]
with open(d + "/log", "a", encoding="utf-8") as f:
    f.write(json.dumps(["hc"] + a, ensure_ascii=False) + "\n")
world = json.load(open(d + "/hc.json", encoding="utf-8"))
if a[0] == "ls":
    role = next((x[5:] for x in a if x.startswith("role=")), "")
    hit = [t for t in world["terminals"] if (not role or t["labels"]["role"] == role) and ("--all" in a or t["state"] != "finished")]
    print(json.dumps({"terminals": [{"address": t["address"], "state": t["state"]} for t in hit]}))
elif a[0] == "get":
    for t in world["terminals"]:
        if t["address"] == a[1]:
            print(json.dumps(t))
elif a[0] == "send":
    sys.exit(world.get("send_rc", 0))
'''
SIBLING = r'''#!/usr/bin/env python3
import json, os, sys
d, name = os.environ["HC_DIR"], os.path.basename(sys.argv[0])
with open(d + "/log", "a", encoding="utf-8") as f:
    f.write(json.dumps([name] + sys.argv[1:], ensure_ascii=False) + "\n")
if os.path.exists("%s/%s.out" % (d, name)):
    sys.stdout.write(open("%s/%s.out" % (d, name), encoding="utf-8").read())
sys.exit(int(open("%s/%s.rc" % (d, name)).read()) if os.path.exists("%s/%s.rc" % (d, name)) else 0)
'''


def term(address, role, state="running", **more):
    return dict({"address": address, "state": state, "labels": {"role": role}, "created_ms": int(address[1:])}, **more)


class WatchCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.root = self.tmp / "demo"
        self.bin = self.root / ".agents/bin"
        self.bin.mkdir(parents=True)
        (self.root / ".agents/hooks").mkdir()
        os.symlink(CORE / "bin/herdr-watch", self.bin / "herdr-watch")
        os.symlink(CORE / "bin/herdr_lib.py", self.bin / "herdr_lib.py")
        os.symlink(CORE / "hooks/commander-input.sh", self.root / ".agents/hooks/commander-input.sh")
        (self.root / ".agents/harness.env").write_text("")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.watch = str(self.bin / "herdr-watch")
        self.home = self.tmp / "home"
        self.dir = self.home / ".claude/herdr/handoff/demo"
        self.dir.mkdir(parents=True)
        self.state = self.dir / "watch"
        self.hc_dir = self.tmp / "hc"
        self.hc_dir.mkdir()
        self.stub = self.tmp / "stub"
        self.stub.mkdir()
        self.script(self.stub / "hc", FAKE_HC)
        for name in ("herdr-session", "herdr-notify", "herdr-clear", "herdr-end-report"):
            self.script(self.bin / name, SIBLING)
        self.world()
        self.now = int(time.time())

    def script(self, path, text):
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def world(self, *terminals, **more):
        (self.hc_dir / "hc.json").write_text(json.dumps(dict({"terminals": list(terminals)}, **more)), encoding="utf-8")

    def reply(self, name, out="", rc=0):
        (self.hc_dir / (name + ".out")).write_text(out, encoding="utf-8")
        (self.hc_dir / (name + ".rc")).write_text(str(rc))

    def calls(self, name=None):
        f = self.hc_dir / "log"
        rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []
        return [r[1:] for r in rows if r[0] == name] if name else rows

    def forget_calls(self):
        (self.hc_dir / "log").write_text("")

    def run_watch(self, *args, env=None):
        base = {"PATH": "%s:/usr/bin:/bin" % self.stub, "HOME": str(self.home), "TZ": "UTC", "HC_DIR": str(self.hc_dir), "LANG": "C.UTF-8",
                "HERDR_PROJECT": "demo", "HERDR_WATCH": "1", "XDG_RUNTIME_DIR": "/nonexistent"}
        base.update(env or {})
        return subprocess.run([self.watch, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=base, cwd=str(self.root))

    def once(self):
        p = self.run_watch("--once")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    def logged(self):
        f = self.dir / "watch.log"
        return [x.split(" ", 1)[1] for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []

    def pending(self):
        f = self.dir / "pending-decisions.md"
        return f.read_text(encoding="utf-8") if f.exists() else ""

    def dead(self, address, role="orchestrator", **more):
        return term(address, role, "finished", **dict({"finished_ms": self.now * 1000}, **more))


class OrchestratorTest(WatchCase):
    def test_비정상으로_끝난_Orchestrator를_이전_도구로_재개_임무와_함께_다시_띄우고_알린다(self):
        self.world(self.dead("t50", reason="holder_lost", argv=["env", "HERDR_TOOL=claude", "claude"]),
                   self.dead("t51", "worker-1", reason="holder_lost"), self.dead("t9", "worker-2", reason="exited", exit_code=0))
        (self.dir / ".orchestrator.clear-request").write_text("%d\n" % self.now)
        self.reply("herdr-session", "Orchestrator 시작 요청\nt60\n")
        self.once()
        (args,) = self.calls("herdr-session")
        self.assertEqual(args[:2] + args[3:], ["--no-commander", "--task", "orchestrator", "claude"])
        self.assertTrue(args[2].startswith("재개 — 이전 Orchestrator(t50)가 holder_lost로 끝나 감시자(herdr-watch)가 다시 띄웠다. 같은 때 끝난 세션: "), args[2])
        self.assertIn("worker-1(t51)", args[2])
        self.assertNotIn("worker-2(t9)", args[2])
        self.assertTrue(args[2].endswith("보내지 못한 사용자 결정이 있었는지 pending-decisions.md를 확인한다."), args[2])
        (note,) = self.calls("herdr-notify")
        self.assertEqual(note[0], "Orchestrator 자동 재기동")
        self.assertTrue(note[1].startswith("holder_lost로 끝난 Orchestrator(t50)를 다시 띄웠다(t60). 요청 모델·effort는 시작 명령에서 확인하고 "
                                           "실제 화면에서도 확인한다. 같이 끝난 세션: "), note[1])
        self.assertIn("Orchestrator(t50) holder_lost — 다시 띄움: Orchestrator 시작 요청\nt60 (요청 claude/설정·기본값/설정·기본값; 실제 화면 미확인)\n",
                      (self.dir / "watch.log").read_text(encoding="utf-8"))
        self.assertTrue((self.state / "handled.t50").exists())
        self.assertFalse((self.dir / ".orchestrator.clear-request").exists())
        self.assertEqual(len((self.state / "restarts").read_text().split()), 1)
        self.forget_calls()
        self.once()
        self.assertEqual(self.calls("herdr-session"), [])

    def test_설정이_비면_이전_Codex_세션의_요청_모델과_effort를_넘기고_설정이_있으면_넘기지_않는다(self):
        argv = ["env", "HERDR_TOOL=codex", "codex", "-m", "gpt-6.2-astra", "-c", 'model_reasoning_effort="xhigh"']
        self.world(self.dead("t50", signal=9, reason="exited", argv=argv))
        self.once()
        self.assertEqual([a[:2] + a[3:] for a in self.calls("herdr-session")],
                         [["--no-commander", "--task", "--model", "gpt-6.2-astra", "orchestrator", "codex", "xhigh"]])
        self.assertIn("Orchestrator(t50) SIGKILL(OOM 등) — 다시 띄움:  (요청 codex/gpt-6.2-astra/xhigh; 실제 화면 미확인)", self.logged())

        argv = ["env", "HERDR_TOOL=codex", "HERDR_REQUESTED_MODEL=", "HERDR_REQUESTED_EFFORT=", "codex", "-m", "gpt-6.2-sol", "-c",
                'model_reasoning_effort="high"']
        self.world(self.dead("t51", reason="holder_lost", argv=argv))
        self.forget_calls()
        self.once()
        self.assertEqual([a[:2] + a[3:] for a in self.calls("herdr-session")], [["--no-commander", "--task", "orchestrator", "codex"]])

        (self.root / ".agents/harness.env").write_text("HERDR_ORCHESTRATOR_TOOL=claude\nHERDR_ORCHESTRATOR_MODEL=opus\n")
        self.world(self.dead("t52", reason="holder_lost", argv=["env", "HERDR_TOOL=claude", "claude", "--model", "fable", "--effort", "high"]))
        self.forget_calls()
        self.once()
        self.assertEqual([a[:2] + a[3:] for a in self.calls("herdr-session")], [["--no-commander", "--task", "orchestrator", "high"]])

    def test_살아_있거나_hc_kill로_끝났거나_오래전에_끝난_것은_다시_띄우지_않는다(self):
        old = (self.now - 7200) * 1000
        for terms, handled in (([self.dead("t50", reason="holder_lost"), term("t54", "orchestrator")], None),
                               ([self.dead("t52", reason="killed", signal=9)], "t52"),
                               ([self.dead("t53", reason="holder_lost", finished_ms=old)], "t53"),
                               ([self.dead("t55", reason="exited", exit_code=0)], "t55")):
            self.world(*terms)
            self.once()
            self.assertEqual(self.calls("herdr-session") + self.calls("herdr-notify"), [], terms)
            self.assertEqual(sorted(x.name for x in self.state.glob("handled.*")), ["handled." + handled] if handled else [], terms)
            for f in self.state.glob("handled.*"):
                f.unlink()

    def test_0이_아닌_끝_코드로_끝났으면_다시_띄우지_않고_차단을_남기고_알린다(self):
        self.world(self.dead("t57", reason="exited", exit_code=7))
        self.once()
        stop = ("[차단] Orchestrator(t57)가 끝 코드 7 로 종료됐다. 모델 한도·시작 오류와 실제 세션 모델을 확인한다. "
                "Claude Opus/Fable 또는 Codex Sol/Astra 중 사용 가능한 모델로 재개하고 하한 미달 대체는 하지 않는다.")
        self.assertEqual(self.pending(), "- %s\n" % stop)
        self.assertEqual(self.calls("herdr-notify")[0], ["[차단] Orchestrator 종료", stop])
        self.assertEqual(self.calls("herdr-session"), [])
        self.assertEqual(self.logged()[0], stop)
        self.assertTrue((self.state / "handled.t57").exists())

    def test_한_시간_재기동_상한에_닿으면_띄우지_않고_차단을_남긴다(self):
        self.state.mkdir(exist_ok=True)
        (self.state / "restarts").write_text("%d\n%d\n1\n%d\n" % (self.now, self.now - 10, self.now - 20))
        self.world(self.dead("t53", reason="holder_lost"))
        self.once()
        stop = ("[차단] Orchestrator(t53) holder_lost 뒤 자동 재기동 3회로 상한에 도달했다. 모델 한도·실제 세션 모델·메모리 상태를 확인하고, "
                "Claude Opus/Fable 또는 Codex Sol/Astra 중 사용 가능한 모델로 재개한다. 하한 미달 대체는 금지한다.")
        self.assertEqual(self.pending(), "- %s\n" % stop)
        self.assertEqual(self.calls("herdr-notify")[0], ["[차단] Orchestrator 자동 재기동 중단", stop])
        self.assertEqual(self.calls("herdr-session"), [])
        self.assertEqual(self.logged()[0], "Orchestrator(t53) holder_lost — 한 시간 재기동 상한(3)이라 띄우지 않음")
        self.assertTrue((self.state / "handled.t53").exists())

    def test_실행기가_4로_거부하면_차단을_남기고_그_밖의_실패는_다음에_다시_시도한다(self):
        self.world(self.dead("t56", reason="holder_lost"))
        self.reply("herdr-session", "[차단] 모델 거부\n", 4)
        self.once()
        self.assertEqual(self.pending(), "- [차단] Orchestrator(t56) holder_lost 뒤 재기동 중지: [차단] 모델 거부 "
                         "Claude Opus/Fable 또는 Codex Sol/Astra 한도와 설정을 확인한다.\n")
        self.assertEqual(self.calls("herdr-notify")[0],
                         ["[차단] Orchestrator 재기동 중지", "holder_lost로 끝난 Orchestrator(t56)를 다시 띄우지 못했다: [차단] 모델 거부"])
        self.assertTrue((self.state / "handled.t56").exists())

        self.world(self.dead("t58", reason="holder_lost"))
        self.reply("herdr-session", "hc 터미널을 열지 못했다\n", 1)
        self.forget_calls()
        self.once()
        self.assertEqual(self.calls("herdr-notify")[0],
                         ["Orchestrator 재기동 실패", "holder_lost로 끝난 Orchestrator(t58)를 다시 띄우지 못했다: hc 터미널을 열지 못했다"])
        self.assertFalse((self.state / "handled.t58").exists())
        self.assertIn("Orchestrator(t58) holder_lost — 다시 띄우지 못함: hc 터미널을 열지 못했다", self.logged())
        self.forget_calls()
        self.once()
        self.assertEqual(len(self.calls("herdr-session")), 1)


class CommanderTest(WatchCase):
    def test_Commander가_없으면_전하지_못한_결정_요청을_알리고_간격_안에는_다시_알리지_않는다(self):
        pending = self.dir / "pending-decisions.md"
        pending.write_text("- 11-13 10:00 [완료] A-1 (orchestrator)\n- 11-13 10:05 [차단] B-1 (orchestrator)\n", encoding="utf-8")
        self.once()
        self.assertEqual(self.calls("herdr-notify"), [[
            "결정 요청 2건 대기(Commander 없음)",
            "- 11-13 10:05 [차단] B-1 (orchestrator) — herdr 패널에서 .agents/bin/herdr-session --here commander 로 Commander를 띄우면 전달된다. "
            "파일: %s" % pending]])
        self.assertEqual(self.logged(), ["Commander 없음, 전하지 못한 보고 2건 — 사용자에게 알림"])
        self.forget_calls()
        self.once()
        self.assertEqual(self.calls("herdr-notify"), [])

        (self.state / "notified").write_text("%d\n" % (self.now - 10))
        with pending.open("a", encoding="utf-8") as f:
            f.write("- 11-13 10:10 [승인요청] D-09 배포 (orchestrator)\n- 11-13 10:11 [완료] C-1 (orchestrator)\n")
        self.once()
        self.assertEqual(self.calls("herdr-notify")[0][0], "[승인요청] 1건 대기(Commander 없음)")
        self.assertTrue(self.calls("herdr-notify")[0][1].startswith("- 11-13 10:10 [승인요청] D-09 배포 (orchestrator) — herdr 패널에서"))

    def test_Commander가_있으면_결정_요청을_알리지_않는다(self):
        (self.dir / "pending-decisions.md").write_text("- x\n")
        self.world(term("t7", "commander"))
        self.once()
        self.assertEqual(self.calls("herdr-notify"), [])

    def test_Commander가_비정상으로_끝났으면_한_번_알린다(self):
        self.world(self.dead("t7", "commander", reason="holder_lost"))
        self.once()
        self.once()
        self.assertEqual(self.calls("herdr-notify"), [[
            "Commander가 끝났다", "Commander(t7)가 holder_lost로 끝났다. herdr 패널에서 .agents/bin/herdr-session --here commander 로 다시 띄운다."]])
        self.assertEqual(self.logged(), ["Commander(t7) holder_lost로 끝남 — 사용자에게 알림"])


class ClearTest(WatchCase):
    def request(self, ago):
        (self.dir / ".orchestrator.clear-request").write_text("%d\n" % (self.now - ago))
        return self.dir / ".orchestrator.clear-request"

    def test_Commander가_없으면_쉬는_Orchestrator를_대신_정리한다(self):
        req = self.request(600)
        self.world(term("t61", "orchestrator"))
        self.reply("herdr-clear", "정리했다\n")
        self.once()
        self.assertEqual(self.calls("herdr-clear"), [["--if-idle", "orchestrator"]])
        self.assertEqual(self.logged(), ["[CLEAR 요청](10분 전)을 대신 처리: 정리했다"])
        self.assertTrue(req.exists())

    def test_대신_정리하지_못하면_이유를_남긴다(self):
        self.request(600)
        self.world(term("t61", "orchestrator"))
        self.reply("herdr-clear", "일하는 중\n", 3)
        self.once()
        self.assertEqual((self.state / "clear.last").read_text(encoding="utf-8"), "일하는 중\n")
        self.assertEqual(self.logged(), [])

    def test_Commander가_있고_시한_전이면_두고_시한이_지나면_대신_정리한다(self):
        req = self.request(600)
        self.world(term("t61", "orchestrator"), term("t62", "commander"))
        self.once()
        self.assertEqual(self.calls("herdr-clear"), [])
        self.assertTrue(req.exists())
        self.request(4000)
        self.once()
        self.assertEqual(self.calls("herdr-clear"), [["--if-idle", "orchestrator"]])

    def test_이미_정리됐거나_Orchestrator가_없거나_요청보다_나중에_뜬_것이면_요청을_지운다(self):
        req = self.request(600)
        (self.dir / "sessions.tsv").write_text("epoch\ttime\trole\ttool\tmodel\tsession_id\tsource\ttranscript\tterminal\n"
                                               "%d\tt\torchestrator\tclaude\tm\ts9\tclear\t\tt61\n" % (self.now - 60))
        self.world(term("t61", "orchestrator"))
        self.once()
        self.assertFalse(req.exists())
        self.assertEqual(self.logged(), ["[CLEAR 요청]은 요청 뒤 Orchestrator가 이미 정리돼 지움"])
        (self.dir / "sessions.tsv").unlink()

        req = self.request(600)
        self.world()
        self.once()
        self.assertFalse(req.exists())

        req = self.request(600)
        self.world(term("t61", "orchestrator", created_ms=(self.now - 30) * 1000))
        self.once()
        self.assertFalse(req.exists())
        self.assertEqual(self.logged()[-1], "[CLEAR 요청]이 지금 Orchestrator보다 오래돼 지움")
        self.assertEqual(self.calls("herdr-clear"), [])


class PollTest(WatchCase):
    def poll_on(self, started_ago=1000, idle=300, every=0, stall=1800, goal="목표 A"):
        self.state.mkdir(exist_ok=True)
        (self.state / "poll").write_text("p_started=%d\np_idle=%d\np_every=%d\np_stall=%d\np_goal='%s'\n"
                                         % (self.now - started_ago, idle, every, stall, goal), encoding="utf-8")

    def sent(self):
        return [a[1:] for a in self.calls("hc") if a[0] == "send"]

    def test_무입력_시간이_차면_Commander에_상태_조회를_보내고_변동이_없으면_보내지_않는다(self):
        self.poll_on()
        self.world(term("t7", "commander", status={"state": "idle"}), term("t3", "worker-1", status={"state": "idle"}))
        self.once()
        ((to, msg),) = self.sent()
        self.assertEqual(to, "t7")
        self.assertEqual(msg, (
            "[상태 조회] 사용자 입력 없이 16분(감시자 herdr-watch --poll, 0초 간격). 바뀐 것: 첫 조회. 목표: 목표 A. "
            "docs/status/status-board.md와 hc ls --label project=demo 로 지금 상태를 읽는다. 완료·차단·결정 요청처럼 사용자가 알아야 할 "
            "변화만 짧게 알리고, 없으면 한 줄로 끝낸다. Orchestrator를 깨워 상태를 묻지 않는다. Orchestrator의 최종 [완료]를 시작 계약 "
            "전체로 확인했으면 .agents/bin/herdr-watch --poll done \"<근거>\" 로 이 조회를 끝낸다."))
        self.assertEqual((self.state / "poll.snap").read_text(encoding="utf-8"),
                         "file status-board.md -\nfile pending-decisions.md -\nreports \nsession worker-1(t3) idle\n")
        self.assertEqual(self.logged(), ["상태 조회: Commander(t7)에 보냄 — 첫 조회"])
        self.once()
        self.once()
        self.assertEqual(len(self.sent()), 1)
        self.assertEqual(self.logged()[1:], ["상태 조회: 지난 조회 뒤 변동 없음 — 보내지 않음"])

    def test_바뀐_상태판과_보고와_세션_상태를_적어_보낸다(self):
        self.poll_on()
        self.world(term("t7", "commander", status="idle"), term("t3", "worker-1", status={"state": "idle"}))
        (self.dir / "reports.tsv").write_text("epoch\ttime\trole\tsession_id\ttag\ttask\tsha\n")
        self.once()
        (self.root / "docs/status").mkdir(parents=True)
        (self.root / "docs/status/status-board.md").write_text("판\n", encoding="utf-8")
        with (self.dir / "reports.tsv").open("a", encoding="utf-8") as f:
            f.write("1\tx\tworker-1\ts1\t완료\tA-1\tabc\n")
        self.world(term("t7", "commander", status="idle"), term("t3", "worker-1", status={"state": "working"}), term("t4", "worker-2"))
        self.once()
        self.assertIn(" 바뀐 것: 상태판; 보고 1건(worker-1 [완료] A-1); 세션 worker-1(t3) idle→working, worker-2(t4) 없음→running. 목표: ",
                      self.sent()[-1][1])

    def test_Commander가_일하는_중이면_미루고_한_번만_기록한다(self):
        self.poll_on()
        self.world(term("t7", "commander", status={"state": "working"}))
        self.once()
        self.once()
        self.assertEqual(self.sent(), [])
        self.assertEqual(self.logged(), ["상태 조회: Commander(t7)가 일하는 중이라 미룸"])

    def test_오래_변동이_없으면_멈춤_확인을_한_번_보낸다(self):
        self.poll_on(stall=100)
        self.world(term("t7", "commander", status={"state": "idle"}))
        self.once()
        (self.state / "poll.last").write_text("%d\n" % (self.now - 200))
        self.once()
        self.assertIn(" 바뀐 것: 3분째 변동 없음 — 멈춘 곳이 없는지 본다. 목표: ", self.sent()[-1][1])

    def test_사용자_입력이_최근이거나_Commander가_없거나_보내지_못하면_조회_시각을_남기지_않는다(self):
        self.poll_on()
        self.world(term("t7", "commander", status={"state": "idle"}))
        (self.dir / ".commander.input").write_text("%d\n" % (self.now - 10))
        self.once()
        self.assertEqual(self.sent(), [])
        (self.dir / ".commander.input").unlink()

        self.world()
        self.once()
        self.assertEqual(self.sent(), [])

        self.world(term("t7", "commander", status={"state": "idle"}), send_rc=1)
        self.once()
        self.assertEqual(len(self.sent()), 1)
        self.assertFalse((self.state / "poll.last").exists())
        self.assertEqual(self.logged(), ["상태 조회: Commander(t7)에 보내지 못함"])

    def test_hook_기록이_없어도_대화_기록의_사용자_입력으로_무입력_시간을_잰다(self):
        self.poll_on()
        self.world(term("t7", "commander", status={"state": "idle"}))
        transcript = self.tmp / "commander.jsonl"
        (self.dir / "sessions.tsv").write_text("epoch\ttime\trole\ttool\tmodel\tsession_id\tsource\ttranscript\tterminal\n"
                                               "1\tt\tcommander\tclaude\tm\ts1\tstartup\t%s\tt7\n" % transcript)

        def stamp(ago):
            return time.strftime("%Y-%m-%dT%H:%M:%S.123Z", time.gmtime(self.now - ago))
        rows = [{"type": "user", "timestamp": stamp(20), "message": {"content": "진행 상황 알려줘"}},
                {"type": "user", "timestamp": stamp(5), "message": {"content": [{"type": "tool_result", "content": "x"}]}},
                {"type": "user", "timestamp": stamp(4), "isMeta": True, "message": {"content": "메타"}},
                {"type": "user", "timestamp": stamp(3), "message": {"content": "[상태 조회] 사용자 입력 없이"}}]
        transcript.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        self.once()
        self.assertEqual(self.sent(), [])

        rows[0]["timestamp"] = stamp(900)
        transcript.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        self.once()
        self.assertTrue(self.sent()[0][1].startswith("[상태 조회] 사용자 입력 없이 15분(감시자"), self.sent())

        codex = [{"type": "response_item", "timestamp": stamp(30), "payload": {"type": "message", "role": "user",
                                                                               "content": [{"type": "input_text", "text": "계속 진행"}]}}]
        transcript.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in codex), encoding="utf-8")
        (self.state / "poll.last").unlink()
        self.forget_calls()
        self.once()
        self.assertEqual(self.sent(), [])


class PollCommandTest(WatchCase):
    def poll(self, *args):
        return self.run_watch("--poll", *args, env={"HERDR_WATCH": "0"})

    def test_켜면_설정과_목표를_남기고_다시_켜면_설정만_바꾼다(self):
        self.assertEqual(self.poll("status").stdout, "상태 조회: 꺼짐\n")
        p = self.poll("on", "--idle", "60", "--every", "30", "it's 목표")
        self.assertEqual((p.returncode, p.stdout, p.stderr),
                         (0, "상태 조회: 켰다 — 사용자 입력이 60초 없으면 30초마다 Commander에 [상태 조회]를 보낸다\n", ""))
        lines = (self.state / "poll").read_text(encoding="utf-8").split("\n")
        self.assertRegex(lines[0], r"^p_started=\d+$")
        self.assertEqual(lines[1:], ["p_idle=60", "p_every=30", "p_stall=1800", "p_goal='it'\\''s 목표'", ""])
        self.assertEqual((self.state / "poll.goal").read_text(encoding="utf-8"), "it's 목표\n")
        (self.state / "poll.last").write_text("1\n")
        p = self.poll("on", "--stall", "90")
        self.assertEqual(p.stdout, "상태 조회: 이미 켜져 있어 설정을 바꿨다 — 사용자 입력이 300초 없으면 300초마다 Commander에 [상태 조회]를 보낸다\n")
        self.assertFalse((self.state / "poll.last").exists())
        self.assertEqual((self.state / "poll.goal").read_text(encoding="utf-8"), "시작 계약\n")
        self.assertEqual(self.logged(), ["상태 조회 켬: 무입력 60초 뒤 30초 간격, 목표: it's 목표", "상태 조회 갱신: 무입력 300초 뒤 300초 간격, 목표: 시작 계약"])
        self.assertEqual(self.poll("status").stdout, (
            "상태 조회: 켜짐 — 무입력 300초 뒤 300초 간격(변동 없으면 90초까지 보내지 않음), 목표: 시작 계약\n"
            "  마지막 사용자 입력: 없음 · 마지막 조회: 아직\n"))
        (self.dir / ".commander.input").write_text("%d\n" % (self.now - 130))
        (self.state / "poll.last").write_text("%d\n" % (self.now - 70))
        self.assertEqual(self.poll("status").stdout.split("\n")[1], "  마지막 사용자 입력: 2분 전 · 마지막 조회: 1분 전")

    def test_틀린_켜기_인자는_거부한다(self):
        for args, rc, err in ((["on", "--every", "5m"], 2, "--idle·--every·--stall은 초 단위 숫자다\n"),
                              (["on", "--bogus"], 2, "모르는 옵션: --bogus\n"),
                              (["on", "--idle"], 1, "%s: $2: unbound variable\n" % self.watch),
                              (["nope"], 2, '사용: herdr-watch --poll on [--idle 초] [--every 초] [--stall 초] ["<목표>"] | off | done "<근거>" | status\n')):
            p = self.poll(*args)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (rc, "", err), args)
            self.assertFalse((self.state / "poll").exists(), args)

    def test_끝낼_때는_근거를_남기고_설정을_지운다(self):
        self.assertEqual(self.poll("off").stdout, "상태 조회: 꺼져 있다\n")
        self.poll("on", "목표 A")
        p = self.poll("done")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (2, "", "--poll done \"<완료 근거>\"(최종 [완료]를 확인한 근거)를 적는다\n"))
        self.assertTrue((self.state / "poll").exists())
        p = self.poll("done", "최종", "[완료] 확인")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "상태 조회: 끝냈다(done)\n", ""))
        self.assertEqual(sorted(x.name for x in self.state.glob("poll*")), ["poll.history"])
        self.assertRegex((self.state / "poll.history").read_text(encoding="utf-8"), r"^\S+\tdone\t목표 A\t최종 \[완료\] 확인\n$")
        self.assertEqual(self.logged()[-1], "상태 조회 끝(done): 최종 [완료] 확인")
        self.poll("on")
        self.assertEqual(self.poll("off").stdout, "상태 조회: 끝냈다(off)\n")
        self.assertEqual(self.logged()[-1], "상태 조회 끝(off): 사용자 중지")


class ControlTest(WatchCase):
    def test_끄면_돌던_감시자를_끝내고_상태는_없음과_기록_끝을_낸다(self):
        p = self.run_watch("--status")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (1, "감시자: 없음\n", ""))
        self.state.mkdir(exist_ok=True)
        proc = subprocess.Popen(["sleep", "60"])
        self.addCleanup(proc.kill)
        (self.state / "pid").write_text("%d\n" % proc.pid)
        (self.dir / "watch.log").write_text("".join("줄 %d\n" % i for i in range(7)), encoding="utf-8")
        p = self.run_watch("--status")
        self.assertEqual((p.returncode, p.stdout), (0, "감시자: 돈다(pid %d)\n줄 2\n줄 3\n줄 4\n줄 5\n줄 6\n" % proc.pid))
        p = self.run_watch("--stop")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "감시자: 껐다\n", ""))
        self.assertEqual(proc.wait(timeout=5), -15)
        self.assertFalse((self.state / "pid").exists())

    def test_꺼_둔_설정이면_살피지도_띄우지도_않고_모르는_인자에는_사용법을_낸다(self):
        self.world(self.dead("t50", reason="holder_lost"))
        for args in (["--once"], ["--ensure"]):
            p = self.run_watch(*args, env={"HERDR_WATCH": "0"})
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""), args)
        self.assertEqual(self.calls(), [])
        p = self.run_watch("--nope")
        self.assertEqual((p.returncode, p.stdout), (2, ""))
        self.assertEqual(p.stderr.split("\n")[0], "프로젝트 감시자. hc 밖(systemd 사용자 서비스)에서 돌며, 사용자가 자리에 없어도 자율주행이 멈추지 않게 한다.")
        self.assertEqual(len(p.stderr.split("\n")), 8)

    def test_한_번_살필_때_종료_보고_누락_감시를_부르고_실패하면_기록한다(self):
        self.once()
        self.assertEqual(self.calls("herdr-end-report"), [[]])
        self.reply("herdr-end-report", "", 1)
        self.once()
        self.assertEqual(self.logged(), ["종료 보고 누락 감시 실패"])


if __name__ == "__main__":
    unittest.main()
