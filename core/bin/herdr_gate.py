"""병합까지 가는 관문들이 함께 쓰는 판단과 기록(import 해서 쓴다). 실행 파일이 아니다.

- Rules: 받은 [배정]의 등급, 경량 기준, 독립 검증 대상인지. herdr-report의 관문과 herdr-review의 병합 전 최종 검토가 같은 답을 낸다
- 상태 문서 커밋: 병합 방식 pr에서 워커가 메인 체크아웃의 상태 문서를 실은 커밋(herdr-state-docs carry). 커밋 꼬리로 알아본다
- Reviews: PR 리뷰 장부(reviews.tsv). verdicts.tsv와 따로 둔다. 그 장부는 작업과 패치만으로 판정을 찾아 리뷰 줄이 섞이면 독립 검증
  판정으로 읽히고 검증 회차도 는다
"""
import collections
import re
import time

import herdr_agent
import herdr_lib as h

SETTINGS = {"HERDR_LIGHT_MAX_LINES": "150", "HERDR_LIGHT_DENY_PATHS": "", "HERDR_VERIFY_CODE": "1", "HERDR_CHECK_NARROW_CMD": ""}
STATE_DOCS = ("docs/status", "docs/progress", "docs/harness-errors")
OTHER_TREE = "other-tree"
Row = collections.namedtuple("Row", h.LEDGERS["reviews"])
CARRIED_KEY, CARRIED_VALUE = "Herdr-State-Docs", "carried"


# --- 상태 문서 커밋


def git_lines(*args):
    return [x for x in (h.capture(["git", *args])[1] or "").split("\n") if x]


def carried_commits(base, sha):
    """base..sha에서 상태 문서만 실은 커밋들(새것부터). 꼬리가 있어도 상태 문서 밖을 고쳤으면 세지 않는다"""
    rows = git_lines("log", "--no-merges", "--format=%%H %%(trailers:key=%s,valueonly,separator=%%x2C)" % CARRIED_KEY, "%s..%s" % (base, sha))
    marked = [r.split(" ")[0] for r in rows if r.split(" ", 1)[1:] == [CARRIED_VALUE]]
    return [c for c in marked if all(f.startswith(tuple(d + "/" for d in STATE_DOCS)) for f in commit_files(c))]


def commit_files(commit):
    return git_lines("-c", "core.quotePath=false", "diff-tree", "--no-commit-id", "--no-renames", "--name-only", "-r", commit)


def carried_files(base, sha):
    """base..sha에서 상태 문서 커밋만 고친 파일. 다른 커밋도 고친 파일은 작업의 변경이다"""
    carried = carried_commits(base, sha)
    if not carried:
        return set()
    files = {f for c in carried for f in commit_files(c)}
    others = set(git_lines("rev-list", "--no-merges", "%s..%s" % (base, sha))) - set(carried)
    return files - {f for c in others for f in commit_files(c)}


def carried_note(base, sha):
    """리뷰·검증 프롬프트에 넣는 줄. 실은 상태 문서가 없으면 빈 글"""
    commits = carried_commits(base, sha)
    if not commits:
        return ""
    return ("- 상태 문서 커밋: %s 는 메인 체크아웃의 상태 문서(%s)를 함께 실은 것이다. 이 작업의 변경이 아니므로 배정 범위 밖 변경으로 보지 않는다.\n"
            % (", ".join(c[:12] for c in commits), "·".join(STATE_DOCS)))


# --- 작업의 등급과 검증 대상


def bash_pattern(glob):
    """bash case 패턴 → 정규식(*·?·[…]·[!…]·[^…]·\\ 이스케이프. *는 /도 넘는다)"""
    out, i, n = [], 0, len(glob)
    while i < n:
        c = glob[i]
        if c == "\\" and i + 1 < n:
            out.append(re.escape(glob[i + 1]))
            i += 2
        elif c == "*":
            out.append(".*")
            i += 1
        elif c == "?":
            out.append(".")
            i += 1
        elif c == "[":
            j = i + 1
            if j < n and glob[j] in "!^":
                j += 1
            if j < n and glob[j] == "]":
                j += 1
            while j < n and glob[j] != "]":
                j += 1
            if j >= n:
                out.append(re.escape(c))
                i += 1
                continue
            body = glob[i + 1:j]
            neg = body[:1] in ("!", "^")
            body = body[1:] if neg else body
            out.append("[" + ("^" if neg else "") + body.replace("\\", "\\\\").replace("[", "\\[") + "]")
            i = j + 1
        else:
            out.append(re.escape(c))
            i += 1
    return "".join(out)


def changed_files(mb, sha="HEAD"):
    _, o = h.capture(["git", "diff", "--no-renames", "--name-only", mb, sha])
    return o.split("\n") if o else []


def code_changed(base, sha="HEAD"):
    """기준 커밋. 갈라진 뒤 문서 밖의 파일을 바꿨으면 참"""
    # shortcut: docs/*와 *.md만 문서로 본다. 상태·지침 파일이 다른 경로에 있는 프로젝트가 생기면 경로를 harness.env 설정으로 뺀다
    mb = h.capture_git("merge-base", base, sha)
    if mb is None:
        return True
    return any(not (f.startswith("docs/") or f.endswith(".md")) for f in changed_files(mb, sha))


class Rules:
    """그 역할이 받은 [배정]과 설정으로 정하는 것. env에는 SETTINGS의 칸이 있어야 한다"""

    def __init__(self, folder, role, env):
        self.folder, self.role, self.env = folder, role, env

    def received_last(self, task, n):
        """이 역할이 받은 그 작업의 마지막 [배정]의 n번째 칸"""
        return h.received_last(self.folder, self.role, task, n)

    def verify_of(self, task):
        """작업 ID → 이 역할이 받은 마지막 [배정]이 독립 검증을 요구하면 "필요\""""
        return self.received_last(task, 8)

    def grade_of(self, task):
        """작업 ID → 이 역할이 받은 마지막 [배정]의 등급(경량|일반)"""
        return self.received_last(task, 7) or "일반"

    def batch_of(self, task):
        """작업 ID → 이 역할이 받은 [배정]의 '검사 묶음:' 줄. 묶음 검사를 쓰지 않는 프로젝트에서는 없는 것으로 본다"""
        return h.assigned_batch(self.folder, self.role, task) if self.env["HERDR_CHECK_NARROW_CMD"] else h.Batch(False, ())

    def light_over(self, base, sha="HEAD"):
        """기준 커밋. 경량 기준을 넘으면 이유를 낸다. 함께 실은 상태 문서의 줄은 세지 않는다"""
        mb = h.capture_git("merge-base", base, sha)
        if mb is None:
            return "기준과 갈라진 곳을 찾지 못함"
        carried = carried_files(mb, sha)
        _, o = h.capture(["git", "-c", "core.quotePath=false", "diff", "--numstat", mb, sha])
        lines = 0.0
        for x in o.split("\n") if o else []:
            f = x.split("\t", 2)
            if h.col(f, 3) in carried:
                continue
            lines += h.awk_num(f[0]) + (h.awk_num(f[1]) if len(f) > 1 else 0)
        lines_s = h.awk_fmt(lines)
        if not h.bash_cmp(lines_s, "le", self.env["HERDR_LIGHT_MAX_LINES"]):
            return "바뀐 줄 %s줄 > HERDR_LIGHT_MAX_LINES %s" % (lines_s, self.env["HERDR_LIGHT_MAX_LINES"])
        for f in changed_files(mb, sha):
            for g in [x for x in re.split(r"[ \t\n]+", self.env["HERDR_LIGHT_DENY_PATHS"]) if x]:
                try:
                    hit = re.fullmatch(bash_pattern(g), f, re.S)
                except re.error:
                    hit = g == f
                if hit:
                    return "경량 금지 경로 %s(%s)" % (f, g)
        return ""

    def code_verify(self, task, base, sha="HEAD"):
        """작업 ID 기준 커밋. HERDR_VERIFY_CODE=1에서 코드 변경이라 자동 검증할 작업이면 참. 경량 기준 안의 경량은 빼고(사용자 결정 2026-12-06)"""
        if not (self.env["HERDR_VERIFY_CODE"] == "1" and code_changed(base, sha)):
            return False
        return not (self.grade_of(task) == "경량" and not self.light_over(base, sha))

    def needs_verdict(self, task, base, sha="HEAD"):
        """이 커밋이 병합되려면 독립 검증 PASS가 있어야 하는가. 묶음은 작업마다 받은 판정으로 대신한다(herdr_lib.batch_trouble)"""
        return self.verify_of(task) == "필요" or (not self.batch_of(task).tasks and self.code_verify(task, base, sha))


# --- PR 리뷰 장부


class Reviews:
    """reviews.tsv. 줄의 result가 APPROVE·REJECT·ERROR면 리뷰 한 번이고, POSTED(뒤늦게 PR에 남김)·MERGED(병합)는 앞 리뷰에 이어진 일이다.
    posted: PR에 남긴 것("<GitHub 상태> review <ID>") 또는 남기지 못한 까닭("실패: …"). MERGED 줄에서는 병합 커밋의
    내용이 검사한 head와 다를 때만 OTHER_TREE"""

    def __init__(self, folder):
        self.folder = folder

    def rows(self, task, head=None, results=()):
        return [r for r in herdr_agent.ledger_rows(self.folder, "reviews")
                if h.awk_eq(r.task, task) and (head is None or r.head == head) and (not results or r.result in results)]

    @staticmethod
    def row(**cells):
        """지금 시각의 새 줄. 칸·줄을 나누는 글자는 빈칸으로 바꾼다"""
        cells = dict({"epoch": int(time.time()), "time": h.now_iso()}, **cells)
        return Row(*(re.sub(r"[\t\r\n]+", " ", str(cells.get(k, ""))) for k in Row._fields))

    def after(self, verdict, result, **cells):
        """판정 줄에 이어진 일(POSTED·MERGED)의 줄"""
        kept = {k: getattr(verdict, k) for k in ("role", "task", "pr", "base", "head", "patch", "record", "tool", "model", "effort")}
        return self.row(result=result, **kept, **cells)

    def add(self, row):
        h.ledger_append(self.folder, "reviews", row)

    def verdict(self, task, head):
        """그 커밋의 마지막 판정 줄(posted는 뒤에 남긴 것까지 본 값). 없으면 None"""
        found = None
        for r in self.rows(task, head, ("APPROVE", "REJECT", "POSTED")):
            if r.result != "POSTED":
                found = r
            elif found and found.pr == r.pr:
                found = found._replace(posted=r.posted)
        return found

    def last(self, task, pr=None):
        """그 작업(과 PR)의 마지막 판정 줄. 없으면 None"""
        rows = [r for r in self.rows(task, results=("APPROVE", "REJECT")) if pr is None or r.pr == str(pr)]
        return rows[-1] if rows else None

    def current(self, task, pr, head):
        """그 PR의 마지막 판정이 이 커밋의 것이면 그 줄, 아니면 None"""
        last = self.last(task, pr)
        return self.verdict(task, head) if last and last.head == head else None

    def merged(self, task, head):
        """PR에 승인이 남고 병합까지 된 그 커밋의 병합 줄. 없으면 None"""
        v = self.verdict(task, head)
        done = [r for r in self.rows(task, head, ("MERGED",)) if v and r.pr == v.pr]
        return done[-1] if done and v.result == "APPROVE" and posted_review(v.posted) else None

    def since(self, task, result):
        """마지막 [배정] 뒤로 그 결과의 줄 수"""
        at = herdr_agent.assigned_at(self.folder, task)
        return sum(1 for r in self.rows(task, results=(result,)) if h.awk_num(r.epoch) >= at)


def posted_review(posted):
    """posted 칸 → PR에 남은 리뷰의 ID. 남기지 못했으면 빈 글"""
    m = re.fullmatch(r"(?:APPROVED|CHANGES_REQUESTED) review (\d+)", posted)
    return m.group(1) if m else ""
