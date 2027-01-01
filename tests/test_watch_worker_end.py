"""설치된 herdr-watch --once가 비정상으로 끝난 워커를 Orchestrator에 알리는 때와 알리지 않는 때를 확인한다.

실행: python3 -B tests/test_watch_worker_end.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 장부와 설정을 쓰므로 그 사본을 쓴다.
시각은 고정한다(tests/fakes/sitecustomize-set-clock.py). 시험 하나가 smoke의 검사 하나로 세어진다.
끝난 터미널의 모양은 실제 hc 0.1.23에서 본 것이다: 프로그램·scope의 SIGKILL과 oomd는 reason exited·signal 9, holder의 죽음은
holder_lost, hc kill은 killed다.
"""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import installed_project as installed

setUpModule = installed.setUpModule
END = 1798460529  # 워커가 끝난 때(epoch 초)
WORKING = {"app": "claude-code", "state": "working"}
BLOCKED = {"app": "claude-code", "kind": "permission", "state": "blocked"}


def terminal(address, role, **more):
    return dict({"address": address, "state": "live", "created_ms": 1, "labels": {"project": "demo", "role": role}, "notify": True,
                 "status": WORKING, "status_ms": 1, "reason": None, "signal": None, "exit_code": None, "finished_ms": None, "parent": None}, **more)


def ended(address="t5", role="worker-1", **more):
    """띄운 Orchestrator(t1)가 이미 없는, SIGKILL로 끝난 터미널"""
    return terminal(address, role, **dict({"state": "finished", "status": None, "reason": "exited", "signal": 9,
                                           "finished_ms": END * 1000 + 384, "parent": "t1"}, **more))


class WorkerEndTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.project, self.world, stub = self.tmp / "demo", self.tmp / "world", self.tmp / "stub"
        shutil.copytree(str(installed.project), str(self.project), symlinks=True, ignore=shutil.ignore_patterns(".git", ".worktrees"))
        self.world.mkdir()
        installed.fake("hc-permission", stub / "hc")
        installed.fake("sitecustomize-set-clock.py", self.tmp / "clock/sitecustomize.py")
        self.env = installed.isolated_env(self.tmp / "home", HERDR_WATCH="1", HERDR_PROJECT="demo", PERM_WORLD=self.world,
                                          PYTHONPATH=self.tmp / "clock")
        self.env["PATH"] = "%s:%s" % (stub, self.env["PATH"])
        self.handoff = self.tmp / "home/.claude/herdr/handoff/demo"
        self.orchestrator = terminal("t2", "orchestrator")

    def have(self, *terminals):
        (self.world / "terminals.json").write_text(json.dumps(terminals), encoding="utf-8")

    def look(self, after=30):
        """워커가 끝나고 after초 뒤에 한 번 살핀다. 이번에 hc send로 나간 [받는 터미널, 글]들을 낸다"""
        log = self.world / "hc.jsonl"
        log.write_text("")
        ran = subprocess.run([str(self.project / ".agents/bin/herdr-watch"), "--once"], cwd=str(self.tmp), stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, encoding="utf-8", env=dict(self.env, TEST_NOW=str(END + after)))
        self.assertEqual((ran.returncode, ran.stdout), (0, ""), ran.stderr)
        calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        self.assertLessEqual({call[0] for call in calls}, {"ls", "get", "send"}, "세션을 끄거나 띄우거나 키를 보냈다")
        return [call[1:] for call in calls if call[0] == "send"]

    def told_user(self):
        path = self.handoff / "notify.log"
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        return [(title.replace("[demo] ", ""), body) for title, body in (line.split("\t")[2:] for line in lines)]

    def session_stub(self, script):
        """Orchestrator를 다시 띄우는 herdr-session 자리에 둔다"""
        path = self.project / ".agents/bin/herdr-session"
        path.write_text("#!/usr/bin/env python3\n" + script, encoding="utf-8")

    def test_told(self):
        """비정상으로 끝난 워커를 Orchestrator에 알리고 역할·주소·까닭·다시 배정하라는 안내를 적음"""
        for reason, end in {"SIGKILL": {}, "holder_lost": {"reason": "holder_lost", "signal": None}}.items():
            with self.subTest(reason):
                address = "t5" if reason == "SIGKILL" else "t6"
                self.have(self.orchestrator, ended(address, **end))
                (to, text), = self.look()
                self.assertEqual(to, "t2")
                self.assertTrue(text.startswith("[워커 종료] "), text)
                for part in ("worker-1(%s)" % address, reason, "worktree", "다시 배정"):
                    self.assertIn(part, text)
                self.assertIn("워커 종료: worker-1(%s)" % address, (self.handoff / "watch.log").read_text(encoding="utf-8"))
        self.assertEqual(self.told_user(), [])

    def test_once(self):
        """같은 종료는 한 번만, 다른 종료는 워커마다 따로 알림"""
        self.have(self.orchestrator, ended())
        self.assertEqual([len(self.look(at)) for at in (30, 90, 1900, 3500)], [1, 0, 0, 0])
        self.have(self.orchestrator, ended(), ended("t7", finished_ms=(END + 3000) * 1000), ended("t8", "worker-2", finished_ms=(END + 3000) * 1000))
        self.assertEqual([[text.split("가 ")[0] for _, text in self.look(at)] for at in (3560, 3620)],
                         [["[워커 종료] worker-1(t7)", "[워커 종료] worker-2(t8)"], []])

    def test_reused_address(self):
        """hc가 주소를 처음부터 다시 매겨 같은 주소의 워커가 또 끝나면 새로 알림"""
        self.have(self.orchestrator, ended())
        self.assertEqual(len(self.look()), 1)
        self.have(self.orchestrator, ended(finished_ms=(END + 600) * 1000))
        self.assertEqual(len(self.look(630)), 1)

    def test_meant(self):
        """정상 종료, hc kill, SIGTERM, 다른 프로젝트, 살아 있는 워커, 한 시간 넘은 종료, 워커가 아닌 터미널은 알리지 않음"""
        others = {"정상 종료": {"signal": None, "exit_code": 0}, "오류 끝 코드": {"signal": None, "exit_code": 1}, "SIGTERM": {"signal": 15},
                  "hc kill": {"reason": "killed", "signal": 1}, "SIGKILL까지 간 hc kill": {"reason": "killed"},
                  "다른 프로젝트": {"labels": {"project": "other", "role": "worker-1"}}, "역할 없음": {"labels": {"project": "demo"}},
                  "빈 역할": {"labels": {"project": "demo", "role": ""}},
                  "Orchestrator": {"labels": {"project": "demo", "role": "orchestrator"}}, "살아 있음": {"state": "live"},
                  "오래된 종료": {"finished_ms": (END - 3700) * 1000}}
        for name, other in others.items():
            with self.subTest(name):
                self.have(self.orchestrator, ended(**other))
                self.assertEqual((self.look(), self.told_user()), ([], []))

    def test_commander(self):
        """Commander의 비정상 종료는 이미 있던 사용자 알림만 감"""
        self.have(self.orchestrator, ended("t9", "commander"))
        self.assertEqual(self.look(), [])
        self.assertEqual([title for title, _ in self.told_user()], ["Commander가 끝났다"])

    def test_hc_told(self):
        """띄운 Orchestrator가 살아 있으면 hc가 이미 알렸으므로 보내지 않고, 그 Orchestrator가 바뀐 뒤에도 보내지 않음"""
        self.have(self.orchestrator, ended(parent="t2"))
        self.assertEqual((self.look(), self.told_user()), ([], []))
        self.have(terminal("t2", "orchestrator", state="finished", reason="killed", finished_ms=(END + 60) * 1000), terminal("t9", "orchestrator"),
                  ended(parent="t2"))
        self.assertEqual((self.look(90), self.told_user()), ([], []))

    def test_hc_did_not_tell(self):
        """부모가 다른 세션이거나 없음, 부모에 알리지 않게 띄움, hc가 알리는지 확인하지 못한 holder_lost는 알림"""
        self.have(self.orchestrator, terminal("t3", "commander"), ended("t5", parent="t3"), ended("t6", parent=None), ended("t7", parent="t2", notify=False),
                  ended("t8", parent="t2", reason="holder_lost", signal=None))
        self.assertEqual([to for to, _ in self.look()], ["t2"] * 4)

    def test_no_orchestrator(self):
        """Orchestrator가 없으면 사용자에게 한 번 알림"""
        self.have(ended())
        self.assertEqual([self.look(at) for at in (30, 90)], [[], []])
        (title, body), = self.told_user()
        self.assertIn("worker-1(t5)", title)
        self.assertIn("SIGKILL", body)

    def test_orchestrator_blocked(self):
        """Orchestrator가 막혀 있으면 그 창에 글을 보내지 않고 사용자에게 알림"""
        self.have(terminal("t2", "orchestrator", status=BLOCKED), ended())
        self.assertEqual(self.look(), [])
        self.assertEqual([title for title, _ in self.told_user() if "worker" in title], ["워커 종료: worker-1(t5)"])

    def test_send_fails(self):
        """Orchestrator에 보내지 못하면 사용자에게 알리고 다시 보내지 않음"""
        self.have(self.orchestrator, ended())
        fake = self.tmp / "stub/hc"
        fake.write_text(fake.read_text(encoding="utf-8").replace('elif args[0] == "send":', 'elif args[0] == "send":\n    sys.exit(1)'), encoding="utf-8")
        self.assertEqual([len(self.look(at)) for at in (30, 90)], [1, 0])
        self.assertEqual(len(self.told_user()), 1)

    def test_restarted_together(self):
        """Orchestrator와 함께 끝나 재개 글에 적힌 워커는 다시 알리지 않음"""
        lost = {"reason": "holder_lost", "signal": None}
        self.have(ended("t1", "orchestrator", parent=None, **lost), ended("t5", **lost), ended("t6", "worker-2", finished_ms=(END - 600) * 1000))
        self.session_stub("import json, os, pathlib, sys\n"
                          "world = pathlib.Path(os.environ['PERM_WORLD'])\n"
                          "(world / 'task').write_text(sys.argv[sys.argv.index('--task') + 1])\n"
                          "path = world / 'terminals.json'\n"
                          "path.write_text(json.dumps(json.loads(path.read_text()) + [%r]))\nprint('t2')\n" % self.orchestrator)
        self.assertEqual([text.split("가 ")[0] for _, text in self.look()], ["[워커 종료] worker-2(t6)"])
        self.assertIn("worker-1(t5)", (self.world / "task").read_text(encoding="utf-8"))
        self.assertEqual(self.look(90), [])
        self.assertEqual([title for title, _ in self.told_user() if "워커 종료" in title], [])

    def test_restart_fails(self):
        """함께 끝난 Orchestrator를 다시 띄우지 못하면 워커의 종료는 사용자에게 알림"""
        self.have(ended("t1", "orchestrator", parent=None), ended())
        self.session_stub("raise SystemExit(4)\n")
        self.assertEqual(self.look(), [])
        self.assertEqual([title for title, _ in self.told_user()], ["[차단] Orchestrator 재기동 중지", "결정 요청 1건 대기(Commander 없음)", "워커 종료: worker-1(t5)"])

    def test_unreadable(self):
        """hc의 출력이 깨지거나 필드가 없어도 감시자가 죽지 않고 알리지 않음"""
        for name, odd in {"끝난 때 없음": {"finished_ms": None}, "끝난 때 글자": {"finished_ms": "어제"}, "끝난 때 참거짓": {"finished_ms": True}, "끝난 때 무한": {"finished_ms": float("inf")},
                          "신호 목록": {"signal": [9]}, "까닭 묶음": {"reason": {"x": 1}, "signal": None}, "라벨 목록": {"labels": ["role"]},
                          "라벨 없음": {"labels": None}, "역할 숫자": {"labels": {"project": "demo", "role": 3}}}.items():
            with self.subTest(name):
                self.have(self.orchestrator, ended("t9", "worker-9"))
                (self.world / "broken.get").write_text(json.dumps(ended(**odd)), encoding="utf-8")
                self.assertEqual((self.look(), self.told_user()), ([], []))
        (self.world / "broken.get").unlink()
        for command in "ls", "get":
            for text in "", "not json", "[1]", '{"terminals": 3}', "null", '{"address": ':
                with self.subTest(command + " " + text):
                    path = self.world / ("broken." + command)
                    path.write_text(text)
                    self.assertEqual((self.look(), self.told_user()), ([], []))
                    path.unlink()

    def test_missing_fields(self):
        """부모·알림 필드가 없는 hc에서는 알렸는지 모르므로 알림"""
        worker = ended()
        del worker["parent"], worker["notify"]
        self.have(self.orchestrator, worker)
        self.assertEqual(len(self.look()), 1)


if __name__ == "__main__":
    unittest.main()
