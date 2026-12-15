"""하네스 명령·hook이 함께 쓰는 도구(import 해서 쓴다). 실행 파일이 아니다.

- 설정: harness.env는 셸 문법이라 bash로 읽어 값만 받는다(따옴표·변수·export를 셸과 같게 푼다)
- 잠금: <경로>.lockd 폴더(mkdir — 한 번에 하나만 성공, flock 없는 맥에서도 걸림), 안의 pid에 쥔 프로세스 번호.
  그 프로세스가 없으면 버려진 잠금으로 보고 걷는다. 걷기는 <경로>.lockd.reap 폴더를 쥔 한 프로세스만 하고, 쥔 뒤 다시 확인한다:
  여럿이 같은 버려진 잠금을 보고 차례로 걷으면 앞 프로세스가 걷고 새로 쥔 잠금을 뒤 프로세스가 치워 둘이 함께 쥔다.
- 병합 방식(HERDR_MERGE_MODE): herdr-report와 role-guard가 같은 규칙을 쓴다. 모르는 값을 auto로 읽지 않는다:
  user를 잘못 적은 프로젝트에서 워커가 main에 병합하면 되돌리기 어렵다.
- 사용 한도: codex rollout의 rate_limits, 상태줄이 남긴 ~/.claude/herdr/claude-usage.json
"""
import glob
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time

BIN = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.join(BIN, "..", "harness.env")
HOME = os.path.expanduser("~")


def handoff(project):
    return os.path.join(HOME, ".claude", "herdr", "handoff", project)


def cache_home():
    return os.environ.get("XDG_CACHE_HOME") or os.path.join(HOME, ".cache")


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def run(args, **kw):
    """명령을 돌려 (끝 코드, 표준 출력)을 낸다. 실행하지 못하면 (127, "")"""
    kw.setdefault("stdout", subprocess.PIPE)
    kw.setdefault("stderr", subprocess.DEVNULL)
    try:
        p = subprocess.run(args, universal_newlines=True, **kw)
    except OSError:
        return 127, ""
    return p.returncode, p.stdout or ""


def out(args, **kw):
    """명령의 표준 출력(끝 줄바꿈 뺌). 실패하면 None — 셸의 x="$(명령)" || …"""
    rc, o = run(args, **kw)
    return o.rstrip("\n") if rc == 0 else None


def git(*args, cwd=None):
    return out(["git"] + list(args), cwd=cwd)


def common_dir(where=None):
    return git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=where)


def repo_root(bin_dir=BIN):
    """bin 폴더가 든 저장소의 메인 체크아웃. git이 아니면 bin/../.."""
    c = common_dir(bin_dir)
    return os.path.dirname(c) if c else os.path.realpath(os.path.join(bin_dir, "..", ".."))


def project_of_bin(bin_dir=BIN):
    """HERDR_PROJECT, 없으면 이 파일이 든 저장소 이름. 정하지 못하면 빈 값"""
    p = os.environ.get("HERDR_PROJECT", "")
    if p:
        return p
    c = common_dir(bin_dir)
    return os.path.basename(os.path.dirname(c)) if c else ""


def read(path, default=""):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return default


def append(path, text):
    with open(path, "a", encoding="utf-8") as f:
        f.write(text)


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def safe(s):
    """tr -c 'A-Za-z0-9._-' '_'"""
    return re.sub(r"[^A-Za-z0-9._-]", "_", s.encode("utf-8").decode("latin-1")) if s else s


def utf8_clean(b):
    """잘못된 UTF-8 바이트를 버린다(hc·herdr·도구는 잘못된 UTF-8을 거부한다)"""
    if isinstance(b, str):
        b = b.encode("utf-8", "surrogateescape")
    return b.decode("utf-8", "ignore")


def cut_bytes(s, n):
    """head -c n | iconv -c: n바이트로 자르고 끝의 깨진 글자를 버린다"""
    return utf8_clean(s.encode("utf-8")[:n])


def usage(path, first, last, code=2):
    """그 파일의 머리 주석 first..last 줄을 '# '를 떼고 stderr에 쓰고 끝낸다"""
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")[first - 1:last]
    sys.stderr.write("".join(re.sub(r"^# *", "", x) + "\n" for x in lines))
    sys.exit(code)


def exit_on_signals():
    """TERM·INT·HUP을 받으면 128+신호로 끝내 finally·atexit를 돈다(bash의 EXIT trap과 같다)"""
    def bye(sig, _frame):
        sys.exit(128 + sig)
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, bye)


def load_env(defaults, names=(), path=None, quiet=False, keep_env=()):
    """harness.env를 셸처럼 읽는다. defaults를 먼저 두고 파일을 읽은 뒤 defaults·names의 값을 낸다.
    keep_env의 이름은 환경 변수에 값이 있으면 파일보다 앞선다(시험·일시 끄기).
    셸은 이미 환경에 있는(export된) 이름에 값을 넣으면 자식에게도 그 값이 간다. 그래서 os.environ도 같이 바꾼다."""
    path = path or ENV_FILE
    keys = list(dict.fromkeys(list(defaults) + list(names)))
    env = dict(os.environ)
    env.update({k: str(v) for k, v in defaults.items()})
    script = ('[[ -f "$1" ]] && . "$1" >&2 %s; shift; for v in "$@"; do printf "%%s\\0" "${!v-}"; done'
              % ("2>/dev/null" if quiet else ""))
    try:
        p = subprocess.run(["bash", "-c", script, "_", path] + keys, env=env, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL if quiet else None)
        vals = p.stdout.decode("utf-8", "surrogateescape").split("\0")[:len(keys)]
    except OSError:
        vals = []
    got = dict(zip(keys, vals)) if len(vals) == len(keys) else {k: env.get(k, "") for k in keys}
    for k in keep_env:
        if os.environ.get(k):
            got[k] = os.environ[k]
    for k, v in got.items():
        if k in os.environ:
            os.environ[k] = v
    return got


def merge_mode(path=None):
    """auto|approve|user. 빈 값·칸 없음은 auto. 모르는 값이면 알리고 None"""
    saved = os.environ.pop("HERDR_MERGE_MODE", None)
    try:
        m = load_env({}, ["HERDR_MERGE_MODE"], path=path, quiet=True)["HERDR_MERGE_MODE"]
    finally:
        if saved is not None:
            os.environ["HERDR_MERGE_MODE"] = saved
    if (m or "auto") in ("auto", "approve", "user"):
        return m or "auto"
    sys.stderr.write("harness.env의 HERDR_MERGE_MODE=%s 는 모르는 값이다(auto|approve|user). 고친 뒤 다시 한다.\n" % m)
    return None


def alive(pid):
    """kill -0"""
    try:
        pid = int(str(pid).strip())
    except ValueError:
        return False
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def older_than(path, secs):
    try:
        return time.time() - os.stat(path).st_mtime > secs
    except OSError:
        return False


def _abandoned(lk, holder):
    """번호가 없으면 막 만든 중이거나 적기 전에 죽은 것이다. 1분이 지나도 없으면 버려진 것으로 본다"""
    return (holder and not alive(holder)) or (not holder and older_than(lk, 60))


def lock(path, try_=False):
    """쥘 때까지 기다린다. try_면 못 쥐면 바로 False"""
    lk, said = path + ".lockd", False
    while True:
        try:
            os.mkdir(lk)
            break
        except OSError:
            pass
        holder = read(lk + "/pid")
        if _abandoned(lk, holder):
            try:
                os.mkdir(lk + ".reap")
            except OSError:
                # 걷던 프로세스가 죽어 남은 걷기 잠금(1분 넘음)은 치운다
                if older_than(lk + ".reap", 60):
                    try:
                        os.rmdir(lk + ".reap")
                    except OSError:
                        pass
                time.sleep(0.1)
                continue
            if read(lk + "/pid") == holder and _abandoned(lk, holder):
                sys.stderr.write("버려진 잠금을 걷는다(쥔 프로세스 %s이 없다): %s\n" % (holder or "번호 없음", lk))
                stale = "%s.stale.%d" % (lk, os.getpid())
                try:
                    os.rename(lk, stale)
                    shutil.rmtree(stale, ignore_errors=True)
                except OSError:
                    pass
            try:
                os.rmdir(lk + ".reap")
            except OSError:
                pass
            continue
        if try_:
            return False
        if not said:
            said = True
            sys.stderr.write("잠금을 쥔 프로세스 %s가 끝나기를 기다린다: %s\n" % (holder or "?", lk))
        time.sleep(2)
    write(lk + "/pid", "%d\n" % os.getpid())
    return True


def unlock(path):
    """자기 것일 때만 푼다"""
    if read(path + ".lockd/pid") == str(os.getpid()):
        shutil.rmtree(path + ".lockd", ignore_errors=True)


def lock_busy(path):
    """살아 있는 프로세스가 쥐고 있으면 True"""
    h = read(path + ".lockd/pid")
    return bool(h) and alive(h)


def _window_max(items, now):
    if not items:
        return None
    pct, at = max(items)
    return int(pct), time.strftime("%m-%d %H:%M", time.localtime(at)) if at else "?"


def codex_used_pct():
    """codex 최근 rollout의 rate_limits에서 아직 재설정되지 않은 창의 쓴 비율 중 큰 값과 재설정 시각. 모르면 None"""
    base = os.environ.get("CODEX_HOME") or os.path.join(HOME, ".codex")
    files = glob.glob(os.path.join(base, "sessions", "*", "*", "*", "rollout-*.jsonl"))
    try:
        f = max(files, key=os.path.getmtime) if files else None
    except OSError:
        return None
    if not f:
        return None
    key, line = '"rate_limits":{', None
    try:
        with open(f, encoding="utf-8", errors="replace") as fh:
            for x in fh:
                if key in x:
                    line = x
    except OSError:
        return None
    if line is None:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(line[line.index(key) + len('"rate_limits":'):])
        now, used = time.time(), []
        for k in ("primary", "secondary"):
            w = obj.get(k) or {}
            if w.get("used_percent") is not None and (w.get("resets_at") or now + 1) > now:
                used.append((w["used_percent"], w.get("resets_at")))
        return _window_max(used, now)
    except (ValueError, AttributeError, TypeError):
        return None


def claude_used_pct():
    """상태줄이 남긴 Claude 구독 한도(~/.claude/herdr/claude-usage.json)에서 아직 재설정되지 않은 창의 쓴 비율 중 큰 값.
    Claude Code는 한도를 상태줄 명령의 입력으로만 준다. 상태줄이 {saved_at, rate_limits}를 이 파일에 써야 한다(README)"""
    try:
        with open(os.path.join(HOME, ".claude", "herdr", "claude-usage.json"), encoding="utf-8") as fh:
            d = json.load(fh)
        now, used = time.time(), []
        for k in ("five_hour", "seven_day"):
            w = (d.get("rate_limits") or {}).get(k) or {}
            at = w.get("resets_at")
            if w.get("used_percentage") is None or (at or 0) <= now:
                continue
            used.append((w["used_percentage"], at))
        return _window_max(used, now)
    except (OSError, ValueError, AttributeError, TypeError):
        return None


def hc_json(*args):
    """hc … --json 의 JSON. 실패하면 None"""
    o = out(["hc"] + list(args))
    try:
        return json.loads(o) if o else None
    except ValueError:
        return None


def hc_addresses(project, role=None, *more):
    labels = ["--label", "project=" + project] + (["--label", "role=" + role] if role else [])
    d = hc_json("ls", "--json", *(labels + list(more)))
    return [t.get("address") for t in (d or {}).get("terminals") or [] if t.get("address")]


def latest_role(project, role):
    """역할 → 그 역할의 살아 있는 세션 중 가장 최근에 띄운 것. hc ls는 시각을 주지 않아 hc get으로 본다"""
    best, bm = "", -1
    for a in hc_addresses(project, role):
        m = ((hc_json("get", a, "--json") or {}).get("created_ms") or 0)
        try:
            m = int(m)
        except (TypeError, ValueError):
            m = 0
        if m > bm:
            best, bm = a, m
    return best


def hc_send(target, message):
    return run(["hc", "send", target, message])[0] == 0
