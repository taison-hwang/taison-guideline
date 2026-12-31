"""설치된 herdr-watch --once가 오래 뜬 권한 창을 Orchestrator에 알리는 때와 알리지 않는 때를 확인한다.

실행: python3 -B tests/test_watch_permission.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 장부와 설정을 쓰므로 그 사본을 쓴다.
시각은 고정한다(tests/fakes/sitecustomize-set-clock.py). 시험 하나가 smoke의 검사 하나로 세어진다.
"""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import installed_project as installed

setUpModule = installed.setUpModule
BORN = 1798460529  # 창이 뜬 때(epoch 초)
PERMISSION = {"app": "claude-code", "kind": "permission", "msg": "approve Bash: touch probe-file", "state": "blocked"}
WORKING = {"app": "claude-code", "state": "working"}


def terminal(address, role, status, since=BORN, **more):
    return dict({"address": address, "state": "live", "created_ms": 1, "labels": {"project": "demo", "role": role},
                 "status": status, "status_ms": since * 1000 + 384}, **more)


class PermissionTest(unittest.TestCase):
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
        self.orchestrator = terminal("t2", "orchestrator", WORKING)
        self.have(self.orchestrator, terminal("t5", "worker-1", PERMISSION))

    def have(self, *terminals):
        (self.world / "terminals.json").write_text(json.dumps(terminals), encoding="utf-8")

    def look(self, after):
        """창이 뜨고 after초 뒤에 한 번 살핀다. 이번에 hc send로 나간 [받는 터미널, 글]들을 낸다"""
        log = self.world / "hc.jsonl"
        log.write_text("")
        ran = subprocess.run([str(self.project / ".agents/bin/herdr-watch"), "--once"], cwd=str(self.tmp), stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, encoding="utf-8", env=dict(self.env, TEST_NOW=str(BORN + after)))
        self.assertEqual((ran.returncode, ran.stdout), (0, ""), ran.stderr)
        calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        self.assertLessEqual({call[0] for call in calls}, {"ls", "get", "send"}, "창에 키를 보냈다")
        return [call[1:] for call in calls if call[0] == "send"]

    def told_user(self):
        path = self.handoff / "notify.log"
        return [line.split("\t")[2:] for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def test_told(self):
        """설정한 시간이 지난 권한 창은 Orchestrator에 한 번 알리고 역할·주소·떠 있던 시간·할 일을 적음"""
        (to, text), = self.look(725)
        self.assertEqual(to, "t2")
        self.assertTrue(text.startswith("[권한 창] "), text)
        for part in ("worker-1", "t5", "12분", "hc read t5"):
            self.assertIn(part, text)
        self.assertEqual(self.told_user(), [])
        self.assertIn("worker-1(t5)", (self.handoff / "watch.log").read_text(encoding="utf-8"))

    def test_not_yet(self):
        """권한 창이 설정한 시간 전이면 알리지 않음"""
        self.assertEqual(self.look(599), [])
        self.assertEqual(len(self.look(601)), 1)

    def test_own_limit(self):
        """기다리는 시간은 harness.env의 HERDR_WATCH_PERMISSION을 따름"""
        installed.set_setting(self.project, "HERDR_WATCH_PERMISSION", "60")
        self.assertEqual(self.look(59), [])
        self.assertEqual(len(self.look(61)), 1)

    def test_told_again(self):
        """계속 떠 있는 권한 창은 HERDR_WATCH_RENOTIFY 간격마다 다시 알리고 그 안에는 알리지 않음"""
        self.assertEqual([len(self.look(at)) for at in (700, 760, 2499, 2501, 2560, 4300, 4302)], [1, 0, 0, 1, 0, 0, 1])

    def test_new_prompt(self):
        """풀렸다가 새로 뜬 권한 창은 시간을 새로 셈"""
        self.assertEqual(len(self.look(700)), 1)
        self.have(self.orchestrator, terminal("t5", "worker-1", WORKING, BORN + 710))
        self.assertEqual(self.look(1400), [])
        self.have(self.orchestrator, terminal("t5", "worker-1", PERMISSION, BORN + 1410))
        self.assertEqual(self.look(1410 + 599), [])
        self.assertEqual(len(self.look(1410 + 601)), 1)  # 앞 창을 알린 지 HERDR_WATCH_RENOTIFY초가 지나지 않았다

    def test_two_prompts(self):
        """함께 뜬 권한 창은 터미널마다 따로 알림"""
        self.have(self.orchestrator, terminal("t5", "worker-1", PERMISSION), terminal("t6", "worker-2", PERMISSION, BORN + 300))
        told = [[text.split("(")[0] for _, text in self.look(at)] for at in (700, 1000, 1060)]
        self.assertEqual(told, [["[권한 창] worker-1"], ["[권한 창] worker-2"], []])

    def test_other_states(self):
        """권한 창이 아닌 상태, 다른 프로젝트, 끝난 터미널에는 알리지 않음"""
        others = {"질문": {"status": dict(PERMISSION, kind="question")}, "로그인": {"status": dict(PERMISSION, kind="auth")},
                  "종류 모름": {"status": {"state": "blocked"}}, "일하는 중": {"status": WORKING},
                  "끝냄": {"status": {"state": "done"}}, "남은 kind": {"status": dict(PERMISSION, state="working")},
                  "다른 프로젝트": {"labels": {"project": "other", "role": "worker-1"}}, "끝난 터미널": {"state": "finished"},
                  "프로젝트 없음": {"labels": {"role": "worker-1"}}}
        for name, other in others.items():
            with self.subTest(name):
                self.have(self.orchestrator, dict(terminal("t5", "worker-1", PERMISSION), **other))
                self.assertEqual((self.look(7200), self.told_user()), ([], []))

    def test_ended_between(self):
        """ls와 get 사이에 끝난 터미널에는 알리지 않음"""
        self.have(self.orchestrator)
        gone = terminal("t5", "worker-1", PERMISSION, state="finished")
        (self.world / "broken.get").write_text(json.dumps(gone))
        self.assertEqual((self.look(7200), self.told_user()), ([], []))

    def test_no_orchestrator(self):
        """Orchestrator가 없으면 사용자에게 알리고 간격을 지킴"""
        self.have(terminal("t5", "worker-1", PERMISSION))
        self.assertEqual([self.look(at) for at in (700, 760)], [[], []])
        (title, body), = self.told_user()
        self.assertIn("worker-1(t5)", title)
        self.assertIn("hc read t5", body)

    def test_orchestrator_itself(self):
        """Orchestrator 자신의 권한 창과 그동안의 워커 권한 창은 사용자에게 알리고 그 창에 글을 보내지 않음"""
        self.have(terminal("t2", "orchestrator", PERMISSION), terminal("t5", "worker-1", PERMISSION))
        self.assertEqual(self.look(700), [])
        self.assertEqual(["t2" in title for title, _ in self.told_user()], [True, False])

    def test_send_fails(self):
        """Orchestrator에 보내지 못하면 사용자에게 알림"""
        (self.world / "terminals.json").write_text(json.dumps([self.orchestrator, terminal("t5", "worker-1", PERMISSION)]))
        fake = self.tmp / "stub/hc"
        fake.write_text(fake.read_text(encoding="utf-8").replace('elif args[0] == "send":', 'elif args[0] == "send":\n    sys.exit(1)'), encoding="utf-8")
        self.assertEqual(len(self.look(700)), 1)
        self.assertEqual(len(self.told_user()), 1)

    def test_commander(self):
        """사용자가 보는 Commander의 권한 창은 다루지 않음"""
        self.have(self.orchestrator, terminal("t1", "commander", PERMISSION))
        self.assertEqual((self.look(7200), self.told_user()), ([], []))

    def test_off(self):
        """HERDR_WATCH_PERMISSION=0이면 권한 창을 살피지 않음"""
        installed.set_setting(self.project, "HERDR_WATCH_PERMISSION", "0")
        self.assertEqual((self.look(7200), self.told_user()), ([], []))

    def test_unset(self):
        """설정 칸이 없는 harness.env에서는 기본 600초"""
        env = self.project / ".agents/harness.env"
        env.write_text("".join(line for line in env.read_text(encoding="utf-8").splitlines(True) if "HERDR_WATCH_PERMISSION" not in line),
                       encoding="utf-8")
        self.assertEqual([len(self.look(at)) for at in (599, 601)], [0, 1])

    def test_unreadable(self):
        """hc의 출력이 깨지거나 필드가 없어도 감시자가 죽지 않고 알리지 않음"""
        base = terminal("t5", "worker-1", PERMISSION)
        for name, odd in {"status 없음": {"status": None}, "status 글자": {"status": "blocked"}, "시각 없음": {"status_ms": None},
                          "시각 글자": {"status_ms": "어제"}, "시각 참거짓": {"status_ms": True}, "라벨 목록": {"labels": ["role"]},
                          "라벨 없음": {"labels": None}}.items():
            with self.subTest(name):
                self.have(self.orchestrator, dict(terminal("t9", "worker-9", PERMISSION)))
                (self.world / "broken.get").write_text(json.dumps(dict(base, **odd)), encoding="utf-8")
                self.assertEqual((self.look(7200), self.told_user()), ([], []))
        (self.world / "broken.get").unlink()
        for command in "ls", "get":
            for text in "", "not json", "[1]", '{"terminals": 3}', "null", '{"address": ':
                with self.subTest(command + " " + text):
                    path = self.world / ("broken." + command)
                    path.write_text(text)
                    self.assertEqual((self.look(7200), self.told_user()), ([], []))
                    path.unlink()


if __name__ == "__main__":
    unittest.main()
