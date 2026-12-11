#!/usr/bin/env bash
# 워커의 보고 누락을 막는다. 워커 화면은 아무도 읽지 않으므로 보고 없이 턴이 끝나면 자율 진행이 조용히 멈춘다.
#   worker-turn.sh start   UserPromptSubmit: 턴 시작 시각을 기록한다. 입력이 [배정]·[병합]이면
#                          받은 시각, 작업 ID, 등급(`등급: 경량`이면 경량, 없으면 일반), 독립 검증(`독립 검증:` 항목이
#                          있으면 필요)을 received.tsv에 남긴다. [배정]은 원문도 assign/<역할>/<작업>.txt에 남긴다.
#                          herdr-flow가 흐름을 재고, herdr-report가 등급·독립 검증으로 관문을 고르고,
#                          herdr-verify가 원문을 검증 서브에이전트에 넘긴다(작성자의 설명 대신 Orchestrator가 쓴 기준)
#                          [병합완료]를 보낸 작업의 하네스 알림 턴은 보고한 턴으로 친다.
#   worker-turn.sh stop    Stop: 이 턴에 herdr-report를 보내지 않았으면 한 번 막는다.
#                          그래도 보내지 않으면 Orchestrator에 [미보고]를 직접 보내고 끝낸다.
case "${HERDR_ROLE:-}" in '' | commander | orchestrator) exit 0 ;; esac
[ -n "${HERDR_PROJECT:-}" ] || exit 0
exec 2>/dev/null

input="$(cat)"
dir="$HOME/.claude/herdr/handoff/$HERDR_PROJECT"
start_file="$dir/.$HERDR_ROLE.turn-start"
reported_file="$dir/.$HERDR_ROLE.reported"

case "${1:-}" in
  start)
    mkdir -p "$dir" && date +%s >"$start_file"
    # 원문을 자르지 않는다. 길이 상한(head -c)을 두면 뒤쪽 독립 검증 항목이 잘려 검증이 그 항목을 놓친다(ohmystock AU-14, 22161바이트)
    full="$(printf '%s' "$input" | jq -r '.prompt // ""')"
    prompt="$(printf '%s' "$full" | head -c 2000)"
    # [병합완료]를 보낸 작업에 늦게 온 하네스 알림([판정]·[검사 …]·[검증 취소])은 보고할 새 내용이 없다. 이 턴은 보고를 요구하지
    # 않는다(root-kms-ingest R-05 2026-12-06: 알림마다 새 내용 없는 [진행]을 되풀이). 지시([배정]·[병합])나 다른 메시지(<hc 둘 이상)가
    # 함께 왔거나, 병합 뒤 같은 작업을 다시 [배정]받았으면 면제하지 않는다
    note_re='^(<hc[^>]*>)?[[:space:]]*\[(판정|검사[^]]*|검증 취소)\][[:space:]]+([^[:space:]]+)'
    order_re='(^|'$'\n''|>)[[:space:]]*\[(배정|병합)\]'
    if [[ "$prompt" =~ $note_re ]]; then
      ntask="${BASH_REMATCH[3]}"
      if ! [[ "$full" =~ $order_re ]] && [[ "$(printf '%s' "$full" | grep -o '<hc' | wc -l)" -le 1 ]]; then
        # macOS awk는 en_US.UTF-8에서 한글 문자열을 모두 같다고 본다("진행" == "병합완료"가 참). 한글을 비교하는 awk는 LC_ALL=C로 돌린다
        merged="$(LC_ALL=C awk -F'\t' -v r="$HERDR_ROLE" -v t="$ntask" '$3 == r && $6 == t { g = $5; e = $1 } END { if (g == "병합완료") print e }' "$dir/reports.tsv")"
        assigned="$(LC_ALL=C awk -F'\t' -v r="$HERDR_ROLE" -v t="$ntask" '$3 == r && $5 == "배정" && $6 == t { e = $1 } END { print e + 0 }' "$dir/received.tsv")"
        [[ -n "$merged" && "$assigned" -lt "$merged" ]] && date +%s >"$reported_file"
      fi
    fi
    if [[ "$prompt" =~ \[(배정|병합)\][[:space:]]+([^[:space:]]+) ]]; then
      tag="${BASH_REMATCH[1]}"
      task="${BASH_REMATCH[2]}"
      task="${task%%[,.:;—)(]*}"
      grade=일반 verify=""
      [[ "$prompt" =~ 등급:[[:space:]]*경량 ]] && grade=경량
      if [[ "$tag" == 배정 && "$full" =~ 독립[[:space:]]*검증[[:space:]]*: ]]; then
        verify=필요
        [[ "$full" =~ 독립[[:space:]]*검증[[:space:]]*:[[:space:]]*(없음|안[[:space:]]*함|하지[[:space:]]*않음|-) ]] && verify=""
      fi
      tsv="$dir/received.tsv"
      [ -s "$tsv" ] || printf 'epoch\ttime\trole\tsession_id\ttag\ttask\tgrade\tverify\n' >"$tsv"
      printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(date +%s)" "$(date +%Y-%m-%dT%H:%M:%S%z)" "$HERDR_ROLE" \
        "$(cat "$dir/.$HERDR_ROLE.session" 2>/dev/null)" "$tag" "$task" "$grade" "$verify" >>"$tsv"
      if [[ "$tag" == 병합 ]]; then # approve 방식의 [병합완료] 관문이 승인 줄을 본다
        mkdir -p "$dir/assign/$HERDR_ROLE"
        printf '%s\n' "$full" >"$dir/assign/$HERDR_ROLE/$(printf '%s' "$task" | tr -c 'A-Za-z0-9._-' '_').merge.txt"
      fi
      if [[ "$tag" == 배정 ]]; then
        mkdir -p "$dir/assign/$HERDR_ROLE"
        assignment="$dir/assign/$HERDR_ROLE/$(printf '%s' "$task" | tr -c 'A-Za-z0-9._-' '_').txt"
        if [[ -s "$assignment" ]]; then
          printf '\n\n--- 보완 배정 (%s) ---\n%s\n' "$(date +%Y-%m-%dT%H:%M:%S%z)" "$full" >>"$assignment"
        else
          printf '%s\n' "$full" >"$assignment"
        fi
      fi
    fi
    ;;
  stop)
    [ -f "$start_file" ] || exit 0
    started="$(cat "$start_file")"
    reported="$(cat "$reported_file" 2>/dev/null)"
    [ "${reported:-0}" -ge "${started:-0}" ] && exit 0
    if [ "$(printf '%s' "$input" | jq -r '.stop_hook_active // false')" = true ]; then
      # Orchestrator가 둘이면(교체 중) 가장 최근에 띄운 세션에 보낸다
      target="$(hc ls --json --label "project=$HERDR_PROJECT" --label role=orchestrator | jq -r '.terminals[].address' |
        while read -r t; do printf '%s %s\n' "$(hc get "$t" --json | jq -r '.created_ms // 0')" "$t"; done | sort -n | tail -n 1 | cut -d' ' -f2)"
      [ -n "$target" ] && hc send "$target" "[미보고] $HERDR_ROLE ${HC_TERMINAL_ID:-}: 보고 없이 턴을 끝냈다. hc read로 화면을 확인한다." >/dev/null
      date +%s >"$reported_file"
      exit 0
    fi
    jq -nc --arg r '보고 없이 턴을 끝낼 수 없다. 화면에 쓴 글은 아무도 읽지 않는다. 작업을 끝냈으면 herdr-report "[완료] <작업 ID> <변경 파일, 커밋, 검증 결과, 위험>", 병합을 끝냈으면 "[병합완료] <작업 ID> <병합한 SHA>"(병합 방식 user면 브랜치를 올리고 "[병합대기] <작업 ID> <PR 또는 브랜치>"), 질문에 답하는 턴이면 "[답변] <내용>"을 보낸다. 끝나지 않았으면 [진행](기다릴 대상과 다시 움직일 조건), [승인요청](사용자 승인 대기), [차단](실제 진행 불가 원인) 중 상태에 맞게 보낸다. 다른 말머리로 대신하거나 hc send로 직접 보내지 않는다.' \
      '{decision: "block", reason: $r}'
    ;;
esac
exit 0
