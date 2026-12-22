"""설치된 herdr-session이 세션에 붙이는 라벨·scope와, 워커 정원·Commander 유무로 띄우기를 거부하는지 확인한다.

실행: python3 -B tests/test_worker_quota.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed

setUpModule = installed.setUpModule


class WorkerQuotaTest(installed.LauncherCase):
    """워커 정원. 떠 있는 세션은 Commander, Orchestrator, 워커 둘, 예전 실행기로 띄운 검증 세션이다"""
    WITHOUT_COMMANDER = "orchestrator", "worker-1", "worker-2", "verifier-1"

    def setUp(self):
        super().setUp()
        self.terminals("commander", *self.WITHOUT_COMMANDER)

    def assert_launched(self, role, *args):
        done = self.session(*args)
        self.assertEqual((done.returncode, done.stdout), (0, "t99\n"), done.stderr)
        launched = self.launches()
        self.assertEqual(len(launched), 1)
        self.assertIn(" --label role=%s --label project=demo " % role, launched[0])

    def test_kind_label(self):
        """세션에 kind 라벨"""
        self.assertIn(" --label kind=worker ", self.dry_run("worker-1", "codex")[0])

    def test_scope(self):
        """세션은 자기 systemd scope에서(herdr-scope)"""
        self.assertRegex(self.dry_run("worker-1", "codex")[0], "herdr-scope demo-worker-1 .* -- env ")

    def test_scope_path_from_subfolder(self):
        """하위 폴더에서 띄워도 herdr-scope는 절대 경로(hc run --cwd 기준으로 풀리지 않게)"""
        command, _ = self.dry_run("worker-1", "codex", program="bin/herdr-session", cwd=self.project / ".agents")
        self.assertRegex(command, "-- /[^ ]*/herdr-scope ")

    def test_orchestrator_without_commander(self):
        """Commander가 없으면 Orchestrator를 띄우지 않고 --here commander를 안내"""
        self.terminals(*self.WITHOUT_COMMANDER)
        self.assert_refused_launch(2, "--here commander", "orchestrator", "codex")
        self.terminals("commander", *self.WITHOUT_COMMANDER)
        self.assert_launched("orchestrator", "orchestrator", "codex")

    def test_no_commander_option(self):
        """--no-commander면 Commander 없이 띄움"""
        self.terminals(*self.WITHOUT_COMMANDER)
        self.assert_launched("orchestrator", "--no-commander", "orchestrator", "codex")

    def test_full(self):
        """워커가 정원이면 거부"""
        self.settings(HERDR_MAX_WORKERS="2")
        self.assert_refused_launch(1, "워커가 이미 2개다", "worker-3", "codex")

    def test_verifier_is_not_a_worker(self):
        """남아 있는 예전 검증 세션은 워커로 세지 않음"""
        self.settings(HERDR_MAX_WORKERS="3")
        self.assert_launched("worker-3", "worker-3", "codex")


if __name__ == "__main__":
    unittest.main()
