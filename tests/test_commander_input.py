"""설치된 commander-input.sh hook이 Commander에 사용자가 친 글이 들어온 시각만 남기는지, 두 도구의 hook 설정에 등록됐는지 확인한다.

실행: python3 -B tests/test_commander_input.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 장부와 설정을 쓰므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import subprocess
import unittest

import installed_project as installed

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


class CommanderInputTest(installed.PolledCase):
    def test_typed(self):
        """사용자 입력 hook: 사용자가 친 글은 입력 시각을 남김"""
        self.assertNotIn(".commander.input", self.after("bad interval").files)
        moment = self.after("typed")
        self.assert_ran(moment)
        self.assertRegex(moment.files[".commander.input"], r"^[0-9]+\n$")

    def test_relayed(self):
        """사용자 입력 hook: hc send로 온 보고(감쌈·herdr-report 꼬리)·herdr-tell 전달·감시자 조회·다른 역할은 세지 않음"""
        moment = self.after("relayed")
        self.assert_ran(moment, *[""] * 5)
        self.assertEqual(moment.files[".commander.input"], "1\n")

    def test_registered(self):
        """상태 조회: 사용자 입력 hook을 Claude·Codex에 등록"""
        for settings in ".claude/settings.json", ".codex/hooks.json":
            found = subprocess.run(["jq", "-e", '.hooks.UserPromptSubmit[].hooks[] | select(.command | endswith("commander-input.sh"))',
                                    str(installed.project / settings)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8")
            self.assertEqual(found.returncode, 0, settings + "\n" + found.stdout)
            self.assertIn("commander-input.sh", found.stdout)


if __name__ == "__main__":
    unittest.main()
