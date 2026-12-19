"""관문 명령(herdr-check·herdr-verify)과 판정 hook(verify-agent.py)이 herdr_lib와 함께 지키는 바깥 계약: 사용법 글과 판정 장부의 모양."""

import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core/bin"))
import herdr_lib as h  # noqa: E402

CHECK_USAGE = """\
프로젝트 검사 실행기. 검사 명령은 .agents/harness.env에서 읽는다(하네스는 언어별 설정을 담지 않는다).
herdr-check                전체 검사를 지금 폴더의 git 작업 트리 최상위에서 돌리고 결과를 기록한다
herdr-check --files <파일…>  빠른 파일 검사(HERDR_CHECK_FILE_CMD). 이 프로젝트 저장소(worktree 포함)의 파일만 본다. 기록하지 않는다. 편집 hook이 쓴다
herdr-check --status       지금 HEAD의 기록을 출력한다: PASS <sha> [이어받음 <sha>] | FAIL <sha> | NONE | UNSET
herdr-check --status-of <SHA>  그 커밋의 기록을 출력한다. 작업 트리의 커밋 안 된 변경은 보지 않는다(병합 확인용)
herdr-check --affected <기준>  일반 작업의 관문: 기준과 갈라진 뒤 바뀐 파일을 HERDR_CHECK_AFFECTED_CMD에 넘겨 그 파일에
영향을 받는 검사만 돌리고 AFFECTED로 기록한다. 명령이 없거나 끝 코드 4(범위를 정할 수 없음)면 전체 검사를 돈다
herdr-check --light <기준>  경량 작업의 관문: 바뀐 파일에 빠른 파일 검사(HERDR_CHECK_FILE_CMD)만 돌리고 LIGHT로 기록한다
--affected·--light는 커밋된 상태에서만 돈다. 전체 회귀는 병합 뒤 기본 브랜치에서 돈다(herdr-report)
끝 코드: 0 통과, 1 실패, 3 검사 명령 미설정, 5 디스크 여유 부족(검사를 돌리지 않음),
7 대기열에서 빠지거나(herdr-queue drop) 뒤 커밋의 검사가 거둠(실패가 아니다 — checks.tsv 에 DROPPED·SUPERSEDED). 기록은 HEAD SHA와 커밋 안 된 변경 유무에 묶인다.
"""

VERIFY_USAGE = """\
독립 검증 서브에이전트. 워커가 자기 작업의 검증을 맡긴다. 실행기가 PATH에 넣으므로 어느 폴더에서나 쓴다.
herdr-verify <작업 ID>                     지금 HEAD를 검증하고 판정이 나올 때까지 기다린다
herdr-verify --bg <작업 ID>                뒤에서 검증하고, 끝나면 이 세션에 [판정]을 보낸다(내장 Agent 조합은 전경과 같다)
herdr-verify --focus "<메모>" <작업 ID>    지적이 틀렸다고 볼 때 근거 명령과 출력을 넘겨 다시 판정받는다
herdr-verify --status [--sha S] <작업 ID>  그 패치의 판정: "PASS|ISSUES|BLOCKED <SHA> <기록>" 또는 NONE
herdr-verify --probe [--sha S] <작업 ID>   이 설정이면 내장 Agent로 검증하는지: agent 또는 other(아무것도 띄우거나 만들지 않는다)
herdr-verify --cancel [--role R] <작업 ID> 그 역할(기본 이 세션)·작업의 도는 검증을 끝낸다. 판정을 남기지 않는다(그 검증의 끝 코드 143)
"""


def run_cmd(name, *args):
    with tempfile.TemporaryDirectory() as home:
        env = {k: v for k, v in os.environ.items() if not k.startswith("HERDR_")}
        env.update(HOME=home, XDG_CACHE_HOME=home + "/cache", PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([str(ROOT / "core/bin" / name)] + list(args), cwd=home, env=env, capture_output=True, timeout=60)


class UsageTest(unittest.TestCase):
    def test_herdr_check_explains_itself_on_an_unknown_flag_and_ends_with_2(self):
        p = run_cmd("herdr-check", "--bogus")
        self.assertEqual((p.returncode, p.stdout, p.stderr.decode()), (2, b"", CHECK_USAGE))

    def test_herdr_verify_explains_itself_on_an_unknown_flag_and_ends_with_2(self):
        for args in (["--nope"], ["--sha"], []):
            with self.subTest(args=args):
                p = run_cmd("herdr-verify", *args)
                self.assertEqual((p.returncode, p.stdout, p.stderr.decode()), (2, b"", VERIFY_USAGE))


class VerdictLedgerTest(unittest.TestCase):
    """verify-agent.py는 herdr_lib를 가져오지 않으므로(UTF-8이 아닌 로캘에서 표준 입력을 읽은 뒤 다시 뜨게 된다) 장부 모양을 따로 갖는다.
    바뀌면 이 시험이 어긋남을 잡는다"""

    def setUp(self):
        spec = importlib.util.spec_from_file_location("verify_agent_gate", ROOT / "core/hooks/verify-agent.py")
        self.agent = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.agent)

    def test_hook_writes_the_verdict_ledger_with_the_libs_head_line(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(d + "/verify")
            req = dict(record=d + "/verify/T-1-abc-1.md", role="worker-1", task="T-1", base="b", sha="s", patch="p")
            self.agent.append_tsv(req, "PASS", "m", "e", 3.2)
            with open(d + "/verdicts.tsv", encoding="utf-8") as f:
                head, row = f.read().split("\n")[:2]
        self.assertEqual(head.split("\t"), list(h.LEDGERS["verdicts"]))
        self.assertEqual(row.split("\t")[2:], ["worker-1", "T-1", "b", "s", "p", "PASS", d + "/verify/T-1-abc-1.md", "claude-agent", "m", "e", "3"])

    def test_hook_guards_the_same_edit_tools_as_herdr_shell(self):
        # herdr_shell을 가져오면 도구 호출마다 그 소스를 다시 컴파일한다(.agents/bin에 바이트코드를 두지 않음). 목록만 맞춘다
        import herdr_shell
        self.assertEqual(self.agent.EDIT_TOOLS, herdr_shell.EDIT_TOOLS)

    def test_hook_looks_for_requests_in_the_libs_handoff_folder(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"HERDR_PROJECT": "demo", "HOME": home}):
            os.makedirs(h.handoff("demo") + "/agent-verify")
            Path(h.handoff("demo") + "/agent-verify/r1.json").write_text("{}")
            self.setUp()
            self.assertEqual(self.agent.request_files(), [h.handoff("demo") + "/agent-verify/r1.json"])


if __name__ == "__main__":
    unittest.main()
