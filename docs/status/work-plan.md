# 작업 계획

갱신: 2026-11-30T00:51:37+09:00

## 시작 계약

- 완료 조건: 공식 이벤트 경로에서 조기 실패가 기존 판정·횟수를 보존하며 terminal ERROR로 기록되고 안전하게 정리되며, 지정 회귀와 실제 사용 경로 확인 및 독립 검증 PASS 뒤 main에 반영된다. 사용자 변경과 TGH-KEEP-01을 보존하고 개선 기록에 반영한다. 설치·인계 근거를 기록한다.
- 허용 범위: myharness 설치 산출물의 선택적 정리, 지침 통합 검토, 새 worktree의 lifecycle 소스·테스트·관련 문서. KMS 코드, 수동 검증 JSON 수정, hook 위조, 보호 우회, push·공개 배포는 금지한다.
- 탈출 조건: 공식 이벤트로 수용 기준을 충족할 수 없거나 독립 검증·도구 한도 문제, 사용자 결정이 필요한 지침 충돌이 생기면 근거와 함께 보고한다.

## 작업

| 작업 ID | 묶음 | 내용 | 수용 기준 | 의존 | 바꿀 파일·모듈 |
| --- | --- | --- | --- | --- | --- |
| TGH-VERIFY-PREP-01 | 복구 | 지침 통합 판단 및 설치·worktree 준비 | 템플릿 보존, 충돌과 색인 정합성 보고, baseline 보존 및 실행 가능한 별도 worktree 준비 | 없음 | 설치 산출물, docs/status, worktree |
| TGH-VERIFY-FIX-01 | 복구 | lifecycle 결함·회귀·문서 수정 | 조기 실패 terminal ERROR, 기존 판정·횟수 및 잠금 보존, 정상·중복·재개·만료 회귀와 실제 경로 확인, 독립 검증 PASS | PREP-01 | core, tests, README 및 관련 문서 |
| TGH-VERIFY-MAIN-01 | 복구 | 병합 후 확인·정리 | 독립 검증 PASS SHA 병합, main 전체 검사 및 사용자 변경 보존, worktree 정리 | FIX-01 | main, handoff |
