"""설치된 context-signal hook이 맥락 크기를 재어 임계와 간격에서만 알리는지 확인한다.

실행: python3 -B tests/test_context_signal.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다).
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import installed_project as installed

setUpModule = installed.setUpModule


def usage(tokens):
    return {"input_tokens": tokens, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}


class SoftSignalTest(unittest.TestCase):
    """소프트 신호"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.transcript = self.home / "t.jsonl"

    def fire(self, used, role="worker-1"):
        """마지막 응답의 usage가 used인 대화 기록으로 hook을 부른다"""
        self.transcript.write_text(json.dumps({"type": "assistant", "message": {"usage": used}}, separators=(",", ":")) + "\n")
        env = dict(os.environ, HOME=str(self.home), HERDR_PROJECT="demo", HERDR_ROLE=role)
        for name in ("HERDR_SOFT_SIGNAL_TOKENS", "HERDR_SOFT_SIGNAL_STEP") + (() if role else ("HERDR_ROLE",)):
            env.pop(name, None)
        payload = {"session_id": "s1", "transcript_path": str(self.transcript), "hook_event_name": "PostToolUse"}
        done = subprocess.run([str(installed.project / ".agents/hooks/context-signal.sh")], input=json.dumps(payload), env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout

    def alert(self, tokens, role="worker-1"):
        """세션에 넣은 알림 글"""
        out = self.fire(usage(tokens), role)
        self.assertNotEqual(out, "", "%d 토큰에서 알리지 않았다" % tokens)
        output = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "PostToolUse")
        return output["additionalContext"]

    def assert_silent(self, used, tokens):
        """알리지 않았다. hook은 고장 나도 조용히 0으로 끝나므로 크기를 재어 남겼는지도 본다"""
        self.assertEqual(self.fire(used), "")
        measured = self.home / ".claude/herdr/handoff/demo/.worker-1.ctx"
        self.assertTrue(measured.exists(), "맥락 크기를 남기지 않았다")
        self.assertEqual(measured.read_text(), "%d\n" % tokens)

    def test_below_threshold(self):
        """임계 미만 무출력"""
        self.assert_silent(usage(299000), 299000)

    def test_at_threshold(self):
        """임계에서 알림"""
        self.assertIn("소프트 신호 300k", self.alert(300000))

    def test_worker_continues(self):
        """워커에 계속 진행 안내"""
        self.assertIn("수용 기준까지 계속한다", self.alert(300000))

    def test_worker_does_not_ask_for_clear(self):
        """워커에 /clear 요청 금지 안내"""
        self.assertIn("/clear를 요청하지 않는다", self.alert(300000))

    def test_worker_is_not_told_to_wrap_up(self):
        """워커에 마무리 지시 없음"""
        self.assertNotIn("커밋 가능한 지점", self.alert(300000))

    def test_worker_is_not_kept_from_new_work(self):
        """워커 신호로 새 작업을 막지 않음"""
        self.assertNotIn("새 작업", self.alert(300000))

    def test_within_step(self):
        """간격 안에서 재알림 없음"""
        self.alert(300000)
        self.assert_silent(usage(350000), 350000)

    def test_beyond_step(self):
        """간격을 넘으면 재알림"""
        self.alert(300000)
        self.fire(usage(350000))  # 알리지 않은 크기는 다음 간격의 기준이 되지 않는다
        self.alert(400000)

    def test_after_compact(self):
        """compact로 내려간 뒤 다시 알림"""
        self.alert(400000)
        self.fire(usage(100000))
        self.alert(310000)

    def test_orchestrator(self):
        """Orchestrator 문구"""
        self.assertIn("CLEAR 요청", self.alert(300000, "orchestrator"))

    def test_orchestrator_keeps_assigning(self):
        """Orchestrator는 정리 대기 중에도 같은 묶음 배정을 계속"""
        self.assertIn("같은 묶음의 배정과 [병합] 지시는 계속한다", self.alert(300000, "orchestrator"))

    def test_without_role(self):
        """role 없으면 무출력"""
        self.assertEqual(self.fire(usage(300000), role=""), "")
        self.assertFalse((self.home / ".claude").exists(), "역할이 없는데 기록을 남겼다")

    def test_advisor_iterations(self):
        """advisor 호출이 섞인 메시지는 마지막 본 호출 크기로 재고 알리지 않음"""
        # 서버 도구를 부른 메시지의 usage는 여러 호출(iterations)의 합이다(root-auth 2026-12-03 309k↔163k)
        calls = [("message", 2, 141214, 12524), ("advisor_message", 0, 150583, 0), ("message", 2, 154599, 857)]
        self.assert_silent({"input_tokens": 4, "cache_read_input_tokens": 306396, "cache_creation_input_tokens": 2798,
                            "iterations": [{"type": kind, "input_tokens": new, "cache_read_input_tokens": read,
                                            "cache_creation_input_tokens": created} for kind, new, read, created in calls]}, 155458)


if __name__ == "__main__":
    unittest.main()
