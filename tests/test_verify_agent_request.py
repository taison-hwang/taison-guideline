"""설치된 herdr-verify가 워커도 검증 도구도 claude면 claude -p 대신 내장 Agent 요청을 만들고 부를 방법을 알리는지 확인한다.

실행: python3 -B tests/test_verify_agent_request.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
from pathlib import Path
import unittest

import installed_project as installed
from installed_project import git, read, until_exists

setUpModule = installed.setUpModule


class PendingRequestTest(installed.AgentCase):
    """V-60의 첫 요청. 배정 원문은 수용 기준 파일로 넘긴다"""

    def setUp(self):
        super().setUp()
        self.head = self.commit(self.work, {"ag1.txt": "ag1\n"})
        before = self.verifications()
        self.rid, self.said = self.requested("V-60")
        self.assertEqual(self.verifications(), before)

    def test_made(self):
        """[S-A·S-G] 워커 claude·검증 claude: claude -p를 띄우지 않고 내장 Agent 요청을 만들어 부를 방법을 알림(끝 코드 8)"""
        self.assertEqual(self.request_ids(), [self.rid])
        self.assertIn('subagent_type "herdr-verifier", prompt "herdr-verify %s"' % self.rid, self.said)
        req = self.request(self.rid)
        self.assertEqual([req[name] for name in ("status", "task", "sha")], ["pending", "V-60", self.head])

    def test_contents(self):
        """요청: 설정 모델·effort(비면 fable·medium), 검증 전용 worktree, [배정] 원문 프롬프트"""
        req = self.request(self.rid)
        self.assertEqual((req["model"], req["effort"]), ("fable", "medium"))
        self.assertEqual(req["wt"], str(self.verify_folder("V-60")))
        self.assertEqual(git(req["wt"], "rev-parse", "HEAD").strip(), self.head)
        self.assertIn("목표: x", req["prompt"])
        self.assertIn(req["wt"], req["prompt"])

    def test_busy_queue(self):
        """[S-G] 시작 전 요청을 안내할 때 무거운 검사 대기열이 차 있으면 건수를 알리고, 비어 있으면 알리지 않음"""
        gate = self.tmp / "av.go"
        holder = self.start("bin/herdr-queue", "run", "--role", "hold", "--", "bash", "-c", until_exists(gate), cwd=self.work)
        for _ in range(50):
            if self.call("bin/herdr-queue", "ahead", cwd=self.work)[1] == "1\n":
                break
            self.give(0.1, lambda: False)
        rid, busy = self.requested("V-60")
        gate.touch()
        self.assertEqual(holder.finish(), 0, holder.err)
        self.assertEqual(rid, self.rid)
        self.assertIn("대기열에 1건", busy)
        self.assertNotIn("대기열에", self.said)

    def test_common_prompt(self):
        """검증 프롬프트(헤드리스·내장 Agent 공통): 대기열 실행은 전경에서 끝까지 기다리고(백그라운드로 넣고 응답을 끝내지 않음), 최종 보고(마지막 메시지)의 마지막 줄이 판정 줄"""
        for prompt in self.prompt(), self.request(self.rid)["prompt"]:
            for text in "전경에서 끝까지 기다린다", "백그라운드로 넣고 응답을 끝내지 않는다", "최종 보고(마지막 메시지)의 마지막 줄에 판정 줄":
                self.assertIn(text, prompt)

    def test_verdict_place(self):
        """내장 Agent 프롬프트·에이전트 정의: 판정을 읽는 자리는 최종 보고(SubagentHandback으로 넘기면 그 message)의 마지막 줄"""
        self.assertIn("최종 보고(SubagentHandback으로 넘기면 그 message, 아니면 마지막 메시지)의 마지막 줄로 기록한다", self.request(self.rid)["prompt"])
        self.assertNotIn("최종 보고(SubagentHandback", self.prompt())
        self.assertRegex(read(self.project / ".claude/agents/herdr-verifier.md"), r"(?m)^- 최종 보고의 마지막 줄은 정확히")

    def test_asked_again(self):
        """[S-E] 같은 패치로 다시 부르면 같은 요청을 다시 알림(새 요청·worktree 없음)"""
        req = self.request(self.rid)
        owner = Path(req["wt"], ".herdr-owner").stat()
        self.assertEqual(self.requested("V-60"), (self.rid, self.said))
        self.assertEqual(self.request_ids(), [self.rid])
        self.assertEqual(self.request(self.rid), req)
        self.assertEqual(Path(req["wt"], ".herdr-owner").stat(), owner)

    def test_settings_changed(self):
        """[S-E] 시작 전 요청은 다시 부를 때 지금 설정의 모델·effort를 따름(같은 요청, 설정을 되돌리면 되돌아감)"""
        def model():
            req = self.request(self.rid)
            return req["model"], req["effort"]
        self.settings(HERDR_VERIFIER_MODEL="opus", HERDR_VERIFIER_EFFORT="high")
        rid, said = self.requested("V-60")
        self.assertEqual((rid, model()), (self.rid, ("opus", "high")))
        self.assertIn("모델 opus·effort high", said)
        self.settings(HERDR_VERIFIER_MODEL="", HERDR_VERIFIER_EFFORT="")
        self.assertEqual(self.requested("V-60")[0], self.rid)
        self.assertEqual(model(), ("fable", "medium"))
        self.assertEqual(self.request_ids(), [self.rid])

    def test_clean(self):
        """[S-J] herdr-clean은 열린 내장 Agent 요청의 검증 worktree를 지우지 않음"""
        self.agent_called(self.rid, "toolu_60")
        code, out, err = self.call("bin/herdr-clean", cwd=self.work)
        self.assertEqual((code, err), (0, ""), out)
        self.assertIn("쓰는 중이라 둔다(내장 Agent 검증 요청): verify/demo/worker-13-V-60\n", out)
        self.assertEqual(git(self.request(self.rid)["wt"], "rev-parse", "HEAD").strip(), self.head)


class BackgroundFlagTest(installed.AgentCase):
    def test_same_as_foreground(self):
        """[S-G] 이 조합의 herdr-verify --bg는 전경과 같은 안내·끝 코드 8(뒤로 떼지 않음, send 0, 남은 프로세스 0)"""
        self.agents_before()
        self.agent_misled("V-61", "toolu_61c")
        self.assigned("V-62", {"ag3.txt": "ag3\n"})
        self.hc_log.write_text("")
        for flags in (), ("--bg",):  # 옛 검사처럼 관문이 거절한 뒤에 부른다
            self.assertEqual(self.report(*flags, "[완료] V-62 x", cwd=self.work)[0], 3)
        foreground = self.requested("V-62")
        self.assertEqual(self.requested("V-62", "--bg"), foreground)
        self.give(1, lambda: False)
        self.assertEqual(read(self.hc_log), "")
        self.assertEqual(self.background(), [])



class OtherBaseTest(installed.AgentCase):
    """메인 체크아웃 대신 다른 커밋을 기준으로 한 검증(--base)"""

    def test_base(self):
        """--base를 주면 그 커밋부터의 범위로 요청을 만들고(--bg도 같음), 그 판정은 그 기준으로만 보임"""
        self.change("first")
        base = installed.git(self.work, "rev-parse", "HEAD").strip()
        head = self.change("second")
        rid, said = self.requested("V-63", "--bg", "--base", base[:12])
        self.assertIn("herdr-verify --status --base %s V-63" % base[:12], said)
        req = self.request(rid)
        self.assertEqual((req["base"], req["sha"]), (base, head))
        self.assertIn("git diff %s %s" % (base, head), req["prompt"])
        self.agent_called(rid, "toolu_b")
        self.agent_stopped(rid, "toolu_b", "판정: PASS")
        for flags, said in ((("--base", base), "PASS"), ((), "NONE")):
            code, out, err = self.judge("V-63", "--status", *flags)
            self.assertEqual((code, out.split()[0], err), (0, said, ""))

    def test_commit_in_main(self):
        """메인 체크아웃에 이미 들어간 커밋도 원격 기준을 주면 --bg로 요청을 만듦"""
        base = installed.git(self.work, "rev-parse", "HEAD").strip()
        self.change("first")
        installed.git(self.repo, "merge", "-q", "--ff-only", self.work.name)
        self.requested("V-63", "--bg", "--base", base)

    def test_unknown_base(self):
        """없는 커밋을 주면 메인 체크아웃 기준으로 바꾸지 않고 끝 코드 2"""
        self.change("first")
        self.assertEqual(self.judge("V-63", "--base", "no-such-commit")[0], 2)


if __name__ == "__main__":
    unittest.main()
