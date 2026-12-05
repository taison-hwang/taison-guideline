# 상태판

갱신: 2026-12-06T01:50:00+09:00

| 작업 ID | 묶음 | 담당(role·터미널) | 상태 | 의존 | 근거 |
| --- | --- | --- | --- | --- | --- |
| TGH-VERIFY-PREP-01 | 복구 | worker-2·t1ky | 완료 | 없음 | f70169d에 포함, 준비 검사·독립 검증 PASS |
| TGH-VERIFY-FIX-01 | 복구 | worker-2·t1ky | 완료 | PREP-01 | f70169d 병합, smoke 691/0·독립 검증 PASS |
| TGH-VERIFY-MERGE-PREP-01 | 복구 | worker-2·t1ky | 완료 | FIX-01 | f70169d 통합·병합, 원문 및 링크 보존 |
| TGH-VERIFY-MAIN-01 | 복구 | worker-2·t1ky | 완료 | FIX-01 | f70169d 실제 Claude 경로 3건 PASS, worktree 정리 |
| KMS-FIX-01 | root-kms-ingest 결함 | 단일 세션(light-verify) | 구현 완료, 병합 대기 | 없음 | c4d9d2e·22f5bb7·81a3540, smoke 894/0 |
| KMS-FIX-02 | root-kms-ingest 결함 | 단일 세션(light-verify) | 구현 완료, 병합 대기 | 없음 | be9ced8·81a3540, smoke 894/0 |
| KMS-FIX-03 | root-kms-ingest 결함 | 단일 세션(light-verify) | 구현 완료, 병합 대기 | 없음 | 73948c9·81a3540, smoke 894/0 |

## 대기

| 작업 ID | 기다리는 것 | 시작 | 풀릴 조건 | 만료 | 만료 시 |
| --- | --- | --- | --- | --- | --- |

## 미확정 사항

- 유료 계정 quota 소진은 미확인이다. KMS U-02 재개는 기존 프로젝트 경로에서 처리한다.
