# 상태판

갱신: 2026-12-18T23:12:00+09:00

| 작업 ID | 묶음 | 담당(role·터미널) | 상태 | 의존 | 근거 |
| --- | --- | --- | --- | --- | --- |
| PY-01 | py-port | worker-1·t3p | 완료 | 없음 | 로컬 main 08fd7f0(rebase 전 3877533). 전체 smoke PASS(864초)·독립 검증 3회째 PASS. 실제 claude -p 확인은 6574369 기준이라 PY-02에서 다시 확인 |
| PY-02 | py-port | worker-1·t3p | 완료 | PY-01 | 로컬 main c836070(rebase 전 b169b24). 전체 smoke 952/0(635초)·독립 검증 2회째 PASS |
| PY-03 | py-port | worker-1·t3p | 완료 | PY-02 | 로컬 main 847405b(rebase 전 3e3e81b). 전체 smoke 948/0(624초)·독립 검증 PASS. [실제 Claude 세션 확인](../progress/2026-12-17T12-24-45+0900--py-port.md) |
| PY-04 | py-port | worker-1·t3p | 완료 | PY-03 | 로컬 main 307bea0(rebase 전 4bdde18). 전체 smoke PASS(623초)·독립 검증 PASS. main에서 `herdr-watch --status \| head -1` 3회 모두 141. [기록](../progress/2026-12-17T13-01-41+0900--py-port.md) |
| PY-05 | py-port | worker-1·t3p | 완료 | PY-04 | 로컬 main af917cb(rebase 전 e91b2f9). 전체 smoke PASS(635초)·독립 검증 2회째 PASS. [기록](../progress/2026-12-18T19-24-04+0900--py-port.md) |
| PY-06 | py-port | worker-1·t3p | 완료 | PY-05 | main 19ec212(rebase 전 843edfb)로 새로 깐 프로젝트의 실제 Claude 세션에서 라벨·hook·첫 임무·보고 도착 확인, 시험 저장소 정리. [기록](../progress/2026-12-18T20-49-47+0900--py-port.md) |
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

## 미확정 사항

- PY-01~05: Linux 실행과, 새 설치에서 실제 Orchestrator가 보고를 처리하는 단계는 미확인이다. 원격 push는 사용자 승인 뒤에 한다.
- PY-05에서 셸 판과 일부러 다르게 둔 곳 3가지는 [기록](../progress/2026-12-18T19-24-04+0900--py-port.md)에 있다. 셸 판과 똑같이 되돌릴지는 사용자가 정할 수 있다.
- 이 저장소가 쓰는 `.agents/` 사본(ead5e74)은 이식 전 판이다. `harness sync`로 새 판을 받을지는 사용자가 정한다.
- RA-FIX-E: `HERDR_HEAVY_MEM_MAX` 기본값 50%를 낮출지는 사용자 결정이 필요하다(root-auth 사고는 상한에 닿기 전에 기계 전체 메모리가 바닥났다).
- RA-FIX-F: 무관한 Orchestrator 줄이 작업 ID를 언급해도 전달로 센다. `알림: <ID>` 꼴만 셀지는 사용자 결정이 필요하다. 보고 장부의 본문이 300자에서 잘려 그 뒤의 작업 ID는 못 본다(root-auth Orchestrator 줄 39개 중 38개가 잘려 있다).
- fix/root-auth 전체는 macOS bash 3.2에서만 돌렸다. Linux bash 5에서는 미확인이다.
- 유료 계정 quota 소진은 미확인이다. KMS U-02 재개는 기존 프로젝트 경로에서 처리한다.
