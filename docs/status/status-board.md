# 상태판

갱신: 2026-12-19T09:00:00+09:00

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
| RA-FIX-G | root-auth 결함 | 단일 세션(fix/queue-mem-max) | 원격 main 반영(a6d4909) | 없음 | a6d4909. 새로 깐 프로젝트에서 `herdr-queue run` 직접 호출 시 MemoryMax 50% → harness.env의 4G(systemd-run만 가짜), smoke 973/0, 독립 리뷰 2차 승인. 리눅스에서 상한이 걸리는지는 미확인 |
| RA-FIX-H | root-auth 결함 | 단일 세션(fix/queue-mem-max) | 원격 main 반영(ce007fe) | 없음 | ce007fe. hook 실패 세 경우에서 실행 중인 검증 worktree가 지워짐 → 남음, smoke 973/0, 독립 리뷰 승인 |
| RA-DOC | root-auth 결함 | 단일 세션(fix/ra-docs) | 원격 main 반영(0f47b53) | 없음 | f9b8833·0f47b53. 지침 네 군데(sync 범위, 경량 작업 정리, 뮤테이션 대기열, 검사 경로 옮기기). 독립 리뷰의 사실 확인 뒤 지적 반영 |
| SMOKE-FIX | py-port | 단일 세션(fix/queue-mem-max) | 원격 main 반영(4233412) | 없음 | 4233412. 이 기계의 main ce227e8은 smoke 960/1(`__pycache__` 검사), 고친 뒤 실패 0 |

## 대기

| 작업 ID | 기다리는 것 | 시작 | 풀릴 조건 | 만료 | 만료 시 |
| --- | --- | --- | --- | --- | --- |

## 미확정 사항

- PY-01~05: Linux 실행과, 새 설치에서 실제 Orchestrator가 보고를 처리하는 단계는 미확인이다. 원격 push는 사용자 승인 뒤에 한다.
- PY-05에서 셸 판과 일부러 다르게 둔 곳 3가지는 [기록](../progress/2026-12-18T19-24-04+0900--py-port.md)에 있다. 셸 판과 똑같이 되돌릴지는 사용자가 정할 수 있다.
- 이 저장소가 쓰는 `.agents/` 사본(ead5e74)은 이식 전 판이다. `harness sync`로 새 판을 받을지는 사용자가 정한다.
- RA-FIX-E: `HERDR_HEAVY_MEM_MAX` 기본값 50%를 낮출지는 사용자 결정이 필요하다(root-auth 사고는 상한에 닿기 전에 기계 전체 메모리가 바닥났다).
- RA-FIX-F: 무관한 Orchestrator 줄이 작업 ID를 언급해도 전달로 센다. `알림: <ID>` 꼴만 셀지는 사용자 결정이 필요하다. 보고 장부의 본문이 300자에서 잘려 그 뒤의 작업 ID는 못 본다(root-auth Orchestrator 줄 39개 중 38개가 잘려 있다).
- RA-FIX-G: root-auth의 `HERDR_HEAVY_MEM_MAX=4G`는 직접 부른 `herdr-queue run`(뮤테이션)에 먹히지 않았다. 기본값 50%를 낮출지(RA-FIX-E)는 이 사실을 놓고 다시 정한다.
- 커밋 없는 작업은 `[진행]`으로 끝내라고 하는데(`herdr-report`가 커밋 없는 `[완료]`를 막는다) `[진행]`은 닫는 보고가 아니라, 그 뒤 워커를 끄면 세션 종료 경고가 난다(root-auth decisions 311·373행, 실제 장부로는 미확인). 커밋 없는 작업의 닫는 보고를 둘지는 사용자 결정이 필요하다.
- `[병합]`과 `[병합완료]` 사이 Orchestrator의 main 커밋은 글 규칙으로만 막는다(root-auth에서 두 번 어김). hook으로 막을지는 사용자 결정이 필요하다.
- 검증 모델 설정을 바꿔도 시작 전 검증 요청은 옛 모델로 다시 안내된다(상태 표 S-E대로). 옛 하네스 판 `herdr-verifier.md`는 sync가 사용자 수정으로 보고 갱신하지 않는다. 둘 다 재현했고 고치지 않았다.
- 검증자가 긴 대기열에서 기다리다 멈추는 고장은 남아 있다. 돌려보내기는 두 번뿐이라 세 번째 멈춤은 ERROR로 닫히고, 검증을 요청할 때 대기열이 붐빈다는 안내도 없다(root-auth 12-05 보고가 바란 것, 코드 읽기로만 확인).
- root-auth는 다른 기계(`/home/rcmis`)에서 돈다. 그쪽 `herdr-harness-report` 보고는 이 기계의 보고함에 닿지 않아, 지금은 저장소의 `docs/error/`로만 전해진다. 기계가 다를 때의 보고 통로는 정하지 않았다.
- RA-FIX-G·H·RA-DOC·SMOKE-FIX는 macOS에서만 확인했다. 새 판은 리눅스 미확인인 Python 이식 위에 있다.
- `herdr-clean`은 요청 파일이 잘렸거나 없으면 전처럼 지운다. 끝 코드 0에 모르는 답을 내는 경우의 시험은 없다.
- fix/root-auth 전체는 macOS bash 3.2에서만 돌렸다. Linux bash 5에서는 미확인이다.
- 유료 계정 quota 소진은 미확인이다. KMS U-02 재개는 기존 프로젝트 경로에서 처리한다.
