# 상태판

갱신: 2026-12-23T15:35:00+09:00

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
| RA-FIX-I | root-auth 결정 | 단일 세션(fix/ra-decisions) | 원격 main 반영(f7bf61e) | 없음 | f7bf61e. sync가 옛 하네스 판 그대로인 `herdr-verifier.md`를 새 판으로 바꿈(임시 프로젝트, 절대·상대 경로), 사용자 수정은 그대로. 독립 리뷰 승인 |
| RA-FIX-J | root-auth 결정 | 단일 세션(fix/ra-decisions) | 원격 main 반영(0903210) | 없음 | ecc2e9e·0903210. 대기 안내 3.5초에 4줄 → 1줄(독립 리뷰 승인). 시작 가드 안내 6초에 3줄 → 1줄은 리뷰 뒤에 쓴 코드라 리뷰와 smoke 검사가 없고 재현 스크립트로만 확인했다 |
| RA-FIX-K | root-auth 결정 | 단일 세션(fix/ra-decisions) | 원격 main 반영(de1ad1b) | 없음 | de1ad1b. 검증 요청 안내에 대기열 건수, 시작 전 요청은 지금 설정의 모델·effort를 따름. 독립 리뷰 승인(모델 갱신은 리뷰어가 실행하지 못해 코드 읽기와 smoke로만 확인) |
| RA-FIX-L | root-auth 결정 | 단일 세션(fix/ra-decisions) | 원격 main 반영(b35af0a) | 없음 | b35af0a. 본문에서 `[병합]`·`[배정]`을 언급만 한 글이 받은 지시 장부에 남지 않음. 실제 지시 원문 272건 중 271건이 전과 같고 1건은 헛줄. 독립 리뷰에서 진짜 지시를 놓치는 경우 없음 |
| RA-DOC-2 | root-auth 결정 | 단일 세션(fix/ra-decisions) | 원격 main 반영(7f454bc) | 없음 | 1ade269·b4a587b·7f454bc. 커밋 없는 작업의 끝 보고, 기계가 다를 때의 보고 길, `[병합완료]` 전 커밋을 어겼을 때. 독립 리뷰가 실행으로 확인한 것은 "끈 뒤에 종료 보고" 한 문장이다. 병합 문장과 7f454bc는 리뷰 뒤에 썼고, README의 다른 기계 절차는 사실 확인을 받지 않았다. 전체 smoke 979/0은 b4a587b 기준이고 그 뒤로는 지침·상태 문서만 바뀌었다(smoke의 글 패턴 647개 대조, 달라진 것 0) |
| REFACTOR-01 | 리팩터링 | 단일 세션(refactor/clean-code) | 원격 main 반영(d904786) | 없음 | 9348c1d 위 커밋 139개(병합 커밋 제외), 검사한 커밋 56872a8. 전체 smoke 1014/0(단독 실행). 구현과 따로 띄운 리뷰어 여덟이 리팩터링 전 판과 견줘 찾은 차이는 되돌리거나 문서에 적었다. Python 3.9와 macOS, 실제 herdr 세션에서는 미확인(이 기계는 Linux·Python 3.14, 3.9는 문법 검사만). [리뷰와 남은 결함](../reviews/2026-12-19-refactor-review.md) |
| OPS-1220 | 운영 개선 | 단일 세션 | 완료(2026-12-20 원격 main 반영. 이 저장소·zip-viewer·uni-auth에 2e8bb60 sync, 로컬 커밋) | 없음 | 무관한 배정 막기(`HERDR_ASSIGN_GATE`), 모델 한도 시 하위 모델 전환, 뒤에서 띄운 세션의 색, 하네스 오류 기록 지침. 실제 Claude Code 2.1.353·Codex 세션에서 정리·반려·붙어 온 메시지·모델 전환을 확인. 실제 Fable 한도 오류가 났을 때의 전환은 미확인(기록된 오류 문구로만 시험). 검사한 커밋 a5a8efd, 전체 smoke 통과 1019, 실패 0. 독립 리뷰 2회(지적 반영). 한 입력으로 묶여 온 메시지를 나누는 것은 단위 테스트와 흉내 화면으로만 확인. sync한 세 프로젝트의 `harness.env` 모델 설명은 고쳤다. 남은 결함(낮음): `herdr_lib.lock`은 잠금의 상위 폴더가 사라지면 끝없이 기다린다(시험이 임시 폴더를 지운 뒤 남은 `herdr-requeue` 2개로 확인. 실제 handoff 폴더는 지우지 않아 운영 영향은 없을 것으로 추론) |
| HS-01 | 하네스 사본 갱신 | worker-1·t4g | 완료(커밋 없음) | 없음 | `bin/harness sync`로 `.agents` 사본 ead5e74 → ce227e8. 바뀐 23개(bin 15, hooks 8)는 모두 `.gitignore`의 설치 산출물이라 커밋할 변경이 없다. 감시자 pid 40270(셸 판) → 60115(Python 판). 사용자 파일 해시 그대로. herdr-check는 ce227e8의 12-18 PASS 기록을 다시 씀 |
| HS-PUSH-2 | 원격 맞추기 | worker-1·t4g | 완료(원격 main 3ee5477) | HS-01 | 7972304를 origin/main 29b02b8 위로 rebase해 987748d(되돌리기 브랜치 `pre-rebase-7972304`). `.agents` 사본 ce227e8 → 987748d, 감시자 60115 → 66039. 987748d 전체 smoke 통과 1009·실패 3(bash-guard 절, 원인은 SMOKE-MAC-01)이라 push하지 않음. 사용자 결정 A(12-22 13:38): SMOKE-MAC-01 병합 뒤 상태 커밋과 함께 일반 push |
| SMOKE-MAC-01 | OS 호환 | worker-1·t4g | 완료(원격 main 3ee5477) | HS-PUSH-2 | 두 OS에서 실제로 깨진 곳 둘을 고침: `tests/smoke.sh` `fixed()` 기본값(bash 3.2.57에서 `{\}`가 됨), `tests/test_model_step_down.py` `wait_sent()`(macOS에서 간헐 실패하던 경쟁 조건). core·bin 변경 없음. 1536d23에서 macOS 전체 smoke 통과 1012·실패 0(811초), Ubuntu 24.04 컨테이너 통과 1017·실패 0(614초), 독립 검증 3번째 PASS. 미확인: Ubuntu의 systemd 경로·실제 herdr/hc 세션, x86_64와 24.04 밖의 판. main 위로 rebase해 3ee5477로 병합(패치 동일), 3ee5477 macOS 전체 smoke 통과 1012·실패 0(810초). 12-22 15:08 일반 push `29b02b8..3ee5477` |
| LIB-01 | 공통 지침 | worker-1·t4g | 완료(원격 main 02ae26b) | 없음 | `core/AGENTS.core.md:13`에 "라이브러리" 한 줄(확인 줄 아래, 도구 이름 없음). 02ae26b macOS 전체 smoke 통과 1012·실패 0(861초). 문서만 바꿔 독립 검증 없음, Ubuntu 미실행. 12-22 15:26 일반 push `3ee5477..02ae26b`. 이 저장소 `.agents` 사본 987748d → 02ae26b, `AGENTS.md` 표시 블록 한 줄은 HARNESS-SYNC a14bd36(12-22 15:29 상태 커밋과 함께 일반 push `02ae26b..e72eeb5`, 사용자 결정대로 smoke는 다시 돌리지 않음) |
| INTENT-01 | 의도 문서 | worker-1·t4g | 완료(원격 main 8fa57cb) | 없음 | 사용자가 승인한 수정안(12-22 15:28)으로 `intent.md`를 바꿈: 목적에 고도화, Ubuntu·macOS 지원, 복잡한 로직은 Python, push는 승인한 작업에 한해 일반 push, 끝난 복구 작업의 일회성 내용 삭제. 문서 한 파일. 12-22 15:39 사용자 승인으로 일반 push `e72eeb5..8fa57cb`(smoke 생략) |
| SMOKE-PY-01 | smoke-py | worker-1·t4g | 완료(원격 main b6f4297) | 없음 | bash-guard 3개 절을 `tests/test_bash_guard.py`로 옮기고 `smoke.sh`의 `py_tests`가 unittest 시험 하나를 검사 하나로 센다. 항목 수 40 → 40, 뮤테이션 17가지에서 옛·새 실패 항목 일치, 느슨해진 항목 없음(워커 보고, 독립 검증 PASS). macOS 전체 smoke 통과 1012·실패 0(818초), Ubuntu 24.04 컨테이너 통과 1017·실패 0(616초). 12-22 16:11 일반 push `8fa57cb..b6f4297`. [기록](../progress/2026-12-22T15-34-51+0900--smoke-python-port.md) |
| SMOKE-PY-02 | smoke-py | worker-1·t4g | 완료(원격 main 37ec4ce) | SMOKE-PY-01 | 잠금·되풀이 오류 세기·role-guard 절을 `tests/test_lock.py`·`test_usage_errors.py`·`test_role_guard.py`로 옮기고 `py_tests`의 실패 줄 줄바꿈을 고침. 항목 수 31 → 31(15·4·12), 뮤테이션 30가지 중 28가지 옛·새 일치, 2가지는 옛 절의 연쇄 실패(독립 검증이 확인). macOS 전체 smoke 통과 1012·실패 0(827초), Ubuntu 24.04 컨테이너 통과 1017·실패 0(616초), 독립 검증 PASS. 12-22 16:54 일반 push `b6f4297..37ec4ce`. [기록](../progress/2026-12-22T16-25-09+0900--smoke-python-port.md) |
| SMOKE-PY-03 | smoke-py | worker-1·t4g | 완료(원격 main b791d7f) | SMOKE-PY-02 | 넓은 패턴 kill 막기·소프트 신호·compact 복구 절을 `tests/test_guard_kill.py`·`test_context_signal.py`·`test_compact_recovery.py`로 옮기고 설치본 고르는 코드를 `tests/installed_project.py`로 뺌. 항목 수 48 → 48(21·13·14), 뮤테이션 54가지 중 51가지 옛·새 일치(1가지는 옛 절의 연쇄 실패, 2가지는 늘 참이던 옛 검사를 새 시험이 잡음). macOS 전체 smoke 통과 1012·실패 0(824초), Ubuntu 24.04 컨테이너 통과 1017·실패 0(621초), 독립 검증 PASS. 12-22 19:03 일반 push `37ec4ce..b791d7f`. [기록](../progress/2026-12-22T17-08-30+0900--smoke-python-port.md) |
| SMOKE-PY-04 | smoke-py | worker-1·t4g | 완료(원격 main bf54b34) | SMOKE-PY-03 | 설치기 묶음 여덟 절(sync의 프로젝트 내용 보존·새 설정 칸·어긋난 표시·판 번호·설명 묶음·hook 합침, 기존 프로젝트 보호, 프로젝트 지침 장치)을 `tests/test_harness_sync.py`·`test_existing_project.py`·`test_project_guides.py`로 옮기고 `tests/installed_project.py`에 도우미를 더함. "설치" 절과 뒤 절이 받는 `$P` 준비는 셸에 남김. 항목 수 63 → 63(4·6·2·2·1·9·12·27), 뮤테이션 80가지 중 72가지 옛·새 일치(8가지는 새 시험만 더 잡음, 옛 검사만 잡은 것 0. 워커 보고). 독립 검증 1번째(17dede3) ISSUES(새 시험 3개가 옛 검사보다 좁음) → bf54b34에서 고쳐 2번째 PASS. macOS 전체 smoke 통과 1012·실패 0(836초), Ubuntu 24.04 컨테이너 통과 1017·실패 0(647초). 12-22 20:52 일반 push `b791d7f..bf54b34`. [기록](../progress/2026-12-22T19-22-00+0900--smoke-python-port.md) |
| SMOKE-PY-05 | smoke-py | worker-1·t4g | 완료(원격 main a0d0fa2) | SMOKE-PY-04 | 설치기 주변 일곱 절(sync --adopt, .claude 겹침, herdr-detach, 다른 저장소 관문, 하네스 고장 보고함, herdr-timeout, 캐시 정리의 인자)을 `tests/test_sync_adopt.py`·`test_claude_assets.py`·`test_herdr_detach.py`·`test_foreign_repo_gate.py`·`test_harness_inbox.py`·`test_herdr_timeout.py`·`test_clean_arguments.py`로 옮김(남긴 절 없음). 항목 수 55 → 55(18·9·3·16·4·4·1), 뮤테이션 macOS 75가지에서 옛 검사만 잡은 고장 0(53 일치, 8은 옛 절의 연쇄 실패, 14는 새 시험만 더 잡음. 워커 보고). 독립 검증 PASS(1번째). macOS 전체 smoke 통과 1012·실패 0, Ubuntu 24.04 컨테이너 통과 1017·실패 0(681초). 12-22 22:05 일반 push `bf54b34..a0d0fa2`. [기록](../progress/2026-12-22T21-45-00+0900--smoke-python-port.md) |
| SMOKE-PY-06 | smoke-py | worker-1·t4g | 완료(원격 main 288ffc1) | SMOKE-PY-05 | 여덟 절(사용량 기록과 집계, 흐름 측정, 워커 정원, 실행기, Codex·Claude Orchestrator 기본 모델, 문서, 작업별 호출 계약)을 `tests/test_usage_ledger.py`·`test_flow_report.py`·`test_worker_quota.py`·`test_session_launcher.py`·`test_codex_limit.py`·`test_claude_limit.py`·`test_role_guides.py`·`test_call_contract.py`로 옮김(남긴 절 없음). 가짜 hc는 `tests/fakes/hc` 한 벌을 셸과 Python이 함께 씀. 항목 수 121 = 121(26·10·7·40·15·10·10·3, Ubuntu는 herdr가 없어 마지막이 2). 뮤테이션 macOS 117가지에서 옛 검사만 잡는 고장 0(옛=새 90, 새 시험만 26, 옛 절의 연쇄 실패 1. 워커 보고). 독립 검증 1번째(1e43782) ISSUES 3건 → e9fa691에서 고쳐 2번째(288ffc1) PASS. macOS 전체 smoke 통과 1012·실패 0(905초), Ubuntu 24.04 컨테이너 통과 1017·실패 0. 호출 계약 절은 옛 검사와 같이 실제 hc·herdr의 조회 호출 9개를 부름. 가짜 HOME의 flow 장부·codex 기록 하나는 뒤 절이 읽지 않아 남기지 않음(수용). 12-23 00:58 일반 push `a0d0fa2..288ffc1`. [기록](../progress/2026-12-22T23-35-23+0900--smoke-python-port.md) |
| SMOKE-PY-07 | smoke-py | worker-1·t4g | 완료(원격 main 933a06c) | SMOKE-PY-06 | 여덟 절(검사 결과 이어받기, 공용 검사 대기열, 가벼운 검사와 무거운 검사, 뒤에서 도는 검사와 쌓기, 경량 작업, 영향 검사와 병합 뒤 전체 검사, 보고 대상이 둘일 때, 셸 코드의 한글 두 절)을 `tests/test_check_inherit.py`·`test_heavy_queue.py`·`test_check_stages.py`·`test_background_check.py`·`test_light_work.py`·`test_affected_check.py`·`test_report_target.py`·`test_korean_in_shell.py`로 옮김(남긴 절 없음). `tests/installed_project.py`에 CheckCase·기다리는 도우미 추가, 가짜 `tests/fakes/hc-two-orchestrators`. `tests/smoke.sh` 2,672 → 2,407줄. 항목 수 76 = 76(11·26·7·8·11·10·1·2, 두 OS 같음). 뮤테이션 macOS 104가지를 새 시험이 모두 잡음(옛=새 78, 번짐을 끊으면 같음 3, 새 시험만 23). Ubuntu 24가지(옛=새 17, 새 시험만 5, 번짐 1, 옛 시간 항목의 흔들림 1). 워커 기록, 2번째 검증이 수를 대조. 독립 검증 1번째(13b58dd) ISSUES 4건(옛 검사만 잡는 고장) → 28b1852에서 고치고, core/bin 세 명령의 기계적 변형 1,782개를 훑어 여섯 가지를 더 고침 → 2번째(933a06c) PASS. 마지막 코드 커밋 dce77ae에서 macOS 전체 smoke 통과 1012·실패 0, Ubuntu 24.04 컨테이너 통과 1017·실패 0. 미확인: `timeout` 명령이 없는 macOS에서는 이어받기 절이 옛 10·새 11개(이 기계로는 못 잼). 12-23 08:52 일반 push `288ffc1..933a06c`. [기록](../progress/2026-12-23T03-05-35+0900--smoke-python-port.md) |
| SMOKE-PY-08 | smoke-py | worker-1·t4g | 완료(원격 main 6ef9975) | SMOKE-PY-07 | 보고 사슬 네 절(보고와 보고 누락 방지, 검사 관문, 읽는 쪽이 먼저 닫은 출력 파이프, 받은 지시와 판정 기록)을 `tests/test_turn_report.py`·`test_report_delivery.py`·`test_clear_waits.py`·`test_edit_check.py`·`test_check_gate.py`·`test_closed_output.py`·`test_received_orders.py`로 옮김(남긴 절·항목 없음). 가짜 `tests/fakes/hc-nobody`·`hc-commander`·`hc-clearing` 추가. `tests/smoke.sh` 2,407 → 2,115줄. 항목 수 92 = 92(42·28·13·9, 두 OS 같음. 워커 기록). 뮤테이션 83가지를 두 OS에서 새 시험이 모두 잡음(macOS/Ubuntu 옛=새 61/62, 새 시험만 20/19, 번짐 2/2). 변형 훑기 2,098개(옛이 잡은 885개 가운데 옛만 1개와 항목 단위 구멍 5개를 고침), 정리의 문장마다 지연을 넣은 418개에서 옛만 0(14개는 옛 절이 도구 한도 안에 끝나지 않아 비교 못 함). 워커 기록. 독립 검증 1번째(a0ef32c) ISSUES(`herdr-clear` 시간 상한을 `/clear`를 친 뒤만 잼) → 4ae0da5·16d9e44에서 고쳐 2번째(6ef9975) PASS. 마지막 코드 커밋 16d9e44에서 macOS 전체 smoke 통과 1012·실패 0, Ubuntu 24.04 컨테이너 통과 1017·실패 0. 한계: 정리 시험은 시간이 모자라면 120초 안에서 다시 봐서, 가끔만 늦는 고장은 옛 검사보다 덜 잡힐 수 있다. 12-23 15:25 일반 push `933a06c..6ef9975`. [기록](../progress/2026-12-23T11-28-51+0900--smoke-python-port.md) |
| SMOKE-PY-09 | smoke-py | worker-1·t4g | 진행 | SMOKE-PY-08 | 병합 방식 절(HERDR_MERGE_MODE: auto·approve·user, 1963행~ 끝의 단위 시험 줄 앞까지. 역할 경계 측정 항목 포함) 이식 |

## 대기

| 작업 ID | 기다리는 것 | 시작 | 풀릴 조건 | 만료 | 만료 시 |
| --- | --- | --- | --- | --- | --- |
| SMOKE-PY-09 | 세션: worker-1(t4g) 구현·변형 훑기·두 OS 전체 smoke·독립 검증 | 12-23 15:40 | SMOKE-PY-09 `[완료]` | 12-23 21:00 (예측 5시간 20분: 8단계가 네 절 92항목에 배정 08:53부터 [완료] 15:25까지 6시간 32분이었다. 이번은 한 절이고 검증 두 번을 잡는다) | `hc read t4g`로 진행 확인 뒤 만료 다시 예측 |

## 후속 제안(배정하지 않음)

- `core/bin/herdr-timeout:72`의 `os.setpgid(0, 0)`이 macOS에서 드물게 PermissionError로 죽는다(SMOKE-PY-05 워커가 부하를 걸어 1,778번 중 2번 재현). 전체 smoke가 드물게 거짓 실패할 수 있다. 12-22 22:07 Commander에 알림. SMOKE-PY-08 워커가 동시 16개 3,000번 중 4번 다시 재현했다(원인이 부모·자식 경합이라는 것은 추론). 옮긴 시험이 이 명령을 34번 더 불러 macOS 전체 smoke가 거짓 실패할 기회가 늘었다. 12-23 15:30 Commander에 "먼저 고친다"를 추천으로 알림(core 변경이라 사용자 승인 필요).
- `core/bin/herdr-check:352`가 `herdr-check-files`를 실행할 수 없으면 안내 대신 Traceback을 낸다(같은 알림).
- 시험 쪽: `test_herdr_detach`의 "입력은 비움"은 시험의 표준 입력이 이미 비어 있으면 잡지 못한다. `test_herdr_timeout`은 앞에서 도는 sleep을 보지 않는다(SMOKE-PY-05 독립 검증의 막지 않는 제안). `test_no_project_guide`는 함께 쓰는 설치본의 instructions.md를 옮겼다 되돌린다(SMOKE-PY-03).

## 알림 요청

| 작업 ID 또는 조건 | 요청 시각 | 풀릴 조건 |
| --- | --- | --- |
| SMOKE-PY 각 단계 | 2026-12-22 13:52 | 단계마다 병합·push 결과를 `[답변] 알림:`으로 보낸다. 범위가 커지거나 조건을 못 채우면 `[승인요청]` |

## 미확정 사항

- PY-01~05: Linux 실행과, 새 설치에서 실제 Orchestrator가 보고를 처리하는 단계는 미확인이다. 원격 push는 사용자 승인 뒤에 한다.
- PY-05에서 셸 판과 일부러 다르게 둔 곳 3가지는 유지한다(사용자 결정 2026-12-22). [기록](../progress/2026-12-18T19-24-04+0900--py-port.md)
- 이 저장소가 쓰는 `.agents/` 사본(f70169d)은 이식 전 판이다. `harness sync`로 새 판을 받을지는 사용자가 정한다.
- HS-01: 새 감시자(Python 판)가 실제로 Orchestrator를 재기동하거나 보고 누락을 알리는 동작은 미확인이다. sync 뒤 smoke는 새로 돌리지 않았다(사본이 core와 같고 ce227e8의 PASS 기록이 있다).
- RA-FIX-E 결정(2026-12-19, 사용자가 맡김): `HERDR_HEAVY_MEM_MAX` 기본값 50%는 바꾸지 않는다. 맞는 값은 기계마다 달라 사고 한 건으로 정할 수 없고, 기본값을 바꿔도 sync는 빠진 설정만 덧붙여 기존 프로젝트에 닿지 않는다. 실제 빈 곳(설정이 직접 부른 대기열에 먹히지 않음)은 RA-FIX-G로 고쳤고, 작은 기계는 고정값을 두라는 안내는 `templates/harness.env`에 있다.
- RA-FIX-F: 무관한 Orchestrator 줄이 작업 ID를 언급해도 전달로 센다. `알림: <ID>` 꼴만 셀지는 사용자 결정이 필요하다. 보고 장부의 본문이 300자에서 잘려 그 뒤의 작업 ID는 못 본다(root-auth Orchestrator 줄 39개 중 38개가 잘려 있다).
- RA-FIX-G: root-auth의 `HERDR_HEAVY_MEM_MAX=4G`는 직접 부른 `herdr-queue run`(뮤테이션)에 먹히지 않았다. sync 뒤에는 4G가 걸린다.
- 결정(2026-12-19): 커밋 없는 작업의 닫는 꼬리표는 두지 않는다. `[진행]`이 결과 보고이고, 그 워커를 끌 때는 끈 뒤에 종료 보고를 보낸다고 지침에 적었다(RA-DOC-2). 코드로 풀지 않은 이유: 메인 체크아웃에서는 커밋한 작업이 관문을 피하는 것을 막을 수 없었다. 워커를 재사용하다 나중에 끄면 종료 보고를 그때 다시 보내야 한다. 끄기 전에 보고하면 경고가 나는 것은 만든 장부로만 재현했고, root-auth가 이 경고를 실제로 받았다는 기록은 없다.
- 결정(2026-12-19): `[병합]`과 `[병합완료]` 사이 Orchestrator의 커밋을 hook으로 막지 않는다. root-auth의 위반은 세 번이고(모두 상태 문서 커밋) 피해는 되돌리려 한 것과 필요 없는 지시였다. hook을 만들어 독립 리뷰를 받았으나, 워커가 병합을 멈추고 다시 검증받는 흐름(이 기계 장부 161건 중 4건)에서 정당한 상태판 커밋이 12~23분 막혔고 이를 없애려면 장부로 추론하는 규칙 가지가 더 필요해 넣지 않았다. 만든 커밋은 로컬 브랜치 `keep/merge-window-hook`(e3d5245)에 남겼다. 헛막음을 알려진 한계로 두고 넣으려면 그 커밋을 가져온다. 대신 어겼을 때 되돌리거나 다시 지시하지 않는다고 지침에 적었다(RA-DOC-2).
- RA-FIX-K: codex로 검증할 실행이 앞서 대체로 만든 시작 전 요청의 모델을 건드리지 않는 조건은 smoke 검사가 없다.
- 검증자의 대기열 대기: root-auth가 겪은 것은 돌려보내기가 생기기 전 판의 "첫 멈춤이 바로 ERROR"였다. 지금 판에서 세 번째 멈춤이 ERROR로 닫힌 기록은 없다. 혼잡 안내는 넣었다(RA-FIX-K). 남은 것: 기다리던 `herdr-queue run`을 다시 부르면 순번을 잃는다(재현). Bash 시간 제한에 걸렸을 때 명령이 죽는지는 미확인이라 프롬프트의 "다시 불러 이어 기다린다"는 그대로 두었다. 검증자의 백그라운드 호출을 hook으로 거부하는 안과 대기 중 멈춤을 세지 않는 안은 근거가 없어 넣지 않았다.
- 결정(2026-12-19): 프로젝트가 하네스 원본과 다른 기계에서 돌면 보고는 프로젝트 저장소의 `docs/error/`에 손으로 정리해 커밋하고, 수정판 안내는 사용자가 전한다(README, RA-DOC-2). 보고함 파일을 저장소에 자동으로 복사하는 안은 넣지 않았다. 보고함 파일에는 hook 입력이 가림 없이 들어 비밀 값이 git에 오를 수 있다(가짜 토큰으로 재현).
- RA-FIX-G~L·RA-DOC·RA-DOC-2·SMOKE-FIX는 macOS에서만 확인했다. 새 판은 리눅스 미확인인 Python 이식 위에 있다.
- `herdr-clean`은 요청 파일이 잘렸거나 없으면 전처럼 지운다. 끝 코드 0에 모르는 답을 내는 경우의 시험은 없다.
- fix/root-auth 전체는 macOS bash 3.2에서만 돌렸다. Linux bash 5에서는 미확인이다.
- 유료 계정 quota 소진은 미확인이다. KMS U-02 재개는 기존 프로젝트 경로에서 처리한다.
