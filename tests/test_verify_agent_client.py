"""Claude Code가 직접 발생시킨 lifecycle 이벤트로 설치 경로를 확인한다."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
import uuid


ROOT = Path(__file__).resolve().parents[1]


class ClaudeLifecycleTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("claude"), "실제 Claude Code CLI가 필요하다")
    def test_quota_failure_records_error_before_request_expires(self):
        self.exercise("quota", "ERROR")

    @unittest.skipUnless(shutil.which("claude"), "실제 Claude Code CLI가 필요하다")
    def test_early_api_termination_records_error(self):
        self.exercise("early", "ERROR")

    @unittest.skipUnless(shutil.which("claude"), "실제 Claude Code CLI가 필요하다")
    def test_normal_pass(self):
        self.exercise("pass", "PASS")

    @unittest.skipUnless(shutil.which("claude"), "실제 Claude Code CLI가 필요하다")
    def test_normal_issues(self):
        self.exercise("issues", "ISSUES")

    @unittest.skipUnless(shutil.which("claude"), "실제 Claude Code CLI가 필요하다")
    def test_duplicate_calls_run_one_agent(self):
        self.exercise("duplicate", "ERROR")

    @unittest.skipUnless(shutil.which("claude"), "실제 Claude Code CLI가 필요하다")
    def test_same_sha_resumes_with_opus_and_preserves_error_and_round(self):
        self.exercise("quota", "PASS", resume=True)

    @unittest.skipUnless(shutil.which("claude"), "실제 Claude Code CLI가 필요하다")
    def test_missing_failure_hook_does_not_start_verification(self):
        self.exercise("missing-hook", None)

    @unittest.skipUnless(shutil.which("claude"), "실제 Claude Code CLI가 필요하다")
    def test_matching_failure_hooks_remain_usable_after_sync(self):
        for matcher in [None, "*", "^Agent$", "Agent|Bash", "Bash, Agent", "AgentX|Task", "(?i)^agent$", "[[:alpha:]]+"]:
            with self.subTest(matcher=matcher):
                self.exercise("quota", "ERROR", matcher=matcher)

    @unittest.skipUnless(shutil.which("claude"), "실제 Claude Code CLI가 필요하다")
    def test_hook_for_other_agent_name_cannot_claim_readiness(self):
        self.exercise("blocked-hook", None, matcher="^OtherAgent$", sync_hooks=False)

    @unittest.skipUnless(shutil.which("claude"), "실제 Claude Code CLI가 필요하다")
    def test_sync_preserves_conditional_user_hook_and_adds_required_hook(self):
        self.exercise("quota", "ERROR", hook_condition="Bash(false)")

    def exercise(self, mode, expected, resume=False, matcher="Agent", sync_hooks=True, hook_condition=None):
        with tempfile.TemporaryDirectory(prefix="herdr-client-") as tmp:
            project = Path(tmp) / ("lifecycle-" + uuid.uuid4().hex[:12])
            project.mkdir()
            env = dict(os.environ, HERDR_PROJECT=project.name, HERDR_ROLE="worker-fixture", HERDR_TOOL="claude")
            env.pop("HC_TERMINAL_ID", None)
            subprocess.run([str(ROOT / "bin/harness"), "init", str(project)], check=True, capture_output=True)
            config = project / ".agents/harness.env"
            text = config.read_text()
            for key, value in {"HERDR_VERIFIER_TOOL": "claude", "HERDR_VERIFIER_MODEL": "fable" if resume else "opus",
                               "HERDR_VERIFIER_EFFORT": "medium", "HERDR_VERIFY_TIMEOUT": "60",
                               "HERDR_VERIFY_WAIT_MAX": "60", "HERDR_NOTIFY": "0"}.items():
                text = re.sub(rf"^{key}=.*$", f"{key}={value}", text, flags=re.M)
            config.write_text(text)
            for args in [("add", "AGENTS.md"), ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                          "commit", "-qm", "fixture")]:
                subprocess.run(["git", "-C", str(project), *args], check=True)
            (project / "change.txt").write_text("verify this fixture\n")
            subprocess.run(["git", "-C", str(project), "add", "change.txt"], check=True)
            subprocess.run(["git", "-C", str(project), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                            "commit", "-qm", "change"], check=True)
            criteria = Path(tmp) / "criteria.txt"
            criteria.write_text("설치된 lifecycle fixture의 판정과 자원 정리를 확인한다.\n")
            verify = project / ".agents/bin/herdr-verify"
            if matcher != "Agent" or hook_condition is not None:
                settings_path = project / ".claude/settings.json"
                settings_data = json.loads(settings_path.read_text())
                hook = settings_data["hooks"]["PostToolUseFailure"][0]
                if matcher is None:
                    hook.pop("matcher")
                else:
                    hook["matcher"] = matcher
                if hook_condition is not None:
                    hook["hooks"][0]["if"] = hook_condition
                settings_path.write_text(json.dumps(settings_data))
                if sync_hooks:
                    subprocess.run([str(ROOT / "bin/harness"), "sync", str(project)], check=True, capture_output=True)
                    after = settings_path.read_bytes()
                    groups = json.loads(after)["hooks"]["PostToolUseFailure"]
                    self.assertIn(settings_data["hooks"]["PostToolUseFailure"][0], groups)
                    required = {"type": "command", "command": '"$CLAUDE_PROJECT_DIR"/.agents/hooks/verify-agent.py fail', "timeout": 60}
                    managed = [group for group in groups if group.get("matcher") == "Agent" and required in group.get("hooks", [])]
                    self.assertEqual(len(managed), 1)
                    subprocess.run([str(ROOT / "bin/harness"), "sync", str(project)], check=True, capture_output=True)
                    self.assertEqual(settings_path.read_bytes(), after)
            if mode == "missing-hook":
                settings_path = project / ".claude/settings.json"
                settings_data = json.loads(settings_path.read_text())
                settings_data["hooks"].pop("PostToolUseFailure", None)
                settings_path.write_text(json.dumps(settings_data))
            result = subprocess.run([str(verify), "--criteria", str(criteria), "QUOTA"], cwd=project,
                                    env=env, text=True, capture_output=True, timeout=30)
            if mode in ("missing-hook", "blocked-hook"):
                self.assertEqual(result.returncode, 7, result.stdout + result.stderr)
                self.assertIn("PostToolUseFailure", result.stdout)
                folder = Path.home() / ".claude/herdr/handoff" / project.name
                self.assertFalse(list((folder / "agent-verify").glob("*.json")))
                self.assertFalse((folder / "verdicts.tsv").exists())
                return
            self.assertEqual(result.returncode, 8, result.stdout + result.stderr)
            rid = re.search(r"herdr-verify (hv\.[A-Za-z0-9._-]+)", result.stdout).group(1)
            handoff = Path.home() / ".claude/herdr/handoff" / project.name
            request_path = handoff / "agent-verify" / (rid + ".json")
            events = Path(tmp) / "events.jsonl"
            observer = Path(tmp) / "observe.py"
            observer.write_text("import json,sys\nfrom pathlib import Path\n"
                                f"p=Path({str(events)!r})\n"
                                "with p.open('a') as out: out.write(json.dumps(json.load(sys.stdin))+'\\n')\n")
            settings = Path(tmp) / "observe.json"
            settings.write_text(json.dumps({"hooks": {event: [{"hooks": [{"type": "command",
                "command": f"python3 {observer}"}]}] for event in
                ["PreToolUse", "SubagentStart", "SubagentStop", "PostToolUse", "PostToolUseFailure",
                 "Stop", "StopFailure", "SessionEnd"]}}))
            requests = []

            class API(BaseHTTPRequestHandler):
                def log_message(self, *_):
                    pass

                def do_POST(self):
                    body = json.loads(self.rfile.read(int(self.headers.get("content-length", "0"))))
                    requests.append(body)
                    if "count_tokens" in self.path:
                        response, status = {"input_tokens": 100}, 200
                    elif "fixture-parent" not in json.dumps(body.get("messages", [])):
                        if mode in ("quota", "duplicate", "early"):
                            response, status = {"type": "error", "error": {"type": "rate_limit_error" if mode != "early" else "invalid_request_error",
                                "message": "Fixture quota exhausted: HTTP 429" if mode != "early" else "Fixture agent aborted before a verdict"}}, 429 if mode != "early" else 400
                        else:
                            response, status = {"id": "msg_verifier", "type": "message", "role": "assistant",
                                "model": body.get("model"), "content": [{"type": "text", "text": "판정: " + mode.upper()}],
                                "stop_reason": "end_turn", "stop_sequence": None,
                                "usage": {"input_tokens": 100, "output_tokens": 10}}, 200
                    else:
                        has_result = any(block.get("type") == "tool_result" for msg in body.get("messages", [])
                            for block in msg.get("content", []) if isinstance(block, dict))
                        content = [{"type": "text", "text": "fixture complete"}] if has_result else [{
                            "type": "tool_use", "id": "toolu_fixture_verification", "name": "Agent", "input": {
                                "description": "Run verifier", "subagent_type": "herdr-verifier", "prompt": "herdr-verify " + rid}}]
                        if mode == "duplicate" and not has_result:
                            content.append(dict(content[0], id="toolu_fixture_duplicate"))
                        response, status = {"id": "msg_fixture", "type": "message", "role": "assistant",
                            "model": body.get("model", "claude-sonnet-4-6"), "content": content,
                            "stop_reason": "end_turn" if has_result else "tool_use", "stop_sequence": None,
                            "usage": {"input_tokens": 100, "output_tokens": 10}}, 200
                    encoded = json.dumps(response).encode()
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(encoded)))
                    self.send_header("retry-after", "0")
                    self.end_headers()
                    self.wfile.write(encoded)

            server = ThreadingHTTPServer(("127.0.0.1", 0), API)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            client_env = dict(env, HERDR_ROLE="", ANTHROPIC_BASE_URL=f"http://127.0.0.1:{server.server_port}",
                              ANTHROPIC_API_KEY="fixture-key", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
                              CLAUDE_CODE_MAX_RETRIES="0")
            for name in ["ANTHROPIC_AUTH_TOKEN", "CLAUDECODE", "CLAUDE_CODE_CHILD_SESSION",
                         "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY"]:
                client_env.pop(name, None)
            def run_client():
                return subprocess.run(["claude", "-p", "fixture-parent", "--model", "sonnet", "--effort", "low",
                    "--setting-sources", "project", "--settings", str(settings), "--strict-mcp-config",
                    "--mcp-config", '{"mcpServers":{}}', "--allowedTools", "Agent", "--tools", "Agent",
                    "--output-format", "json", "--debug-file", str(Path(tmp) / "debug.log")],
                    cwd=project, env=client_env, text=True, capture_output=True, timeout=60)
            prior = None
            try:
                client = run_client()
                if resume:
                    prior = json.loads(request_path.read_text())
                    self.assertEqual(prior.get("result"), "ERROR")
                    old_rows = (handoff / "verdicts.tsv").read_bytes()
                    old_request = request_path.read_bytes()
                    config.write_text(re.sub(r"^HERDR_VERIFIER_MODEL=.*$", "HERDR_VERIFIER_MODEL=opus", config.read_text(), flags=re.M))
                    result = subprocess.run([str(verify), "--criteria", str(criteria), "QUOTA"], cwd=project,
                                            env=env, text=True, capture_output=True, timeout=30)
                    self.assertEqual(result.returncode, 8, result.stdout + result.stderr)
                    rid = re.search(r"herdr-verify (hv\.[A-Za-z0-9._-]+)", result.stdout).group(1)
                    self.assertNotEqual(rid, prior["id"])
                    self.assertEqual(request_path.read_bytes(), old_request)
                    request_path = handoff / "agent-verify" / (rid + ".json")
                    next_request = json.loads(request_path.read_text())
                    self.assertEqual((next_request["sha"], next_request["round"], next_request["model"]),
                                     (prior["sha"], prior["round"], "opus"))
                    mode = "pass"
                    client = run_client()
                    self.assertTrue((handoff / "verdicts.tsv").read_bytes().startswith(old_rows))
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
            observed = [json.loads(line) for line in events.read_text().splitlines()] if events.exists() else []
            request = json.loads(request_path.read_text())
            evidence = {"project": str(project), "request": request, "events": observed,
                        "stdout": client.stdout, "stderr": client.stderr, "api_requests": len(requests), "prior": prior}
            artifact = handoff / "client-evidence.json"
            artifact.write_text(json.dumps(evidence, ensure_ascii=False, indent=2))
            print(f"client evidence: {artifact}")
            print("official events:", [d["hook_event_name"] for d in observed])
            print("request after client:", request["status"], request.get("result"))
            self.assertTrue(any(d.get("hook_event_name") == "PreToolUse" and d.get("tool_name") == "Agent"
                                for d in observed), client.stdout + client.stderr)
            self.assertEqual(request.get("result"), expected, str(artifact))
            self.assertFalse(Path(request["wt"]).exists())
            rows = [row.split("\t") for row in (handoff / "verdicts.tsv").read_text().splitlines()[1:]]
            self.assertEqual([row[7] for row in rows], ["ERROR", "PASS"] if resume else [expected])
            self.assertEqual(sum(d["hook_event_name"] == "SubagentStart" for d in observed), 2 if resume else 1)
            if expected in ("PASS", "ISSUES"):
                status = subprocess.run([str(verify), "--status", "QUOTA"], cwd=project, env=env,
                                        text=True, capture_output=True, check=True)
                self.assertTrue(status.stdout.startswith(expected + " "), status.stdout)


if __name__ == "__main__":
    unittest.main()
