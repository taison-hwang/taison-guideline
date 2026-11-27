#!/usr/bin/env python3
"""워커가 Claude Code이고 검증 도구도 claude일 때, 독립 검증을 Claude Code 내장 Agent(herdr-verifier)로 돌린다.

herdr-verify가 요청 파일(<handoff>/agent-verify/<요청 ID>.json)을 만들고 워커에 부를 방법을 알린다.
워커는 Agent 도구를 subagent_type "herdr-verifier", prompt "herdr-verify <요청 ID>" 한 줄로 부른다.

  pre   PreToolUse hook(Claude: Agent·Edit·Write·MultiEdit·NotebookEdit·Bash).
        Agent: 요청 ID를 확인하고 prompt·model·effort를 요청에 준비된 값으로 바꿔 넣는다(updatedInput).
        prompt가 그 한 줄이 아니거나(덧붙임), 모르는·이미 시작한·만료된 요청이거나, 서브에이전트 안에서 부르면 거부한다.
        주 세션(agent_id 없음)이 판정 기록·verdicts.tsv·요청·검증 worktree·서브에이전트 기록을 직접 쓰는 것을 막는다.
  stop  SubagentStop hook. herdr-verifier가 끝나면 마지막 메시지에서 판정 줄을 찾아 기록 파일과 verdicts.tsv 줄
        (도구 칸 claude-agent, 실제 모델·effort)을 만든다. 판정 줄이 없거나 받은 프롬프트가 준비된 것과 다르면 ERROR.
  check <기록> <판정> <작업> <패치>   claude-agent 줄의 증거(요청·서브에이전트 기록·프롬프트 해시·마지막 메시지)가 맞으면 끝 코드 0.
  pending <요청 폴더> <역할> <작업> <패치> <만료 초>   같은 역할·작업의 열린 요청을 정리하고, 같은 패치면 그 ID를 낸다.
  expire <요청 파일> <이유> [pending]   기다리다 끝난 요청을 닫는다. 시작한 요청이면 ERROR 줄을 남긴다(pending: 시작 전만).

한계: 같은 OS 사용자가 hook을 끄거나 서브에이전트 기록까지 꾸미면 구분할 수 없다(문서: README 독립 검증).
"""
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

AGENT_TYPE = "herdr-verifier"
TOOL = "claude-agent"
ID_RE = re.compile(r"herdr-verify ([A-Za-z0-9._-]+)")
VERDICT_RE = re.compile(r"판정:\s*(PASS|ISSUES|BLOCKED)")
VERDICT_LINE = re.compile(r"[*_`\s]*판정:\s*(PASS|ISSUES|BLOCKED)[*_`\s.]*")  # 마지막 줄 전체가 판정 줄일 때만
EVIDENCE = "herdr-agent-evidence:"
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
HANDOFF = os.path.join(os.path.expanduser("~"), ".claude", "herdr", "handoff")


def sha256(text):
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save(path, obj):
    tmp = f"{path}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def request_files():
    proj = os.environ.get("HERDR_PROJECT")
    pattern = os.path.join(HANDOFF, proj if proj else "*", "agent-verify", "*.json")
    return glob.glob(pattern)


def find_request(rid):
    for p in request_files():
        if os.path.basename(p) == f"{rid}.json":
            return p
    return None


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": f"herdr: {reason}"}}, ensure_ascii=False))
    sys.exit(0)


def protected_path(p):
    p = os.path.realpath(os.path.expanduser(p)) if p else ""
    if "/.claude/herdr/handoff/" in p and ("/verify/" in p or p.endswith("/verdicts.tsv") or "/agent-verify/" in p):
        return True
    if "/herdr/verify/" in p:  # 검증 전용 worktree(XDG_CACHE_HOME/herdr/verify/…)
        return True
    return "/.claude/projects/" in p and "/subagents/" in p


PROTECTED_CMD = re.compile(r"verdicts\.tsv|agent-verify|\.herdr-verdict|herdr/verify/|handoff/[^ ]*/verify/|/subagents/")
CALL_HOOK = re.compile(r"verify-agent\.py\S*\s+(pre|stop|expire|pending)\b")  # 주 세션이 hook을 직접 불러 판정을 만드는 것
WRITE_CMD = re.compile(r"(?<![0-9&])>(?!\s*/dev/null)(?!&)|\btee\b|\bsed\s+-i|\bmv\b|\bcp\b|\brm\b|\bln\b|\btouch\b|\btruncate\b|\bdd\b|"
                       r"\binstall\b|\bpython[0-9.]*\b|\bperl\b|\bruby\b|\bnode\b|\bjq\b|\bawk\b.*-i")


def pre(d):
    tool, ti = d.get("tool_name"), d.get("tool_input") or {}
    sub = "agent_id" in d
    verifier = sub and d.get("agent_type") == AGENT_TYPE
    if tool == "Agent":
        prompt = (ti.get("prompt") or "").strip()
        m = ID_RE.fullmatch(prompt)
        if ti.get("subagent_type") != AGENT_TYPE:
            if ID_RE.match(prompt):
                deny(f"herdr-verify 요청은 subagent_type \"{AGENT_TYPE}\"로만 부른다.")
            return
        if sub:
            deny("서브에이전트 안에서 검증 에이전트를 부르지 않는다.")
        if not m:
            deny("prompt는 'herdr-verify <요청 ID>' 한 줄만 넘긴다. 설명·근거를 덧붙이지 않는다(작성자 맥락을 넘기지 않게). "
                 "요청 ID는 herdr-verify가 알린 값이다.")
        path = find_request(m.group(1))
        req = load(path) if path else None
        if not req:
            deny(f"모르는 검증 요청이다: {m.group(1)}. herdr-verify를 다시 실행해 받은 ID를 쓴다.")
        if req.get("status") != "pending":
            deny(f"이미 시작했거나 끝난 검증 요청이다(상태 {req.get('status')}). herdr-verify --status로 판정을 본다.")
        if time.time() > req.get("created", 0) + req.get("max_age", 0):
            deny("만료된 검증 요청이다. herdr-verify를 다시 실행한다.")
        if sha256(req["prompt"]) != req.get("prompt_sha256"):
            deny("요청 파일의 프롬프트가 만든 뒤 바뀌었다. herdr-verify를 다시 실행한다.")
        req.update(status="running", tool_use_id=d.get("tool_use_id"), session_id=d.get("session_id"),
                   main_transcript=d.get("transcript_path"), started=time.time())
        save(path, req)
        new = {"subagent_type": AGENT_TYPE, "description": f"herdr 독립 검증 {req['task']} {req['sha'][:12]}",
               "prompt": req["prompt"], "model": req["model"], "effort": req["effort"], "run_in_background": False}
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                                 "permissionDecisionReason": f"herdr: 검증 요청 {req['id']}",
                                                 "updatedInput": new}}, ensure_ascii=False))
        return
    if verifier:
        return  # 검증 에이전트는 검증 worktree에 기록을 쓴다(다른 서브에이전트는 주 세션과 같이 막는다)
    if tool in EDIT_TOOLS:
        if protected_path(ti.get("file_path") or ti.get("notebook_path") or ""):
            deny("판정 기록·verdicts.tsv·검증 요청·검증 worktree는 하네스와 검증 에이전트만 쓴다. 판정은 herdr-verify로 받는다.")
    elif tool == "Bash":
        cmd = ti.get("command") or ""
        if CALL_HOOK.search(cmd) or (PROTECTED_CMD.search(cmd) and WRITE_CMD.search(cmd)):
            deny("판정 기록·verdicts.tsv·검증 요청·검증 worktree는 하네스와 검증 에이전트만 쓴다(읽기만 한다). 판정은 herdr-verify로 받는다.")


def transcript_messages(path):
    """서브에이전트 기록 → (첫 사용자 메시지, 마지막 assistant 글, 마지막 assistant 모델)."""
    first, last, model = None, "", ""
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                msg = d.get("message") or {}
                c = msg.get("content")
                text = c if isinstance(c, str) else "".join(
                    x.get("text", "") for x in (c or []) if isinstance(x, dict) and x.get("type") == "text")
                if d.get("type") == "user" and first is None:
                    first = text
                elif d.get("type") == "assistant":
                    if text:
                        last = text
                    if msg.get("model") and not str(msg.get("model")).startswith("<"):
                        model = msg["model"]
    except OSError:
        return None, "", ""
    return first, last, model


def verdict_in(text):
    """마지막 메시지의 마지막 줄이 판정 줄이면 그 판정. 본문 중간의 인용·설명은 판정이 아니다."""
    lines = [x for x in (text or "").splitlines() if x.strip()]
    m = VERDICT_LINE.fullmatch(lines[-1]) if lines else None
    return m.group(1) if m else None


def append_tsv(req, result, model, effort, secs):
    tsv = os.path.join(os.path.dirname(os.path.dirname(req["record"])), "verdicts.tsv")
    head = "epoch\ttime\trole\ttask\tbase\tsha\tpatch\tresult\trecord\ttool\tmodel\teffort\tseconds\n"
    new = not os.path.exists(tsv) or os.path.getsize(tsv) == 0
    with open(tsv, "a", encoding="utf-8") as f:
        if new:
            f.write(head)
        f.write("\t".join(str(x) for x in (int(time.time()), time.strftime("%Y-%m-%dT%H:%M:%S%z"), req["role"], req["task"],
                                         req["base"], req["sha"], req["patch"], result, req["record"], TOOL, model, effort,
                                         int(secs + 0.5))) + "\n")


def remove_worktree(req):
    wt = req.get("wt", "")
    try:
        with open(os.path.join(wt, ".herdr-owner"), encoding="utf-8") as f:
            if f.read().strip() != f"agent:{req['id']}":
                return  # 같은 경로를 다른 검증이 새로 만들었다
    except OSError:
        return
    if subprocess.run(["git", f"--git-dir={req['common']}", "worktree", "remove", "--force", wt],
                      capture_output=True).returncode != 0:
        shutil.rmtree(wt, ignore_errors=True)
    subprocess.run(["git", f"--git-dir={req['common']}", "worktree", "prune"], capture_output=True)


def subagent_transcript(path):
    """Claude Code가 남기는 서브에이전트 기록 자리(~/.claude/projects/<프로젝트>/<세션>/subagents/agent-<id>.jsonl)인지."""
    p = os.path.realpath(path) if path else ""
    root = os.path.realpath(os.path.join(os.path.expanduser("~"), ".claude", "projects")) + os.sep
    return p.startswith(root) and "/subagents/agent-" in p and p.endswith(".jsonl") and os.path.isfile(p)


def stop(d):
    if d.get("agent_type") != AGENT_TYPE:
        return
    atp = d.get("agent_transcript_path") or ""
    if not subagent_transcript(atp):
        return
    meta = load(re.sub(r"\.jsonl$", "", atp) + ".meta.json") or {}
    tuid = meta.get("toolUseId")
    path = req = None
    for p in request_files():
        r = load(p)
        if r and r.get("status") == "running" and tuid and r.get("tool_use_id") == tuid:
            path, req = p, r
            break
    if not req:
        return  # herdr-verify가 만들지 않은 호출이거나, 다른 패치의 요청으로 바뀐 뒤 끝났다
    first, t_last, model = transcript_messages(atp)
    last = d.get("last_assistant_message") or t_last
    result, why = verdict_in(last), ""
    if first is None or sha256(first) != req["prompt_sha256"]:
        result, why = None, "검증 에이전트가 받은 프롬프트가 준비된 것과 다르다(서브에이전트 기록의 첫 메시지)."
    elif meta.get("agentType") != AGENT_TYPE:
        result, why = None, f"서브에이전트 종류가 {AGENT_TYPE}가 아니다."
    elif not result:
        why = "검증 에이전트가 마지막 메시지의 마지막 줄에 판정 줄을 남기지 않았다."
    elif time.time() > req.get("created", 0) + req.get("max_age", 0):
        result, why = None, (f"요청 수명(만든 때부터 {int(req.get('max_age', 0))}초, HERDR_VERIFY_TIMEOUT + HERDR_VERIFY_WAIT_MAX)을 "
                             "넘겨 끝나 판정을 채택하지 않았다.")
    model = model or meta.get("model") or req["model"]
    effort = meta.get("effort") or req["effort"]
    secs = time.time() - req.get("started", time.time())
    body = ""
    try:
        with open(req["out_file"], encoding="utf-8") as f:
            body = f.read()
    except OSError:
        pass
    final = result or "ERROR"
    with open(req["record"], "w", encoding="utf-8") as f:
        if not result:
            f.write(f"판정 없음(ERROR, 검증 횟수에 세지 않음)\n\n{why}\n\n")
        elif not VERDICT_RE.match(body.lstrip()):
            f.write(f"판정: {result}\n\n")
        if body:
            f.write(body.rstrip("\n") + "\n\n")
        f.write("--- 검증 에이전트의 마지막 메시지\n" + (last or "(없음)").rstrip("\n") + "\n\n")
        if req.get("prior"):
            f.write(f"--- 앞서 codex가 판정 없이 끝나 내장 Agent로 다시 돌렸다. codex 기록: {req['prior']}\n\n")
        f.write(f"--- 하네스 기록(내장 Agent {AGENT_TYPE}, {model}/{effort}, {int(secs + 0.5)}초)\n")
        f.write(EVIDENCE + " " + json.dumps({"request": req["id"], "agent": d.get("agent_id", ""), "tool_use_id": tuid,
                                             "result": final, "task": req["task"], "patch": req["patch"],
                                             "prompt_sha256": req["prompt_sha256"], "transcript": atp},
                                            ensure_ascii=False) + "\n")
    append_tsv(req, final, model, effort, secs)
    req.update(status="done", result=final, agent_id=d.get("agent_id"), transcript=atp, model_used=model,
               effort_used=effort, seconds=int(secs + 0.5), finished=time.time())
    save(path, req)
    remove_worktree(req)


def check(record, result, task, patch):
    """claude-agent 판정 줄의 증거가 맞는지(그 작업·패치의 요청에서 나온 판정인지). 맞으면 0."""
    try:
        with open(record, encoding="utf-8") as f:
            lines = [x for x in f.read().splitlines() if x.startswith(EVIDENCE)]
    except OSError:
        return 1
    if not lines:
        return 1
    raw = lines[-1][len(EVIDENCE):].strip()
    try:
        ev = json.loads(raw)
    except ValueError:  # 앞 판(1c0edb6)의 "키=값 … transcript=<경로>" 형식. 경로에 공백이 있을 수 있어 transcript는 줄 끝까지
        head, _, tr = raw.partition(" transcript=")
        ev = dict(kv.split("=", 1) for kv in head.split() if "=" in kv)
        ev["transcript"] = tr
        ev.setdefault("task", task)  # 앞 판에는 작업·패치가 없다. 아래에서 요청 원본과 대조한다
        ev.setdefault("patch", patch)
    if not isinstance(ev, dict):
        return 1
    rid = str(ev.get("request", ""))
    path = find_request(rid) if ID_RE.fullmatch(f"herdr-verify {rid}") else None
    req = load(path) if path else None
    if not req or req.get("status") != "done" or req.get("result") != result or ev.get("result") != result:
        return 1
    if req.get("task") != task or req.get("patch") != patch or ev.get("task") != task or ev.get("patch") != patch:
        return 1
    if os.path.realpath(req.get("record", "")) != os.path.realpath(record) or req.get("tool_use_id") != ev.get("tool_use_id"):
        return 1
    if sha256(req["prompt"]) != req.get("prompt_sha256") or ev.get("prompt_sha256") != req["prompt_sha256"]:
        return 1
    atp = req.get("transcript", "")
    if not subagent_transcript(atp):
        return 1
    meta = load(re.sub(r"\.jsonl$", "", atp) + ".meta.json") or {}
    if atp != ev.get("transcript") or meta.get("agentType") != AGENT_TYPE or meta.get("toolUseId") != req.get("tool_use_id"):
        return 1
    first, last, _ = transcript_messages(atp)
    if first is None or sha256(first) != req["prompt_sha256"] or verdict_in(last) != result:
        return 1
    return 0


def pending(folder, role, task, patch, max_age):
    """같은 역할·작업의 열린 요청: 만료는 닫고, 다른 패치는 바뀐 것으로 닫고, 같은 패치면 ID를 낸다."""
    keep = ""
    for p in sorted(glob.glob(os.path.join(folder, "*.json")), key=os.path.getmtime):
        r = load(p)
        if not r or r.get("role") != role or r.get("task") != task or r.get("status") not in ("pending", "running"):
            continue
        if time.time() > r.get("created", 0) + float(max_age):
            expire(p, "검증 요청이 만료됐다(실행·대기 상한)")
        elif r.get("patch") == patch and not keep:
            keep = r["id"]
        else:
            r.update(status="superseded", finished=time.time())
            save(p, r)
    if keep:
        print(keep)


def expire(path, why, only=""):
    """only="pending"이면 아직 시작하지 않은 요청만 닫는다(그사이 시작한 요청은 그대로 두고 아무것도 찍지 않는다)."""
    r = load(path)
    if not r or r.get("status") not in ("pending", "running") or (only and r.get("status") != only):
        return
    started = r.get("status") == "running"
    r.update(status="expired", finished=time.time(), why=why)
    if started:  # 에이전트를 띄웠는데 판정이 오지 않았다: 도구 원인이라 ERROR로 센다
        with open(r["record"], "w", encoding="utf-8") as f:
            f.write(f"판정 없음(ERROR, 검증 횟수에 세지 않음)\n\n검증 에이전트를 띄웠지만 판정이 기록되지 않았다: {why}\n")
        append_tsv(r, "ERROR", r["model"], r["effort"], time.time() - r.get("started", time.time()))
        r["result"] = "ERROR"
    save(path, r)
    remove_worktree(r)
    print("ERROR" if started else "EXPIRED")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd in ("pre", "stop"):
        try:
            d = json.load(sys.stdin)
        except ValueError:
            return 0
        try:
            (pre if cmd == "pre" else stop)(d)
        except SystemExit:
            raise
        except Exception as e:  # hook 오류로 워커의 다른 도구 호출을 막지 않는다. 검증 요청이면 판정이 오지 않아 관문이 보류·ERROR로 다룬다
            print(f"herdr verify-agent {cmd}: {e}", file=sys.stderr)
        return 0
    if cmd == "check" and len(sys.argv) == 6:
        return check(*sys.argv[2:])
    if cmd == "pending" and len(sys.argv) == 7:
        pending(*sys.argv[2:])
        return 0
    if cmd == "expire" and len(sys.argv) in (4, 5):
        expire(*sys.argv[2:])
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
