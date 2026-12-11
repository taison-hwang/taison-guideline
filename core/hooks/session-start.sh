#!/usr/bin/env bash
# 세션 시작·/clear·compact 직후(Claude·Codex SessionStart): 역할과 읽을 파일을 주입한다.
# 전역 지침이 다른 스킬을 가리켜도 모델의 기억이나 탐색에 맡기지 않고 프로젝트 규칙으로 시작하게 한다.
# compact 직후에는 작업 상태 파일과 스냅샷도 함께 주입한다. 이후 모든 턴이 다시 읽으므로 길이를 제한한다.
# JSON으로 낸다. Codex 0.166은 이 시점의 평문 출력을 컨텍스트에 넣지 않는다(실측 2026-11-06).
[ -n "${HERDR_ROLE:-}" ] && [ -n "${HERDR_PROJECT:-}" ] || exit 0
input="$(cat)"
source_name="$(printf '%s' "$input" | jq -r '.source // ""' 2>/dev/null)"
dir="$HOME/.claude/herdr/handoff/$HERDR_PROJECT"
mkdir -p "$dir" 2>/dev/null
compacts="$dir/.$HERDR_ROLE.compacts"
case "$source_name" in
  compact) echo $(($(cat "$compacts" 2>/dev/null || echo 0) + 1)) >"$compacts" ;;
  resume) ;;
  *) rm -f "$compacts" "$dir/.$HERDR_ROLE.ctx" ;;
esac

# 사용량 집계(herdr-usage)가 세션을 역할에 잇도록 세션 장부를 남긴다. /clear마다 session_id가 바뀌므로
# 시작·clear·compact 때마다 한 줄씩 쓴다. 메타데이터만 쓰고, 실패해도 역할 주입은 계속한다.
# 끝 칸은 터미널이다: 같은 역할의 세션이 둘일 때 herdr-clear가 /clear를 친 터미널의 줄만 가린다(/clear 전후로 같은 것은 터미널뿐이다).
sid="$(printf '%s' "$input" | jq -r '.session_id // ""' 2>/dev/null)"
case "$sid" in '' | *[!A-Za-z0-9_.-]*) ;; *)
  {
    transcript="$(printf '%s' "$input" | jq -r '.transcript_path // ""')"
    model="$(printf '%s' "$input" | jq -r '.model // ""')"
    tool="${HERDR_TOOL:-}"
    if [ -z "$tool" ]; then case "$transcript" in */.codex/*) tool=codex ;; ?*) tool=claude ;; esac; fi
    ledger="$dir/sessions.tsv"
    [ -s "$ledger" ] || printf 'epoch\ttime\trole\ttool\tmodel\tsession_id\tsource\ttranscript\tterminal\n' >"$ledger"
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(date +%s)" "$(date +%Y-%m-%dT%H:%M:%S%z)" "$HERDR_ROLE" "$tool" \
      "$model" "$sid" "$source_name" "$transcript" "${HC_TERMINAL_ID:-}" | tr -d '\r' >>"$ledger"
    printf '%s\n' "$sid" >"$dir/.$HERDR_ROLE.session"
  } 2>/dev/null
  ;;
esac

case "$HERDR_ROLE" in
  commander | orchestrator) role_file="$HERDR_ROLE" ;;
  *) role_file=worker ;;
esac
skill="${HERDR_HOME:-.}/.agents/skills/running-herdr-autopilot"
{
  echo "[herdr 역할] 이 세션의 역할은 $HERDR_ROLE, 프로젝트는 $HERDR_PROJECT 다."
  echo "먼저 $skill/SKILL.md 와 $skill/references/$role_file.md 를 끝까지 읽고 따른다. 세션·보기 패널·메시지·검사·검증은 그 SKILL.md의 \"작업별 호출\" 표의 명령으로만 한다."
  echo "같은 일을 다루는 전역 스킬(~/.agents/skills/operating-herdr-sessions, 다른 터미널·에이전트 관리 도구의 스킬)은 이 프로젝트에 적용되지 않으므로 목록에 보여도 쓰지 않는다. 표에 없는 herdr·hc 명령은 --help로 인자와 출력 형식을 확인한 뒤 부른다."
  project="${HERDR_HOME:-.}/.agents/project" notes=""
  for f in instructions "$role_file"; do [ -s "$project/$f.md" ] && notes="$notes $project/$f.md"; done
  [ -n "$notes" ] && echo "[프로젝트 지침] 이 프로젝트에만 해당하는 지침이다. 역할 문서 다음에 읽고 따른다:${notes} . 하네스 규칙과 다르면 진행 방식은 하네스 규칙을, 도메인·코드 규약과 검사 명령은 이 지침을 따른다."
  if [ "$HERDR_ROLE" = commander ] && [ -s "$dir/pending-decisions.md" ]; then
    echo "[전하지 못한 보고] Commander가 없는 동안 Orchestrator가 남긴 보고가 $(grep -c '^- ' "$dir/pending-decisions.md") 건 있다($dir/pending-decisions.md)."
    echo "먼저 그 파일을 읽어 [승인요청]을 사용자에게 전하고, [차단]은 실제 진행 불가로 구분해 알린다. 전한 줄은 pending-decisions.done.md 끝으로 옮긴다(감시자가 이 파일이 비어 있지 않으면 계속 알린다)."
  fi
  if [ "$HERDR_ROLE" = commander ] && [ -s "$dir/harness-update.md" ]; then
    echo "[하네스 수정판] 이 프로젝트가 보고한 하네스 고장을 원본에서 고쳤다($dir/harness-update.md). 읽고 Orchestrator에 그 파일 경로와 함께 작업 경계에서 harness sync를 하라고 전한다."
  fi
  if [ "$HERDR_ROLE" = commander ] && [ -f "$dir/watch/poll" ]; then
    echo "[상태 주기 조회 켜짐] 사용자 입력이 없는 동안 감시자가 [상태 조회]를 보낸다(목표: $(head -c 200 "$dir/watch/poll.goal" 2>/dev/null)). 받으면 상태판과 hc ls로 읽고 사용자가 알아야 할 변화만 짧게 알린다. Orchestrator에 상태를 묻지 않는다."
    echo "Orchestrator의 최종 [완료]를 시작 계약 전체로 확인하면 .agents/bin/herdr-watch --poll done \"<근거>\" 로 끝낸다. 상태: .agents/bin/herdr-watch --poll status"
  fi
  if [ "$role_file" = worker ]; then
    echo '모든 턴은 herdr-report "[완료] <내용>" 로 끝낸다. 화면에 쓴 글은 아무도 읽지 않는다.'
  fi
  if [ "$source_name" = compact ]; then
    echo "[compact 복구] 아래로 위치를 확인하고 수용 기준을 다시 읽은 뒤 이어 간다. 기억나지 않는 결정은 추측하지 말고 파일과 커밋에서 확인한다. 규칙: managing-session-context 스킬."
    if [ -f "$dir/$HERDR_ROLE.md" ]; then
      echo "--- 작업 상태($dir/$HERDR_ROLE.md)"
      head -n 40 "$dir/$HERDR_ROLE.md"
    else
      echo "--- 작업 상태 파일 없음. Orchestrator는 상태판과 세션 장부를 읽고, 워커는 상태 파일을 지금 만든다."
    fi
    if [ -f "$dir/$HERDR_ROLE.snapshot.md" ]; then
      echo "--- compact 직전 스냅샷"
      head -n 40 "$dir/$HERDR_ROLE.snapshot.md"
    fi
  fi
} | jq -Rs '{hookSpecificOutput: {hookEventName: "SessionStart", additionalContext: .}}'
exit 0
