"""하네스 명령·hook이 함께 쓰는 도구(import 해서 쓴다). 실행 파일이 아니다.

- 설정: harness.env는 셸 문법이라 bash로 읽어 값만 받는다(따옴표·변수·export를 셸과 같게 푼다)
- 잠금: <경로>.lockd 폴더(mkdir — 한 번에 하나만 성공, flock 없는 맥에서도 걸림), 안의 pid에 쥔 프로세스 번호.
  그 프로세스가 없으면 버려진 잠금으로 보고 걷는다. 걷기는 <경로>.lockd.reap 폴더를 쥔 한 프로세스만 하고, 쥔 뒤 다시 확인한다:
  여럿이 같은 버려진 잠금을 보고 차례로 걷으면 앞 프로세스가 걷고 새로 쥔 잠금을 뒤 프로세스가 치워 둘이 함께 쥔다.
- hook 입력: 셸 판이 jq -r 로 읽어 $()로 받은 값과 같게 푼다
"""
import json
import locale
import os
import re
import shutil
import subprocess
import sys
import time

# 셸 판은 로캘과 무관하게 바이트를 그대로 다뤄 한글을 UTF-8로 읽고 썼다. ISO8859-1 같은 로캘에서는 UTF-8 모드로 다시 띄운다
if (not sys.flags.utf8_mode and sys.executable and sys.argv and sys.argv[0] not in ("", "-c")
        and locale.getpreferredencoding(False).replace("-", "").lower() != "utf8"):
    os.execv(sys.executable, [sys.executable, "-X", "utf8"] + sys.argv)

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
        p = subprocess.run(args, encoding="utf-8", errors="surrogateescape", **kw)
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
    """tr -c 'A-Za-z0-9._-' '_'. 아직 셸인 명령이 같은 이름의 파일을 찾으므로 tr을 그대로 부른다:
    macOS tr은 UTF-8 로캘에서 글자마다, GNU tr은 바이트마다 바꾼다"""
    if not s:
        return s
    b = s.encode("utf-8", "surrogateescape")
    try:
        p = subprocess.run(["tr", "-c", "A-Za-z0-9._-", "_"], input=b, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if p.returncode == 0:
            return p.stdout.decode("utf-8", "surrogateescape")
    except OSError:
        pass
    return re.sub(r"[^A-Za-z0-9._-]", "_", b.decode("latin-1"))


def utf8_clean(b):
    """잘못된 UTF-8 바이트를 버린다(hc·herdr·도구는 잘못된 UTF-8을 거부한다)"""
    if isinstance(b, str):
        b = b.encode("utf-8", "surrogateescape")
    return b.decode("utf-8", "ignore")


def cut_bytes(s, n):
    """head -c n | iconv -c: n바이트로 자르고 끝의 깨진 글자를 버린다"""
    return utf8_clean(s.encode("utf-8", "surrogateescape")[:n])


def hook_input():
    """hook의 표준 입력 JSON 객체. 읽지 못하면 빈 객체(셸 판의 jq가 실패해 빈 값을 받은 것과 같다).
    잘못된 UTF-8은 jq처럼 U+FFFD로 바꾼다"""
    try:
        d = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    except (ValueError, OSError, AttributeError):
        return {}
    return _no_surrogates(d) if isinstance(d, dict) else {}


def test_int(s):
    """[ "${s:-0}" -ge … ]의 정수. 빈 값은 0, [ 가 받지 않는 값(1_00, 0x10)은 ValueError"""
    if "_" in (s or ""):
        raise ValueError(s)
    return int(s or 0)


def _no_surrogates(v):
    """jq는 짝 없는 \\ud800 이스케이프를 U+FFFD로 읽는다"""
    if isinstance(v, str):
        return re.sub("[\ud800-\udfff]", "\ufffd", v)
    if isinstance(v, list):
        return [_no_surrogates(x) for x in v]
    if isinstance(v, dict):
        return {_no_surrogates(k): _no_surrogates(x) for k, x in v.items()}
    return v


def jq_alt(*vals):
    """jq의 a // b: null·false가 아닌 첫 값"""
    return next((v for v in vals if v is not None and v is not False), None)


def jq_text(v):
    """jq -r 의 출력을 셸 $()로 받은 값: null·false는 빈 값, 문자열이 아니면 JSON, 끝 줄바꿈은 빠진다"""
    if v is None or v is False:
        return ""
    return (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, indent=2)).rstrip("\n")


def jq_join(v, sep):
    """jq -r '… | if type == "array" then join(sep) else . end': null은 빈 글자, 문자열이 아닌 값은 JSON"""
    if not isinstance(v, list):
        return jq_text(v)
    return sep.join("" if x is None else x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, separators=(",", ":"))
                    for x in v).rstrip("\n")


def jq_json(obj, compact=False):
    """jq(-c)가 내는 JSON: 한글은 그대로 두고 DEL(0x7f)은 jq처럼 \\u007f로 적는다"""
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":")) if compact else json.dumps(obj, ensure_ascii=False, indent=2)
    return s.replace("\x7f", "\\u007f")


def pwd():
    """셸의 $PWD: 물려받은 PWD가 지금 폴더를 가리키면 그 경로(심볼릭 링크를 풀지 않는다)"""
    p = os.environ.get("PWD", "")
    try:
        if p.startswith("/") and os.path.samefile(p, "."):
            return p
    except OSError:
        pass
    return os.getcwd()


def usage(path, first, last, code=2):
    """그 파일의 머리 주석 first..last 줄을 '# '를 떼고 stderr에 쓰고 끝낸다"""
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")[first - 1:last]
    sys.stderr.write("".join(re.sub(r"^# *", "", x) + "\n" for x in lines))
    sys.exit(code)


def load_env(defaults, names=(), keep_env=()):
    """harness.env를 셸처럼 읽는다. defaults를 먼저 두고 파일을 읽은 뒤 defaults·names의 값을 낸다.
    keep_env의 이름은 환경 변수에 값이 있으면 파일보다 앞선다(시험·일시 끄기).
    셸은 이미 환경에 있는(export된) 이름에 값을 넣으면 자식에게도 그 값이 간다. 그래서 os.environ도 같이 바꾼다."""
    keys = list(dict.fromkeys(list(defaults) + list(names)))
    env = dict(os.environ)
    env.update({k: str(v) for k, v in defaults.items()})
    script = '[[ -f "$1" ]] && . "$1" >/dev/null 2>&1; shift; for v in "$@"; do printf "%s\\0" "${!v-}"; done'
    try:
        p = subprocess.run(["bash", "-c", script, "_", ENV_FILE] + keys, env=env, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL)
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


def alive(pid):
    """kill -0. 남의 사용자 프로세스(EPERM)도 셸처럼 없는 것으로 본다: 잠금을 쥔 쪽은 늘 같은 사용자이므로
    그 번호를 남이 쓰고 있으면 쥔 프로세스는 이미 끝났다"""
    try:
        pid = int(str(pid).strip())
    except ValueError:
        return False
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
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


def hc_json(*args):
    """hc … --json 의 JSON. 셸 판처럼(hc … | jq) hc의 끝 코드는 보지 않는다. 읽지 못하면 None"""
    o = run(["hc"] + list(args))[1]
    try:
        return json.loads(o) if o.strip() else None
    except ValueError:
        return None


def _field(d, key):
    return d.get(key) if isinstance(d, dict) else None


def hc_addresses(project, role=None):
    """jq -r '.terminals[]?.address'"""
    labels = ["--label", "project=" + project] + (["--label", "role=" + role] if role else [])
    ts = _field(hc_json("ls", "--json", *labels), "terminals")
    out = []
    for t in ts if isinstance(ts, list) else []:
        a = _field(t, "address")
        if a is not None and a is not False and a != "":
            out.append(a if isinstance(a, str) else json.dumps(a))
    return out


def created_ms(address):
    """hc get의 created_ms(jq -r '.created_ms // 0'). 정수가 아니면 0"""
    m = _field(hc_json("get", address, "--json"), "created_ms")
    try:
        return int(m) if m is not None and m is not False and not isinstance(m, float) else 0
    except (TypeError, ValueError):
        return 0


def latest_role(project, role):
    """역할 → 그 역할의 살아 있는 세션 중 가장 최근에 띄운 것. hc ls는 시각을 주지 않아 hc get으로 본다"""
    best, bm = "", -1
    for a in hc_addresses(project, role):
        m = created_ms(a)
        if m > bm:
            best, bm = a, m
    return best


def hc_send(target, message, stderr=subprocess.DEVNULL):
    return run(["hc", "send", target, message], stdout=subprocess.DEVNULL, stderr=stderr)[0] == 0
