timestamp: 2026-11-30T11:13:10+09:00
topic: verify-managed-failure-hook
type: investigation
status: done
supersedes: docs/progress/2026-11-30T10-49-51+0900--verify-review-fixes.md

# 실패 hook의 관리 등록 보장

앞 기록의 정상 종료 세션 소유권 수정은 유지한다. matcher 준비 검사 설계는 아래 실행 근거로 대체한다. f162ce1은 전체 smoke 684/0 PASS였지만 독립 2회째에서 ISSUES였다. 공식 기록은 `~/.claude/herdr/handoff/myharness/verify/TGH-VERIFY-FIX-01-f162ce1348e7-2.md`다. 판정과 횟수는 수정하지 않았다.

## 원인과 최종 선택

실제 Claude Code 2.1.332는 `AgentX|Task`를 Agent 실패에 적용하지만 앞 준비 검사는 거부했다. 반대로 jq 정규식 엔진이 인정하는 `(?i)^agent$`·`[[:alpha:]]+`를 허용해 요청을 만들었으나 실제 실패 callback은 오지 않아 running이 남았다. 모델 API의 429와 matcher 없는 관찰 hook을 통해 이벤트 부재와 잘못된 필터를 구분했다.

다른 정규식 엔진으로 SDK의 matcher 의미를 구현하는 코드를 제거한다. `harness init/sync`가 PostToolUseFailure의 필수 `Agent` 관리 등록을 보장하고 herdr-verify는 그 등록을 확인한다. 이 이벤트만 적용 범위와 handler 객체(명령·타입·실행 설정)가 같은지를 기준으로 중복을 판단한다. 사용자 matcher·명령·조건부 hook은 보존하며 필요한 관리 등록을 추가한다. 다른 이벤트의 기존 병합 방식은 바꾸지 않는다. 중복 callback의 ERROR 기록은 기존 요청 잠금과 terminal 상태 검사로 하나다.

## 실행 확인

- 수정 전 회귀: `AgentX|Task`는 7 대신 8을 기대해 실패했고, `(?i)^agent$`·`[[:alpha:]]+`는 실제 PostToolUseFailure 이후에도 running/판정 없음으로 실패했다. 원본 `managed-hook-before.log`에 세 실패를 보존했다.
- 수정 후 `python3 tests/test_verify_agent_client.py -v`: 10테스트 통과, 48.994초. matcher 8종을 바꾼 뒤 공식 sync, 원래 사용자 등록 보존, 필수 등록 1개, 두 번째 sync의 바이트 동일성, 실제 429 뒤 ERROR 한 줄·worktree 정리를 확인한다. 조건이 붙은 사용자 callback도 보존한 채 필요한 관리 handler를 추가하는 회귀가 포함된다. 정상 판정·같은 SHA 재개도 유지된다.
- `python3 tests/test_verify_agent_lifecycle.py -v`: 12건 통과. 저장·소유권·중복·타 자원 보존 및 만료 회귀다.
- 뮤테이션: 원래 실패/소유권 7개, 느슨한 준비 검사 복원, 필수 관리 등록 병합 제거까지 생성 9·잡힘 9·생존 0. `mutation-managed-final.log`와 `mutation.py`를 handoff에 보존했다.
- 공식 sync, shell syntax, 링크·색인, git diff 공백 검사를 확인했다. 새 최종 SHA의 전체 검사와 독립 3회째가 남아 있으며 PASS 전 병합하지 않는다.

실행 로그는 `~/.claude/herdr/handoff/myharness/TGH-VERIFY-FIX-01/`의 `client-managed-final.log`, `managed-hook-after.log` 등에 있다. 실제 CLI와 로컬 API만 쓰며 사용자 계정 quota를 소진하지 않는다. 이벤트가 전혀 오지 않는 강제 종료는 기존 수명 상한 경로를 유지한다. 사용자 파일·다른 프로젝트·기존 판정/횟수·기존 worktree를 조작하지 않는다.
