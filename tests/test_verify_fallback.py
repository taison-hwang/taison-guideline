"""설치된 herdr-verify가 검증 도구·모델을 설정대로 고르고, 쓸 수 없으면 대체 도구나 아래 모델로 바꾸거나 보류하는지 확인한다.

실행: python3 -B tests/test_verify_fallback.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import shutil
import time
import unittest

import installed_project as installed
from installed_project import path_without

setUpModule = installed.setUpModule
CODEX_REFUSING = '#!/bin/sh\necho "codex: not logged in" >&2\nexit 1\n'
FABLE_LIMITED = '''#!/bin/sh
case "$*" in *"--model fable"*) echo "You've hit your Fable limit · resets 1am (Asia/Seoul)"; exit 1 ;; esac
exec "%s" "$@"
'''


class ToolCase(installed.DirectVerifyCase):
    def fallback(self, tool, effort=""):
        self.settings(HERDR_VERIFIER_FALLBACK_TOOL=tool, HERDR_VERIFIER_FALLBACK_MODEL="", HERDR_VERIFIER_FALLBACK_EFFORT=effort)

    def program(self, name, text, mode=0o755):
        path = self.write(name, text)
        path.chmod(mode)
        return path

    def replace_tools(self, codex, claude=None):
        """codex·claude 자리의 가짜 검증 도구를 바꾼다. codex가 None이면 없앤다. claude는 그대로면 앞의 가짜다"""
        places, tool = self.agent / "bin", self.agent / "tool/claude"
        tool.parent.mkdir()
        (places / "codex").rename(tool)
        (places / "claude").unlink()
        if codex:
            self.program("agent/bin/codex", codex)
        if claude:
            self.program("agent/bin/claude", claude % tool)
        else:
            (places / "claude").symlink_to(tool)

    def masked(self, *commands):
        """그 명령만 가린 PATH. 이 기계에 깔린 진짜 도구도 가린다"""
        return path_without(self.tmp / ("masked-" + "-".join(commands)), *commands, path=self.env["PATH"])

    def passed(self, task, **env):
        """PASS로 끝난 검증의 출력"""
        self.change("PASS")
        code, out, err = self.judge(task, **env)
        self.assertEqual(code, 0, out + err)
        return out + err

    def held(self, task, *reasons, launched=0, **env):
        """띄우지 않고 보류한다: 끝 코드 7과 까닭, 판정 줄 없음"""
        self.change("PASS")
        before = self.verifications()
        code, out, err = self.judge(task, **env)
        self.assertEqual(code, 7, out + err)
        self.assertIn("[판정] %s 검증 보류" % task, out)
        for reason in reasons:
            self.assertIn(reason, out)
        self.assertEqual(self.verifications(), before + launched)
        self.assertEqual(self.verdicts(task), [])
        self.assertEqual(self.status(task), "NONE")


class LimitTest(ToolCase):
    """codex의 쓴 비율이 98%다"""

    def setUp(self):
        super().setUp()
        limits = {"limit_id": "codex", "primary": {"used_percent": 98.0, "window_minutes": 10080, "resets_at": int(time.time()) + 3600}, "secondary": None}
        event = {"type": "event_msg", "payload": {"type": "token_count", "rate_limits": limits}}
        self.write("codexhome/sessions/2026/11/13/rollout-x.jsonl", json.dumps(event, separators=(",", ":")) + "\n")
        self.env["CODEX_HOME"] = str(self.tmp / "codexhome")

    def test_no_fallback(self):
        """codex 한도가 기준 이상이고 대체 도구가 없으면 띄우지 않고 [차단] 안내"""
        self.held("V-09", "codex 한도 98%", "[차단]")

    def test_fallback(self):
        """대체 도구가 있으면 그 도구로 검증(모델·effort를 비우면 최상위 fable·medium)"""
        self.held("V-09")
        self.fallback("claude")
        code, out, err = self.judge("V-09")  # 보류된 그 커밋을 다시 검증한다
        self.assertEqual(code, 0, out + err)
        self.assertRegex(self.last_call(), r"^-p .*--model fable --effort medium")


class RefusingTest(ToolCase):
    """codex가 판정 없이 곧바로 끝난다(로그인·모델 거절 등). 대체 도구는 claude다"""

    def setUp(self):
        super().setUp()
        self.replace_tools(CODEX_REFUSING)

    def test_effort(self):
        """대체 effort를 설정하면 그 값(high)을 따름"""
        self.fallback("claude", "high")
        self.passed("V-10")
        self.assertRegex(self.last_call(), r"^-p .*--effort high")

    def test_fallback(self):
        """codex가 판정 없이 끝나면 대체 도구로 다시 돌려 판정"""
        self.fallback("claude", "high")
        self.passed("V-10")
        self.assertRegex(self.last_call(), r"^-p .*--model fable")
        self.assertEqual([[row[7], row[9]] for row in self.verdicts("V-10")], [["PASS", "claude"]])
        self.assertIn("codex: not logged in", self.last_record("V-10"))

    def test_no_claude(self):
        """codex가 판정 없이 끝났는데 대체 도구 명령이 없으면 보류(ERROR·오류 횟수에 세지 않음)"""
        self.fallback("claude")
        self.held("V-49", "대체 도구 claude 명령도 찾지 못", "사용자 몫", PATH=self.masked("claude"))


class NoCodexTest(ToolCase):
    """codex 명령이 없다. 대체 도구는 claude다"""

    def setUp(self):
        super().setUp()
        self.replace_tools(None)
        self.fallback("claude")
        self.path = self.masked("codex")

    def test_fallback(self):
        """codex 명령이 없으면 대체 도구로 검증"""
        self.passed("V-11", PATH=self.path)
        self.assertEqual([[row[7], row[9]] for row in self.verdicts("V-11")], [["PASS", "claude"]])

    def test_mask(self):
        """codex만 가린 PATH는 같은 폴더의 다른 도구를 남김"""
        self.assertIsNone(shutil.which("codex", path=self.path))
        for tool in "timeout", "git", "claude":
            self.assertEqual(bool(shutil.which(tool, path=self.path)), bool(shutil.which(tool, path=self.env["PATH"])), tool)
        self.assertTrue(shutil.which("git", path=self.path))

    def test_no_claude(self):
        """대체 도구 명령도 없으면 띄우지 않고 [판정] 검증 보류(없는 도구와 사용자 결정 안내), ERROR·횟수에 세지 않음"""
        self.held("V-46", "대체 도구 claude 명령도 찾지 못", "사용자 몫", PATH=self.masked("codex", "claude"))

    def test_not_executable(self):
        """실행 권한이 없는 대체 도구는 없는 것으로 보고 보류"""
        folder = self.program("noexec/claude", "", 0o644).parent
        self.held("V-50", PATH="%s:%s" % (folder, self.masked("codex", "claude")))

    def test_unsupported(self):
        """실행기가 띄우지 못하는 대체 도구(claude 밖)는 보류하고 지원 도구를 안내"""
        folder = self.program("other/review-agent", '#!/bin/sh\nprintf "판정: PASS\\n" >"$HERDR_VERIFY_RECORD"\n').parent
        self.fallback("review-agent")
        self.held("V-51", "지원하는 대체 도구는 claude", PATH="%s:%s" % (folder, self.masked("codex", "claude")))

    def test_no_fallback(self):
        """codex 명령이 없고 대체 도구도 없으면 띄우지 않음"""
        self.fallback("")
        self.held("V-12", "codex 명령을 찾지 못해", PATH=self.path)


class ModelLimitTest(ToolCase):
    """codex가 없고, 대체 도구 claude의 fable은 사용 한도가 찼다"""

    def setUp(self):
        super().setUp()
        self.replace_tools(None, FABLE_LIMITED)
        self.fallback("claude")
        self.env["PATH"] = self.masked("codex")

    def test_lower_model(self):
        """검증 모델의 사용 한도가 차면 바로 아래 모델(opus)로 다시 돌려 판정"""
        self.assertIn("claude fable/", self.passed("V-61"))
        self.assertIn("--model opus", self.last_call())
        self.assertEqual(self.status("V-61"), "PASS")

    def test_remembered(self):
        """한도가 풀리기 전 다음 검증은 처음부터 아래 모델로 돌린다"""
        self.passed("V-61")
        said = self.passed("V-62")
        self.assertIn("fable의 사용 한도가 차서 opus로 검증", said)
        self.assertNotIn("claude fable/", said)


class WorkerSettingsTest(ToolCase):
    """검증 도구를 정하지 않았고 워커는 claude sonnet이다"""

    def setUp(self):
        super().setUp()
        self.settings(HERDR_VERIFIER_TOOL="", HERDR_WORKER_TOOL="claude", HERDR_WORKER_MODEL="sonnet")

    def test_worker_settings(self):
        """검증 설정이 비면 워커 설정과 effort high로, 워커 세션이 codex면 claude는 -p"""
        self.passed("V-06")
        self.assertRegex(self.last_call(), r"^-p .*--model sonnet --effort high")

    def test_background(self):
        """--bg는 끝나면 이 세션에 [판정]을 보냄"""
        self.hc_log.write_text("")
        head = self.change("PASS")
        code, out, err = self.judge("V-08", "--bg")
        self.assertEqual(code, 0, out + err)
        self.within_sent("t13", "[판정] V-08 PASS")
        self.background_done()
        (told,) = self.sent("t13")
        self.assertTrue(told.startswith("[판정] V-08 PASS %s %s" % (head[:12], self.record("V-08", head))), told)


if __name__ == "__main__":
    unittest.main()
