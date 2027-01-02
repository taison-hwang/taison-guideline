"""--supersede가 거두는 줄의 범위: 자기도 --supersede로 넣은 줄뿐이다. 다른 길로 넣은 같은 역할의 줄은 남는다."""

import unittest

from test_check_gate_branches import ProjectCase, QueueCase, subprocess, wait_until


class ScopeTest(QueueCase):
    def setUp(self):
        super().setUp()
        self.work = self.repo()
        self.old = self.commit(self.work, "a")
        self.new = self.commit(self.work, "b")

    def supersede(self, role="merged"):
        return self.start(role, self.new, "true", extra=("--supersede",), cwd=self.work)

    def test_손으로_넣은_같은_역할의_대기_줄은_남아_차례에_돈다(self):
        holder, _ = self.hold()
        by_hand = self.start("merged", self.old, "true", cwd=self.work)
        self.wait_ticket("merged", "wait")
        newer = self.supersede()
        wait_until(lambda: len(self.tickets()) == 3)
        holder.terminate()
        self.assertEqual(self.end(by_hand)[0], 0)
        rc, err = self.end(newer)
        self.assertEqual(rc, 0)
        self.assertIn("[대기열] 거두지 않음: p/merged %s(--supersede로 넣은 줄이 아님)\n" % self.old[:12], err)
        self.assertNotIn("거둠:", err)

    def test_손으로_넣은_같은_역할의_실행_중인_줄은_끝까지_돈다(self):
        go = self.tmp / "go"
        by_hand = self.start("merged", self.old, "sh", "-c", 'while [ ! -e "$0" ]; do sleep 0.1; done', str(go), cwd=self.work)
        self.wait_ticket("merged", "run")
        newer = self.supersede()
        self.wait_ticket("merged", "wait")
        self.assertIsNone(by_hand.poll())
        go.touch()
        self.assertEqual((self.end(by_hand)[0], self.end(newer)[0]), (0, 0))

    def test_supersede로_넣은_줄이라도_다른_역할과_다른_프로젝트의_줄은_남는다(self):
        holder, _ = self.hold()
        other_holder = self.start("other-h", self.old, "sleep", "60", extra=("--project", "q"))
        self.wait_ticket("other-h", "run")
        other_role = self.start("worker-1", self.old, "true", extra=("--supersede",), cwd=self.work)
        other_project = self.start("merged", self.old, "true", extra=("--supersede", "--project", "q"), cwd=self.work)
        self.assertTrue(wait_until(lambda: len(self.tickets()) == 4))
        newer = self.supersede()
        self.assertTrue(wait_until(lambda: len(self.tickets()) == 5))
        holder.terminate()
        other_holder.terminate()
        self.assertEqual([self.end(p)[0] for p in (other_role, other_project, newer)], [0, 0, 0])

    def test_표에_넣은_길이_없는_옛_판의_줄은_거두지_않는다(self):
        holder, _ = self.hold()
        older = self.start("merged", self.old, "true", extra=("--supersede",), cwd=self.work)
        ticket = self.wait_ticket("merged", "wait")
        path = self.heavy / "tickets" / (ticket["id"] + ".json")
        path.write_text(path.read_text().replace('"supersede"', '"unknown"'))
        newer = self.supersede()
        wait_until(lambda: len(self.tickets()) == 3)
        holder.terminate()
        self.assertEqual([self.end(p)[0] for p in (older, newer)], [0, 0])


class CallerTest(ProjectCase):
    """--supersede로 거두기를 기대하는 호출자는 herdr-check의 역할 merged 하나다"""

    def test_herdr_check의_병합_뒤_검사는_대기_중인_앞_줄도_supersede로_넣어_거둬진다(self):
        self.commit(self.proj, "b")
        old_tree = self.tmp / "old"
        self.git("worktree", "add", "-q", "--detach", str(old_tree), self.sha, cwd=self.proj)
        checks = []

        def check(cwd, role):
            p = subprocess.Popen([str(self.bin / "herdr-check")], cwd=str(cwd), env=dict(self.env, HERDR_ROLE=role),
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.started.append(p)
            checks.append(p)
            return p
        holder = check(self.proj, "worker-1")
        self.wait_ticket("worker-1", "run")
        first = check(old_tree, "merged")
        self.wait_ticket("merged", "wait")
        second = check(self.proj, "merged")
        _, err = first.communicate(timeout=20)
        self.assertEqual(first.returncode, 7, err)
        self.assertIn("검사 SUPERSEDED %s" % self.sha[:12], err)
        self.assertIsNone(holder.poll())
        self.go()
        for p in (holder, second):
            _, err = p.communicate(timeout=20)
            self.assertEqual(p.returncode, 0, err)


if __name__ == "__main__":
    unittest.main()
