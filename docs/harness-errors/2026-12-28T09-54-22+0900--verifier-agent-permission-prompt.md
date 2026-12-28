timestamp: 2026-12-28T09:54:22+09:00
topic: verifier-agent-permission-prompt
type: harness-error
status: open
harness: 02ae26b
source: 독립 검증 내장 Agent(herdr-verifier)의 Bash 권한 창
report: taison-guideline-herdr-verifier____Agent_-3606572992.md

## 증상

- 하려던 일: SMOKE-PY-PWD(062f7c1)의 독립 검증 1회차. 워커 worker-1(t4g, Claude Code 2.1.354, bypass permissions on)이 전경 `herdr-verify`의 안내대로 내장 Agent `herdr-verifier`를 뒤에서 돌렸다.
- 검증 Agent가 검증 worktree(`~/.cache/herdr/verify/taison-guideline/worker-1-SMOKE-PY-PWD`) 안에서 `bash -c '… rm -rf ".vtmp/cmp$1" … git archive … | tar -x …'` 꼴의 명령을 부르자 워커 세션에 권한 창이 떴다.

  ```
  Bash command · from the herdr-verifier agent
  This shell -c script runs rm and could not be checked
  Do you want to proceed?
  ❯ 1. Yes
    2. No
  ```

- 창은 2026-12-28 07:35부터 09:29까지 약 2시간 그대로였다. `hc get t4g --json`의 status는 `kind=permission`, `state=blocked`였고, 워커 본 세션은 `Waiting for 1 background agent to finish`로 쉬고 있었다.
- Orchestrator의 `hc wait --children any`는 07:35에 `status: blocked`로 한 번 돌아왔고 그 뒤 알림은 없었다.

## 기대 동작

- 본 세션의 권한 창은 약 2분 뒤 스스로 막히고 에이전트가 명령을 고쳐 다시 했다(12-27, 이 프로젝트 세션 장부의 메모). 뒤에서 도는 Agent의 창도 그렇게 풀리거나, 오래 뜬 권한 창을 하네스가 Orchestrator에 알려야 관문이 멈추지 않는다.
- 근거: `.agents/skills/running-herdr-autopilot/references/orchestrator.md` 5절은 검증 대기를 워커와 검증 Agent 사이에서 끝나는 것으로 둔다. 권한 창을 누가 처리하는지는 적혀 있지 않다.

## 재현

- 다시 일으키지 않았다. 순서: 워커 Claude Code + 검증 도구 claude(내장 Agent) 조합에서 검증 Agent가 `bash -c` 안에 `rm`이 든 명령을 부른다.

## 원인

- 미확인. 추론: Claude Code가 `bash -c` 안의 `rm`을 검사하지 못하면 bypass permissions에서도 창을 띄우고, 뒤에서 도는 Agent의 창에는 자동 거절이 없다.

## 영향과 우회

- 독립 검증 관문이 약 2시간 멈췄다. 판정과 기록에는 영향이 없다(09:51 PASS).
- 우회: Orchestrator가 09:29에 `hc keys t4g 2`(No)로 거절했다. 승인하지 않았다. 검증 Agent는 명령을 고쳐 이어 갔다.
- 그 뒤 운영: `hc wait`가 `status blocked`·`kind=permission`으로 돌아오면 10분 뒤 `hc get <t> --json`으로 다시 보고, 그대로면 No를 누른다.

## 다시 남

- 2026-12-28 22:14쯤(이 기계 Ubuntu, worker-2 t28, CHK-03 c6b210b의 독립 검증 1회차): 검증 Agent가 검증 worktree의 `.vtmp` 안에서 `for k in new old; do rm -rf $T/$k; …` 를 부르자 같은 창이 떴다. 이번 창의 까닭 글은 `Dangerous rm operation on possibly-empty variable path: $T/$k`였다(`bash -c`가 아니라 변수로 된 경로). `hc wait --children any`가 `status blocked`로 돌아와 `hc get t28 --json`으로 `kind=permission`을 보고 `hc read t28`로 명령을 읽은 뒤 22:17에 `hc keys t28 2`(No)로 거절했다. 승인하지 않았다. 떠 있던 시간은 몇 분이다. 거절 뒤 t28은 `working`으로 돌아왔다.
- 2026-12-28 22:53쯤(Ubuntu, worker-2 t28, CHK-04 2f8f723의 독립 검증 1회차): 검증 Agent가 검증 worktree의 `.vtmp` 안에서 `bwrap … bash -c`로 꽉 찬 tmpfs·읽기 전용 자리를 돌리는 명령(안에 `rm -f $S/seen`)을 부르자 같은 창이 떴다. 까닭 글은 `This shell -c script runs rm and could not be checked`였다. hc가 `t28 is blocked (permission)`을 알려 `hc get t28 --json`(`kind=permission`)·`hc read t28`로 명령을 읽고 22:54에 `hc keys t28 2`(No)로 거절했다. 승인하지 않았다. 거절 뒤 t28은 `working`이고 검증 Agent가 이어 간다. 이 기계에서 오늘 세 번째다.
- 2026-12-28 23:19쯤(Ubuntu, worker-1 t22, ENV-TMP-01): 이번에는 검증 Agent가 아니라 워커 본 세션의 Bash 명령(커밋 뒤 `bash -c '… rmdir "$d"'`로 값이 풀리는지 확인)에 같은 창이 떴다(`This shell -c script runs rm and could not be checked`, 화면에 2분 뒤 스스로 막는다는 글). 23:20에 `hc keys t22 2`(No)로 거절했다. 승인하지 않았다. 본 세션의 창을 거절하니 함께 부른 명령 둘이 `Interrupted`로 끊기고 t22가 `idle`로 턴을 끝냈다(검증 Agent 때와 다르다). 미커밋 변경이 남아 `hc send`로 같은 배정을 이어 가게 했다. 이 기계에서 오늘 네 번째다.
- 2026-12-29 07:26쯤(Ubuntu, worker-2 t28, CHK-04 c1ab274의 독립 검증 3회차): 검증 Agent가 검증 worktree에서 `. .vtmp/lib.sh && rm -rf $SEATS/* && …`를 부르자 같은 창이 떴다. 까닭 글은 `Dangerous rm operation on possibly-empty variable path: $SEATS/*`. Orchestrator가 `hc keys t28 2`로 거절했고 세션은 working으로 돌아왔다. 알림은 hc의 `t28 is blocked (permission)`으로 왔다.

## 해결
