#!/usr/bin/env bash
# Commander가 사용자 입력을 받은 시각을 남긴다(UserPromptSubmit). herdr-watch --poll이 이 시각으로 무입력 시간을 잰다.
# 사용자 입력이 아닌 것: 에이전트 세션이 hc send로 보낸 글(<hc from="…">로 감싸 들어온다), herdr-report 보고와
# herdr-tell 전달(끝에 "(<역할> <t> · … MM-DD HH:MM)"·"(<보낸 쪽> YYYY-MM-DD HH:MM 보냄)"을 붙인다. 셸에서 보내면
# 감싸지 않는다), 감시자의 [상태 조회].
[ "${HERDR_ROLE:-}" = commander ] && [ -n "${HERDR_PROJECT:-}" ] || exit 0
exec 2>/dev/null
prompt="$(jq -r '.prompt // ""')"
prompt="${prompt#"${prompt%%[![:space:]]*}"}"
case "${prompt:0:200}" in
  '' | '<hc from'* | '[상태 조회]'*) exit 0 ;;
esac
tail="$prompt"; [ "${#tail}" -gt 200 ] && tail="${tail: -200}"
tail="$(printf '%s' "$tail" | tr '\n' ' ')"
if [[ "$tail" =~ \([a-z][a-z0-9-]*\ [^\ ]*\ ·.*[0-9]{2}-[0-9]{2}\ [0-9]{2}:[0-9]{2}\)[[:space:]]*$ ]] ||
  [[ "$tail" =~ [0-9]{4}-[0-9]{2}-[0-9]{2}\ [0-9]{2}:[0-9]{2}\ 보냄\)[[:space:]]*$ ]]; then
  exit 0
fi
dir="$HOME/.claude/herdr/handoff/$HERDR_PROJECT"
mkdir -p "$dir" && date +%s >"$dir/.commander.input"
exit 0
