"""설치된 herdr-verify·verify-agent.py가 다른 호출과 겹치거나 그사이 [배정] 원문이 바뀌어도 지금의 상태·원문으로 판단하는지 확인한다.

실행: python3 -B tests/test_verify_agent_overlap.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import sys
import unittest
from unittest import mock

import installed_project as installed
from installed_project import fake, read, wait_until

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule

# 요청 폴더의 잠금을 2초 쥐었다가, 놓기 전에 그 요청을 superseded로 바꾼다
HOLD_LOCK = '''import fcntl, sys, time, json
f = open(sys.argv[1] + "/.lock", "a"); fcntl.flock(f, fcntl.LOCK_EX); open(sys.argv[3], "w").close(); time.sleep(2)
d = json.load(open(sys.argv[2])); d["status"] = "superseded"; json.dump(d, open(sys.argv[2], "w"))'''


class OverlapCase(installed.ErroredCallCase):
    BEFORE = installed.ErroredCallCase.BEFORE + ("S-24", "S-25", "S-26", "S-27")
    PASSED = dict(installed.ErroredCallCase.PASSED, **{"S-09": ([], ["superseded"]), "S-11": (["ISSUES"], ["done"]), "S-18": ([], ["pending"])})

    def called_under_lock(self):
        """S-09를 부르는 사이 다른 호출이 요청 폴더의 잠금을 쥐고 그 요청을 superseded로 바꿨다. (요청 ID, 부르기 전 hook의 답, hook이 낸 글 그대로)"""
        rid, held = self.opened("S-09"), self.tmp / "held"
        holder = self.spawn(sys.executable, "-c", HOLD_LOCK, self.request_file(rid).parent, self.request_file(rid), held)
        wait_until("다른 호출이 잠금을 쥠", held.exists)
        answer = self.before_agent("herdr-verify " + rid, tool_use_id="toolu_s9")
        said = self.runs[-1].out
        self.assertEqual(holder.finish(), 0, holder.err)
        return rid, answer, said

    def judged_while_ending(self):
        """S-11을 다시 부른 herdr-verify가 요청의 model을 읽은 직후, 그 값을 돌려받기 전에 에이전트가 ISSUES로 끝났다. 그 (끝 코드, 표준 출력, 표준 오류)"""
        rid = self.opened("S-11")
        self.agent_called(rid, "toolu_s11")
        with mock.patch.object(self, "agent_hook", lambda step, data: data):  # 기록만 남기고 hook에 줄 JSON을 받는다
            stopped = self.agent_stopped(rid, "toolu_s11", "지적\n판정: ISSUES")
        given = self.write("stop11.json", json.dumps(stopped, ensure_ascii=False, separators=(",", ":")) + "\n")
        ending = self.write("race-stop.sh", 'python3 "%s" stop <"%s"\n' % (self.project / ".agents/hooks/verify-agent.py", given))
        fake("sitecustomize-read-race.py", self.tmp / "racejq/sitecustomize.py")
        mark = self.tmp / "r11.mark"
        done = self.judge("S-11", PYTHONPATH=self.tmp / "racejq", RACE_ON=".model", RACE_DO=ending, RACE_MARK=mark)
        self.assertTrue(mark.exists())
        return done

    def reordered_while_waiting(self):
        """S-18의 작업 잠금을 다른 프로세스가 쥐어 herdr-verify가 기다리는 사이 [배정] 원문이 바뀌었다. 만든 요청의 프롬프트를 낸다"""
        self.changed("S-18")
        order = self.write("crit18.txt", "[배정] S-18 x\n수용 기준: OLD-18\n")
        lock = self.verify_folder("S-18").with_name(self.verify_folder("S-18").name + ".lockd")
        lock.mkdir()
        holder = self.spawn("sleep", "30")
        self.addCleanup(holder.process.kill)
        (lock / "pid").write_text("%d\n" % holder.process.pid)
        run = self.start("bin/herdr-verify", "--criteria", order, "S-18", cwd=self.work)
        wait_until("작업 잠금을 기다림", lambda: "잠금을 쥔 프로세스 %d가 끝나기를 기다린다" % holder.process.pid in run.err)
        order.write_text("[배정] S-18 x\n수용 기준: NEW-18\n", encoding="utf-8")
        holder.process.kill()
        self.assertEqual(run.finish(), 8, run.out + run.err)
        rid = self.only_request("S-18")
        self.assertIn('prompt "herdr-verify %s"' % rid, run.out)
        return self.request(rid)["prompt"]

    def go_through(self, task):
        steps = {"S-09": self.called_under_lock, "S-11": self.judged_while_ending, "S-18": self.reordered_while_waiting}
        if task not in steps:
            super().go_through(task)
            return
        steps[task]()
        statuses = [self.request(rid)["status"] for rid in self.request_ids(task)]
        self.assertEqual(([row[7] for row in self.verdicts(task)], statuses), self.PASSED[task], task)


class FolderLockTest(OverlapCase):
    def test_called(self):
        """[잠금] 잠금을 쥔 쪽이 바꾼 상태(superseded)를 보고 시작을 거부(잠금 전에 본 pending으로 시작하지 않음)"""
        rid, answer, said = self.called_under_lock()
        self.assertEqual(self.decision(answer), "deny")
        self.assertIn("끝난 검증 요청", answer["permissionDecisionReason"])
        self.assertIn("끝난 검증 요청", said)  # \u로 바꿔 적지 않는다
        self.assertEqual(self.request(rid)["status"], "superseded")


class EndedMeanwhileTest(OverlapCase):
    BEFORE = OverlapCase.BEFORE + ("S-09",)

    def test_asked_again(self):
        """[S-G] 다시 부르는 사이 끝났으면 부르라고 하지 않고 그 판정(ISSUES)을 알림"""
        code, out, err = self.judged_while_ending()
        self.assertEqual(code, 1, out + err)
        self.assertIn("[판정] S-11 ISSUES", out + err)
        self.assertNotIn("subagent_type", out + err)
        self.assertEqual(self.results("S-11"), [("claude-agent", "ISSUES")])


class ReorderedWhileWaitingTest(OverlapCase):
    BEFORE = OverlapCase.BEFORE + ("S-09", "S-11")

    def test_request(self):
        """[S-A] 작업 잠금을 기다리는 사이 원문이 바뀌면 잠금을 쥔 뒤 읽은 새 원문으로 요청(프롬프트에 옛 원문 없음)"""
        prompt = self.reordered_while_waiting()
        self.assertIn("NEW-18", prompt)
        self.assertNotIn("OLD-18", prompt)


class ReorderedTest(OverlapCase):
    BEFORE = OverlapCase.BEFORE + ("S-09", "S-11", "S-18")

    def test_request(self):
        """[S-F] 원문이 바뀐 뒤 다시 부르면 앞 요청은 줄 없이 superseded, 새 요청의 프롬프트는 새 원문만"""
        self.changed("S-16")
        order = self.write("crit16.txt", "[배정] S-16\n수용 기준: 옛 기준 OLD-16\n")
        code, out, err = self.verify("--criteria", order, "S-16")
        self.assertEqual(code, 8, out + err)
        old = self.only_request("S-16")
        self.assertIn('"task": "S-16"', read(self.request_file(old)))  # grep으로 찾는 꼴
        order.write_text("[배정] S-16\n수용 기준: 새 기준 NEW-16\n", encoding="utf-8")
        code, out, err = self.verify("--criteria", order, "S-16")
        self.assertEqual(code, 8, out + err)
        new = self.only_request("S-16", old)
        self.assertIn('prompt "herdr-verify %s"' % new, out)
        self.assertEqual(self.request(old)["status"], "superseded")
        answer = self.before_agent("herdr-verify " + new, tool_use_id="toolu_s16")
        self.assertEqual(self.decision(answer), "allow")
        prompt = answer["updatedInput"]["prompt"]
        self.assertIn("NEW-16", prompt)
        self.assertNotIn("OLD-16", prompt)
        self.assertEqual(self.verdicts("S-16"), [])


if __name__ == "__main__":
    unittest.main()
