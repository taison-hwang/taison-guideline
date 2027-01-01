timestamp: 2026-12-28T21:31:25+09:00
topic: watch-permission-prompt
type: progress
status: done

# 오래 뜬 권한 창을 감시자가 Orchestrator에 다시 알린다(PERM-01)

근거: [검증 Agent의 권한 창이 2시간 떠 있던 오류 기록](../harness-errors/2026-12-28T09-54-22+0900--verifier-agent-permission-prompt.md). 창이 왜 떴는지는 다루지 않았다.

## 결론

- `herdr-watch`가 살피는 것에 `check_permission`을 더했다. 세션의 권한 창이 `HERDR_WATCH_PERMISSION`초(기본 600, 0이면 끔) 넘게 떠 있으면 Orchestrator에 `[권한 창]`을 보내고, 그대로면 `HERDR_WATCH_RENOTIFY`초마다 다시 보낸다. 창은 누르지 않는다.
- Orchestrator가 없거나, 막혀 있거나(자신의 권한 창 포함), 보내기에 실패하면 `herdr-notify`로 사용자에게 알린다. 막힌 터미널에 넣은 글은 그 창의 답이 될 수 있어, hc의 거부에 기대지 않고 보내기 전에 거른다.
- 다시 알리는 간격은 새 칸을 만들지 않고 `HERDR_WATCH_RENOTIFY`를 재사용했다. 뜻("풀리지 않은 일을 다시 알리는 간격")이 같고, 따로 조절할 필요가 확인되지 않았다.
- Commander 자신의 권한 창은 다루지 않는다. 배정 범위(워커, Orchestrator) 밖이다.

## 실제 hc에서 확인한 사실(hc 0.1.23, Claude Code 2.1.358)

- `hc ls --json`의 `status`는 글자(`"blocked"`)뿐이다. `hc get --json`의 `status`가 `{"app","kind":"permission","msg","state":"blocked"}`이고 `status_ms`가 함께 있다. 폴더 신뢰 창도 `kind=permission`이다.
- `status_ms`는 `state`가 바뀔 때만 새로 찍힌다. 같은 보고를 되풀이하거나 `kind`·`msg`만 바꾸면 그대로다(OSC 7501을 직접 내는 임시 터미널로 잼).
- 실제 Claude Code에서 권한 창 둘을 잇달아 띄우면 사이에 `working`을 거쳐 `status_ms`가 새로 찍힌다. 그래서 `status_ms`를 그 창의 시작이자 이름으로 쓴다. `working`을 거치지 않고 `kind`만 바뀌는 프로그램이면 앞 상태의 시간이 더해진다(그런 경우는 보지 못했다).
- 권한 창이 뜬 터미널에 `hc send`하면 끝 코드 9로 거부하고 창은 그대로다.

## 근거

- 선행 실패: 새 시험 `tests/test_watch_permission.py`(15항목)를 구현 전에 돌려 11항목이 알림 없음·설정 칸 없음으로 실패했다. `test_unreadable`은 깨진 입력에서 이미 있던 `herdr-end-report`가 표준 오류에 낸 글 때문에도 실패해, 감시자의 끝 코드와 표준 출력만 보게 고쳤다. 구현 뒤 15항목 통과.
- 관련 회귀: `test_watch*.py` 전부, `test_harness_sync`, `test_end_report`, `test_clear`, `test_installer`, `test_call_contract`, `test_role_guides`, `test_herdr_lib` 통과.
- 뮤테이션(손으로 만든 고장 20가지): 19가지를 의도한 단언이 잡았다. 남은 하나는 경계 `<` → `<=`로, 설정한 시간과 같은 초에만 달라 동등하게 본다.

  | 고장 | 잡은 시험 |
  | --- | --- |
  | 기다리는 시간을 보지 않음, 새 창을 가리지 않음, 창에 키를 보냄 | `test_new_prompt` |
  | `kind`·`state`를 보지 않음, 모든 프로젝트를 봄 | `test_other_states` |
  | 끝난 터미널도 봄 | `test_ended_between` |
  | 다시 알리지 않음 | `test_told_again` |
  | 알린 때를 적지 않음 | `test_no_orchestrator` |
  | 막힌 Orchestrator에도 보냄, 표시를 터미널이 나눠 씀 | `test_orchestrator_itself` |
  | 보내지 못해도 알리지 않음 / 늘 사용자에게도 알림 | `test_send_fails` / `test_told` |
  | Commander도 다룸 / 0으로 끄지 못함 / 기본값 6000 | `test_commander` / `test_off` / `test_unset` |
  | `status_ms`·라벨·`status`의 모양을 확인하지 않음 | `test_unreadable` |

- 첫 뮤테이션 실행은 버렸다. `/tmp`(tmpfs)의 사용자 할당량이 차서 고장 내지 않은 사본도 가끔 실패했다. `TMPDIR`을 디스크로 옮겨 처음부터 다시 돌린 결과가 위의 것이다.
- 실제 사용 경로: worktree의 코드를 `bin/harness init`으로 깐 임시 프로젝트(라벨 `perm01demo`)에서 실제 Claude의 Bash 권한 창과 실제 hc 터미널(`role=orchestrator`, 프로그램은 `cat`)로 `herdr-watch --once`를 불렀다. 설정한 시간 전에는 오지 않고, 넘으면 한 번 오고, 바로 다시 부르면 오지 않고, 간격이 지나면 다시 왔다(`hc read`, `watch.log`). 그동안 창의 상태와 화면은 그대로였다. Orchestrator 터미널을 끝내면 `notify.log`로 갔고, 창에 답한 뒤에는 오지 않았다. 간격과 시간은 설정을 줄여 확인했다.

## 미확인

- macOS. Ubuntu에서만 확인했다.
- 실제 Claude Orchestrator가 `[권한 창]`을 받고 지침대로 답하는 것.
- 뒤에서 도는 검증 Agent의 창을 다시 일으키지 않았다. 오류 기록에 남은 상태(`kind=permission`, `state=blocked`)가 같은 것까지만 확인했다.

## 다음 행동

- 후속 제안: `hc`가 라벨 없는 터미널이나 JSON 객체가 아닌 값을 내면 `herdr-end-report`가 오류로 끝난다. 감시자는 `종료 보고 누락 감시 실패`를 적고 계속 돈다.
