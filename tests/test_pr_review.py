"""설치된 herdr-review가 PR head에 고정한 worktree에서 설정한 모델로 리뷰하고, 실제 승인·변경 요청을 남기고, 병합 전 최종 검토를
통과한 그 커밋만 병합하는지 확인한다(병합 방식 pr).

실행: python3 -B tests/test_pr_review.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
GitHub 자리에는 tests/fakes/gh(원격은 임시 bare 저장소), PR 에이전트 자리에는 tests/fakes/codex-review를 둔다. 실제 원격에는 쓰지 않는다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import unicodedata
import unittest

import installed_project as installed
from installed_project import fake, git, read, wait_until

setUpModule = installed.setUpModule

COLUMNS = ["epoch", "time", "role", "task", "pr", "base", "head", "patch", "result", "record", "tool", "model", "effort", "seconds",
           "posted", "merge_sha", "merged_at"]
MERGED, REJECTED, UNUSABLE, NOT_MERGED, NOT_POSTED, ROUNDS, ERROR, ERRORS = range(8)
TOKEN = "reviewer-secret"
APPROVAL = "판정: APPROVE\n커밋: <SHA>\n막을 것과 조건이 없고, 남길 의견도 없다."


class ReviewCase(installed.CheckCase):
    """작업 T-1을 배정받은 워커가 worktree work(브랜치 pr1)에 커밋하고, 검사를 통과한 뒤 원격에 올려 PR 7을 연 상태"""
    ROLE, TERMINAL, CACHE = "worker-13", "t13", "cache"
    ORDER = "T-1 — 저장 로직\n수용 기준: 저장 뒤 다시 읽힌다"

    def setUp(self):
        super().setUp()
        self.agent = self.tmp / "agent"
        fake("codex-review", self.agent / "bin/codex", DIR=self.agent)
        fake("gh", self.agent / "bin/gh", DIR=self.agent)
        self.write("agent/bin/claude", "#!/bin/sh\necho \"$*\" >>'%s/claude.log'\n" % self.agent).chmod(0o755)
        self.env.update(HERDR_TOOL="codex", CODEX_HOME=str(self.tmp / "codex-home"), GH_TOKEN="", PATH="%s:%s" % (self.agent / "bin", self.env["PATH"]))
        del self.env["GH_TOKEN"]
        self.settings(HERDR_MERGE_MODE="pr", HERDR_CHECK_CMD="true", HERDR_VERIFIER_TOOL="codex", HERDR_VERIFIER_MODEL="gpt-x",
                      HERDR_VERIFIER_EFFORT="high", HERDR_VERIFIER_FALLBACK_TOOL="claude", HERDR_REVIEW_TOKEN_CMD="'echo %s'" % TOKEN)
        self.remote = self.tmp / "remote.git"
        git(self.tmp, "init", "-q", "--bare", "-b", "main", str(self.remote))
        git(self.repo, "remote", "add", "origin", str(self.remote))
        git(self.repo, "push", "-q", "origin", "main")
        self.work = self.worktree("pr1")
        self.assign(self.ORDER)
        self.github = {"repo": "o/r", "remote": str(self.remote), "default": "main", "reviews": [],
                       "logins": {"": "writer", TOKEN: "reviewer"},
                       "pr": {"number": 7, "url": "https://github.com/o/r/pull/7", "state": "OPEN", "isDraft": False, "baseRefName": "main",
                              "headRefName": "pr1", "mergeable": "MERGEABLE", "mergeCommit": None, "author": {"login": "writer"}}}
        self.on_github()
        self.answer("APPROVE")
        self.head = self.pushed({"a.txt": "a\n"})

    def assign(self, order):
        self.assertIsNone(self.turn("start", '<hc from="t1">[배정] ' + order))

    def on_github(self, pr=None, **values):
        """가짜 GitHub의 상태를 바꾼다"""
        path = self.agent / "gh.json"
        if path.exists():
            self.github = json.loads(read(path))
        self.github.update(values)
        self.github["pr"].update(pr or {})
        path.write_text(json.dumps(self.github), encoding="utf-8")

    def answer(self, verdict, **plan):
        (self.agent / "codex.json").write_text(json.dumps(dict(plan, verdict=verdict)), encoding="utf-8")

    def checked(self):
        code, out, err = self.check(cwd=self.work)
        self.assertEqual(code, 0, out + err)

    def pushed(self, files):
        """고쳐 커밋하고, 검사를 통과하고, 원격 작업 브랜치에 올린 SHA"""
        head = self.commit(self.work, files)
        self.checked()
        git(self.work, "push", "-q", "-u", "origin", "pr1")
        return head

    def review(self, *args, task="T-1", **options):
        return self.call("bin/herdr-review", *args, task, **dict({"cwd": self.work}, **options))

    def ends(self, code, *args, **options):
        """그 끝 코드로 끝난 리뷰가 화면에 낸 글"""
        found, out, err = self.review(*args, **options)
        self.assertEqual(found, code, out + err)
        return out + err

    def log(self, name):
        path = self.agent / name
        return [json.loads(line) for line in read(path).splitlines()] if path.exists() else []

    def reviewed(self):
        """PR 에이전트를 띄운 기록"""
        return self.log("codex.log")

    def posted(self):
        """PR에 남기려고 보낸 것: (보낸 곳, 토큰, 내용)"""
        return [(call["args"], call["token"], json.loads(call["stdin"])) for call in self.log("gh.log") if call["stdin"]]

    def merges(self):
        return [call for call in self.log("gh.log") if call["args"][:2] == ["pr", "merge"]]

    def results(self):
        """리뷰 장부의 결과 칸들"""
        return [row[COLUMNS.index("result")] for row in self.ledger("reviews")[1:]]

    def last(self):
        """리뷰 장부의 마지막 줄"""
        return dict(zip(COLUMNS, self.ledger("reviews")[-1]))

    def assert_untouched(self):
        """PR에 아무것도 남기지 않았고 병합하지도 않았다"""
        self.assertEqual((self.posted(), self.merges()), ([], []))
        self.assertEqual(self.on_main(), self.main_before)

    def on_main(self):
        return git(self.remote, "rev-parse", "main").strip()

    @property
    def main_before(self):
        return git(self.repo, "rev-parse", "main").strip()


class RunTest(ReviewCase):
    """PR 에이전트를 띄우는 법"""

    def option(self, name):
        args = self.reviewed()[-1]["args"]
        return args[args.index(name) + 1]

    def test_pinned_and_configured(self):
        """PR 에이전트는 PR head에 고정한 별도 worktree에서 codex gpt-6.3-astra/medium으로, 네트워크 없는 샌드박스에서 뜸"""
        self.ends(MERGED)
        (call,) = self.reviewed()
        self.assertEqual((call["args"][0], self.option("-m"), self.option("--effort"), self.option("-s")),
                         ("exec", "gpt-6.3-astra", "medium", "workspace-write"))
        self.assertIn("--ignore-user-config", call["args"])  # 사용자 설정의 네트워크 허용·MCP·effort가 섞이지 않게
        self.assertFalse([a for a in call["args"] if "bypass" in a or "reasoning_effort" in a])
        self.assertEqual(call["head"], self.head)
        self.assertNotEqual(call["cwd"], str(self.work.resolve()))
        self.assertEqual(self.option("-C").rsplit("/", 1)[1], call["cwd"].rsplit("/", 1)[1])
        self.assertFalse({"GH_TOKEN", "HERDR_ROLE", "HC_TERMINAL_ID"} & set(call["env"]))
        self.assertNotIn(TOKEN, json.dumps(call))

    def test_prompt(self):
        """PR 에이전트는 [배정] 원문과 변경 범위를 받고 작성자의 worktree 경로는 받지 않음"""
        self.assign("T-1 보완\nworktree: %s" % self.work.resolve())
        self.ends(MERGED)
        prompt = read(self.agent / "prompt.last")
        for part in ("저장 뒤 다시 읽힌다", "git diff %s %s" % (self.main_before, self.head), "\n%s\n" % APPROVAL.replace("<SHA>", self.head),
                     "한 글자라도 다르면", "막을 것, 조건, 의견이 하나라도 있으면"):
            self.assertIn(part, prompt)
        self.assertNotIn(str(self.work.resolve()), prompt)

    def test_carried_state_docs(self):
        """실은 상태 문서 커밋은 리뷰와 독립 검증 프롬프트에 배정 범위 밖 변경이 아니라고 알림"""
        docs = self.work / "docs/status"
        docs.mkdir(parents=True)
        (docs / "board.md").write_text("상태\n", encoding="utf-8")
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", "상태\n\nHerdr-State-Docs: carried")
        carried = git(self.work, "rev-parse", "HEAD").strip()
        self.pushed({"b.txt": "b\n"})
        self.answer("PASS")
        code, out, err = self.call("bin/herdr-verify", "T-1", cwd=self.work)
        self.assertEqual(code, 0, out + err)
        said = "상태 문서 커밋: %s 는" % carried[:12]
        self.assertIn(said, read(self.agent / "prompt.last"))
        self.answer("APPROVE")
        self.ends(MERGED)
        self.assertIn(said, read(self.agent / "prompt.last"))

    def test_other_settings(self):
        """모델·effort는 설정에서 읽고 독립 검증의 설정은 쓰지 않음"""
        self.settings(HERDR_PR_REVIEWER_MODEL="gpt-other", HERDR_PR_REVIEWER_EFFORT="high")
        self.ends(MERGED)
        self.assertEqual((self.option("-m"), self.option("--effort")), ("gpt-other", "high"))
        self.assertEqual([self.last()[k] for k in ("tool", "model", "effort")], ["codex", "gpt-other", "high"])

    def test_unknown_tool(self):
        """codex 밖의 도구를 적으면 다른 도구로 바꾸지 않고 끝 코드 2"""
        self.settings(HERDR_PR_REVIEWER_TOOL="claude")
        self.assertIn("HERDR_PR_REVIEWER_TOOL", self.ends(UNUSABLE))
        self.assert_untouched()
        self.assertFalse((self.agent / "claude.log").exists())

    def test_other_merge_modes(self):
        """병합 방식이 pr이 아니면 아무것도 부르지 않고 끝 코드 2"""
        for mode in "", "auto", "approve", "user":
            with self.subTest(mode):
                self.settings(HERDR_MERGE_MODE=mode)
                self.assertIn("HERDR_MERGE_MODE", self.ends(UNUSABLE))
        self.assertEqual((self.log("gh.log"), self.reviewed(), self.ledger("reviews")), ([], [], []))

    def test_gh_not_ready(self):
        """gh를 쓸 수 없으면 까닭을 알리고 멈춤. 로컬 병합으로 바꾸지 않음"""
        self.on_github(broken="To get started with GitHub CLI, please run:  gh auth login")
        self.assertIn("gh auth login", self.ends(UNUSABLE))
        self.assertEqual((self.reviewed(), self.on_main()), ([], self.main_before))


class ErrorTest(ReviewCase):
    """지정한 모델로 리뷰하지 못했을 때"""

    def assert_error(self, *reasons):
        shown = self.ends(ERROR)
        self.assertEqual(self.results(), ["ERROR"])
        self.assert_untouched()
        self.assertFalse((self.agent / "claude.log").exists(), "다른 도구로 바꿨다")
        self.assertEqual(len(self.reviewed()), 1)
        kept = shown + read(installed.Path(self.last()["record"]))
        for reason in reasons:
            self.assertIn(reason, kept)

    def test_refused_model(self):
        """모델이 거절되면 ERROR. 다른 도구·모델로 다시 돌리지 않고 PR에 아무것도 남기지 않음"""
        self.answer("SILENT", model=None)
        self.assert_error("The model is not supported")

    def test_no_verdict(self):
        """판정 줄이 없거나 한 줄에 둘이면 ERROR"""
        self.answer("APPROVE 또는 판정: REJECT")
        self.assert_error()

    def test_unclear_verdict(self):
        """기록 첫 줄이 정확한 판정 줄이 아니거나 다른 판정 줄이 함께 있으면 ERROR. PR에 남기지 않고 병합하지 않음"""
        self.settings(HERDR_VERIFY_MAX_ERRORS="99")
        unclear = {
            "뒤에 글이 붙음": "판정: APPROVE 보류\n\n판정: REJECT\n",
            "뒤에 부호가 붙음": "판정: APPROVE.\n",
            "빈칸이 다름": "판정:APPROVE\n",
            "앞에 빈칸": " 판정: APPROVE\n",
            "앞에 빈 줄": "\n판정: APPROVE\n",
            "뒤에 빈칸": "판정: APPROVE \n",
            "CRLF": "판정: APPROVE\r\n\r\n- 항목\r\n",
            "뒤에 꾸민 판정": "판정: APPROVE\n\n**판정**: REJECT\n",
            "뒤에 전각 쌍점": "판정: APPROVE\n\n판정： REJECT\n",
            "뒤에 소문자": "판정: APPROVE\n\n판정: reject\n",
            "뒤에 긴 앞말": "판정: APPROVE\n\n위의 문제를 모두 놓고 본 이 PR의 최종 판정: REJECT\n",
            "첫 줄이 아님": "검토 결과\n\n판정: APPROVE\n",
            "글 가운데": "최종 판정: APPROVE\n",
            "뒤에 최종 보류": "판정: APPROVE\n\n최종 판정: APPROVE 보류\n",
            "닫지 않은 코드 블록 뒤": "판정: APPROVE\n\n```\n출력\n\n판정: REJECT\n",
            "코드 블록 사이": "판정: APPROVE\n\n```\n출력\n```\n판정: REJECT\n```\n출력\n```\n",
            "쌍점 뒤": "결론: 판정: APPROVE\n",
            "인용 안": "> 판정: APPROVE\n",
            "코드 블록 안": "```\n판정: APPROVE\n```\n",
            "뒤에 반대 판정": "판정: APPROVE\n\n- 항목 결과\n\n판정: REJECT\n",
            "반려 뒤에 승인": "판정: REJECT\n\n- 지적\n\n판정: APPROVE\n",
            "뒤에 인용한 반대 판정": "판정: APPROVE\n\n> **판정: REJECT**\n",
            "뒤에 최종 판정": "판정: APPROVE\n\n## 이 PR의 최종 판정: REJECT\n",
            "뒤에 띄어 쓴 판정": "판정: APPROVE\n\n판정 : REJECT\n",
            "뒤에 보류": "판정: APPROVE\n\n- 판정: APPROVE 보류\n",
        }
        for n, (name, record) in enumerate(unclear.items(), 1):
            with self.subTest(name):
                self.answer("", record=record)
                self.ends(ERROR)
                self.assertEqual(self.results(), ["ERROR"] * n)
                self.assert_untouched()

    def test_unclear_rejection(self):
        """첫 줄이 정확한 반려 줄이 아니면 반려로도 읽지 않고 ERROR"""
        self.settings(HERDR_VERIFY_MAX_ERRORS="99")
        for first in "판정: REJECTED", "판정: REJECT 보류", "판정: REJECT ", " 판정: REJECT", "판정: REJECT\r", "**판정: REJECT**":
            with self.subTest(first):
                self.answer("", record=first + "\n\n- 저장이 두 번 된다\n")
                self.ends(ERROR)
                self.assert_untouched()

    def test_other_verdict_in_last_message(self):
        """기록은 승인인데 마지막 메시지의 판정이 다르면 ERROR"""
        self.answer("APPROVE", last="다시 보니 막을 것이 있다\n판정: REJECT\n")
        self.assert_error("판정: REJECT")

    def test_rejection_in_approval(self):
        """승인 틀 뒤의 어디든 반려 판정 글이 있으면 ERROR. PR에 남기지 않고 병합하지 않음"""
        self.settings(HERDR_VERIFY_MAX_ERRORS="99")
        block, last = "```\n출력\n```\n", "마지막 메시지"
        forms = {
            "닫는 표시가 더 긴 코드 블록 뒤": "```\n출력\n````\n판정: REJECT\n\n" + block,
            "닫는 물결이 더 긴 코드 블록 뒤": "~~~\n출력\n~~~~\n판정: REJECT\n\n~~~\n출력\n~~~\n",
            "네 칸 들여 쓴 코드 블록 꼴 사이": "    ```\n판정: REJECT\n    ```\n",
            "줄 머리의 백틱 셋 조각 뒤": "```판정: APPROVE 보류``` 를 승인으로 읽던 곳은 고쳐졌다.\n\n판정: REJECT\n\n" + block,
            "결론": "결론 판정: REJECT (막는 지적 2건)\n",
            "이 PR의": "이 PR의 판정: REJECT 로 바꾼다\n",
            "따라서": "따라서 판정: REJECT — 위 지적 1 때문이다\n",
            "굵은 앞말": "- **종합** 판정: REJECT (아래 참고)\n",
            "앞말과 뒷말, " + last: "다시 보니 판정: REJECT 가 맞다\n",
            "코드 블록 안": "```\n판정: REJECT\n```\n",
            "코드 블록 안, " + last: "다시 보니 막을 것이 있다\n\n```\n판정: REJECT\n```\n",
            "여는 줄에 백틱": "``` `x`\n판정: REJECT\n" + block,
            "HTML 주석 안": "<!--\n```\n-->\n판정: REJECT\n<!--\n```\n-->\n",
            "네 칸 들여 쓴 줄": "    판정: REJECT 보류\n",
            "백틱 인용": "- `판정: REJECT`를 승인으로 읽던 곳을 고쳤다\n",
            "시험 코드": '```python\nr.answer("APPROVE", last="판정: REJECT")\n```\n',
            "쌍점 뒤": "결론: 판정: REJECT\n",
            "조사": "판정은 REJECT입니다\n",
            "뒤바뀐 차례": "REJECT로 판정을 바꾼다\n",
            "과거형": "판정: rejected\n",
            "소문자와 조사": "이 PR의 판정은 rejected다\n",
            "첫 글자만 대문자": "이 PR의 판정은 Rejected다\n",
            "판정 결과": "판정 결과: 반려\n",
            "다른 앞말": "최종 의견: REJECTED\n",
            "밑줄 꾸밈": "_판정: reject_\n",
            "전각": "판정：ＲＥＪＥＣＴ\n",
            "풀어쓴 한글": unicodedata.normalize("NFD", "판정: REJECT") + "\n",
            "안 보이는 글자": "판정: RE\u200bJECT\n",
            "표 칸": "| 판정 | REJECT |\n",
            "줄 나눔": "항목은 맞다\u2028판정:\u2028REJECT\n",
            "CR": "항목은 맞다\r판정:\rREJECT\r끝\n",
            "다음 줄": "이 PR의 판정은\nREJECT이다\n",
            "제목 다음 문단": "## 최종 판정\n\n**REJECT**\n",
            "낱말만, " + last: "**REJECT**\n",
            "우리말": "최종 판정: 반려\n",
            "조건부 승인": "판정: APPROVE (지적 1을 고치면)\n",
            "승인할 수 없음": "따라서 판정: APPROVE 할 수 없다\n",
            "앞말이 붙은 조건부": "결론 판정: APPROVE (지적 1을 고치면)\n",
            "승인 불가": "- **종합** 판정: APPROVE 불가 (아래 참고)\n",
            "승인은 어렵다, " + last: "다시 보니 판정: APPROVE 는 어렵다\n",
            "승인 철회": "따라서 판정: APPROVE 철회 — 위 지적 1 때문이다\n",
            "붙여 쓴 보류": "따라서 판정: APPROVE(보류)\n",
            "승인이 아님": "판정은 APPROVE가 아니다\n",
            "백틱 뒤의 부정": "`판정: APPROVE` 할 수 없다\n",
            "판정만 백틱": "`판정`: APPROVE 할 수 없다\n",
            "소문자 승인의 부정": "이 PR의 판정 결과: approve 취소\n",
            "떨어진 reject": "판정(verdict): Reject\n",
            "판정을 reject로": "판정을 다시 reject로 바꾼다\n",
            "앞에 온 reject": "- rejected: 이 PR의 판정이다\n",
            "거절": "판정: 거절\n",
            "보류": "최종 판정: 보류\n",
            "불가": "이 PR의 판정은 불가\n",
            "변경 요청": "판정: 변경 요청\n",
            "변경 요청 영문": "판정: REQUEST_CHANGES\n",
            "NOT": "| 판정 | NOT APPROVE |\n",
            "앞말이 붙은 보류": "따라서 판정: APPROVE 보류 — 지적 1 때문이다\n",
        }
        self.assert_not_approval(forms, last)

    def assert_not_approval(self, forms, last="마지막 메시지"):
        """승인 틀 뒤에 그 글이 붙은 기록(이름에 last가 있으면 마지막 메시지)은 ERROR. PR에 남기지 않고 병합하지 않으며 어디가 다른지 알림"""
        for n, (name, text) in enumerate(forms.items(), 1):
            with self.subTest(name):
                self.answer("APPROVE", **({"last": "@OK@\n" + text} if last in name else {"finding": text}))
                self.assertIn("마지막 메시지에 승인 틀과 다른 곳" if last in name else "기록에 승인 틀과 다른 곳", self.ends(ERROR))
                self.assertEqual(self.results(), ["ERROR"] * n)
                self.assert_untouched()

    def test_error_shows_where(self):
        """ERROR 안내에 틀과 달라진 첫 위치와 양쪽의 글, 다시 리뷰받는 방법이 나옴"""
        self.settings(HERDR_VERIFY_MAX_ERRORS="99")
        for plan, where in (
            ({"record": "@OK@\n- 이 변경은 보류한다\n"}, "기록에 .*4째 줄 1째 글자: 틀 '', 받은 글 '- 이 변경은 보류한다"),
            ({"record": "판정: APPROVE\n커밋: @SHA@\n막을 것과 조건이 없고"}, "기록에 .*3째 줄 13째 글자: 틀 ', 남길 의견도 없다.', 받은 글 ''"),
            ({"record": "판정: APPROVE\r\n커밋: @SHA@\r\n막을 것이 있다\r\n"}, "기록에 .*3째 줄 5째 글자: 틀 '과 조건"),
            ({"record": "판정：\u200b APPROVE\n"}, r"기록에 .*1째 줄 3째 글자: 틀 ': APPROVE.*받은 글 '：\\u200b APPROVE"),
            ({"last": "다 봤다.\n\n@OK@"}, "마지막 메시지에 .*1째 줄 1째 글자: 틀 '판정.*받은 글 '다 봤다"),
            ({"last": None}, "마지막 메시지에 .*1째 줄 1째 글자: 틀 '판정.*받은 글 ''"),
        ):
            with self.subTest(plan):
                self.answer("APPROVE", **plan)
                self.assertRegex(self.ends(ERROR), where + "(?s:.*)다시 부르면 새로 리뷰")

    def test_known_leaks(self):
        """a54cc17에서 병합까지 간 네 꼴은 ERROR이고 병합하지 않음"""
        self.settings(HERDR_VERIFY_MAX_ERRORS="99")
        self.assert_not_approval({text: text + "\n" for text in (
            "판정(verdict): APPROVE 할 수 없다", "판정: 조건부 APPROVE", "판정: 승인 보류", "판정: CHANGES_REQUESTED")})

    def test_reported_leaks(self):
        """낱말을 찾아 막던 판이 승인으로 읽은 반대 글은 ERROR"""
        self.settings(HERDR_VERIFY_MAX_ERRORS="99")
        self.assert_not_approval({text: text + "\n" for text in (
            "The reviewer requests changes", "requesting changes", "changes are requested", "changes were requested", "request for changes",
            "변경을 다시 요청", "변경 재요청", "변경해 달라고 요청", "수정 요청", "기각", "불가", "BLOCKED", "HOLD", "denied",
            "할 수 없다", "이대로 넣으면 안 된다", "판 정은 나쁘다", "판<b></b>정: 나쁨",
            unicodedata.normalize("NFD", "거절").replace("\u1165", "\u200b\u1165"), "requests changes, 마지막 메시지", "기각, 마지막 메시지")})

    def test_judging_words_in_approval(self):
        """승인 틀 뒤에 판정 낱말이 든 글이 붙으면 ERROR"""
        self.settings(HERDR_VERIFY_MAX_ERRORS="99")
        self.assert_not_approval({
            "여는 괄호로 끝남": "판정: APPROVE (\n지적 1을 고치면)\n",
            "닫지 않은 백틱": "`판정: APPROVE 보류\n",
            "not으로 시작하는 낱말": "판정: nothing\n",
            "꾸민 같은 판정": "**판정: APPROVE**\n",
            "앞말이 붙은 같은 판정": "최종 판정: APPROVE\n",
            "앞에 빈칸": " 판정: APPROVE\n",
            "뒤에 빈칸": "판정: APPROVE \n",
            "뒤에 표 칸": "판정: APPROVE |\n",
            "소문자 같은 판정": "판정: approve\n",
            "백틱으로 인용": "- 출력: `판정: APPROVE 보류`\n",
            "승인하지 않음": "이 변경은 승인하지 않는다\n",
            "보류": "병합을 보류한다\n",
            "거절": "이 PR은 거절한다\n",
            "변경 요청": "작성자에게 변경을 요청한다\n",
            "변경 사항 요청": "변경 사항 요청이 있다\n",
            "줄이 바뀐 변경 요청": "작성자에게 변경\n요청을 남긴다\n",
            "영문 부정": "This PR is not approved\n",
            "영문 승인 이름꼴": "I withhold approval\n",
            "영문 판정": "Final verdict: blocked\n",
            "영문 변경 요청": "Changes requested: fix item 1\n",
            "영문 변경 요청 뒤바뀜": "I request changes\n",
            "붙임표": "changes-requested\n",
            "전각 영문": "ｖｅｒｄｉｃｔ： ｎｏ\n",
            "글자 사이의 꾸밈": "판**정**은 나쁘다\n",
            "글자 사이의 밑줄": "판_정_은 나쁘다\n",
            "밑줄로 이은 변경 요청": "상태는 CHANGES_REQUESTED\n",
            "한 글자씩 띄움": "판 정: 나쁨\n",
            "영문 한 글자씩 띄움": "R E J E C T\n",
            "이름의 일부": "상수 MAX_REJECT를 봤다\n",
            "코드 블록 안": "```\nif not approved:\n```\n",
            "표 안": "| 결과 | 반려 |\n",
            "인용 안": "> 승인 철회\n",
            "영문 부정, 마지막 메시지": "Not approved.\n",
            "꾸민 같은 판정, 마지막 메시지": "끝\n\n**판정: APPROVE**\n",
        })

    def test_quoted_in_findings(self):
        """재현 코드와 출력, 설명에 다른 판정 문구가 든 반려는 버리지 않고 PR에 변경 요청으로 남김"""
        self.answer("REJECT", finding="""## 막는 지적

- 앞 리뷰의 지적 2(판정: APPROVE 보류를 승인으로 읽음)는 그대로다
- 지적 2는 판정: APPROVE 보류를 승인으로 읽는다

r.answer("APPROVE 보류", finding="판정: APPROVE")

```python
r.answer("REJECT", finding="판정: APPROVE")
```

  ~~~text
  판정: APPROVE 보류
  판정: APPROVE
  ~~~

```
0 ['APPROVE', 'MERGED'] 병합 1 (기록 첫 줄 판정: APPROVE 보류)
```
""")
        self.ends(REJECTED)
        ((_, _, body),) = self.posted()
        self.assertEqual(body["event"], "REQUEST_CHANGES")
        self.assertIn('r.answer("REJECT", finding="판정: APPROVE")', body["body"])

    def test_time_limit(self):
        """시간 제한(HERDR_VERIFY_TIMEOUT)을 넘기면 판정을 썼어도 ERROR"""
        self.settings(HERDR_VERIFY_TIMEOUT="5")
        self.answer("APPROVE", sleep=6)
        self.assert_error("HERDR_VERIFY_TIMEOUT=5")

    def test_other_model(self):
        """실제로 돈 모델이 설정과 다르면 승인이어도 ERROR"""
        self.answer("APPROVE", model="gpt-6.1-sol")
        self.assert_error("gpt-6.1-sol", "gpt-6.3-astra")

    def test_other_effort(self):
        """실제로 돈 effort가 설정과 다르면 승인이어도 ERROR"""
        self.answer("APPROVE", effort="high")
        self.assert_error("high", "medium")

    def test_no_session_log(self):
        """세션 기록에서 모델이나 effort를 읽지 못하면 ERROR"""
        self.answer("APPROVE", model=None)
        self.assert_error("token_usage_record")

    def test_error_cap(self):
        """ERROR가 HERDR_VERIFY_MAX_ERRORS번 쌓이면 띄우지 않고 끝 코드 7. REJECT 회차에는 세지 않음"""
        self.answer("SILENT")
        for _ in range(2):
            self.ends(ERROR)
        self.assertIn("HERDR_VERIFY_MAX_ERRORS", self.ends(ERRORS))
        self.assertEqual(len(self.reviewed()), 2)
        self.answer("REJECT")
        self.ends(REJECTED, "--focus", "로그인을 고쳤다")
        self.assertEqual(self.results(), ["ERROR", "ERROR", "REJECT"])


class ApprovalTest(ReviewCase):
    """승인으로 읽는 것은 기록과 마지막 메시지가 모두 승인 틀과 글자까지 같을 때뿐이다"""
    OK = APPROVAL.replace("<SHA>", "@SHA@")

    def merged(self, **plan):
        self.answer("APPROVE", **plan)
        self.ends(MERGED)
        ((_, _, body),) = self.posted()
        self.assertEqual((body["event"], self.results(), len(self.merges())), ("APPROVE", ["APPROVE", "MERGED"], 1))

    def test_exact(self):
        """틀과 같은 기록은 승인으로 남고 병합까지 감"""
        self.merged(record=self.OK + "\n", last=self.OK)

    def test_line_end(self):
        """마지막 줄바꿈은 기록에 없어도, 마지막 메시지에 있어도 받음"""
        self.merged(record=self.OK, last=self.OK + "\n")

    def test_crlf(self):
        """모든 줄 끝이 CRLF여도 받음"""
        crlf = self.OK.replace("\n", "\r\n")
        self.merged(record=crlf + "\r\n", last=crlf)

    def test_written_in_spec(self):
        """스펙에 적힌 틀이 시험의 틀과 글자까지 같음"""
        self.assertIn("```text\n%s\n```\n" % APPROVAL, read(installed.ROOT / "docs/service-plan/pr-review.md"))

    def refused(self, forms):
        """그 글이 기록 자리에 있어도, 마지막 메시지 자리에 있어도 ERROR로 끝나고 PR에 남긴 것도 병합도 없음"""
        self.settings(HERDR_VERIFY_MAX_ERRORS="999")
        for name, text in forms.items():
            for place in "record", "last":
                with self.subTest(name, place=place):
                    self.assertNotIn(text, (self.OK, self.OK + "\n"))
                    self.answer("APPROVE", **{place: text})
                    self.ends(ERROR)
                    self.assertEqual(set(self.results()), {"ERROR"})
                    self.assert_untouched()

    def test_letters(self):
        """한 글자를 더하거나 빼거나 바꾸면 ERROR"""
        ok = self.OK
        self.refused({
            "첫 글자 뺌": ok[1:],
            "끝 글자 뺌": ok[:-1],
            "쌍점 뺌": ok.replace(":", "", 1),
            "판정 뒤 글자": ok.replace("APPROVE", "APPROVED"),
            "소문자": ok.replace("APPROVE", "approve"),
            "커밋 쌍점 뺌": ok.replace("커밋:", "커밋"),
            "쉼표 뺌": ok.replace(",", ""),
            "글자 더함": ok.replace("남길", "꼭 남길"),
            "끝에 부호": ok + "!",
            "반대로 바꿈": ok.replace("의견도 없다", "의견이 있다"),
            "전각 쌍점": ok.replace(":", "：", 1),
            "전각 영문": ok.replace("APPROVE", "ＡＰＰＲＯＶＥ"),
            "닮은 글자": ok.replace("APPROVE", "\u0410PPROVE"),
            "풀어쓴 한글": unicodedata.normalize("NFD", ok),
            "폭 없는 글자": ok.replace("APPROVE", "APP\u200bROVE"),
            "끝의 폭 없는 글자": ok + "\u200b",
            "바이트 순서 표시": "\ufeff" + ok,
            "결합 문자": ok.replace("없다", "없\u0336다"),
            "NUL": ok + "\0",
        })

    def test_spaces(self):
        """빈칸이나 줄 나눔이 다르면 ERROR"""
        ok = self.OK
        self.refused({
            "앞 빈칸": " " + ok,
            "끝 빈칸": ok + " ",
            "끝 탭": ok + "\t",
            "첫 줄 끝 빈칸": ok.replace("\n", " \n", 1),
            "두 빈칸": ok.replace(": ", ":  ", 1),
            "빈칸 뺌": ok.replace(": ", ":", 1),
            "NBSP": ok.replace(": ", ":\u00a0", 1),
            "들여씀": "\n".join("    " + line for line in ok.split("\n")),
            "앞 빈 줄": "\n" + ok,
            "끝 빈 줄": ok + "\n\n",
            "사이 빈 줄": ok.replace("\n", "\n\n", 1),
            "한 줄": ok.replace("\n", " "),
            "CR만": ok.replace("\n", "\r"),
            "끝에 CR": ok + "\r",
            "섞인 줄 끝": ok.replace("\n", "\r\n", 1),
            "LF 틀 끝에 CRLF": ok + "\r\n",
            "CRLF 틀 끝에 LF": ok.replace("\n", "\r\n") + "\n",
            "줄 나눔 글자": ok.replace("\n", "\u2028"),
        })

    def test_lines(self):
        """줄이 더 있거나 없거나 꾸몄으면 ERROR"""
        ok, lines = self.OK, self.OK.split("\n")
        self.refused({
            "첫 줄만": lines[0],
            "커밋 줄 없음": "\n".join((lines[0], lines[2])),
            "끝 줄 없음": "\n".join(lines[:2]),
            "차례 바뀜": "\n".join((lines[0], lines[2], lines[1])),
            "두 번": ok + "\n" + ok,
            "앞에 글": "다 봤다.\n" + ok,
            "뒤에 칭찬": ok + "\n\n깔끔한 변경이다.\n",
            "뒤에 조건": ok + "\n지적 1을 고치면 된다.\n",
            "같은 줄 뒤에 조건": ok + " 지적 1을 고치면.",
            "뒤에 반려": ok + "\n판정: REJECT\n",
            "코드 블록": "```\n" + ok + "\n```",
            "인용": "\n".join("> " + line for line in lines),
            "목록": "\n".join("- " + line for line in lines),
            "굵게": "**%s**\n" % lines[0] + "\n".join(lines[1:]),
            "백틱": "`%s`\n" % lines[0] + "\n".join(lines[1:]),
            "HTML 주석": ok + "\n<!-- 보류 -->",
        })

    def test_commit(self):
        """커밋 칸이 리뷰한 head의 SHA 40자가 아니면 ERROR"""
        self.refused({name: APPROVAL.replace("<SHA>", sha) for name, sha in {
            "다른 커밋": self.main_before, "앞 12자": self.head[:12], "틀의 빈칸": "<SHA>", "빔": "", "뒤에 글": self.head + " 보류",
            "한 자 더": self.head + "0", "전각 숫자": self.head.translate({48 + n: 0xFF10 + n for n in range(10)})}.items()})

    def test_missing(self):
        """기록이나 마지막 메시지가 없거나 비면 ERROR. 하나로 다른 하나를 대신하지 않음"""
        self.settings(HERDR_VERIFY_MAX_ERRORS="99")
        for plan in {"record": None}, {"last": None}, {"record": ""}, {"last": ""}, {"record": None, "last": None}:
            with self.subTest(plan):
                self.answer("APPROVE", **plan)
                self.ends(ERROR)
                self.assert_untouched()

    def test_committed_by_author(self):
        """PR이 기록 파일을 미리 커밋해 두어도 승인이 되지 않음: 커밋은 자기 SHA를 담을 수 없음"""
        for name in ".herdr-verdict.md", ".herdr-last-message.md":
            (self.work / name).write_text(APPROVAL.replace("<SHA>", self.head), encoding="utf-8")
            git(self.work, "add", "-f", name)
        self.pushed({"b.txt": "b\n"})
        self.answer("APPROVE", record=None, last=None)
        self.ends(ERROR)
        self.assert_untouched()

    def test_rejection_not_turned(self):
        """반려와 승인이 기록과 마지막 메시지에 갈라지거나 한 기록에 함께 있으면 ERROR"""
        self.settings(HERDR_VERIFY_MAX_ERRORS="99")
        reject = "판정: REJECT\n\n- 저장이 두 번 된다\n"
        for plan in {"record": reject}, {"last": reject}, {"record": reject + "\n" + self.OK, "last": None}, {"last": "저장이 두 번 된다\n판정: REJECT"}:
            with self.subTest(plan):
                self.answer("APPROVE", **plan)
                self.ends(ERROR)
                self.assert_untouched()


class PostTest(ReviewCase):
    """PR에 남기기"""

    def test_approve(self):
        """APPROVE: 별도 리뷰 주체의 토큰으로 그 head SHA에 실제 승인을 남김"""
        self.ends(MERGED)
        ((where, token, body),) = self.posted()
        self.assertIn("repos/o/r/pulls/7/reviews", where)
        self.assertEqual((token, body["event"], body["commit_id"]), (TOKEN, "APPROVE", self.head))
        self.assertEqual(self.last()["merge_sha"], self.on_main())

    def test_reject(self):
        """REJECT: 그 head SHA에 실제 변경 요청과 지적을 남기고 병합하지 않음(끝 코드 1)"""
        self.answer("REJECT", finding="- 저장이 두 번 된다\n재현: python3 save.py")
        self.ends(REJECTED)
        ((_, token, body),) = self.posted()
        self.assertEqual((token, body["event"], body["commit_id"]), (TOKEN, "REQUEST_CHANGES", self.head))
        self.assertIn("- 저장이 두 번 된다\n재현: python3 save.py", body["body"])
        self.assertEqual((self.merges(), self.on_main()), ([], self.main_before))

    def test_no_private_text(self):
        """PR에 남기는 글에 로컬 경로와 토큰이 없음"""
        folder = self.tmp / "cache/herdr/review/demo/worker-13-T-1"
        self.answer("REJECT", finding="- %s/a.txt:1 %s %s %s" % (folder.resolve(), self.repo, self.tmp / "home/.codex", TOKEN))
        self.ends(REJECTED)
        body = self.posted()[0][2]["body"]
        self.assertIn("a.txt:1", body)
        for private in str(self.tmp), str(self.tmp.resolve()), TOKEN:
            self.assertNotIn(private, body)

    def assert_not_posted(self, *reasons):
        shown = self.ends(NOT_POSTED)
        for reason in reasons:
            self.assertIn(reason, shown)
        self.assertEqual((self.merges(), self.on_main()), ([], self.main_before))
        self.assertTrue(self.last()["posted"].startswith("실패: "), self.last())
        self.assertNotIn(TOKEN, shown + "".join(map(str, self.last().values())))

    def test_no_credentials(self):
        """자격 증명이 없으면 댓글·상태로 바꾸지 않고 끝 코드 4. 무엇이 없는지와 연결 방법을 알림"""
        for command in "", "true", "'exit 3'":
            with self.subTest(command):
                self.settings(HERDR_REVIEW_TOKEN_CMD=command)
                self.assert_not_posted("HERDR_REVIEW_TOKEN_CMD", "gh auth token --user", "Pull requests")
        self.assertEqual(self.posted(), [])
        self.assertEqual(len(self.reviewed()), 1, "남기지 못한 판정을 버리고 다시 리뷰했다")

    def test_refused(self):
        """GitHub가 거절하면 다른 방법으로 바꾸지 않고 끝 코드 4. 까닭을 알림"""
        self.on_github(refuse="gh: Unprocessable Entity (HTTP 422)")
        self.assert_not_posted("HTTP 422")
        self.assertEqual([body["event"] for _, _, body in self.posted()], ["APPROVE"])

    def test_refused_shows_how(self):
        """GitHub가 등록을 거절하면(403·404·422) 원격 오류, 리뷰 주체의 권한 확인, 연결 방법을 알림. 토큰 값은 섞이지 않음"""
        for error in "Resource not accessible by integration (HTTP 403)", "Not Found (HTTP 404)", "Unprocessable Entity (HTTP 422)":
            with self.subTest(error):
                self.on_github(refuse="gh: %s %s" % (error, TOKEN))
                self.assert_not_posted(error, "o/r", "쓰기 협업자", "Pull requests 쓰기 권한", "HERDR_REVIEW_TOKEN_CMD=", "gh auth token --user")

    def test_same_account(self):
        """리뷰 주체가 PR 작성자와 같은 계정이면 남기지 않고 끝 코드 4"""
        self.on_github(logins={"": "writer", TOKEN: "writer"})
        self.assert_not_posted("PR 작성자와 같은 계정")
        self.assertEqual(self.posted(), [])

    def test_app_token(self):
        """계정을 읽을 수 없는 GitHub App 설치 토큰으로도 남김"""
        self.on_github(logins={"": "writer"})
        self.ends(MERGED)
        self.assertEqual(self.posted()[0][1], TOKEN)

    def test_connected_later(self):
        """남기지 못한 APPROVE는 자격 증명을 연결한 뒤 다시 부르면 리뷰를 다시 하지 않고 남긴 다음 병합함"""
        self.settings(HERDR_REVIEW_TOKEN_CMD="")
        self.ends(NOT_POSTED)
        self.settings(HERDR_REVIEW_TOKEN_CMD="'echo %s'" % TOKEN)
        self.ends(MERGED)
        self.assertEqual((len(self.reviewed()), self.results()), (1, ["APPROVE", "POSTED", "MERGED"]))


class LedgerTest(ReviewCase):
    """리뷰 장부"""

    def test_columns(self):
        """리뷰마다 reviews.tsv에 한 줄: PR·기준·head·패치·판정·기록·도구·모델·effort·시간·남긴 방법"""
        self.answer("REJECT")
        self.ends(REJECTED)
        header, row = self.ledger("reviews")
        self.assertEqual(header, COLUMNS)
        row = dict(zip(COLUMNS, row))
        self.assertEqual([row[k] for k in ("role", "task", "pr", "base", "head", "result", "tool", "model", "effort", "posted")],
                         ["worker-13", "T-1", "7", self.main_before, self.head, "REJECT", "codex", "gpt-6.3-astra", "medium",
                          "CHANGES_REQUESTED review 500"])
        self.assertRegex(row["patch"], "^[0-9a-f]{40}$")
        self.assertRegex(row["seconds"], "^[0-9]+$")
        self.assertIn("판정: REJECT", read(installed.Path(row["record"])))

    def test_merge_row(self):
        """병합하면 병합 커밋과 시각이 이어진 줄에 남음"""
        self.ends(MERGED)
        self.assertEqual(self.results(), ["APPROVE", "MERGED"])
        last = self.last()
        self.assertEqual((last["head"], last["pr"], last["merge_sha"]), (self.head, "7", self.on_main()))
        self.assertTrue(last["merged_at"])

    def test_verdicts_untouched(self):
        """리뷰는 verdicts.tsv와 독립 검증 판정·회차를 바꾸지 않음"""
        self.answer("PASS")
        code, out, err = self.call("bin/herdr-verify", "T-1", cwd=self.work)
        self.assertEqual(code, 0, out + err)
        before = (self.ledger("verdicts"), self.call("bin/herdr-verify", "--status", "T-1", cwd=self.work))
        self.answer("REJECT")
        for _ in range(3):
            self.ends(REJECTED, "--focus", "다시")
        self.assertEqual((self.ledger("verdicts"), self.call("bin/herdr-verify", "--status", "T-1", cwd=self.work)), before)
        self.answer("PASS")  # 검증 상한이 3이다. 리뷰가 회차에 섞였으면 여기서 끝 코드 5다
        code, out, err = self.call("bin/herdr-verify", "--focus", "한 번 더", "T-1", cwd=self.work)
        self.assertEqual(code, 0, out + err)
        self.assertIn("2회째", out)

    def test_status(self):
        """--status: 지금 HEAD의 리뷰 판정과 병합 여부를 띄우지 않고 읽음"""
        self.assertEqual(self.review("--status"), (0, "NONE\n", ""))
        self.answer("REJECT")
        self.ends(REJECTED)
        code, out, _ = self.review("--status")
        self.assertEqual((code, out.split(" ")[:2]), (0, ["REJECT", self.head]))
        self.answer("APPROVE")
        self.head = self.pushed({"a.txt": "b\n"})
        self.ends(MERGED)
        self.assertEqual(self.review("--status")[1].split(" ")[:3], ["APPROVE", self.head, "MERGED"])
        self.assertEqual(len(self.reviewed()), 2)


class AgainTest(ReviewCase):
    """반려와 다시 리뷰"""

    def reject(self, finding="- 저장이 두 번 된다"):
        self.answer("REJECT", finding=finding)
        self.ends(REJECTED)

    def test_told(self):
        """REJECT는 뒤에서 돌 때 작성 워커에 [리뷰]로 오고 Orchestrator에 [진행]이 한 번 감"""
        self.answer("REJECT")
        self.assertIn("뒤에서", self.ends(0, "--bg"))
        wait_until("작성 세션에 [리뷰]", lambda: self.sent("t13", "[리뷰]"))
        self.background_done()
        (told,) = self.sent("t13")
        self.assertTrue(told.startswith("[리뷰] T-1 REJECT %s https://github.com/o/r/pull/7" % self.head[:12]), told)
        (progress,) = self.sent("t9")
        self.assertTrue(progress.startswith("[진행] T-1 PR 리뷰 REJECT %s" % self.head[:12]), progress)

    def test_approved_told(self):
        """APPROVE 뒤 병합까지 끝나면 작성 워커에 [리뷰]로 알리고 Orchestrator에는 보내지 않음"""
        self.ends(0, "--bg")
        wait_until("작성 세션에 [리뷰]", lambda: self.sent("t13", "[리뷰]"))
        self.background_done()
        self.assertIn("[리뷰] T-1 APPROVE %s" % self.head[:12], self.sent("t13")[0])
        self.assertIn("[병합완료] T-1 %s" % self.head[:12], self.sent("t13")[0])
        self.assertEqual(self.sent("t9"), [])

    def test_second_review(self):
        """고쳐 다시 부르면 앞 지적과 고친 부분만 보게 앞 기록이 프롬프트에 들어감"""
        self.reject()
        first, self.head = self.head, self.pushed({"a.txt": "b\n"})
        self.answer("APPROVE")
        self.ends(MERGED)
        prompt = read(self.agent / "prompt.last")
        for part in "[다시 리뷰]", "- 저장이 두 번 된다", "git diff %s %s" % (first, self.head):
            self.assertIn(part, prompt)

    def test_same_commit(self):
        """이미 반려한 커밋은 다시 리뷰하지 않고 끝 코드 1. --focus로 반박하면 같은 커밋을 다시 판정함"""
        self.reject()
        self.ends(REJECTED)
        self.assertEqual((len(self.reviewed()), len(self.posted())), (1, 1))
        self.answer("APPROVE")
        self.ends(MERGED, "--focus", "python3 save.py 출력: 한 번")
        self.assertIn("python3 save.py 출력: 한 번", read(self.agent / "prompt.last"))

    def test_rounds(self):
        """마지막 [배정] 뒤 REJECT가 HERDR_VERIFY_MAX_ROUNDS에 닿으면 띄우지 않고 까닭을 알림. APPROVE는 세지 않고, 다시 배정받으면 새로 셈"""
        self.on_github(pr={"mergeable": "CONFLICTING"})
        self.answer("APPROVE", run="true")
        self.on_github(pr={"mergeable": "MERGEABLE"}, on_review="python3 - <<'E'\nimport json\np='%s'\nd=json.load(open(p))\nd['pr']['mergeable']='CONFLICTING'\njson.dump(d,open(p,'w'))\nE" % (self.agent / "gh.json"))
        self.ends(NOT_MERGED)
        self.on_github(pr={"mergeable": "MERGEABLE"}, on_review="")
        for n in range(3):
            self.pushed({"a.txt": "r%d\n" % n})
            self.reject()
        self.pushed({"a.txt": "last\n"})
        self.assertIn("HERDR_VERIFY_MAX_ROUNDS", self.ends(ROUNDS))
        self.assertEqual(len(self.reviewed()), 4)
        installed.next_second()
        self.assign(self.ORDER)
        self.answer("APPROVE")
        self.ends(MERGED)


class FinalCheckTest(ReviewCase):
    """병합 전 최종 검토"""

    def assert_not_merged(self, *reasons, reviews=0):
        shown = self.ends(NOT_MERGED)
        for reason in reasons:
            self.assertIn(reason, shown)
        self.assertEqual((self.merges(), len(self.reviewed())), ([], reviews), shown)
        self.assertNotIn("MERGED", self.results())

    def advance_main(self):
        """다른 곳에서 원격 main에 커밋을 하나 넣는 셸 명령"""
        other = self.tmp / "other"
        git(self.tmp, "clone", "-q", str(self.remote), str(other))
        return "cd '%s' && echo x >other.txt && git add -A && git -c user.name=t -c user.email=t@e.invalid commit -q -m x && git push -q origin HEAD:main" % other

    def set_pr(self, **values):
        """PR의 칸을 바꾸는 셸 명령"""
        return "python3 -c 'import json; p=\"%s\"; d=json.load(open(p)); d[\"pr\"].update(json.loads(r\"\"\"%s\"\"\")); json.dump(d, open(p, \"w\"))'" \
            % (self.agent / "gh.json", json.dumps(values))

    def test_merge_call(self):
        """모두 맞으면 그 SHA에 걸어 병합 커밋 방식으로 병합함. squash·rebase·관리자·자동 병합 인자를 쓰지 않음"""
        self.ends(MERGED)
        (call,) = self.merges()
        self.assertEqual(call["args"], ["pr", "merge", "7", "--merge", "--match-head-commit", self.head, "-R", "o/r"])
        self.assertEqual(call["token"], "")  # 병합은 지금 로그인된 계정이 한다
        git(self.remote, "merge-base", "--is-ancestor", self.head, "main")
        self.assertEqual(git(self.remote, "rev-parse", "main^{tree}"), git(self.work, "rev-parse", "HEAD^{tree}"))

    def test_new_commit_after_approval(self):
        """승인 뒤 커밋이 더해진 PR은 병합하지 않음. 새 커밋을 다시 리뷰받아야 함"""
        self.commit(self.work, {"late.txt": "late\n"})
        self.on_github(on_review="git -C '%s' push -q origin HEAD:pr1" % self.work)
        git(self.work, "reset", "-q", "--soft", "HEAD~1")
        late = "git -C '%s' -c user.name=t -c user.email=t@e.invalid commit -q -m late && git -C '%s' push -q origin HEAD:pr1" % (self.work, self.work)
        self.on_github(on_review=late)
        self.assert_not_merged("head", reviews=1)
        self.on_github(on_review="")
        self.checked()
        self.ends(MERGED)
        self.assertEqual(self.results(), ["APPROVE", "APPROVE", "MERGED"])

    def test_no_check_record(self):
        """검사 기록이 없는 SHA는 병합하지 않음"""
        head = self.commit(self.work, {"b.txt": "b\n"})
        git(self.work, "push", "-q", "origin", "pr1")
        self.assert_not_merged("검사", head[:12])

    def test_failed_check(self):
        """검사가 실패한 SHA는 병합하지 않음"""
        self.settings(HERDR_CHECK_CMD='"test ! -e broken.txt"')
        self.commit(self.work, {"broken.txt": "b\n"})
        self.assertEqual(self.check(cwd=self.work)[0], 1)
        git(self.work, "push", "-q", "origin", "pr1")
        self.assert_not_merged("검사")

    def test_no_check_command(self):
        """검사 명령이 없는 프로젝트는 검사로 막지 않음"""
        self.settings(HERDR_CHECK_CMD="")
        self.commit(self.work, {"b.txt": "b\n"})
        git(self.work, "push", "-q", "origin", "pr1")
        self.ends(MERGED)

    def test_verdict_of_other_patch(self):
        """독립 검증 대상이면 같은 패치의 PASS가 있어야 함. 다른 패치의 PASS로는 병합하지 않음"""
        self.settings(HERDR_VERIFY_CODE="1")
        self.assert_not_merged("독립 검증")
        self.answer("PASS")
        self.assertEqual(self.call("bin/herdr-verify", "T-1", cwd=self.work)[0], 0)
        self.answer("APPROVE")
        passed = len(self.reviewed())
        self.pushed({"a.txt": "other patch\n"})
        self.assert_not_merged("독립 검증", reviews=passed)
        self.answer("PASS")
        self.assertEqual(self.call("bin/herdr-verify", "T-1", cwd=self.work)[0], 0)
        self.answer("APPROVE")
        self.ends(MERGED)

    def verified(self):
        """독립 검증 PASS를 받는다"""
        self.answer("PASS")
        code, out, err = self.call("bin/herdr-verify", "T-1", cwd=self.work)
        self.assertEqual(code, 0, out + err)
        self.answer("APPROVE")
        return len(self.reviewed())

    def assert_verified_on_remote(self, seen):
        """로컬 기준의 PASS로는 병합하지 않는다. 알린 명령대로 원격 기준의 판정을 받으면 병합한다"""
        on_remote = self.on_main()
        self.assert_not_merged("독립 검증", "herdr-verify --base %s T-1" % on_remote[:12], reviews=seen)
        code, out, _ = self.call("bin/herdr-verify", "--status", "T-1", cwd=self.work)
        self.assertEqual((code, out.split(" ")[0]), (0, "PASS"), "로컬 기준의 판정이 없어 시험이 되지 않는다")
        self.answer("PASS")
        code, out, err = self.call("bin/herdr-verify", "--bg", "--base", on_remote[:12], "T-1", cwd=self.work)
        self.assertEqual(code, 0, out + err)
        self.background_done()
        self.answer("APPROVE")
        self.ends(MERGED)
        self.assertEqual(self.last()["patch"], self.ledger("verdicts")[-1][6])

    def test_remote_ahead_of_local(self):
        """검증한 커밋 일부가 원격 main에 먼저 들어가 PR의 패치가 달라졌으면 메인 체크아웃 기준의 PASS로 병합하지 않음"""
        self.settings(HERDR_VERIFY_CODE="1")
        self.head = self.pushed({"b.txt": "b\n"})
        seen = self.verified()
        git(self.work, "push", "-q", "origin", "HEAD~1:main")
        self.assert_verified_on_remote(seen)

    def test_local_ahead_of_remote(self):
        """메인 체크아웃에 원격에 없는 커밋이 있으면 그 커밋을 뺀 패치의 PASS로 병합하지 않음"""
        self.settings(HERDR_VERIFY_CODE="1")
        git(self.repo, "merge", "-q", "--ff-only", "pr1")
        self.head = self.pushed({"b.txt": "b\n"})
        self.assert_verified_on_remote(self.verified())

    def test_local_and_remote_diverged(self):
        """메인 체크아웃과 원격 main이 갈라졌으면 메인 체크아웃 기준의 PASS로 병합하지 않음"""
        self.settings(HERDR_VERIFY_CODE="1")
        self.spawn("bash", "-c", self.advance_main()).finish()
        git(self.repo, "merge", "-q", "--ff-only", "pr1")
        git(self.work, "fetch", "-q", "origin")
        git(self.work, "merge", "-q", "-m", "merge", "origin/main")
        self.head = self.pushed({"b.txt": "b\n"})
        self.assert_verified_on_remote(self.verified())

    def test_same_patch_other_base(self):
        """원격 main이 앞서 나갔어도 PR의 패치가 그대로면 앞의 PASS를 그대로 씀"""
        self.settings(HERDR_VERIFY_CODE="1")
        seen = self.verified()
        self.spawn("bash", "-c", self.advance_main()).finish()
        git(self.repo, "pull", "-q", "--ff-only", "origin", "main")
        git(self.work, "merge", "-q", "-m", "merge", "main")
        self.checked()
        git(self.work, "push", "-q", "origin", "pr1")
        self.ends(MERGED)
        self.assertEqual(len(self.reviewed()), seen + 1)

    def test_behind(self):
        """원격 main의 최신 커밋을 담지 않은 브랜치는 리뷰도 병합도 하지 않음. 합치라고 알림"""
        self.spawn("bash", "-c", self.advance_main()).finish()
        self.assert_not_merged("origin/main")

    def test_behind_after_approval(self):
        """승인을 남긴 사이 원격 main이 앞서 나가면 병합하지 않음"""
        self.on_github(on_review=self.advance_main())
        self.assert_not_merged("origin/main", reviews=1)

    def test_not_open(self):
        """닫힌 PR, 초안, 기준이 기본 브랜치가 아닌 PR, 충돌이 있는 PR은 병합하지 않음"""
        good = dict(self.github["pr"])
        for bad in {"state": "CLOSED"}, {"isDraft": True}, {"baseRefName": "dev"}, {"mergeable": "CONFLICTING"}:
            with self.subTest(bad):
                self.on_github(pr=dict(good, **bad))
                self.assert_not_merged(*bad)

    def test_closed_after_approval(self):
        """승인을 남긴 사이 닫힌 PR은 병합하지 않음"""
        self.on_github(on_review=self.set_pr(state="CLOSED"))
        self.assert_not_merged("state", reviews=1)

    def test_dismissed_approval(self):
        """PR에 남긴 승인이 취소됐으면 장부에 승인이 있어도 병합하지 않음"""
        dismiss = "python3 -c 'import json; p=\"%s\"; d=json.load(open(p)); d[\"reviews\"][-1][\"state\"]=\"DISMISSED\"; json.dump(d, open(p, \"w\"))'" % (self.agent / "gh.json")
        self.on_github(on_review=dismiss)
        self.assert_not_merged("DISMISSED", reviews=1)

    def test_not_pushed(self):
        """원격에 올린 커밋이 HEAD와 다르면 리뷰하지 않음"""
        self.commit(self.work, {"b.txt": "b\n"})
        self.checked()
        self.assert_not_merged("push")

    def test_no_pull_request(self):
        """PR이 없으면 만드는 방법을 알리고 끝 코드 2"""
        self.on_github(pr={"headRefName": "elsewhere"})
        self.assertIn("gh pr create", self.ends(UNUSABLE))
        self.assertEqual(self.reviewed(), [])

    def test_moved_while_merging(self):
        """최종 검토와 병합 사이에 head가 바뀌면 GitHub가 거절하고 병합으로 적지 않음"""
        self.commit(self.work, {"late.txt": "late\n"})
        late = git(self.work, "rev-parse", "HEAD").strip()
        git(self.work, "push", "-q", "origin", "HEAD:late")
        git(self.work, "reset", "-q", "--hard", "HEAD~1")
        self.on_github(on_merge="git --git-dir '%s' update-ref refs/heads/pr1 %s" % (self.remote, late))
        self.assertIn("Head branch was modified", self.ends(NOT_MERGED))
        self.assertEqual((self.results(), self.on_main()), (["APPROVE"], self.main_before))

    def test_other_content(self):
        """병합 커밋의 내용이 검사한 head와 다르면 장부에 적고 Orchestrator에 알림"""
        self.on_github(on_merge=self.advance_main())
        self.ends(MERGED)
        self.assertEqual(self.last()["posted"], "other-tree")
        self.assertEqual(len(self.sent("t9", "[진행] T-1")), 1)

    def test_merged_before_recorded(self):
        """병합 직후 죽어 장부에 못 적었으면 다시 부를 때 병합을 적기만 함"""
        self.ends(MERGED)
        path = self.handoff / "reviews.tsv"
        path.write_text("".join(line + "\n" for line in read(path).splitlines()[:-1]), encoding="utf-8")
        self.ends(MERGED)
        self.assertEqual((self.results(), len(self.merges()), len(self.reviewed())), (["APPROVE", "MERGED"], 1, 1))

    def test_merged_elsewhere(self):
        """리뷰 승인 없이 이미 병합된 PR은 병합으로 적지 않음"""
        self.on_github(pr={"state": "MERGED", "headRefOid": self.head, "mergeCommit": {"oid": self.head}})
        self.assert_not_merged("state")


class LightTest(ReviewCase):
    """경량 작업"""
    ORDER = "T-1 등급: 경량 — 문구\n수용 기준: 문구가 바뀐다"

    def done(self, *args):
        head = self.commit(self.work, {"b.txt": "b\n"})
        code, out, err = self.report(*args, "[완료] T-1 문구", cwd=self.work)
        self.assertEqual(code, 0, out + err)
        wait_until("[완료]", lambda: self.sent("t9", "[완료]"))
        self.background_done()
        git(self.work, "push", "-q", "origin", "pr1")
        return head, self.sent("t9", "[완료]")[-1]

    def full_check(self, *args):
        head, said = self.done(*args)
        self.assertIn("검사 PASS %s" % head, said)
        self.assertNotIn("미설정", said)
        self.ends(MERGED)

    def test_no_file_check(self):
        """전체 검사만 정한 프로젝트의 경량 [완료]는 전체 검사를 돌려 기록을 남기고, 리뷰·병합까지 감"""
        self.full_check()

    def test_no_file_check_background(self):
        """--bg로 보낸 [완료]도 같음"""
        self.full_check("--bg")

    def test_no_file_check_failed(self):
        """그 전체 검사가 실패하면 [완료]를 보내지 않음"""
        self.settings(HERDR_CHECK_CMD="false")
        self.commit(self.work, {"b.txt": "b\n"})
        self.assertEqual(self.report("[완료] T-1 문구", cwd=self.work)[0], 1)
        self.assertEqual(self.sent("t9", "[완료]"), [])

    def test_file_check(self):
        """파일 검사가 있으면 지금처럼 가벼운 검사만 돌고 그 기록으로 병합함"""
        self.settings(HERDR_CHECK_FILE_CMD="true")
        head, said = self.done()
        self.assertIn("가벼운 검사 PASS %s(경량)" % head, said)
        self.ends(MERGED)

    def test_other_modes(self):
        """pr이 아닌 방식의 경량 [완료]는 파일 검사가 없어도 전체 검사를 돌리지 않고 미설정으로 보냄"""
        for mode in "", "auto", "approve", "user":
            with self.subTest(mode):
                self.settings(HERDR_MERGE_MODE=mode)
                head = self.commit(self.work, {"b.txt": mode + "x\n"})
                self.assertEqual(self.report("[완료] T-1 문구", cwd=self.work)[0], 0)
                self.assertIn("가벼운 검사 미설정(경량, HERDR_CHECK_FILE_CMD 없음)", self.sent("t9", "[완료]")[-1])
                self.assertNotIn(head, [row[4] for row in self.ledger("checks")])


class ReportTest(ReviewCase):
    """pr의 병합 보고 관문(herdr-report)"""

    def merged_here(self):
        """원격 main에 맞춘 메인 체크아웃"""
        git(self.repo, "pull", "-q", "--ff-only", "origin", "main")

    def refused(self, code, reason, message, cwd=None):
        before = read(self.hc_log)
        found, out, err = self.report(message, cwd=cwd or self.repo)
        self.assertEqual((found, out), (code, ""), err)
        self.assertIn(reason, err)
        self.background_done()
        self.assertEqual(self.sent("t9"), [line for line in before.splitlines() if line.startswith("send t9")])

    def test_merged(self):
        """pr: 리뷰 승인과 병합 기록이 있는 SHA의 [병합완료]는 검사 기록을 붙여 보냄"""
        self.ends(MERGED)
        self.merged_here()
        message = "[병합완료] T-1 %s x" % self.head[:12]
        code, _, err = self.report(message, cwd=self.repo)
        self.assertEqual(code, 0, err)
        self.assert_sent("t9", "%s · 검사 PASS %s" % (message, self.head))

    def test_merged_without_review(self):
        """pr: 리뷰를 거치지 않고 main에 들어간 SHA의 [병합완료]는 받지 않음(끝 코드 2)"""
        git(self.repo, "merge", "-q", "--ff-only", "pr1")
        self.refused(2, "herdr-review", "[병합완료] T-1 %s x" % self.head[:12])

    def test_approved_but_not_merged_by_review(self):
        """pr: 승인만 있고 리뷰 실행 명령의 병합 기록이 없는 SHA도 받지 않음"""
        self.on_github(on_review="python3 -c 'import json; p=\"%s\"; d=json.load(open(p)); d[\"pr\"][\"state\"]=\"CLOSED\"; json.dump(d, open(p, \"w\"))'" % (self.agent / "gh.json"))
        self.ends(NOT_MERGED)
        git(self.repo, "merge", "-q", "--ff-only", "pr1")
        self.refused(2, "herdr-review", "[병합완료] T-1 %s x" % self.head[:12])

    def test_merge_commit(self):
        """pr: 병합 커밋의 SHA를 적으면 받지 않고 PR head SHA를 적으라고 알림"""
        self.ends(MERGED)
        self.merged_here()
        self.refused(2, "PR head", "[병합완료] T-1 %s x" % self.on_main()[:12])

    def test_not_in_main(self):
        """pr: 메인 체크아웃을 맞추기 전에는 [병합완료]를 받지 않음(기존 확인)"""
        self.ends(MERGED)
        self.refused(1, "HEAD", "[병합완료] T-1 %s x" % self.head[:12])

    def test_other_tree(self):
        """pr: 병합 커밋의 내용이 검사한 head와 달랐으면 병합 뒤 전체 검사를 뒤에서 돌림"""
        self.on_github(on_merge=FinalCheckTest.advance_main(self))
        self.ends(MERGED)
        self.merged_here()
        code, _, err = self.report("[병합완료] T-1 %s x" % self.head[:12], cwd=self.repo)
        self.assertEqual(code, 0, err)
        wait_until("병합 뒤 전체 검사", lambda: [self.on_main(), "PASS"] in [row[4:6] for row in self.ledger("checks")])

    def test_done_on_main(self):
        """pr: 메인 체크아웃의 [완료]와 [병합대기]는 받지 않음"""
        self.commit(self.repo, {"b.txt": "b\n"})
        self.refused(2, "작업 브랜치", "[완료] T-2 x")
        self.refused(2, "herdr-review", "[병합대기] T-1 pr1 x", self.work)


if __name__ == "__main__":
    unittest.main()
