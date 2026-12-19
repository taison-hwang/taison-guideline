"""herdr-verify가 내장 Agent 검증 요청을 다시 만났을 때의 안내·끝 코드와, 그 검증을 쓸 수 있는지 보는 설정 판독을 고정한다."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


CORE = Path(__file__).resolve().parents[1] / "core"

# verify-agent.py pending 자리: 옆의 pending.answer 를 그대로 답한다
PENDING_STUB = """#!/usr/bin/env python3
import os
import sys
if sys.argv[1:2] == ["pending"]:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pending.answer"), encoding="utf-8") as f:
        sys.stdout.write(f.read())
"""


def hooks():
    return {
        "PreToolUse": [{"matcher": "Agent|Bash", "hooks": [{"type": "command", "command": "x/verify-agent.py pre"}]}],
        "SubagentStop": [{"hooks": [{"type": "command", "command": "x/verify-agent.py stop"}]}],
        "PostToolUseFailure": [{"matcher": "Agent", "hooks": [{
            "type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/.agents/hooks/verify-agent.py fail", "timeout": 60}]}],
    }


class Fixture(unittest.TestCase):
    """가짜 HOME·캐시와 하네스를 깐 프로젝트, 기본 브랜치에서 커밋 하나 앞선 작업 worktree."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        outer = {k: v for k, v in os.environ.items() if not k.startswith(("HERDR_", "HC_", "CLAUDE", "GIT_", "XDG_"))}
        self.env = dict(
            outer, HOME=str(self.root / "home"), XDG_CACHE_HOME=str(self.root / "cache"), PYTHONDONTWRITEBYTECODE="1",
            HERDR_ROLE="worker-1", HERDR_PROJECT="demo", HERDR_TOOL="claude",
            GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
            GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
            GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
        self.agents = self.root / "proj/.agents"
        shutil.copytree(CORE / "bin", self.agents / "bin", ignore=shutil.ignore_patterns("__pycache__"))
        (self.agents / "hooks").mkdir()
        self.hook = self.agents / "hooks/verify-agent.py"
        self.hook.write_text(PENDING_STUB, encoding="utf-8")
        self.hook.chmod(0o755)
        self.answer("")
        (self.agents / "harness.env").write_text("HERDR_VERIFIER_TOOL=claude\n", encoding="utf-8")
        self.claude = self.root / "proj/.claude"
        (self.claude / "agents").mkdir(parents=True)
        (self.claude / "agents/herdr-verifier.md").write_text("---\nname: herdr-verifier\n---\n", encoding="utf-8")
        self.settings({"hooks": hooks()})
        self.requests = self.root / "home/.claude/herdr/handoff/demo/agent-verify"
        self.requests.mkdir(parents=True)
        self.wt = self.root / "cache/herdr/verify/demo/worker-1-T-1"
        (self.root / "crit.txt").write_text("[배정] T-1\n수용 기준: 저장 뒤 다시 읽힌다\n", encoding="utf-8")
        repo, self.work = self.root / "repo", self.root / "work"
        repo.mkdir()
        self.git("init", "-q", cwd=repo)
        self.git("symbolic-ref", "HEAD", "refs/heads/main", cwd=repo)
        self.commit(repo, "a.txt")
        self.git("worktree", "add", "-q", str(self.work), "-b", "work", cwd=repo)
        self.commit(self.work, "b.txt")
        self.sha = self.git("rev-parse", "HEAD", cwd=self.work).strip()

    def git(self, *args, cwd):
        return subprocess.run(["git"] + list(args), cwd=cwd, env=self.env, check=True, text=True, capture_output=True).stdout

    def commit(self, where, name):
        (where / name).write_text(name + "\n", encoding="utf-8")
        self.git("add", name, cwd=where)
        self.git("commit", "-q", "-m", name, cwd=where)

    def answer(self, text):
        (self.agents / "hooks/pending.answer").write_text(text, encoding="utf-8")

    def settings(self, value, name="settings.json"):
        (self.claude / name).write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")

    def verify(self):
        """끝 코드, 표준 출력, 표준 오류."""
        done = subprocess.run(
            [sys.executable, "-B", str(self.agents / "bin/herdr-verify"), "--criteria", str(self.root / "crit.txt"), "T-1"],
            cwd=self.work, env=self.env, text=True, capture_output=True, timeout=120)
        return done.returncode, done.stdout, done.stderr

    def held(self, detail):
        return "[판정] T-1 검증 보류 %s — %s\n" % (self.sha[:12], detail)


class RequestMetAgainTest(Fixture):
    """pending hook이 같은 패치의 요청(OPEN)이나 다른 패치의 실행 중 요청(BUSY)을 답했을 때."""

    def request(self, **fields):
        (self.requests / "hv.final.json").write_text(json.dumps(dict(id="hv.final", **fields), ensure_ascii=False), encoding="utf-8")

    def setUp(self):
        super().setUp()
        self.answer("OPEN hv.final\n")

    def test_finished_request_ends_with_the_verdict_and_round_it_recorded(self):
        for result, code, rest in (
                ("PASS", 0, "herdr-report \"[완료] T-1 …\"로 보낸다(판정이 자동으로 붙는다).\n"),
                ("ISSUES", 1, "남은 횟수 1번.\n"),
                ("BLOCKED", 4, "herdr-report \"[차단] T-1 …\"로 올린다.\n"),
                ("ERROR", 6, "(끝 코드 0, 7초 중 대기 0초). 하네스·도구 원인이라 횟수에 세지 않는다. "
                             "기록의 stderr로 원인을 보고, 풀었으면 다시 보낸다(오류 1/2).\n")):
            with self.subTest(result=result):
                self.request(status="done", result=result, record="/r/x.md", round=2, seconds=7)
                rc, out, _ = self.verify()
                self.assertEqual(rc, code)
                self.assertTrue(out.startswith("[판정] T-1 %s %s /r/x.md — " % (result, self.sha[:12])), out)
                self.assertTrue(out.endswith(rest), out)

    def test_finished_request_without_a_result_is_reported_blocked(self):
        self.request(status="done", record="/r/x.md", round=2, seconds=7)
        rc, out, _ = self.verify()
        self.assertEqual(rc, 4)
        self.assertTrue(out.startswith("[판정] T-1 BLOCKED %s /r/x.md — " % self.sha[:12]), out)

    def test_request_expired_after_the_agent_started_is_reported_as_a_tool_error(self):
        self.request(status="expired", result="ERROR", record="/r/x.md", round=2, seconds=7)
        rc, out, _ = self.verify()
        self.assertEqual(rc, 6)
        self.assertIn("(끝 코드 0, 7초 중 대기 0초, 검증 에이전트를 띄웠지만 판정이 기록되지 않았다)", out)

    def test_request_expired_before_start_is_held_with_its_reason_and_its_result_is_not_adopted(self):
        for fields, why in ((dict(why="닫은 이유"), "닫은 이유"), ({}, "요청 수명이 지났다"), (dict(result="PASS"), "요청 수명이 지났다")):
            with self.subTest(fields=fields):
                self.request(status="expired", record="/r/x.md", round=2, **fields)
                rc, out, _ = self.verify()
                self.assertEqual((rc, out), (7, self.held(
                    "요청 hv.final 이 시작 전에 닫혔다: %s(횟수·오류에 세지 않음). herdr-verify T-1 를 다시 부른다." % why)))

    def test_superseded_unknown_or_unreadable_request_is_held_and_its_result_is_not_adopted(self):
        gone = self.held("요청 hv.final 이 다른 패치의 요청으로 바뀌었다(횟수·오류에 세지 않음).")
        for status in ("superseded", "weird"):
            with self.subTest(status=status):
                self.request(status=status, result="PASS", record="/r/x.md", round=2)
                rc, out, _ = self.verify()
                self.assertEqual((rc, out), (7, gone))
        for text in ("not json", "[1]", None):
            with self.subTest(text=text):
                if text is None:
                    (self.requests / "hv.final.json").unlink()
                else:
                    (self.requests / "hv.final.json").write_text(text, encoding="utf-8")
                rc, out, _ = self.verify()
                self.assertEqual((rc, out), (7, gone))

    def test_running_request_of_another_patch_holds_the_new_verification_and_points_at_its_commit(self):
        self.answer("BUSY hv.final\n")
        self.request(status="running", sha="abcdef0123456789abcdef")
        rc, out, _ = self.verify()
        self.assertEqual(rc, 7)
        self.assertTrue(out.startswith(self.held("앞 검증 요청(패치 abcdef012345, ")[:-1]), out)
        self.assertTrue(out.endswith("herdr-verify --status --sha abcdef0123456789abcdef T-1 로 보고, 기록된 뒤 다시 보낸다.\n"), out)
        self.assertFalse(self.wt.exists())

    def test_unreadable_answer_or_failure_of_the_pending_hook_stops_before_touching_the_worktree(self):
        self.answer("WHAT x\n")
        rc, out, err = self.verify()
        self.assertEqual((rc, out), (2, ""))
        self.assertIn("pending의 답을 읽을 수 없다: WHAT x", err)
        self.hook.write_text("#!/usr/bin/env python3\nimport sys\nsys.exit(3)\n", encoding="utf-8")
        rc, out, err = self.verify()
        self.assertEqual((rc, out), (2, ""))
        self.assertIn("verify-agent.py pending 실패", err)
        self.assertFalse(self.wt.exists())


class AgentReadinessTest(Fixture):
    """내장 Agent 검증에 필요한 에이전트 정의·hook·설정이 갖춰졌는지."""

    NO_HOOKS = ("검증 관리 hook(PreToolUse Agent·SubagentStop·PostToolUseFailure Agent의 verify-agent.py)이 "
                ".claude/settings.json에 없다")

    def assert_held(self, why):
        rc, out, _ = self.verify()
        self.assertEqual(rc, 7, out)
        self.assertTrue(out.startswith(self.held(
            "워커가 Claude Code이고 검증 도구가 claude라 내장 Agent(herdr-verifier)로 검증하는데 쓸 수 없다: " + why)[:-1]), out)
        self.assertEqual(list(self.requests.iterdir()), [])
        self.assertFalse(self.wt.exists())

    def test_request_is_made_when_the_three_hooks_sit_among_unrelated_ones(self):
        h = hooks()
        h["PreToolUse"].insert(0, {"matcher": "Bash", "hooks": [{"type": "command", "command": "other"}]})
        h["PreToolUse"].append({"hooks": [{"type": "command", "command": "other"}]})
        h["SubagentStop"].insert(0, {"hooks": [{"type": "command", "command": "other"}]})
        h["PostToolUseFailure"].append({"matcher": "Bash", "hooks": [{"type": "command", "command": "other"}]})
        self.settings({"hooks": h, "disableAllHooks": False})
        rc, out, _ = self.verify()
        self.assertEqual(rc, 8, out)
        made = list(self.requests.glob("*.json"))
        self.assertEqual(len(made), 1)
        self.assertIn("prompt \"herdr-verify %s\" 한 줄로 부른다" % made[0].name[:-len(".json")], out)

    def test_missing_or_differently_shaped_hook_holds_the_verification(self):
        def drop(event):
            return lambda h: h.pop(event)
        cases = {
            "PreToolUse 없음": drop("PreToolUse"),
            "SubagentStop 없음": drop("SubagentStop"),
            "PostToolUseFailure 없음": drop("PostToolUseFailure"),
            "pre hook의 matcher에 Agent가 없음": lambda h: h["PreToolUse"][0].update(matcher="Bash"),
            "pre hook의 명령이 다름": lambda h: h["PreToolUse"][0]["hooks"][0].update(command="x/verify-agent.py stop"),
            "fail hook의 matcher가 Agent 하나가 아님": lambda h: h["PostToolUseFailure"][0].update(matcher="Agent|Bash"),
            "fail hook의 timeout이 다름": lambda h: h["PostToolUseFailure"][0]["hooks"][0].update(timeout=5),
            "fail hook에 칸이 더 있음": lambda h: h["PostToolUseFailure"][0]["hooks"][0].update(extra=1),
        }
        for name, edit in cases.items():
            with self.subTest(name):
                h = hooks()
                edit(h)
                self.settings({"hooks": h})
                self.assert_held(self.NO_HOOKS)

    def test_malformed_entry_after_the_right_hook_holds_the_verification(self):
        cases = {
            "뒤 PreToolUse 묶음의 matcher가 문자열이 아님": lambda h: h["PreToolUse"].append({"matcher": 3, "hooks": []}),
            "뒤 PreToolUse 묶음이 객체가 아님": lambda h: h["PreToolUse"].append("x"),
            "뒤 pre hook의 명령이 문자열이 아님": lambda h: h["PreToolUse"][0]["hooks"].append({"command": 3}),
            "뒤 stop hook의 명령이 문자열이 아님": lambda h: h["SubagentStop"].append({"hooks": [{"command": 3}]}),
            "뒤 PostToolUseFailure 묶음이 객체가 아님": lambda h: h["PostToolUseFailure"].append("x"),
        }
        for name, edit in cases.items():
            with self.subTest(name):
                h = hooks()
                edit(h)
                self.settings({"hooks": h})
                self.assert_held(self.NO_HOOKS)

    def test_unreadable_settings_hold_the_verification(self):
        for text in ("not json", json.dumps({"hooks": []}), json.dumps([])):
            with self.subTest(text=text):
                self.settings(text)
                self.assert_held(self.NO_HOOKS)

    def test_hooks_switched_off_in_any_settings_file_hold_the_verification(self):
        self.settings({"disableAllHooks": True}, "settings.local.json")
        self.assert_held("hook이 꺼져 있다(%s의 disableAllHooks)" % (self.claude / "settings.local.json"))
        (self.claude / "settings.local.json").unlink()
        user = self.root / "home/.claude/settings.json"
        user.write_text(json.dumps({"disableAllHooks": True}), encoding="utf-8")
        self.assert_held("hook이 꺼져 있다(%s의 disableAllHooks)" % user)

    def test_missing_agent_definition_or_unrunnable_hook_holds_the_verification(self):
        self.hook.chmod(0o644)
        self.assert_held("검증 hook(.agents/hooks/verify-agent.py)이 없거나 실행 권한이 없다")
        (self.claude / "agents/herdr-verifier.md").unlink()
        self.assert_held("검증 에이전트 정의(.claude/agents/herdr-verifier.md)가 없다")


if __name__ == "__main__":
    unittest.main()
