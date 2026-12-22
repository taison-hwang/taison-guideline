"""Claude 모델 하나의 사용 한도가 찼을 때 멈추지 않고 바로 아래 모델로 이어 가는 것: 기록(model-limit.py), 떠 있는 세션(herdr-step-down),
새 세션(herdr-session)."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest


CORE = Path(__file__).resolve().parents[1] / "core"
sys.dont_write_bytecode = True
sys.path.insert(0, str(CORE / "bin"))
import herdr_lib as h  # noqa: E402

FABLE_LIMIT = "You've hit your Fable limit · resets 1am (Asia/Seoul)"
# Claude Code 2.1.353의 모델 선택 창: /model로 열고, 위아래로 옮기고, s가 이 세션만 바꾼다. 긴 대화면 확인 창이 한 번 더 뜬다
HC_STUB = r'''#!/usr/bin/env python3
import json, os, sys
root, args = os.environ["STUB"], sys.argv[1:]
with open(os.path.join(root, "hc.log"), "a") as log:
    log.write(json.dumps(args, ensure_ascii=False) + "\n")
path = os.path.join(root, "ui.json")
ui = json.load(open(path)) if os.path.exists(path) else {"view": "chat", "row": 0, "input": os.environ.get("STUB_INPUT", ""), "model": "Fable 5.2", "said": ""}
rows = [r for r in ["Default (recommended)  Opus 5.5", "Opus 5.5", "Fable 5.2", "Sonnet 5.5", "Haiku 5.5"]
        if not r.startswith(os.environ.get("STUB_HIDES", "없음"))]
if args[0] == "get":
    print(json.dumps({"status": {"app": os.environ.get("STUB_APP", "claude-code"), "state": "done"}}))
elif args[0] == "keys":
    for key in args[2:]:
        if ui["view"] == "chat" and len(key) == 1: ui["input"] += key
        elif ui["view"] == "chat" and key == "backspace": ui["input"] = ui["input"][:-1]
        elif ui["view"] == "chat" and key == "enter":
            if ui["input"] == "/model": ui.update(view="pick", row=rows.index("Fable 5.2"))
            else: ui["submitted"] = ui["input"]
            ui["input"] = ""
        elif ui["view"] == "chat" and key == "esc": ui["interrupted"] = True
        elif ui["view"] == "pick" and key in ("up", "down"): ui["row"] = max(0, min(len(rows) - 1, ui["row"] + (1 if key == "down" else -1)))
        elif ui["view"] == "pick" and key == "enter": ui.update(view="chat", said="Set model to %s and saved as your default for new sessions" % rows[ui["row"]])
        elif ui["view"] == "pick" and key == "s":
            ui["view"] = "confirm" if os.environ.get("STUB_CONFIRMS") else "chat"
            if ui["view"] == "chat": ui["said"] = "Set model to %s for this session only" % rows[ui["row"]]
        elif ui["view"] == "confirm" and key == "enter": ui.update(view="chat", said="Set model to %s for this session only" % rows[ui["row"]])
        elif key == "esc": ui["view"] = "chat"
elif args[0] == "read":
    if ui["view"] == "pick":
        print("  Select model" if not os.environ.get("STUB_SHORT") else "")
        for i, r in enumerate(rows): print("  %s %d.  %s   설명" % ("❯" if i == ui["row"] else " ", i + 1, r))
        print("  ↑/↓ to navigate · s to use this session only · enter to save · esc to cancel")
    elif ui["view"] == "confirm": print("  Switch model?\n  ❯ 1. Yes, switch to %s\n    2. No, go back\n  enter to confirm · esc to cancel" % rows[ui["row"]])
    else: print("❯ /model\n  ⎿  " + ui["said"] + "\n" + "─" * 60 + "\n❯ " + ui["input"] + "\n" + "─" * 60 + "\n  ❯ /model    Switch model\n    /effort")
json.dump(ui, open(path, "w"))
'''
RECORDER = '#!/usr/bin/env python3\nimport json, os, sys\nopen(os.path.join(os.environ["STUB"], os.path.basename(sys.argv[0]) + ".log"), "a").write(json.dumps(sys.argv[1:], ensure_ascii=False) + "\\n")\n'


class StepDownCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.limits = self.root / ".claude/herdr/model-limits"
        self.handoff = self.root / ".claude/herdr/handoff/demo"
        self.handoff.mkdir(parents=True)
        self.agents = self.root / "demo/.agents"
        (self.agents / "bin").mkdir(parents=True)
        (self.agents / "hooks").mkdir()
        for f in (CORE / "bin").iterdir():
            if f.is_file() and f.name != "herdr-notify":
                os.symlink(f, self.agents / "bin" / f.name)
        hook = CORE / "hooks/model-limit.py"
        if hook.exists():
            self.script(self.agents / "hooks/model-limit.py", hook.read_text(encoding="utf-8"))
        self.script(self.agents / "bin/herdr-notify", RECORDER)
        (self.root / "stub").mkdir()
        self.script(self.root / "stub/hc", HC_STUB)
        subprocess.run(["git", "init", "-q", str(self.root / "demo")], check=True)
        self.env = {"PATH": "%s:/usr/bin:/bin" % (self.root / "stub"), "HOME": str(self.root), "STUB": str(self.root), "LANG": "C.UTF-8",
                    "HERDR_ROLE": "worker-1", "HERDR_PROJECT": "demo", "HC_TERMINAL_ID": "t2", "HERDR_REQUEUE_SETTLE": "0",
                    "TERM": "xterm-256color"}

    def script(self, path, text):
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def run_bin(self, *args, stdin="", **env):
        return subprocess.run([str(self.agents / args[0]), *args[1:]], env=dict(self.env, **env), input=stdin, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, encoding="utf-8", cwd=str(self.root / "demo"))

    def limit(self, family, seconds=3600):
        self.limits.mkdir(parents=True, exist_ok=True)
        (self.limits / family).write_text("%d\n" % (time.time() + seconds))

    def calls(self, name="hc"):
        f = self.root / (name + ".log")
        return [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []

    def sent(self):
        return [c[2] for c in self.calls() if c[0] == "send"]

    def ui(self):
        f = self.root / "ui.json"
        return json.loads(f.read_text(encoding="utf-8"))["said"] if f.exists() else ""


class HookTest(StepDownCase):
    def stop_failure(self, message=FABLE_LIMIT, params=None, error="rate_limit", recorded=None, **env):
        transcript = self.root / "t.jsonl"
        row = {"type": "assistant", "isApiErrorMessage": True, "error": error, "apiErrorParams": params or {},
               "message": {"content": [{"type": "text", "text": recorded or message}]}}
        transcript.write_text('{"type":"user"}\n' + json.dumps(row) + "\n")
        return self.run_bin("hooks/model-limit.py", stdin=json.dumps({"error": error, "last_assistant_message": message,
                                                                    "transcript_path": str(transcript)}), **env)

    def until(self, family):
        f = self.limits / family
        return int(f.read_text()) if f.exists() else 0

    def wait_sent(self):
        deadline = time.monotonic() + 30
        # 뒤에서 도는 전환의 마지막 일은 전환 알림이다. 그 전에 시험을 끝내면 HOME을 지우는 중에 파일이 생긴다(macOS Python은 캐시를 HOME에 쓴다)
        while not (self.sent() and any(c[0] == "모델 전환" for c in self.calls("herdr-notify"))):
            self.assertLess(time.monotonic(), deadline, "이어 가라는 메시지가 오지 않았다")
            time.sleep(0.02)

    def test_records_the_reset_time_claude_code_gave_and_switches_the_session(self):
        reset = int(time.time()) + 7200
        self.stop_failure(params={"limit_kind": "model", "limit_model": "Fable", "rate_limit_info": {"resetsAt": reset}})
        self.assertEqual(self.until("fable"), reset)
        self.wait_sent()
        self.assertEqual(self.ui(), "Set model to Opus 5.5 for this session only")

    def test_older_records_without_the_model_field_are_read_from_the_message_for_an_hour(self):
        self.stop_failure()
        self.assertAlmostEqual(self.until("fable"), time.time() + 3600, delta=60)
        self.wait_sent()

    def test_limit_of_the_whole_account_does_not_switch_but_tells_the_user(self):
        self.stop_failure("You've hit your weekly limit · resets 1am")
        self.assertFalse(self.limits.exists())
        self.assertEqual(self.calls(), [])
        deadline = time.monotonic() + 20
        while not self.calls("herdr-notify") and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertIn("사용 한도", " ".join(self.calls("herdr-notify")[0]))

    def test_values_of_an_earlier_error_are_not_used(self):
        fable = {"limit_kind": "model", "limit_model": "Fable", "rate_limit_info": {"resetsAt": int(time.time()) - 7200}}
        self.stop_failure("You've hit your weekly limit · resets 1am", params=fable, recorded=FABLE_LIMIT)
        self.assertFalse(self.limits.exists())
        self.stop_failure(params=fable)
        self.assertAlmostEqual(self.until("fable"), time.time() + 3600, delta=60)
        self.wait_sent()

    def test_headless_run_inside_a_session_does_not_touch_that_session(self):
        self.stop_failure(CLAUDE_CODE_ENTRYPOINT="sdk-cli")
        self.assertTrue(self.until("fable"))
        self.stop_failure("You've hit your weekly limit", CLAUDE_CODE_ENTRYPOINT="sdk-cli")
        time.sleep(0.3)
        self.assertEqual(self.calls() + self.calls("herdr-notify"), [])

    def test_slow_notifier_does_not_hold_the_hook(self):
        self.script(self.agents / "bin/herdr-notify", "#!/bin/sh\nsleep 5\n")
        began = time.monotonic()
        self.stop_failure("You've hit your weekly limit · resets 1am")
        self.assertLess(time.monotonic() - began, 4)

    def test_session_without_a_role_is_recorded_but_not_touched(self):
        self.stop_failure(HERDR_ROLE="")
        self.assertTrue(self.until("fable"))
        self.assertEqual(self.calls(), [])


class LiveSessionTest(StepDownCase):
    def step(self, **env):
        return self.run_bin("bin/herdr-step-down", "fable", **env)

    def test_never_saves_the_choice_as_the_users_default(self):
        self.limit("fable")
        self.assertEqual(self.step().returncode, 0)
        self.assertEqual(self.ui(), "Set model to Opus 5.5 for this session only")
        self.assertEqual(len(self.sent()), 1)

    def test_answers_the_confirmation_of_a_long_conversation(self):
        self.limit("fable")
        self.assertEqual(self.step(STUB_CONFIRMS="1").returncode, 0)
        self.assertEqual(self.ui(), "Set model to Opus 5.5 for this session only")

    def test_worker_goes_below_opus_but_orchestrator_does_not(self):
        self.limit("fable")
        self.limit("opus")
        self.assertEqual(self.step().returncode, 0)
        self.assertEqual(self.ui(), "Set model to Sonnet 5.5 for this session only")
        (self.root / "ui.json").unlink()
        self.assertEqual(self.step(HERDR_ROLE="orchestrator").returncode, 1)
        self.assertEqual(self.ui(), "")
        self.assertIn("[차단]", self.calls("herdr-notify")[-1][0])

    def test_text_the_user_is_typing_is_neither_submitted_nor_lost(self):
        self.limit("fable")
        self.assertEqual(self.step(STUB_INPUT="지우지 말고 ").returncode, 1)
        ui = json.loads((self.root / "ui.json").read_text(encoding="utf-8"))
        self.assertEqual((ui["input"], ui.get("submitted"), ui.get("interrupted")), ("지우지 말고 ", None, None))
        self.assertIn("[차단]", self.calls("herdr-notify")[-1][0])

    def test_picker_cut_off_at_the_top_is_closed_and_reported(self):
        self.limit("fable")
        self.assertEqual(self.step(STUB_SHORT="1", HERDR_STEP_DOWN_WAIT="1").returncode, 1)
        self.assertEqual(json.loads((self.root / "ui.json").read_text(encoding="utf-8"))["view"], "chat")
        self.assertIn("[차단]", self.calls("herdr-notify")[-1][0])

    def test_closes_the_picker_and_reports_when_the_model_is_not_listed(self):
        self.limit("fable")
        self.assertEqual(self.step(STUB_HIDES="Opus").returncode, 1)
        self.assertEqual(self.sent(), [])
        self.assertEqual([c[-1] for c in self.calls() if c[0] == "keys"][-1], "esc")
        self.assertIn("[차단]", self.calls("herdr-notify")[-1][0])


class NewSessionTest(StepDownCase):
    def model_of(self, *args, **settings):
        (self.agents / "harness.env").write_text("HERDR_TMP_ON_DISK=0\n" + "".join("%s=%s\n" % kv for kv in settings.items()))
        p = self.run_bin("bin/herdr-session", "--dry-run", *args)
        self.assertEqual(p.returncode, 0, p.stderr)
        words = p.stdout.split()
        return words[words.index("--model") + 1]

    def test_starts_one_step_below_a_limited_model_even_when_the_model_is_set(self):
        self.assertEqual(self.model_of("orchestrator", "claude", HERDR_ORCHESTRATOR_MODEL="fable"), "fable")
        self.limit("fable")
        self.assertEqual(self.model_of("orchestrator", "claude", HERDR_ORCHESTRATOR_MODEL="fable"), "opus")
        self.assertEqual(self.model_of("worker-1", "claude", HERDR_WORKER_MODEL="claude-fable-5-2"), "opus")
        self.assertEqual(self.model_of("worker-1", "claude", HERDR_WORKER_MODEL="opus"), "opus")

    def test_returns_to_the_model_after_the_reset(self):
        self.limit("fable", -1)
        self.assertEqual(self.model_of("orchestrator", "claude"), "fable")

    def test_orchestrator_keeps_the_model_when_everything_above_its_floor_is_limited(self):
        self.limit("fable")
        self.limit("opus")
        self.assertEqual(self.model_of("orchestrator", "claude"), "fable")
        self.assertEqual(self.model_of("worker-1", "claude", HERDR_WORKER_MODEL="opus"), "sonnet")


class LimitRecordTest(StepDownCase):
    def test_unknown_reset_does_not_shorten_a_known_one(self):
        old, os.environ["HOME"] = os.environ["HOME"], str(self.root)
        self.addCleanup(os.environ.__setitem__, "HOME", old)
        known = int(time.time()) + 72 * 3600
        h.note_model_limit("fable", known)
        h.note_model_limit("fable")
        self.assertEqual(int((self.limits / "fable").read_text()), known)


class VerifierTest(StepDownCase):
    def test_limit_in_a_verifier_error_is_found(self):
        self.assertEqual(h.limited_model("stderr\n" + FABLE_LIMIT), "fable")
        self.assertIsNone(h.limited_model("You've hit your weekly limit"))
        self.assertIsNone(h.limited_model("정상 보고"))


if __name__ == "__main__":
    unittest.main()
