"""병합 방식 pr에서 세션이 직접 부르면 안 되는 명령을 고른다(import 해서 쓴다). 실행 파일이 아니다. bash-guard hook이 부른다.

막는 것: gh pr review의 승인·변경 요청, gh pr merge, 같은 일을 하는 gh api 쓰기, 기본 브랜치 push, 강제 push.
이 일은 herdr-review만 한다. 명령의 글자만 보므로 실수를 막는 장치이지 보안 경계가 아니다(지나쳐도 [병합완료] 관문이 리뷰 기록을 본다).
변수로 적은 인자처럼 읽지 못하는 것은 막지 않는다.
"""
import os
import re
import shlex
import subprocess

from herdr_shell import WRAPPERS, segments, strip_heredocs, tokens_of

MAY_MATTER = re.compile(r"\b(gh|push)\b")
KEYWORDS = {"if", "then", "elif", "else", "while", "until", "do", "!"}
SHELLS = {"bash", "sh", "zsh", "dash"}
RUNNERS = {"herdr-queue", "herdr-scope", "herdr-timeout", "herdr-detach"}
ASSIGNMENT = re.compile(r"[A-Za-z_]\w*\+?=")
WRAPPER_ARG = re.compile(r"-|\d+(\.\d+)?[smhd]?$|[A-Za-z_]\w*=")
GIT_VALUED = ("-C", "-c", "--git-dir", "--work-tree", "--namespace")
PUSH_VALUED = ("-o", "--push-option", "--receive-pack", "--exec", "--repo")
API_VALUED = ("-X", "--method", "-H", "--header", "-f", "--raw-field", "-F", "--field", "-q", "--jq", "-t", "--template", "-p", "--preview",
              "--input", "--hostname", "--cache", "-R", "--repo")
GRAPHQL_WRITES = re.compile(r"\b(mergePullRequest|enablePullRequestAutoMerge|addPullRequestReview|submitPullRequestReview|dismissPullRequestReview|"
                            r"mergeBranch|updateRefs?|deleteRef|createCommitOnBranch)\b")


def reason(command, cwd):
    """막을 까닭. 막지 않으면 빈 글"""
    if not MAY_MATTER.search(command):
        return ""
    # gh api의 자리표({owner} 등)를 셸의 묶음 괄호로 읽지 않게 한다
    command = re.sub(r"\{(owner|repo|branch)\}", r"\1", command)
    try:
        tokens = tokens_of(strip_heredocs(command)[0])
    except ValueError:
        return ""
    for words in segments(tokens):
        while words and (words[0] in KEYWORDS or ASSIGNMENT.match(words[0])):
            words = words[1:]
        found = next(filter(None, (reason(inner, cwd) for word in words for inner in re.findall(r"\$\(([^()]*)\)", word))), "") or judge(words, cwd)
        if found:
            return found
        if words[:1] == ["cd"] and len(words) == 2:
            cwd = os.path.join(cwd, os.path.expanduser(words[1]))
    return ""


def judge(words, cwd):
    if not words:
        return ""
    name, args = os.path.basename(words[0]), words[1:]
    if name in WRAPPERS:
        while args and WRAPPER_ARG.match(args[0]):
            args = args[1:]
        return judge(args, cwd)
    if name in SHELLS:
        at = next((i for i, a in enumerate(args) if re.fullmatch(r"-[a-z]*c", a)), None)
        return reason(args[at + 1], cwd) if at is not None and at + 1 < len(args) else ""
    if name == "eval":
        return reason(" ".join(args), cwd)
    if name in RUNNERS and "--" in args:
        return reason(shlex.join(args[args.index("--") + 1:]), cwd)
    if name == "xargs":
        at = next((i for i, a in enumerate(args) if os.path.basename(a) in ("gh", "git") or a in SHELLS), None)
        return judge(args[at:], cwd) if at is not None else ""
    if name == "gh":
        return gh_reason(args, cwd)
    if name == "git":
        return git_reason(args, cwd)
    return ""


# --- gh


def split_args(args, valued):
    """(위치 인자들, [(플래그, 값)…]). 값을 받는 플래그는 다음 낱말이나 =·붙여 쓴 글을 값으로 읽는다"""
    places, flags, args = [], [], list(args)
    while args:
        a = args.pop(0)
        if not a.startswith("-") or a == "-":
            places.append(a)
        elif a.startswith("--") and "=" in a:
            flags.append(tuple(a.split("=", 1)))
        elif a in valued:
            flags.append((a, args.pop(0) if args else ""))
        elif not a.startswith("--") and len(a) > 2:
            if a[:2] in valued:
                flags.append((a[:2], a[2:].lstrip("=")))
            else:  # 붙여 쓴 짧은 플래그(-ab 글)는 하나씩 읽는다
                flags.append((a[:2], ""))
                args.insert(0, "-" + a[2:])
        else:
            flags.append((a, ""))
    return places, flags


def gh_reason(args, cwd):
    places, flags = split_args(args, API_VALUED if "api" in args else ("-R", "--repo", "-b", "--body", "-F", "--body-file"))
    names = {name for name, value in flags if value != "false"}
    if names & {"--help", "-h"}:
        return ""
    if places[:2] == ["pr", "merge"]:
        return "gh pr merge로 직접 병합하지 않는다"
    if places[:2] == ["pr", "review"] and names & {"-a", "--approve", "-r", "--request-changes"}:
        return "gh pr review로 직접 승인·변경 요청하지 않는다"
    if places[:1] == ["api"]:
        return api_reason(places[1:], flags, cwd)
    return ""


def api_reason(places, flags, cwd):
    fields = [value for name, value in flags if name in ("-f", "--raw-field", "-F", "--field")]
    writes = bool(fields) or any(name == "--input" for name, _ in flags)
    method = next((value.upper() for name, value in flags if name in ("-X", "--method")), "POST" if writes else "GET")
    path = places[0].strip("/").split("?")[0] if places else ""
    if path == "graphql":
        hit = GRAPHQL_WRITES.search(" ".join(fields))
        return "gh api graphql의 %s로 직접 승인·병합하지 않는다" % hit.group(1) if hit else ""
    if method == "GET":
        return ""
    if re.search(r"pulls/[^/]+/merge$|(^|/)merges$", path):
        return "gh api로 직접 병합하지 않는다"
    if re.search(r"pulls/[^/]+/reviews(/|$)", path) and "event=COMMENT" not in fields:
        return "gh api로 직접 승인·변경 요청하지 않는다"
    ref = re.search(r"git/refs/heads/(.+)$", path)
    if ref and ("force=true" in fields or ref.group(1) in default_branches(cwd)):
        return "gh api로 기본 브랜치를 바꾸거나 강제로 덮지 않는다"
    if "/contents/" in path and {f[len("branch="):] for f in fields if f.startswith("branch=")} <= default_branches(cwd):
        return "gh api로 기본 브랜치에 직접 커밋하지 않는다"
    return ""


# --- git push


def git_out(cwd, *args):
    try:
        done = subprocess.run(["git", "-C", cwd, *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace", timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def default_branches(cwd):
    """기본 브랜치의 이름들. 원격이 알려 주지 않았으면(origin/HEAD 없음) 흔한 이름과 메인 체크아웃의 브랜치로 본다"""
    known = git_out(cwd, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if known:
        return {known.split("/", 1)[1]}
    main = os.path.dirname(git_out(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    return {"main", "master"} | {b for b in [git_out(main, "branch", "--show-current") if main else ""] if b}


def git_reason(args, cwd):
    args = list(args)
    while args and args[0].startswith("-"):
        if args[0] == "-C" and len(args) > 1:
            cwd = os.path.join(cwd, os.path.expanduser(args[1]))
        args = args[2:] if args[0] in GIT_VALUED else args[1:]
    if args[:1] != ["push"]:
        return ""
    places, flags = split_args(args[1:], PUSH_VALUED)
    names = {name for name, _ in flags}
    if names & {"-n", "--dry-run", "-h", "--help"}:
        return ""
    refs = places[1:]
    if names & {"-f", "--force", "--force-with-lease", "--mirror"} or any(r.startswith("+") for r in refs):
        return "강제 push하지 않는다. 원격 기본 브랜치가 앞서 나갔으면 rebase 대신 합친(merge) 뒤 일반 push한다"
    if names & {"--all", "--branches"} or any(r == ":" or "*" in r for r in refs):
        return "브랜치를 한꺼번에 push하지 않는다(기본 브랜치가 들어간다). 작업 브랜치만 push한다"
    here = git_out(cwd, "branch", "--show-current")
    if refs:
        targets = {r.split(":", 1)[-1] for r in refs}
        targets = {here if t in ("HEAD", "@") else t for t in targets}
    else:
        targets = {here, git_out(cwd, "rev-parse", "--abbrev-ref", "@{push}").split("/", 1)[-1]}
    if {re.sub(r"^refs/heads/", "", t) for t in targets} & default_branches(cwd):
        return "기본 브랜치에 직접 push하지 않는다. 작업 브랜치를 올린다"
    return ""
