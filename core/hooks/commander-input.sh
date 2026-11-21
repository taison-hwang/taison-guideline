#!/usr/bin/env bash
# Commander가 사용자 입력을 받은 시각을 남긴다(UserPromptSubmit). herdr-watch --poll이 이 시각으로 무입력 시간을 잰다.
# 사용자 입력이 아닌 것: 에이전트 세션이 hc send로 보낸 글(<hc from="…">로 감싸 들어온다), herdr-report 보고와
# herdr-tell 전달(끝에 "(<역할> <t> · … MM-DD HH:MM)"·"(<보낸 쪽> YYYY-MM-DD HH:MM 보냄)"을 붙인다. 셸에서 보내면
# 감싸지 않는다), 감시자의 [상태 조회], 도구가 넣는 글(<environment_context>, <command-name> 등 <로 시작하는 것).
#   commander-input.sh --classify   stdin {"prompt": …}가 사용자 입력이면 끝 코드 0(감시자가 대화 기록을 읽을 때 같은 규칙을 쓴다)
is_user() {
  local prompt="$1" tail
  prompt="${prompt#"${prompt%%[![:space:]]*}"}"
  case "${prompt:0:200}" in
    '' | '<'* | '[상태 조회]'* | '# AGENTS.md'*) return 1 ;;
  esac
  tail="$prompt"; [ "${#tail}" -gt 200 ] && tail="${tail: -200}"
  tail="$(printf '%s' "$tail" | tr '\n' ' ')"
  if [[ "$tail" =~ \([a-z][a-z0-9-]*\ [^\ ]*\ ·.*[0-9]{2}-[0-9]{2}\ [0-9]{2}:[0-9]{2}\)[[:space:]]*$ ]] ||
    [[ "$tail" =~ [0-9]{4}-[0-9]{2}-[0-9]{2}\ [0-9]{2}:[0-9]{2}\ 보냄\)[[:space:]]*$ ]]; then
    return 1
  fi
  return 0
}
if [ "${1:-}" = --classify ]; then is_user "$(jq -r '.prompt // ""' 2>/dev/null)"; exit; fi
[ "${HERDR_ROLE:-}" = commander ] && [ -n "${HERDR_PROJECT:-}" ] || exit 0
exec 2>/dev/null
is_user "$(jq -r '.prompt // ""')" || exit 0
dir="$HOME/.claude/herdr/handoff/$HERDR_PROJECT"
mkdir -p "$dir" && date +%s >"$dir/.commander.input"
exit 0
