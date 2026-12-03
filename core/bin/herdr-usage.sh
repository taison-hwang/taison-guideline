# 에이전트 사용 한도 읽기. herdr-verify·herdr-session이 source 한다
codex_used_pct() { # codex 최근 rollout의 rate_limits에서 아직 재설정되지 않은 창의 쓴 비율 중 큰 값(정수). 모르면 빈 값
  local f
  f="$(ls -t "${CODEX_HOME:-$HOME/.codex}"/sessions/*/*/*/rollout-*.jsonl 2>/dev/null | head -n 1)"
  [[ -n "$f" ]] || return 0
  grep -o '"rate_limits":{.*' "$f" 2>/dev/null | tail -n 1 | python3 -c '
import json, re, sys, time
line = sys.stdin.read()
try:
    obj, _ = json.JSONDecoder().raw_decode(line[len("\"rate_limits\":"):])
except ValueError:
    sys.exit(0)
now, used = time.time(), []
for k in ("primary", "secondary"):
    w = obj.get(k) or {}
    if w.get("used_percent") is not None and (w.get("resets_at") or now + 1) > now:
        used.append((w["used_percent"], w.get("resets_at")))
if used:
    pct, at = max(used)
    print(int(pct), time.strftime("%m-%d %H:%M", time.localtime(at)) if at else "?")
' 2>/dev/null
}
claude_used_pct() { # 상태줄이 남긴 Claude 구독 한도(~/.claude/herdr/claude-usage.json)에서 아직 재설정되지 않은 창의 쓴 비율 중 큰 값(정수). 모르면 빈 값
  # Claude Code는 한도를 상태줄 명령의 입력으로만 준다. 상태줄이 {saved_at, rate_limits}를 이 파일에 써야 한다(README)
  local f="$HOME/.claude/herdr/claude-usage.json"
  [[ -f "$f" ]] || return 0
  python3 -I - "$f" <<'PY' 2>/dev/null
import json, sys, time
try:
    d = json.load(open(sys.argv[1]))
except (OSError, ValueError):
    sys.exit(0)
now, used = time.time(), []
for k in ("five_hour", "seven_day"):
    w = (d.get("rate_limits") or {}).get(k) or {}
    at = w.get("resets_at")
    if w.get("used_percentage") is None or (at or 0) <= now:
        continue
    used.append((w["used_percentage"], at))
if used:
    pct, at = max(used)
    print(int(pct), time.strftime("%m-%d %H:%M", time.localtime(at)))
PY
}
