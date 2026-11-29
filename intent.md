# myharness 의도

## 목적

herdr에서 Codex와 Claude Code 세션이 역할을 나눠 구현·검사·독립 검증·병합을 이어 가는 기본 하네스를 제공한다. 설치·운영 절차와 구조는 [README](README.md)를 따른다.

## 대상 사용자와 가치

herdr로 프로젝트를 운영하는 사용자와 에이전트가 쓴다. 역할 경계, 사용자 변경 보존, 실행으로 확인한 판정, 최소 수정이 판단 기준이다.

## 사용자 승인과 경계

최소 init 및 세션 설정은 TGH-VERIFY-BOOTSTRAP-01에서 승인됐다. Fable quota 고갈을 고려해 역할별 Codex 기본 표를 사용하고 Fable 자동 대체는 비운다. Claude Opus의 사용 가능 여부는 이 bootstrap에서 시험하지 않았다.

하네스 lifecycle 결함의 소스·회귀 테스트·문서 정합성은 프로젝트 Orchestrator가 워커에게 배정한다. 공식 hook·event·API만 사용하고 기존 판정·횟수·사용자 변경을 보존한다. 독립 검증 PASS 뒤 main 반영까지 진행하며, push·public 배포·KMS 코드 수정은 범위 밖이다. KMS U-02의 같은 `4dced6c` Opus 1회 재개는 하네스 복구 뒤 기존 프로젝트 경로에서 처리한다.
