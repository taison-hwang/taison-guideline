timestamp: 2026-11-30T10:42:34+09:00
topic: verify-check-isolation
type: investigation
status: done

# 전체 검사에서 드러난 감시자 fixture 환경 격리

TGH-VERIFY-FIX-01의 첫 공식 전체 검사(4e010c9)는 통과 683·실패 1, 끝 코드 1이었다. lifecycle 집중 회귀 11건은 이 전체 실행에서도 통과했다. 실패한 기존 단언은 `감시자 시험은 사용자 알림 명령을 실행하지 않음`이다. 원본 로그는 `~/.claude/herdr/handoff/myharness/TGH-VERIFY-FIX-01/smoke-4e010c9-fail.log`에 보존했다.

실행 중 fixture의 `watch-notifications.log`를 읽은 출력은 `herdr pane list` 두 줄이었고, `notify.log`의 전송 경로는 모두 `없음`이었다. 부모 세션의 `HERDR_VIEW_ANCHOR=w8:p1`이 watcher 재기동 시험에 흘러 보기 패널 조회가 생겼다. main 172ccdf가 넣은 빈 알림 명령 로그 단언은 이 조회까지 알림으로 오인했다. 실제 사용자 알림 전송 실패가 아니며 lifecycle 패치의 동작과도 관계없다.

검사 종료를 기다린 뒤 watcher fixture 호출 `wo`에서만 부모의 `HERDR_VIEW_ANCHOR`·`HERDR_PANE_ID`를 제거한다. 알림 보호, 검사 명령, 기존 단언은 유지한다. 보기 패널 시험은 자신의 명시적 패널 값을 계속 쓴다. main에 별도 watch·worker 지침·smoke 미커밋 작업이 있음을 Orchestrator에 먼저 알렸으며, 감시자 소스와 그 사용자의 수정은 건드리지 않는다. 검사 중 관찰한 기존 `out[*]: unbound variable` 출력도 별도 작업에 맡긴다.

새 커밋에서 공식 전체 검사와 독립 검증을 다시 받고, 이전 실패를 PASS로 바꾸거나 판정·횟수를 직접 수정하지 않는다.
