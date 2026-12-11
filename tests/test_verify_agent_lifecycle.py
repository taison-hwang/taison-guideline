"""격리한 상태 저장소에서 실패 이벤트의 소유권·단일성·자원 보존을 검증한다."""

from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "core/hooks/verify-agent.py"
spec = importlib.util.spec_from_file_location("verify_agent", SCRIPT)
agent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent)


class FailureLifecycleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.handoff = self.root / "handoff/demo"
        self.requests = self.handoff / "agent-verify"
        self.requests.mkdir(parents=True)
        (self.handoff / "verify").mkdir()
        self.env = patch.dict("os.environ", {"HERDR_PROJECT": "demo"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.home = patch.object(agent, "HANDOFF", str(self.root / "handoff"))
        self.home.start()
        self.addCleanup(self.home.stop)
        self.req = self.request("current", "call-1")
        self.other = self.request("other", "call-2")
        self.event = {"hook_event_name": "PostToolUseFailure", "tool_name": "Agent",
                      "tool_use_id": "call-1", "session_id": "session-1", "error": "HTTP 429 quota"}

    def request(self, rid, tool):
        wt = self.root / rid
        wt.mkdir()
        (wt / ".herdr-owner").write_text("agent:" + rid)
        req = {"id": rid, "role": "worker-1", "task": rid, "base": "base", "sha": "same-sha",
               "patch": "patch", "round": 1, "model": "fable", "effort": "medium", "status": "running",
               "session_id": "session-1", "tool_use_id": tool, "created": time.time(), "max_age": 60,
               "started": time.time(), "wt": str(wt), "common": str(self.root / "absent.git"),
               "record": str(self.handoff / "verify" / (rid + ".md")), "out_file": str(wt / ".herdr-verdict.md")}
        agent.save(self.requests / (rid + ".json"), req)
        return req

    def read(self, rid="current"):
        return json.loads((self.requests / (rid + ".json")).read_text())

    def rows(self):
        tsv = self.handoff / "verdicts.tsv"
        return tsv.read_text().splitlines()[1:] if tsv.exists() else []

    def test_failure_is_terminal_error_and_leaves_other_request_and_lock(self):
        other_bytes = (self.requests / "other.json").read_bytes()
        lock = Path(self.other["wt"] + ".lockd")
        lock.mkdir()
        (lock / "pid").write_text("existing owner")
        agent.fail(self.event)
        self.assertEqual((self.read()["status"], self.read()["result"]), ("done", "ERROR"))
        self.assertFalse(Path(self.req["wt"]).exists())
        self.assertTrue(Path(self.other["wt"]).exists())
        self.assertEqual((self.requests / "other.json").read_bytes(), other_bytes)
        self.assertEqual((lock / "pid").read_text(), "existing owner")
        self.assertEqual(len(self.rows()), 1)
        self.assertIn("PostToolUseFailure: HTTP 429 quota", Path(self.req["record"]).read_text())

    def test_duplicate_and_concurrent_events_append_exactly_one_error(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(agent.fail, [self.event] * 12))
        before = Path(self.req["record"]).read_bytes()
        agent.fail(self.event)
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(Path(self.req["record"]).read_bytes(), before)

    def test_failure_cannot_overwrite_completed_verdict_or_old_counts(self):
        agent.append_tsv(self.other, "ISSUES", "opus", "medium", 1)
        old = (self.handoff / "verdicts.tsv").read_bytes()
        Path(self.req["record"]).write_text("판정: PASS\n")
        req = dict(self.req, status="done", result="PASS")
        agent.save(self.requests / "current.json", req)
        agent.fail(self.event)
        self.assertEqual(self.read(), req)
        self.assertEqual(Path(self.req["record"]).read_text(), "판정: PASS\n")
        self.assertEqual((self.handoff / "verdicts.tsv").read_bytes(), old)

    def test_existing_results_survive_when_new_failure_is_appended(self):
        agent.append_tsv(self.other, "ISSUES", "opus", "medium", 1)
        old = (self.handoff / "verdicts.tsv").read_bytes()
        agent.fail(self.event)
        self.assertTrue((self.handoff / "verdicts.tsv").read_bytes().startswith(old))
        self.assertEqual([row.split("\t")[7] for row in self.rows()], ["ISSUES", "ERROR"])

    def test_failed_request_cannot_remove_replaced_worktree(self):
        (Path(self.req["wt"]) / ".herdr-owner").write_text("agent:replacement")
        agent.fail(self.event)
        self.assertEqual(self.read()["result"], "ERROR")
        self.assertTrue(Path(self.req["wt"]).exists())

    def test_only_the_matching_parent_tool_failure_can_close_a_request(self):
        cases = [{"session_id": "other-session"}, {"tool_use_id": "other-call"}, {"tool_name": "Bash"},
                 {"agent_id": "nested-agent"}, {"hook_event_name": "SubagentStart"},
                 {"hook_event_name": "StopFailure"}, {"hook_event_name": "PreToolUse"},
                 {"session_id": None}, {"tool_use_id": None}]
        for change in cases:
            with self.subTest(change=change):
                agent.fail(dict(self.event, **change))
                self.assertEqual(self.read()["status"], "running")
                self.assertTrue(Path(self.req["wt"]).exists())
                self.assertEqual(self.rows(), [])

    def test_pending_and_expired_requests_remain_unchanged(self):
        for status in ["pending", "expired", "superseded"]:
            req = dict(self.req, status=status)
            agent.save(self.requests / "current.json", req)
            agent.fail(self.event)
            self.assertEqual(self.read(), req)
        self.assertEqual(self.rows(), [])

    def test_failure_hook_invocation_remains_protected(self):
        with self.assertRaises(SystemExit), patch("builtins.print"):
            agent.pre({"tool_name": "Bash", "tool_input": {"command": "python3 verify-agent.py fail"}})

    def test_expiry_and_late_failure_leave_one_error(self):
        with patch.object(agent.time, "time", return_value=self.req["created"] + 61), patch("builtins.print"):
            agent.pending(str(self.requests), "worker-1", "current", "patch")
        self.assertEqual(self.read()["status"], "expired")
        self.assertEqual(self.read()["result"], "ERROR")
        agent.fail(self.event)
        self.assertEqual(len(self.rows()), 1)
        self.assertTrue(Path(self.other["wt"]).exists())

    def test_cleanup_dry_run_preserves_request_then_actual_cleanup_expires(self):
        before = (self.requests / "current.json").read_bytes()
        with patch.object(agent.time, "time", return_value=self.req["created"] + 61), patch("builtins.print"):
            agent.reclaim(str(self.requests / "current.json"), "dry")
            self.assertEqual((self.requests / "current.json").read_bytes(), before)
            self.assertEqual(self.rows(), [])
            agent.reclaim(str(self.requests / "current.json"))
        self.assertEqual(self.read()["status"], "expired")
        self.assertEqual(len(self.rows()), 1)

    def test_different_patch_waits_for_existing_running_request(self):
        with patch("builtins.print") as printed:
            agent.pending(str(self.requests), "worker-1", "current", "new-patch")
        printed.assert_called_once_with("BUSY current")
        self.assertEqual(self.read()["status"], "running")
        self.assertTrue(Path(self.req["wt"]).exists())
        self.assertEqual(self.rows(), [])

    def main_transcript(self, *lines):
        path = self.root / "main.jsonl"
        path.write_text("".join((x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)) + "\n" for x in lines))
        req = dict(self.req, main_transcript=str(path))
        agent.save(self.requests / "current.json", req)
        return req

    def test_call_result_of_any_shape_is_read_without_raising(self):
        def result(content, **more):
            return {"type": "user", "message": {"content": [dict({"type": "tool_result", "tool_use_id": "call-1", "content": content}, **more)]}}

        api = "Agent terminated early due to an API error: 429"
        cases = [("오류 표시가 있고 글이 null", [result([{"type": "text", "text": None}], is_error=True)], "내용 없는 오류 결과(is_error)"),
                 ("오류 표시가 있고 내용이 숫자", [result(5, is_error=True)], "내용 없는 오류 결과(is_error)"),
                 ("오류 표시가 있고 내용이 객체", [result({"type": "text", "text": "x"}, is_error=True)], "내용 없는 오류 결과(is_error)"),
                 ("글 조각에 문자열이 아닌 것이 섞임", [result([{"type": "text", "text": 7}, "call-1", None, {"type": "text", "text": api}])], api),
                 ("오류 표시 없이 글이 null", [result([{"type": "text", "text": None}])], ""),
                 ("오류 표시 없이 내용이 숫자", [result(5)], ""),
                 ("읽지 못하는 줄 뒤의 오류 결과", ['"call-1"', '["call-1"]', {"message": "call-1"}, {"message": {"content": "call-1"}},
                                         {"message": {"content": ["call-1", {"type": "tool_result", "tool_use_id": ["call-1"]}]}},
                                         result("HTTP 429", is_error=True)], "HTTP 429")]
        for name, lines, expected in cases:
            with self.subTest(name):
                self.assertEqual(agent.call_error(self.main_transcript(*lines)), expected)
        for name, change in [("tool_use_id가 문자열이 아님", {"tool_use_id": 7}), ("주 세션 기록 경로가 문자열이 아님", {"main_transcript": 7})]:
            with self.subTest(name):
                self.assertEqual(agent.call_error(dict(self.main_transcript(result("HTTP 429", is_error=True)), **change)), "")

    def test_failed_task_notification_of_the_call_is_an_error(self):
        # Claude Code 2.1.332의 실제 기록 꼴: Agent 호출은 띄웠다는 결과만 돌려주고, 실패는 뒤에 알림으로 온다
        def note(status, tuid="call-1", summary='Agent "herdr 독립 검증" failed: Agent terminated early due to an API error: 429'):
            return (f"<task-notification>\n<task-id>a1</task-id>\n<tool-use-id>{tuid}</tool-use-id>\n<output-file>/x</output-file>\n"
                    f"<status>{status}</status>\n<summary>{summary}</summary>\n<note>n</note>\n</task-notification>")

        failed = 'Agent "herdr 독립 검증" failed: Agent terminated early due to an API error: 429'

        def delivered(prompt, mode="task-notification", origin={"kind": "task-notification", "producer": "session-task"}):
            return {"type": "attachment", "attachment": {"type": "queued_command", "commandMode": mode, "origin": origin, "prompt": prompt}}

        quoted = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "other", "content": note("failed")}]}}
        cases = [("주 세션에 전달된 실패 알림", [delivered(note("failed"))], failed),
                 ("요약이 없는 실패 알림", [delivered(note("failed").replace("<summary>", "<s>"))], "내용 없는 실패 알림(task-notification failed)"),
                 ("끝났다는 알림", [delivered(note("completed", summary="finished"))], ""),
                 ("다른 호출의 실패 알림(그 ID와 상태는 요약 글에만 있음)",
                  [delivered(note("completed", tuid="other", summary="<tool-use-id>call-1</tool-use-id> <status>failed</status>"))], ""),
                 ("사람이 보낸 글에 인용된 실패 알림", [delivered("이 알림을 봐 줘: " + note("failed"), mode="prompt", origin={"kind": "human"})], ""),
                 ("출처 표시가 없는 대기열 줄", [{"type": "queue-operation", "operation": "enqueue", "content": note("failed")},
                                       delivered(note("failed"), origin=None), delivered(note("failed"), mode=None)], ""),
                 ("닫히지 않은 알림", [delivered(note("failed").replace("</task-notification>", ""))], ""),
                 ("다른 도구 결과에 인용된 실패 알림", [quoted], ""),
                 ("알림이 문자열이 아님", [delivered({"x": "call-1"}), delivered(["call-1", note("failed")])], "")]
        for name, lines, expected in cases:
            with self.subTest(name):
                self.assertEqual(agent.call_error(self.main_transcript(*lines)), expected)

    def test_rerun_closes_running_request_whose_error_result_has_no_text(self):
        self.main_transcript({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "call-1", "is_error": True, "content": [{"type": "text", "text": None}]}]}})
        with patch("builtins.print"):
            agent.pending(str(self.requests), "worker-1", "current", "patch")
        self.assertEqual((self.read()["status"], self.read()["result"]), ("done", "ERROR"))
        self.assertEqual(len(self.rows()), 1)

    def stop(self, first, said, last_message=None):
        """맞는 세션·tool_use_id의 herdr-verifier가 first를 받고 said를 말한 뒤 멈춘 SubagentStop."""
        folder = self.root / ".claude/projects/demo/session-1/subagents"
        folder.mkdir(parents=True, exist_ok=True)
        transcript = folder / "agent-child.jsonl"
        transcript.write_text(json.dumps({"type": "user", "message": {"content": first}}) + "\n" +
                              json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": said}]}}) + "\n")
        (folder / "agent-child.meta.json").write_text(json.dumps({"agentType": "herdr-verifier", "toolUseId": "call-1"}))
        event = {"agent_type": "herdr-verifier", "agent_id": "child", "session_id": "session-1", "agent_transcript_path": str(transcript)}
        if last_message is not None:
            event["last_assistant_message"] = last_message
        with patch.object(agent.os.path, "expanduser", return_value=str(self.root)), patch("builtins.print"):
            agent.stop(event)

    def prepared(self, prompt="verify fixture"):
        self.req = dict(self.req, prompt=prompt, prompt_sha256=agent.sha256(prompt))
        agent.save(self.requests / "current.json", self.req)
        return prompt

    def assert_recorded(self, status, result):
        self.assertEqual((self.read()["status"], self.read().get("result")), (status, result))
        if result:
            self.assertEqual([row.split("\t")[7] for row in self.rows()], [result])
            Path(self.req["record"]).read_bytes().decode("utf-8")

    def test_error_result_that_utf8_cannot_encode_still_closes_the_request(self):
        # JSON의 \ud800 이스케이프는 단독 대리 문자로 풀리고, 그 글은 UTF-8로 쓸 수 없다
        self.main_transcript('{"type":"user","message":{"content":[{"type":"tool_result","tool_use_id":"call-1",'
                             '"is_error":true,"content":"\\ud800 quota"}]}}')
        with patch("builtins.print"):
            agent.pending(str(self.requests), "worker-1", "current", "patch")
        self.assert_recorded("done", "ERROR")

    def test_failure_event_text_that_utf8_cannot_encode_is_recorded(self):
        agent.fail(dict(self.event, error="\ud800 HTTP 429", error_details="\udfff"))
        self.assert_recorded("done", "ERROR")

    def test_final_message_that_utf8_cannot_encode_keeps_its_verdict(self):
        self.stop(self.prepared(), "보고", last_message="확인했다 \ud800\n판정: PASS")
        self.assert_recorded("done", "PASS")

    def test_interim_message_that_utf8_cannot_encode_is_sent_back(self):
        self.stop(self.prepared(), "기다린다 \ud800", last_message="기다린다 \ud800")
        self.assert_recorded("running", None)
        self.assertEqual(self.read()["interim_stops"], 1)

    def test_received_prompt_that_utf8_cannot_encode_is_a_different_prompt(self):
        self.prepared()
        self.stop("verify fixture \ud800", "판정: PASS", last_message="판정: PASS")
        self.assert_recorded("done", "ERROR")

    def test_verdict_file_that_is_not_utf8_keeps_the_verdict(self):
        prompt = self.prepared()
        Path(self.req["out_file"]).write_bytes("판정: PASS\n\n".encode("utf-8") + b"\xff\xfe log\n")
        self.stop(prompt, "판정: PASS", last_message="판정: PASS")
        self.assert_recorded("done", "PASS")

    def test_agent_transcript_that_is_not_utf8_is_still_read(self):
        path = self.root / "agent.jsonl"
        path.write_bytes(json.dumps({"type": "user", "message": {"content": "first"}}).encode("utf-8") + b"\n" +
                         b'{"type":"assistant","message":{"content":[{"type":"text","text":"\xff log\\n' +
                         "판정: PASS".encode("utf-8") + b'"}]}}\n')
        first, last, _, _ = agent.transcript_messages(str(path))
        self.assertEqual((first, agent.verdict_in(last)), ("first", "PASS"))

    def test_final_message_is_the_handback_report_only_when_it_is_the_last_action(self):
        def said(text):
            return {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}

        def called(name, tool_input):
            return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": tool_input}]}}

        thinking = {"type": "assistant", "message": {"content": [{"type": "thinking", "thinking": ""}]}}
        delivered = {"type": "user", "message": {"content": [{"type": "tool_result", "content": [{"type": "text", "text": "delivered"}]}]}}
        report = called("SubagentHandback", {"message": "보고\n판정: PASS"})
        cases = [("글 뒤의 최종 보고", [said("WAITING"), thinking, report, delivered], ("보고\n판정: PASS", True)),
                 ("최종 보고 뒤의 글", [report, said("판정: ISSUES")], ("판정: ISSUES", False)),
                 ("최종 보고 뒤의 다른 도구 호출", [said("글"), report, called("Read", {"file_path": "/x"})], ("글", False)),
                 ("다른 도구의 message 인자", [said("글"), called("SendMessage", {"message": "판정: PASS"})], ("글", False)),
                 ("글이 아닌 message", [said("글"), called("SubagentHandback", {"message": ["판정: PASS"]})], ("글", False)),
                 ("최종 보고만", [thinking, report], ("보고\n판정: PASS", True))]
        for name, lines, expected in cases:
            with self.subTest(name):
                path = self.root / "transcript.jsonl"
                path.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n"
                                        for x in [{"type": "user", "message": {"content": "prompt"}}, *lines]))
                first, last, _, reported = agent.transcript_messages(str(path))
                self.assertEqual((first, last, reported), ("prompt", *expected))

    def test_stop_with_reused_tool_id_only_finishes_the_matching_session(self):
        prompt = "verify fixture"
        for req, session in [(self.other, "session-1"), (self.req, "session-2")]:
            req.update(tool_use_id="shared-call", session_id=session, prompt=prompt, prompt_sha256=agent.sha256(prompt))
            agent.save(self.requests / (req["id"] + ".json"), req)
        old = (self.requests / "other.json").read_bytes()
        folder = self.root / ".claude/projects/demo/session-2/subagents"
        folder.mkdir(parents=True)
        transcript = folder / "agent-child.jsonl"
        transcript.write_text(json.dumps({"type": "user", "message": {"content": prompt}}) + "\n" +
                              json.dumps({"type": "assistant", "message": {"content": "판정: PASS"}}) + "\n")
        (folder / "agent-child.meta.json").write_text(json.dumps({"agentType": "herdr-verifier", "toolUseId": "shared-call"}))
        event = {"agent_type": "herdr-verifier", "agent_id": "child", "session_id": "session-2",
                 "agent_transcript_path": str(transcript), "last_assistant_message": "판정: PASS"}
        with patch.object(agent.os.path, "expanduser", return_value=str(self.root)), patch.object(agent, "request_files",
                return_value=[str(self.requests / "other.json"), str(self.requests / "current.json")]):
            agent.stop(event)
        self.assertEqual((self.requests / "other.json").read_bytes(), old)
        self.assertEqual(self.read()["result"], "PASS")
        self.assertTrue(Path(self.other["wt"]).exists())
        self.assertEqual([row.split("\t")[3] for row in self.rows()], ["current"])


if __name__ == "__main__":
    unittest.main()
