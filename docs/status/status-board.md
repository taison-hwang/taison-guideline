# 상태판

갱신: 2026-12-15T15:23:32+09:00

| 작업 ID | 묶음 | 담당(role·터미널) | 상태 | 의존 | 근거 |
| --- | --- | --- | --- | --- | --- |
| PY-01 | py-port | worker-1·t3p | 완료 | 없음 | 로컬 main 3877533. 전체 smoke PASS(864초)·독립 검증 3회째 PASS. 실제 claude -p 확인은 6574369 기준이라 PY-02에서 다시 확인 |
| PY-02 | py-port | worker-1·t3p | 진행 | PY-01 | |
| PY-03 | py-port | worker-1 예약 | 대기 | PY-02 | |
| TGH-VERIFY-PREP-01 | 복구 | worker-2·t1ky | 완료 | 없음 | f70169d에 포함, 준비 검사·독립 검증 PASS |
| TGH-VERIFY-FIX-01 | 복구 | worker-2·t1ky | 완료 | PREP-01 | f70169d 병합, smoke 691/0·독립 검증 PASS |
| TGH-VERIFY-MERGE-PREP-01 | 복구 | worker-2·t1ky | 완료 | FIX-01 | f70169d 통합·병합, 원문 및 링크 보존 |
| TGH-VERIFY-MAIN-01 | 복구 | worker-2·t1ky | 완료 | FIX-01 | f70169d 실제 Claude 경로 3건 PASS, worktree 정리 |
| KMS-FIX-01 | root-kms-ingest 결함 | 단일 세션(light-verify) | 구현 완료, 병합 대기 | 없음 | c4d9d2e·22f5bb7·81a3540, smoke 894/0 |
| KMS-FIX-02 | root-kms-ingest 결함 | 단일 세션(light-verify) | 구현 완료, 병합 대기 | 없음 | be9ced8·81a3540, smoke 894/0 |
| KMS-FIX-03 | root-kms-ingest 결함 | 단일 세션(light-verify) | 구현 완료, 병합 대기 | 없음 | 73948c9·81a3540, smoke 894/0 |
| RA-FIX-A | root-auth 결함 | 단일 세션(fix/root-auth) | 원격 main 반영(e2f95a5) | 없음 | f3d4465·8525035·0eab99a·2a84de1·253b55c, smoke 936/0, Codex 리뷰 승인 |
| RA-FIX-B | root-auth 결함 | 단일 세션(fix/root-auth) | 원격 main 반영(e2f95a5) | 없음 | 50d6a5a·ca109f5·5bd4e61·a94ae00·7ac269e·0ca4c2a, smoke 936/0, Codex 리뷰 승인. 실제 hc 세션에서는 미확인 |
| RA-FIX-CD | root-auth 결함 | 단일 세션(fix/root-auth) | 원격 main 반영(e2f95a5) | 없음 | 411edcd·f8b76b2·04dc4e3·13363da·e0528d0·0934c29·47dd39e·154f442·9aa6eac, smoke 936/0, Codex 리뷰 승인(9aa6eac). 실제 Claude Code 2.1.339에서 herdr-verifier 끝-끝 한 번 PASS 기록 확인 |
| RA-FIX-E | root-auth 결함 | 단일 세션(fix/root-auth) | 안내 주석만 반영, 기본값은 사용자 결정 대기 | 없음 | 140a950 |
| MAC-FIX | macOS 호환 | 단일 세션(fix/root-auth) | 원격 main 반영(e2f95a5) | 없음 | c75c6ec·94c605c·48a22e9, 기준 e669124는 이 기계에서 실패 17 → 0 |
| RA-FIX-F | root-auth 결함 | 단일 세션(fix/end-report) | 원격 main 반영(21f3a9a) | 없음 | 21f3a9a, smoke 936/0, 실제 hc 터미널로 거짓 경고 2건 → 0건, 독립 리뷰 6차 승인 |

## 대기

| 작업 ID | 기다리는 것 | 시작 | 풀릴 조건 | 만료 | 만료 시 |
| --- | --- | --- | --- | --- | --- |
| PY-02 | 세션 worker-1(t3p) 구현·검사·검증 | 15:23 | `[완료]` PY-02 | 21:30 (예측 4h: PY-01이 3h 걸렸고 옮길 줄이 더 많다) | worker-1 화면과 `herdr-queue` 순번 확인 |
| 다음 전체 smoke | 사용자 결정: `HERDR_HEAVY_SLOTS` 1→3 | 14:13 | 사용자 답 | 결정 없이 이식·독립 검증·smoke 대기를 계속한다 | 답이 오면 경량으로 설정 변경 배정 |

## 미확정 사항

- RA-FIX-E: `HERDR_HEAVY_MEM_MAX` 기본값 50%를 낮출지는 사용자 결정이 필요하다(root-auth 사고는 상한에 닿기 전에 기계 전체 메모리가 바닥났다).
- RA-FIX-F: 무관한 Orchestrator 줄이 작업 ID를 언급해도 전달로 센다. `알림: <ID>` 꼴만 셀지는 사용자 결정이 필요하다. 보고 장부의 본문이 300자에서 잘려 그 뒤의 작업 ID는 못 본다(root-auth Orchestrator 줄 39개 중 38개가 잘려 있다).
- fix/root-auth 전체는 macOS bash 3.2에서만 돌렸다. Linux bash 5에서는 미확인이다.
- 유료 계정 quota 소진은 미확인이다. KMS U-02 재개는 기존 프로젝트 경로에서 처리한다.
