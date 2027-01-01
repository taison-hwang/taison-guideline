# 작업 계획

갱신: 2027-01-01T03:11:01+09:00

## 시작 계약: PR 리뷰 절차 추가 (2026-12-27T02:40:00+09:00)

- 목표(사용자 2026-12-27 02:34, Commander 전달): 작업이 끝나면 PR을 올리고, 리뷰 에이전트(Codex GPT-6.3 Astra / medium, 사용자 확정)가 PR을 리뷰한다. 지적을 고쳐 다시 올리고, 통과하면 PR을 승인한다. 통과하지 못하면 반려하고 리뷰 내용으로 다시 작업한다. 이 절차를 하네스(`core/`)에 더한다.
- 적용 범위(사용자 추가 요청 12-27 02:36): 모든 작업(문서·경량 포함)이 끝나면 PR을 올리고, PR 에이전트가 approve·reject한다. 사용자 추가 승인(12-27 02:38): 승인된 PR은 에이전트가 병합 전 최종 검토를 한 뒤 자동으로 병합한다. reject나 필수 검증 미통과면 병합하지 않고 지적을 작성 세션에 돌려준다. 상태 문서도 예외로 두지 않는다: 절차가 켜진 프로젝트에서는 모든 변경이 검토된 PR로 main에 들어가고, 상태 문서는 관련 작업 PR에 싣는다(Commander 12-27 02:39). 기존 장치와의 모순 12가지와 대응은 `~/.claude/herdr/handoff/myharness/pr-review-conflicts-2026-12-27.md`.
- 완료 조건:
  1. 이 절차는 설정으로 켠다. 켜지 않은 프로젝트는 `[완료]`·`[병합]`·`[병합완료]`·`[병합대기]`의 동작과 끝 코드가 지금과 같다(기존 시험이 그대로 통과).
  2. 켠 프로젝트에서 워커가 작업 브랜치를 올리고 PR을 만든 뒤 리뷰를 부르면, 리뷰 에이전트가 설정한 도구·모델·effort(기본 codex·`gpt-6.3-astra`·medium)로 뜬다. 하네스는 다른 모델·effort로 낮추지 않는다. 그 모델을 쓸 수 없으면 리뷰는 오류로 끝나고 PR은 승인되지 않는다.
  3. 리뷰 판정이 통과면 PR에 승인이 남고, 통과가 아니면 변경 요청(반려)과 지적이 PR에 남는다. 판정·PR 번호·head SHA·도구·모델·effort가 장부에 남는다.
  4. 반려된 PR은 워커가 지적을 고쳐 같은 PR에 올리고 다시 리뷰받는다. 회차 상한을 넘으면 `[차단]`으로 올라온다. 승인 뒤 head가 바뀌면 그 승인은 쓰지 않는다.
  5. 병합 전 최종 검토: 병합할 PR head SHA에 리뷰 승인, 검사 PASS, (대상이면) 같은 패치의 독립 검증 PASS가 모두 맞을 때만 에이전트가 PR을 병합한다. 리뷰 뒤 새 커밋이 생겨 SHA가 다르면 병합하지 않고 다시 리뷰받게 한다. 패치가 같은지는 기존 장치(`git patch-id`, 판정·검사 장부)로 본다. 병합은 그 SHA에만 걸리게 부르고(강제 push·검증 우회 없음), 병합 뒤 `[병합완료]` 관문은 지금처럼 그 SHA가 기본 브랜치에 들어갔는지 본다. 리뷰 승인 없이는 닫는 보고를 관문이 받지 않는다.
  6. 기존 독립 검증과의 관계는 사용자 결정 2에 따른다(추천: 둘 다, 코드·시험 변경은 독립 검증 PASS 뒤에 PR 리뷰로 간다). 승인·반려는 리뷰 실행 명령만 하고, 워커·Orchestrator가 `gh`로 직접 승인·병합하는 것은 가드가 막는다.
  7. 실제 사용 경로: 실제 `codex`로 `gpt-6.3-astra`/medium 리뷰가 한 번 돌고, 실제 `gh`로 PR 생성·리뷰 남기기가 한 번 돈 출력이 있다(실제 PR을 어디에 만들지는 사용자 결정 4).
  8. macOS와 Ubuntu 전체 smoke 실패 0, 독립 검증 PASS. 이 구현은 실제 PR로 올려 새 절차(리뷰·승인·병합 전 최종 검토·자동 병합)로 main에 넣는다. 그 뒤 이 저장소의 `.agents` 사본을 sync하고 `harness.env`에서 PR 방식을 켠다.
- 허용 범위: `core/bin`, `core/hooks`, `core/skills`·`core/AGENTS.core.md`의 해당 절, `templates/harness.env`, `docs/policy`, `README.md`, `tests/`, `docs/service-plan`, 이 작업의 `docs/progress`. 기존 판정·횟수 기록 형식은 칸을 끝에 더하는 것만 한다. 다른 세션의 브랜치 `fix/guard-writes`·`fix/detach-scope`와 그 worktree, 기존 사용자 변경은 건드리지 않는다. 사용자 결정 4 전에는 원격에 쓰지 않는다(push, PR 생성·댓글·승인·병합 모두).
- 권한 범위(이번 요청이 준 것): 이 절차를 하네스 원본에 구현하고 로컬에서 검증하는 것. 절차가 켜진 프로젝트에서 작업 브랜치 push·PR 생성·에이전트의 승인·반려·자동 병합(12-27 02:38 승인). 주지 않은 것: 강제 push, 검증 우회, 다른 프로젝트로의 전달, 이 구현 작업 자체의 원격 push와 실제 PR 시험 위치(결정 4), 이 저장소 `harness.env`에서 절차 켜기와 `.agents` sync.
- 탈출 조건: 사용자 결정 1~4 없이는 정할 수 없는 동작에 닿거나, 기존 방식의 동작을 바꿔야 하거나, 실제 모델 ID가 받아들여지지 않으면 멈추고 보고한다.
- 사용자 결정(Commander 12-27 02:39 전달): 결정 2 = 기존 독립 검증 PASS 관문을 유지하고 PR 리뷰를 더한다. 결정 3 = 빈 값의 뜻은 바꾸지 않고 새 PR 방식을 더해 새 프로젝트의 기본값으로 두며, 이 프로젝트에는 적용한다(다른 프로젝트의 sync·설정 변경은 범위 밖). 승인 뒤 병합은 에이전트가 한다. 이 구현의 실제 PR은 요청 범위 안이다. 회차 상한 같은 새 제한은 늘리지 않고 기존 장치(`HERDR_VERIFY_MAX_ROUNDS`, 재배정 2번·재계획)를 다시 쓴다. 사용자 지시(Commander 12-27 03:01): 전체 완료까지 자율 진행한다. 결정 1 = 실제 approve·request-changes를 유지하고, 이미 연결·설정된 별도 리뷰 계정이나 App이 있으면 비밀 값을 드러내지 않고 확인해 다시 쓴다. 없으면 그 인증 실행 단계만 막고 나머지를 모두 끝낸 뒤 부족한 권한과 연결 방법을 `[차단]`으로 보고한다(댓글 + 상태로 대신하지 않는다). 결정 4 = 이 구현의 실제 PR(생성·리뷰·병합)을 실제 사용 경로 확인에 쓴다. 계정 만들기, 비용, 다른 프로젝트 변경, 강제 push는 하지 않는다. 이 프로젝트 적용(설치 사본 sync와 `harness.env`의 방식 켜기)은 이 지시의 범위 안이다.

| 작업 ID | 묶음 | 내용 | 수용 기준 | 의존 | 바꿀 파일·모듈 |
| --- | --- | --- | --- | --- | --- |
| PRREV-01 | pr-review | 스펙과 실측(경량, 문서만): 지금 흐름 위에 PR 리뷰 절차를 얹는 스펙을 쓰고, 실제 codex의 `gpt-6.3-astra`/medium 호출과 `codex review`·`gh pr` 명령의 인자·출력을 실행으로 확인 | 스펙에 완료 조건 1~7의 동작이 선택지별로 적혀 있다. 실측 기록에 명령과 출력이 있다. 원격에 쓰지 않았다 | 없음 | `docs/service-plan/pr-review.md`(새 파일), `docs/service-plan/index.md`, `docs/progress` 새 기록 |
| PRREV-02 | pr-review | 구현(일반, 독립 검증): 설정·리뷰 실행·판정 장부·PR 승인과 반려·병합 전 최종 검토·자동 병합·관문·가드·지침 문서. 실제 승인·반려를 남기는 주체(결정 1)에 걸린 부분은 갈아 끼울 수 있게 나눠 둔다 | 완료 조건 1~6, 8 | PRREV-01(결정 1은 승인·반려를 실제로 남기는 단계만 막는다) | PRREV-01 스펙이 정한 파일 |
| PRREV-03 | pr-review | 구현 PR의 실제 경로: 026235e 일반 push, PR 생성, `herdr-review`의 실제 codex 리뷰, (반려면 수정·재리뷰), 승인, 병합 전 최종 검토, 병합, 메인 체크아웃 맞추기 | 완료 조건 7. 단계마다 실제 명령과 출력 | PRREV-02, 별도 리뷰 주체의 자격 증명(없으면 PR에 남기는 단계에서 `[차단]`) | 없음(원격의 브랜치와 PR) |
| PRREV-04 | pr-review | 이 프로젝트 적용(경량): `.agents` 사본 sync, `.agents/harness.env`에 `HERDR_MERGE_MODE=pr`과 PR 에이전트 칸, 상태 문서를 실어 새 절차의 PR로 병합 | 완료 조건 8의 뒷부분. sync 뒤 `.agents/bin`이 `core/bin`과 같다 | PRREV-03 병합 | `.agents/harness.env`, `docs/status` |

## 시작 계약: taffice-neo 하네스 반영 (2026-12-28T21:32:00+09:00)

- 목표(사용자 2026-12-28, Commander 전달 21:26): taffice-neo가 자기 사본에 더한 15항목과 새 제안 6개를 항목마다 검토해 받음·고쳐서 받음·받지 않음을 정하고, 받는 것을 원본에 넣는다. 급한 것은 가의 1~4. 판정: [항목별 판정](../progress/2026-12-28T21-31-00+0900--taffice-neo-upstream.md).
- 완료 조건: 판정에서 받기로 한 항목마다 (1) 새 설정이 비었거나 0일 때 c6e0572와 같게 움직임을 시험이 고정하고 (2) 켰을 때의 행동을 새 시험이 확인하고 (3) 결함 고침은 고치기 전 재현 출력이 있고 (4) 독립 검증 PASS 뒤 로컬 main에 들어간다. 로컬 main HEAD의 전체 `tests/smoke.sh` 실패 0. 사용자 결정 항목(CHK-SPEC 승인)은 결정대로 처리됐다. 12가·14는 받지 않는다(사용자 결정 2026-12-28 21:33). 사용자 승인 뒤 push하고 `~/.claude/herdr/handoff/taffice-neo/harness-update.md`를 쓴다.
- 허용 범위: `core/`, `templates/harness.env`, `README.md`·`docs/policy`·`docs/service-plan`의 해당 설명, `tests/`의 새 시험·가짜, `docs/progress`. taffice-neo 저장소는 읽기만. taffice-neo의 값·경로·언어 도구를 원본에 넣지 않는다. 무거운 시험은 공용 대기열로만 돌린다. 워커는 둘까지. `.agents/` 사본, SMOKE-PY 작업, 원격 push·sync·[하네스 수정판] 전달(사용자 승인 뒤)은 하지 않는다.
- 탈출 조건: 항목이 "비우면 지금과 같게"를 지킬 수 없거나, 결함이 재현되지 않거나(그 항목은 다시 판정), 재배정 2번과 재계획 뒤에도 통과하지 못하면 보고한다.

| 작업 ID | 묶음 | 내용 | 수용 기준 | 의존 | 바꿀 파일·모듈 |
| --- | --- | --- | --- | --- | --- |
| CHK-SPEC | chk | 가-1·2(묶음 검사, 검사 정책)의 스펙: 설정 이름, 기록 낱말, 관문이 통과로 보는 것, 프로젝트 명령과의 계약(문서) | 사용자 승인 | 없음 | `docs/service-plan` |
| CHK-03 | chk | 가-3 문서만·주석만, `!` 제외, 라-6 안내 | 완료 조건 | PERM-01 첫 [완료] | `core/bin/herdr-check`·`herdr-report`, 템플릿 |
| CHK-04 | chk | 가-4 실행별 임시 자리(새 설정 이름), 라-2 /tmp 쓰기 확인 | 완료 조건 | CHK-03 | `herdr-check`·`herdr-verify`·`herdr_lib.py`·`herdr-clean` |
| CHK-01 | chk | 가-1 묶음 검사 | 스펙의 수용 기준 | CHK-SPEC 승인, CHK-04 | `herdr-check`·`herdr-report`·`herdr-flow`, 스킬 문서 |
| CHK-02 | chk | 가-2 검사 정책 | 스펙의 수용 기준 | CHK-01 | 같음 |
| CHK-05 | chk | 나-5 병합 뒤 검사 하나만, 나-11 지워진 cwd | 완료 조건(재현 먼저) | CHK-02 | `herdr-report`·`herdr-detach`, `orchestrator.md` |
| CHK-07 | chk | 나-7 뒤 실행 보고 다시 보내기(전달 기록은 넣지 않음) | 완료 조건(재현 먼저) | CHK-05 | `herdr-report` |
| CHK-06 | chk | 나-6 앞 로그 남김, 라-4 대기 시간 기록. 덧붙임(Commander 12-28 23:03 전달, taffice-neo): 영향·좁은 검사 명령 안에서 `herdr-queue run`을 여러 번 부르면 대기 시간이 `HERDR_CHECK_TIMEOUT`에 들어가 코드와 무관하게 FAIL이 된다(taffice-neo f3434d243, 2시간 42분 대기 뒤 끊김). 원본에 같은 길이 있는지 재현 먼저, 있으면 대기 시간을 제한에서 빼는 것을 검토. CHK-01·02 배정문에도 이 길을 알린다. 근거(읽기만): `/home/revm/codejobs/projects/taffice-neo/docs/harness-errors/2026-12-28-repeated-stalls.md` ② 절 | 완료 조건 | CHK-07 | `herdr-check`·`herdr-report`·`herdr_lib.py` |
| WATCH-01 | perm-renotify | 라-1 워커의 비정상 종료를 Orchestrator에 알림 | 완료 조건(hc가 이미 알리는지 먼저 확인) | PERM-01 | `herdr-watch` 또는 `herdr-end-report` |
| VQ-01 | vq | 나-8 대기열이 움직이면 검증을 끊지 않음, 나-10 supersede 범위. 추가(Commander 12-28 23:46 전달, taffice-neo, 판정 미정): 독립 검증 서브에이전트가 무거운 시험을 검사 대기열 밖에서 직접 돌렸다(BATCH-1228 298771283, 원인은 그쪽 추정: '시험은 대기열 안에서만'이 검증자 지시문에 없음). 배정 때 원본의 검증 지시문·hook에 같은 자리가 있는지 먼저 확인하게 하고, 받음·고쳐서 받음·받지 않음을 정한다(후보: 검증 지시문에 규칙 넣기 또는 대기열 밖 실행 막기) | 완료 조건 | WATCH-01(같은 워커) | `herdr-verify`·`herdr-queue`·`verify-agent.py` |
| CLEAN-01 | vq | 라-3 끝난 세션 임시 폴더를 후보로 보여 주기만 | 완료 조건 | VQ-01, CHK-04(같은 파일) | `herdr-clean` |
| DOC-13 | doc | 다-13 고침 순환 규칙을 있는 규칙에 합침 | 문서 대조 | 없음(경량) | `core/skills`, `herdr-verify` 검증 지시문 |

## 시작 계약: 오래 뜬 권한 창 다시 알리기 (2026-12-28T21:20:00+09:00)

- 목표(사용자 2026-12-28): 세션의 권한 창이 오래 떠 있으면 하네스가 Orchestrator에 다시 알려 관문이 조용히 멈추지 않게 한다. 근거: [하네스 오류 기록](../harness-errors/2026-12-28T09-54-22+0900--verifier-agent-permission-prompt.md). 권한 창이 왜 떴는지(원인)는 다루지 않는다.
- 완료 조건: (1) 프로젝트 워커의 hc 상태가 권한 창(`kind=permission`·`state=blocked`)으로 정한 시간 넘게 이어지면 감시자가 Orchestrator에 알림을 보내고, 풀릴 때까지 정한 간격으로 다시 보낸다. (2) 정한 시간 안에 풀린 창, 권한 창이 아닌 상태, 간격이 지나지 않은 때에는 보내지 않는다. (3) Orchestrator가 없으면 사용자 알림으로 간다. (4) 받은 Orchestrator가 할 일이 역할 지침에 적혀 있다. (5) 이 기계(Ubuntu)의 전체 `tests/smoke.sh` 실패 0, 독립 검증 PASS 뒤 로컬 main 병합. (6) 실제 hc 터미널의 권한 창 상태에서 알림이 실제 Orchestrator 역할 터미널에 닿는 것을 확인하거나, 못 하면 미확인으로 적는다.
- 허용 범위: `core/`(감시자와 그 지침·스킬 문서), `templates/harness.env`, `README.md`·`docs/policy`의 해당 설명, `tests/`의 새 시험, 이 작업의 `docs/progress`. 권한 창을 하네스가 대신 누르지 않는다(승인도 거절도). `.agents/` 설치 사본, SMOKE-PY 작업(다른 기계에서 진행 중일 수 있음), 원격 push(사용자 승인 뒤), `harness sync`(사용자 승인 뒤)는 하지 않는다.
- 탈출 조건: hc가 권한 창 상태나 그 시작 시각을 감시자가 읽을 수 있는 꼴로 주지 않거나, 재배정 2번과 재계획 뒤에도 통과하지 못하면 근거와 함께 보고한다.

| 작업 ID | 묶음 | 내용 | 수용 기준 | 의존 | 바꿀 파일·모듈 |
| --- | --- | --- | --- | --- | --- |
| PERM-01 | perm-renotify | 감시자(`core/bin/herdr-watch`)에 살피는 것 하나 추가: 오래 뜬 권한 창을 Orchestrator에 알리고 다시 알림. 설정 칸, 역할 지침·메시지 표, 시험 | 완료 조건 전부(등급 일반, 독립 검증) | 없음 | `core/bin/herdr-watch`, `core/`의 스킬 문서, `templates/harness.env`, `README.md`, `tests/`의 새 시험·가짜, `docs/progress` |

## 시작 계약: smoke 점진적 Python 이식 (2026-12-22T15:30:00+09:00)

- 목표(사용자 2026-12-22): `tests/smoke.sh`(약 3,400줄)의 복잡한 시험 로직을 단계적으로 Python 시험으로 옮긴다. 한 번에 다 옮기지 않는다.
- 완료 조건(단계마다): 옮긴 절의 실행 항목 수가 같은 기계에서 옮기기 전과 같다. 옮기기 전 대상을 일부러 깨뜨린 뮤테이션마다 옛 셸 검사와 새 Python 시험이 같은 항목에서 실패한다. macOS(bash 3.2, `/usr/bin/python3` 3.9)와 Ubuntu(docker 컨테이너) 전체 smoke 실패 0. `herdr-check`의 전체 결과(`결과:` 줄)에 Python 시험이 들어간다. 독립 검증 PASS 뒤 로컬 main 병합, 이어서 원격 일반 push(모든 단계 사전 승인, 2026-12-22 13:52).
- 허용 범위: `tests/`와 이 작업의 `docs/progress` 기록. 옮긴 Python 시험은 옮기기 전 셸 시험이 부르던 대상과 같은 것을 부른다(설치본을 부르던 절은 설치본. 사용자 결정 2026-12-22 15:22). 시험을 지우거나 약하게 하지 않는다. `core/`·`bin/`의 동작은 바꾸지 않는다.
- 탈출 조건: 항목 수나 판정을 같게 유지할 수 없거나, 옮기려면 `core/`를 바꿔야 하거나, 범위가 계획보다 커지면 멈추고 `[승인요청]`으로 보고한다.
- 1단계 보고 때 제안: "시험을 새로 넣거나 크게 고칠 때는 Python으로 쓴다"를 프로젝트 지침에 넣을지.

| 작업 ID | 묶음 | 내용 | 수용 기준 | 의존 | 바꿀 파일·모듈 |
| --- | --- | --- | --- | --- | --- |
| SMOKE-PY-01(완료 b6f4297) | smoke-py | Python 시험 집계 기반(시험 수·실패 수를 `결과:` 줄에 더하고 실패 내용을 로그에 보임) + bash-guard 3개 절(`tests/smoke.sh` 3151~3215행, 검사 줄 35개, 대상 설치본 `$P/.agents/hooks/bash-guard.sh`) 이식 | 완료 조건 전부. 옮긴 절과 그 도우미(`guard`·`blocks`·`fixed`·`hguard`·`hblocks`)가 셸에 남지 않음 | 없음 | `tests/smoke.sh`, `tests/test_bash_guard.py`(새 파일) |
| SMOKE-PY-02(완료 37ec4ce) | smoke-py | role-guard(3263행~), 되풀이 오류 세기(3237행~), 잠금(176행~) 절 이식. 병합 방식 절이 쓰는 `rg`·`rblocks`는 그 절을 옮길 때까지 셸에 남김 | 완료 조건 전부 | SMOKE-PY-01 | `tests/smoke.sh`, 새 Python 시험 |
| SMOKE-PY-03(완료 b791d7f) | smoke-py | 넓은 패턴 kill 막기(2626행~, 검사 줄 21), 소프트 신호(478행~, 13), compact 복구(505행~, 14) 절 이식. 설치본을 고르는 코드(HERDR_TEST_PROJECT, 없으면 새로 깖)를 공용 시험 모듈로 뺌. 뒤 절이 쓰는 공용 준비(소프트 신호 절의 가짜 `HOME`, compact 복구 절의 `D`)는 셸에 남김 | 완료 조건 전부 | SMOKE-PY-02 | `tests/smoke.sh`, 새 Python 시험, 공용 시험 모듈 |
| SMOKE-PY-04(완료 bf54b34) | smoke-py | 설치기 묶음 이식: "갱신은 프로젝트 내용을 보존"(129행~)·"새 설정 칸은 sync가 끝에 추가"·"AGENTS.md 표시가 어긋나면…"·"하네스 판 번호"·"한 설명 묶음 아래…"·"이미 있는 hook 설정에는 빠진 hook만 합침"(~201행), "기존 프로젝트 보호"(223행~), "프로젝트 지침 장치"(243행~297행). "설치" 절은 뒤 절 모두의 준비라 셸에 남김. 뒤 절이 기대는 `$P`의 상태(설정 값 등)는 옮긴 뒤에도 같아야 함 | 완료 조건 전부 | SMOKE-PY-03 | `tests/smoke.sh`, 새 Python 시험 |
| SMOKE-PY-05(완료 a0d0fa2) | smoke-py | 설치기 주변 절 이식(행 번호는 bf54b34의 `tests/smoke.sh`): "프로젝트 고유 지침을 LLM으로 정리(sync --adopt)"(168행~), ".claude의 hook·스킬·에이전트 겹침과 실제 스킬 폴더"(228행~), "뒤 작업 떼기(herdr-detach)"(255행~), "다른 저장소에서는 이 프로젝트의 관문을 돌리지 않음"(281행~), "하네스 고장 보고함"(335행~), "timeout 명령이 없는 기계의 시간 제한(herdr-timeout)"(357행~), "캐시 정리의 인자"(374행~379행). 아직 없는 가짜 hc 공용 도우미가 있어야만 옮길 수 있는 절은 셸에 남기고 이유를 보고함. 뒤 절이 기대는 `$P`와 셸 변수는 옮긴 뒤에도 같아야 함 | 완료 조건 전부 | SMOKE-PY-04 | `tests/smoke.sh`, 새 Python 시험, `tests/installed_project.py` |
| SMOKE-PY-06(완료 288ffc1) | smoke-py | 가짜 hc에 가볍게 기대는 절 이식(행 번호는 a0d0fa2의 `tests/smoke.sh`): "사용량 기록과 집계"(493행~), "흐름 측정"(1896행~), "워커 정원"(1922행~), "실행기"(1949행~), "Codex Orchestrator 기본 Astra…"(1997행~), "Claude Orchestrator 기본 Fable/medium…"(2030행~2062행), "문서"(2712행~), "작업별 호출 계약"(2729행~2749행). 가짜 hc·가짜 도구가 필요하면 셸에 남은 절과 새 시험이 같은 한 벌을 쓰게 함(두 벌로 갈라지지 않게). 옮기기 어려운 절은 셸에 남기고 이유를 보고 | 완료 조건 전부 | SMOKE-PY-05 | `tests/smoke.sh`, 새 Python 시험, `tests/installed_project.py`, 가짜 hc 공용 파일 |
| SMOKE-PY-07(완료 933a06c) | smoke-py | 검사 계열과 작은 절 이식(행 번호는 288ffc1의 `tests/smoke.sh`): "검사 결과 이어받기"(495행~), "공용 검사 대기열"(533행~), "가벼운 검사와 무거운 검사"(600행~), "뒤에서 도는 검사와 쌓기"(633행~), "경량 작업"(664행~), "영향 검사와 병합 뒤 전체 검사"(709행~754행), "보고 대상이 둘일 때"(1818행~), "변수 이름 뒤에 한글이 붙지 않음"·"한글을 비교하는 awk는 LC_ALL=C"(156행~160행). 커밋 있는 임시 저장소와 뒤 실행을 기다리는 도우미는 이번 절에 필요한 만큼만 `tests/installed_project.py`에 더함. 보고 → 검사 관문 사슬을 통째로 옮겨야만 하는 절은 셸에 남기고 이유를 보고 | 완료 조건 전부 | SMOKE-PY-06 | `tests/smoke.sh`, 새 Python 시험, `tests/installed_project.py`, `tests/fakes/` |
| SMOKE-PY-08(완료 6ef9975) | smoke-py | 보고 사슬 이식(행 번호는 933a06c의 `tests/smoke.sh`): "보고와 보고 누락 방지"(183행~), "검사 관문"(333행~), "읽는 쪽이 먼저 닫은 출력 파이프"(398행~470행), "받은 지시와 판정 기록"(1538행~1563행). 독립 검증 전에 7단계의 변형 훑기 도구로 이 절이 부르는 `herdr-report`·`worker-turn` hook을 훑어 옛 검사만 잡는 변형을 0으로 만든다. 공용 대기열에 `--urgent`를 쓰지 않는다 | 완료 조건 전부 | SMOKE-PY-07 | `tests/smoke.sh`, 새 Python 시험, `tests/installed_project.py`, `tests/fakes/` |
| SMOKE-PY-09(완료 2552e8e) | smoke-py | 병합 방식 절 이식(행 번호는 6ef9975의 `tests/smoke.sh`): "병합 방식(HERDR_MERGE_MODE: auto·approve·user)"(1963행~, 끝의 "[S-H] 실패 이벤트" 줄 앞까지. role-guard 판정, 병합 보고 관문, 역할 경계 측정 항목 포함). 원격 역할의 임시 저장소 도우미는 이번 절에 필요한 만큼만 더함. 시간 한도 항목은 옛 검사와 같은 구간·같은 한도로 잼. 독립 검증 전에 변형 훑기 | 완료 조건 전부 | SMOKE-PY-08 | `tests/smoke.sh`, 새 Python 시험, `tests/installed_project.py`, `tests/fakes/` |
| SMOKE-PY-10(완료 c6eeae0) | smoke-py | 독립 검증 서브에이전트 절의 앞부분 이식(행 번호는 2552e8e의 `tests/smoke.sh`): 231행~599행(검사 57개. 기본 흐름·rebase 뒤 판정 재사용·ISSUES·경량·취소·검사 FAIL 뒤 검증·같은 보고의 중복 방지 H-07). 셸 안의 가짜 검증 도구(가짜 codex)를 `tests/fakes`로 꺼내 남은 셸 절과 함께 씀. 남는 뒷부분(600행~1223행)과 판정 보호 절이 받는 상태를 같게 유지. 훑기·뮤테이션 도구는 시험의 한도·값을 바꾸지 않고 커밋된 그대로 돌림 | 완료 조건 전부 | SMOKE-PY-09 | `tests/smoke.sh`, 새 Python 시험, `tests/installed_project.py`, `tests/fakes/` |
| SMOKE-PY-11(완료 a4355fd) | smoke-py | 독립 검증 서브에이전트 절의 가운데 부분 이식(행 번호는 c6eeae0의 `tests/smoke.sh`): 256행~496행(검사 45개. 판정 줄 없음·[배정] 원문 없음, 실행 시간 제한, 자손 회수, timeout 없는 기계, 앞 기록 자르기, 도구 한도·대체 도구·모델 한도, 디스크 가드, 검증 설정). 판정 보호 절(8개)은 뒷부분이 남긴 상태에 기대지 않으면 함께 옮겨도 됨. 8·9단계 시험의 "긴 한도를 넘겨도 다시 본다" 세 곳(`test_merge_mode` in_time, `test_clear_waits` assert_ends_within·assert_clears)을 10단계 VerifyCase처럼 고침. 컨테이너 자원 상한(메모리 2500m·pids 1500·동시 5개), 원문 옛 절과 견주기, 조건 빼기 변형, 부를 때의 상태 견주기, 훑기 예산 6시간 | 완료 조건 전부 | SMOKE-PY-10 | `tests/smoke.sh`, 새 Python 시험, `tests/installed_project.py`, `tests/fakes/`, `tests/test_merge_mode.py`·`tests/test_clear_waits.py`(그 세 곳만) |
| SMOKE-PY-12(완료 495e190) | smoke-py | 독립 검증 서브에이전트 절의 내장 Agent 부분 앞쪽 이식(행 번호는 a4355fd의 `tests/smoke.sh`): 264행~380행(11단계 워커가 센 수 28개. 내장 Agent 요청 만들기·hook·기록, [완료] 관문, 공백 든 기록 경로, 경량 배정 거절). 컨테이너 자원 상한(메모리 2500m·pids 1500·cpus 8·동시 5개), `herdr-verify:311`·313 변형 제외와 깊이 상한, 도구는 임시 사본에서만 git 쓰기, 원문 옛 절과 견주기, 훑기 예산 6시간 | 완료 조건 전부 | SMOKE-PY-11 | `tests/smoke.sh`, 새 Python 시험, `tests/installed_project.py`, `tests/fakes/` |
| SMOKE-PY-13(완료 4c4224f) | smoke-py | 독립 검증 서브에이전트 절의 내장 Agent 부분 가운데 이식(행 번호는 495e190의 `tests/smoke.sh`): 309행~387행(12단계 워커가 센 수 19개. 대체로 넘어간 claude, 뒤에서 도는 검증의 보류, 쓸 수 없을 때 보류, 요청 수명, 앞 판 증거 형식, 다시 부름). 자원 상한과 git 규칙은 12단계와 같고, 지연 훑기는 처음부터 3초·변형 하나의 시간 상한, 12단계 기록의 `hc.log` 줄 바로잡기 | 완료 조건 전부 | SMOKE-PY-12 | `tests/smoke.sh`, 새 Python 시험, `tests/installed_project.py`, `tests/fakes/` |
| SMOKE-PY-14(완료 a94a1ae) | smoke-py | 독립 검증 서브에이전트 절의 내장 Agent 부분 뒤쪽 앞 이식(행 번호는 4c4224f의 `tests/smoke.sh`): 338행~427행(13단계 워커가 센 수 21개. 요청 상태 표의 남은 칸 S-B·S-D·S-F·S-J·S-L, 수명이 지난 요청, herdr-clean, 판정 줄 없이 멈춘 에이전트, SubagentHandback). 자원 상한과 git 규칙은 앞 단계와 같고, 지연 훑기는 자주 지나는 줄을 빼고 표본을 넓힘, 13단계 기록의 한계에 공백 줄 한 줄, 커밋 전 이미 있던 줄이 바뀌지 않았는지 확인 | 완료 조건 전부 | SMOKE-PY-13 | `tests/smoke.sh`, 새 Python 시험, `tests/installed_project.py`, `tests/fakes/` |
| SMOKE-PY-15(완료 132aac1) | smoke-py | 독립 검증 서브에이전트 절의 남은 셸 검사 이식(행 번호는 a94a1ae의 `tests/smoke.sh`): 382행~478행(14단계 워커가 센 수 macOS 14·Ubuntu 13개. S-M 오류로 끝난 호출, 깨진 요청, 잠금 순서). 옮긴 뒤 이 절의 셸 준비(250~381행)를 읽는 셸 검사가 없으므로, 절 끝의 상태를 옛 판과 견준 뒤 뒤 절이 읽는 것만 만드는 준비로 줄인다. 14단계 검증자의 지적 둘(refused 이름 겹침, swapbin codex 글 중복)도 고친다. 자원 상한과 git 규칙은 앞 단계와 같음 | 완료 조건 전부 | SMOKE-PY-14 | `tests/smoke.sh`, 새 Python 시험, `tests/installed_project.py`, `tests/fakes/` |
| SMOKE-PY-16(완료 45996b6) | smoke-py | 감시자 절 이식(행 번호는 132aac1의 `tests/smoke.sh`): 293행 `== 감시자`부터 412행까지(15단계 워커가 센 수 약 26개. herdr-watch --once·--ensure, herdr-scope). 15단계에서 넘어온 두 가지(`test_verify_agent_fallback.py:63`의 swapbin 글 사본, 15단계 기록의 문장)도 고친다. 옛 검사가 날 출력·파일 글에서 찾던 것은 새 시험도 날 글에서 찾는다. 자원 상한과 git 규칙은 앞 단계와 같음 | 완료 조건 전부 | SMOKE-PY-15 | `tests/smoke.sh`, 새 Python 시험, `tests/installed_project.py`, `tests/fakes/` |
| SMOKE-PY-17(완료 a6b566c) | smoke-py | 상태 주기 조회 절 이식(행 번호는 45996b6의 `tests/smoke.sh`): 301행 `== 상태 주기 조회(herdr-watch --poll)`부터 384행까지(check 줄 23개. herdr-watch --poll의 알림·다시 알리기, Commander 입력 시각, 대화 기록에서 마지막 사용자 입력 읽기). 16단계에서 넘어온 것: 쓰는 곳 없는 `CX`·`cx_used`·`codex_first`·`REFUSED` 지우기, 앞 단계 도우미가 `PWD`를 맞추지 않는 것의 영향 조사(고치는 것은 조사 결과를 보고 따로 정함). 새 시험 준비의 `harness.env`가 옛 절이 받던 것과 한 줄도 다르지 않은지 diff로 본다. 자원 상한과 git 규칙은 앞 단계와 같음 | 완료 조건 전부 | SMOKE-PY-16 | `tests/smoke.sh`, 새 Python 시험, `tests/installed_project.py`, `tests/fakes/` |
| SMOKE-PY-PWD(완료 062f7c1) | smoke-py | 앞 단계 시험 도우미의 구멍 고침: `tests/installed_project.py`의 LauncherCase.session과 CheckCase.spawn이 작업 폴더를 바꿔 명령을 부를 때 `PWD` 환경 변수도 맞춘다(17단계 조사: 이 도우미를 쓰는 47파일 486항목이 `core/lib/herdr_lib.py`의 pwd() None 고장을 22항목만 잡고, 맞추면 298항목). 이미 있는 시험의 단언은 바꾸지 않는다. 가짜를 거치지 않은 `hc ls` 호출이 어느 시험인지도 찾는다(고침은 결과를 보고 정함) | 두 OS 전체 smoke 수 그대로·실패 0, 고장에서 잡는 항목이 줄지 않음, 독립 검증 PASS, 병합·push. 12-28 05:50 Orchestrator가 다시 정함: "잡는 항목이 줄지 않음"은 PWD가 맞을 때의 고장과 값을 쓰는 자리의 고장으로 재고, PWD가 어긋났을 때만의 고장(D1)은 줄어든 항목이 고친 뒤 pwd() None 고장에서 같은 이름으로 잡히는지와 옛 셸 절이 그 갈래를 0으로 잡았는지로 잰다(배정문의 결함, decisions.tsv) | SMOKE-PY-17 | `tests/installed_project.py`, `docs/progress` |
| SMOKE-PY-ISO(완료 657a020) | smoke-py | PWD 조사에서 나온 시험 구멍을 `tests/` 안에서 고침: (가) `tests/test_assign_gate.py` 세 항목이 띄운 herdr-requeue가 시험 뒤에 남아 진짜 hc를 부르는 것 (나) `core/lib/herdr_lib.py`의 pwd()가 PWD가 어긋났을 때 가는 갈래를 겨냥한 시험 추가(D1·D2) (다) 도우미를 거치지 않는 `bin/harness` 호출이 실제 HOME으로 도는지 조사하고 시험 쪽에서 고침. `core/`·`bin/`은 바꾸지 않는다 | 시험이 끝난 뒤 남은 프로세스 0·진짜 hc 호출 0(test_call_contract의 뜻한 호출 제외), D1·D2 고장을 새 시험이 잡음(고치기 전 D2 0항목), 두 OS 전체 smoke 실패 0·이미 있던 항목의 이름·결과 같음, 독립 검증 PASS, 병합·push. 12-28 10:07·10:12 Orchestrator가 다시 정함: 범위에 `tests/test_guard_kill.py`·`tests/test_role_guard.py`를 더함(단독 실행 때 실제 HOME의 notify.log에 쓰고 진짜 herdr를 부름), "잡던 고장을 그대로 잡는다"는 앞 단계 기록의 뮤테이션 24가지(고치기 전 판이 잡는 것은 1가지)와 배정 관문·herdr-requeue를 겨냥해 만든 고장으로 잰다, bin/harness 실제 HOME 호출은 4건만 고친다(decisions.tsv) | SMOKE-PY-PWD | `tests/`, `docs/progress` |
| SMOKE-PY-18 | smoke-py | 보기 패널 절의 앞부분 이식(행 번호는 657a020의 `tests/smoke.sh`, 657a020과 같다): 308행 `== 보기 패널`부터 588행까지(17단계 워커가 센 수 29개). 먼저 셸 안의 가짜 herdr·hc·ps·kill을 `tests/fakes`로 꺼내 남은 셸 절과 새 시험이 함께 쓰게 한다(다른 커밋). 남는 뒷부분(589행~748행)이 받는 상태를 같게 유지. 도우미는 작업 폴더와 PWD를 함께 맞추고, 시험이 띄운 프로세스를 끝나기 전에 거두며, 임시 HOME으로 돈다. 자원 상한과 git 규칙은 앞 단계와 같음 | 완료 조건 전부 | SMOKE-PY-ISO | `tests/smoke.sh`, 새 Python 시험, `tests/installed_project.py`, `tests/fakes/` |
| SMOKE-PY-19 이후 | smoke-py | 후보(17단계 워커 제안, 행 번호는 a6b566c): 19 = 589~656행 44개(표지 없는 패널, 끼어듦), 20 = 657~748행 59개(시작 파일, 실패·유실·강제 종료 뒤 복원, --all). 그 뒤 smoke.sh에 남는 셸이 설치·갱신 준비와 py_tests 호출뿐인지 확인하고 시작 계약의 끝을 사용자에게 보고 | | SMOKE-PY-18 | |

## 시작 계약: 셸 → Python 이식 (2026-12-15T12:24:17+09:00)

- 목표(사용자 2026-12-15): 하네스 셸 스크립트 중 Python에 맞는 기능을 모두 Python으로 바꾼다. 1차는 기능을 그대로 두고 구현만 바꾼다.
- 완료 조건: 아래 PY-01~03의 대상에 셸 구현이 남지 않는다(셸 유지: `herdr-scope`, `tests/smoke.sh`). 로컬 main의 HEAD에서 전체 `tests/smoke.sh` 실패 0. `bin/harness init`으로 새로 깐 프로젝트의 실제 herdr 세션에서 hook·첫 임무 수신·보고가 확인된다. 작업마다 독립 검증 PASS 뒤 로컬 main에 들어간다.
- 허용 범위: `core/bin`, `core/hooks`, `bin/harness`, `tests/`, 구현 이름을 가리키는 문서. 파일 이름·호출 경로·인자·출력·끝 코드·기록 형식은 바꾸지 않는다. 기능 추가·동작 개선, 원격 push, 설치 사본 `.agents/` 직접 수정은 하지 않는다.
- 탈출 조건: 기존 동작을 유지할 수 없어 계약을 바꿔야 하거나, 재배정 2번과 재계획 뒤에도 통과하지 못하면 근거와 함께 보고한다.
- 기준: 변환 전 smoke 통과 936·실패 0(이 Mac, 9aa6eac). 그 뒤 a45131f까지 `core`·`bin`·`tests`·`templates` 변경이 없다.
- 결과(2026-12-17): PY-01 3877533, PY-02 b169b24, PY-03 3e3e81b를 로컬 main에 병합했다. 근거는 [상태판](status-board.md)에 있다. 병합 뒤 출력 파이프가 먼저 닫힐 때의 회귀가 나와 PY-04를 더했다. PY-04는 2026-12-18 4bdde18로 병합했다. 그 검증의 막지 않는 지적을 PY-05로 고친다. PY-05는 2026-12-18 e91b2f9로 병합했다. PY-06(main HEAD에서 실제 세션 다시 확인)도 2026-12-18에 끝나 PY-01~06이 모두 완료다. 완료 조건별 근거는 [완료 시점 정리](../progress/2026-12-18T20-49-47+0900--py-port.md)에 있다. 2026-12-18 원격 main(c07ae34) 위로 rebase해 SHA가 바뀌었다. 이 줄의 SHA는 rebase 전 값이고, 새 값은 PY-01 08fd7f0, PY-02 c836070, PY-03 847405b, PY-04 307bea0, PY-05 af917cb다.

| 작업 ID | 묶음 | 내용 | 수용 기준 | 의존 | 바꿀 파일·모듈 |
| --- | --- | --- | --- | --- | --- |
| PY-01 | py-port | main 위로 rebase, 이식한 hook 7개·공용 모듈 검증, 작은 명령 이식 | 대상이 Python, 전체 smoke 실패 0, 헤드리스 Claude 세션에서 hook 동작 | 없음 | `core/bin/herdr_lib.py`, `core/hooks/*.sh`, `core/bin/herdr-{notify,tell,harness-report,clean}`, `tests/smoke.sh` |
| PY-02 | py-port | 실행기·검사·설치기·감시자·보기 패널 이식 | 대상이 Python, 전체 smoke 실패 0, 새 설치에서 세션 시작·감시자 확인 | PY-01 | `core/bin/herdr-{check,session,watch,view}`, `bin/harness` |
| PY-03 | py-port | 보고·독립 검증 이식, 셸 공용 파일 삭제, 문서 정합 | 셸 공용 파일 3개와 그 참조 없음, 전체 smoke 실패 0, 새 설치의 herdr 세션에서 첫 임무 수신·보고 | PY-02 | `core/bin/herdr-{report,verify}`, `core/bin/herdr-{lock,merge-mode,usage}.sh`, `core/hooks/role-guard.py`, README·docs/policy |
| PY-04 | py-port | 출력 파이프가 먼저 닫힐 때(`… \| head -1`) 셸 판과 같게 끝나기 | PY-01~03에서 옮긴 명령·hook·`bin/harness`가 Traceback을 내지 않고 끝 코드·부작용이 셸 판(a45131f)과 같다, 전체 smoke 실패 0 | PY-03 | `core/bin/herdr_lib.py`, 옮긴 명령·hook, `bin/harness`, `tests/smoke.sh` |
| PY-05 | py-port | 표준 출력·오류가 닫히거나 SIGPIPE가 무시된 채 불릴 때 셸 판과 다른 곳 | 차단 hook은 표준 오류가 닫혀도 셸 판처럼 차단(2)으로 끝난다, 배정에 적은 네 자리의 끝 코드가 셸 판(c0abad9)과 같다, external 갈래 smoke 시험, 전체 smoke 실패 0 | PY-04 | `core/bin/herdr_lib.py`, `core/hooks/bash-guard.sh` 등 옮긴 hook, `core/bin/herdr-{check,clean,report}`, `tests/smoke.sh` |
| PY-06 | py-port | main HEAD로 새로 깐 프로젝트의 실제 Claude 세션 확인(경량, 코드 변경 없음) | hc 라벨, SessionStart hook의 역할 안내, bash-guard 통과·차단, 첫 임무 수신, 설치된 `herdr-report`의 보고 도착이 실제 출력으로 확인된다 | PY-05 | 없음 |

## 이전 시작 계약

- 완료 조건: 공식 이벤트 경로에서 조기 실패가 기존 판정·횟수를 보존하며 terminal ERROR로 기록되고 안전하게 정리되며, 지정 회귀와 실제 사용 경로 확인 및 독립 검증 PASS 뒤 main에 반영된다. 사용자 변경과 TGH-KEEP-01을 보존하고 개선 기록에 반영한다. 설치·인계 근거를 기록한다.
- 허용 범위: myharness 설치 산출물의 선택적 정리, 지침 통합 검토, 새 worktree의 lifecycle 소스·테스트·관련 문서. KMS 코드, 수동 검증 JSON 수정, hook 위조, 보호 우회, push·공개 배포는 금지한다.
- 탈출 조건: 공식 이벤트로 수용 기준을 충족할 수 없거나 독립 검증·도구 한도 문제, 사용자 결정이 필요한 지침 충돌이 생기면 근거와 함께 보고한다.

## 작업

| 작업 ID | 묶음 | 내용 | 수용 기준 | 의존 | 바꿀 파일·모듈 |
| --- | --- | --- | --- | --- | --- |
| KMS-FIX-01 | root-kms-ingest 결함 | 경량 기준(HERDR_LIGHT_MAX_LINES·DENY_PATHS) 안의 `등급: 경량`은 코드를 바꿔도 자동 독립 검증을 띄우지 않는다. `독립 검증:` 줄이 있거나 기준을 넘으면 지금처럼 검증(사용자 결정 2026-12-06) | smoke V-20·V-21(`독립 검증:` 줄 → 검증), V-23(기준 안 → 검증 없이 [완료]), V-24(금지 경로 → 검증) 통과. 정책·지침 문구 정합 | 없음 | core/bin/herdr-report(need_verify 두 곳: [완료]·[병합대기]), tests/smoke.sh(작성함), docs/policy/rules-and-enforcement.md:45, running-herdr-autopilot SKILL.md:46·114, references/orchestrator.md:126·135·142·154, herdr-report 머리 주석 31-33 |
| KMS-FIX-02 | root-kms-ingest 결함 | 자동으로 뜬 독립 검증을 끄는 `herdr-verify --cancel [--role R] <작업 ID>`: 잠금(`~/.cache/herdr/verify/<프로젝트>/<역할>-<작업>.lockd/pid`)의 herdr-verify에 TERM. 검증 세션 묶음까지 끝나고 판정 표에 줄을 남기지 않는다(끝 코드 143). 뒤 실행(herdr-report --bg-run)은 vrc 143이면 [완료]·"판정 없음" 알림 대신 취소를 한 번만 알린다 | 취소 뒤 판정 표 줄 없음·검증 프로세스 없음·[완료] 안 감. 작업별 호출 표에 명령 추가 | 없음 | core/bin/herdr-verify, core/bin/herdr-report, running-herdr-autopilot SKILL.md 작업별 호출 표, tests/smoke.sh |
| KMS-FIX-03 | root-kms-ingest 결함 | [병합완료] 뒤에 늦게 온 하네스 알림([판정]·[검사 …])으로 워커가 새 내용 없는 [진행]을 되풀이(R-05 00:45 두 번). worker-turn start에서 같은 작업의 이 역할 마지막 보고가 [병합완료]인 하네스 알림 턴은 보고를 요구하지 않고, 뒤 실행도 [병합완료] 뒤면 [완료]를 다시 보내지 않는다 | smoke: 병합완료 뒤 [판정] 알림 턴의 stop이 막지 않음, 일반 턴은 그대로 막음 | 없음 | core/hooks/worker-turn.sh, core/bin/herdr-report, tests/smoke.sh |
| RA-FIX-A | root-auth 결함 | 편집 검사 hook이 저장소 밖 파일(인계 폴더, 스크래치, 다른 저장소)에서 가짜 실패. `herdr-check --files`가 볼 파일을 `herdr-check-files`(Python)로 고르고 git 최상위별로 돌린다 | smoke: git 밖 파일·다른 저장소 파일 → 끝 코드 0, 같은 저장소 worktree 파일 → 검사, 고르기 실패 → 끝 코드 1 | 없음 | `core/bin/herdr-check`, `core/bin/herdr-check-files` |
| RA-FIX-B | root-auth 결함 | `herdr-clear`가 정리되지 않았는데 성공을 출력. 쉬는 세션에만 치고, Claude Code 세션은 그 터미널의 새 정리 기록(세션 장부 9번째 칸 = 터미널 ID)이 마감 안에 있어야 성공 | smoke herdr-clear 구간(일하는 중 → 3, 기록 없음 → 3, 다른 터미널 기록 → 3, 마감 뒤 기록 → 3, Codex는 화면 판정) | 없음 | `core/bin/herdr-clear`(Python), `core/hooks/session-start.sh` |
| RA-FIX-CD | root-auth 결함 | 내장 Agent 검증: 오류로 끝난 호출의 요청이 running으로 남음(S-M), 판정 줄 없는 중간 멈춤이 ERROR로 닫힘(S-L), `SubagentHandback`으로 넘긴 최종 보고의 판정을 읽지 못함, 검증 프롬프트에 전경 대기 지시 없음 | smoke `[S-L]`·`[S-M]`·`[S-D]` 시험, `tests/test_verify_agent_lifecycle.py` | 없음 | `core/hooks/verify-agent.py`, `core/bin/herdr-verify`, `core/agents/herdr-verifier.md` |
| RA-FIX-E | root-auth 결함 | 뮤테이션 OOM: 무거운 실행 상한 50%가 14GB 기계에서 보호가 되지 못함. 설정 설명에 고정값 안내만 더했다 | 기본값 변경은 사용자 결정 뒤 | 사용자 결정 | `templates/harness.env` |
| MAC-FIX | macOS 호환 | macOS awk가 UTF-8에서 다른 한글 문자열을 같다고 봐 뒤 검사의 `[완료]`가 가지 않음, bash 3.2의 `$p는`, 시험의 `touch -d` | 이 기계 전체 smoke 실패 0 | 없음 | `core/bin/herdr-report`, `core/bin/herdr-verify`, `core/hooks/worker-turn.sh`, `bin/harness`, `tests/smoke.sh` |
| RA-FIX-F | root-auth 결함 | `herdr-end-report`의 거짓 `[종료 보고 누락]` 두 가지: 같은 role 이름을 새 터미널이 다시 쓰면 정상 종료한 옛 터미널을 새 작업 이름으로 경고, `[답변] 알림: <작업 ID> …`로 전달한 보고를 못 알아봄 | 실제 hc 터미널에서 고치기 전 거짓 경고 2건·고친 뒤 0건, 진짜 누락은 옳은 작업 이름으로 경고. 전체 smoke 실패 0 | 없음 | `core/bin/herdr-end-report`, `tests/test_end_report.py` |
| RA-FIX-G | root-auth 결함 | `herdr-queue run`을 직접 부르면 `harness.env`의 `HERDR_HEAVY_MEM_MAX`가 먹히지 않고 늘 50% | 새로 깐 프로젝트에서 직접 불러 herdr-scope에 설정값이 넘어감. 전체 smoke 실패 0 | 없음 | `core/bin/herdr-queue`, `tests/smoke.sh` |
| RA-FIX-H | root-auth 결함 | `herdr-clean`이 요청 상태를 묻는 hook 호출이 실패해도 실행 중인 검증 worktree를 지움 | hook 실패 때 지우지 않고 알림. 전체 smoke 실패 0 | 없음 | `core/bin/herdr-clean`, `tests/smoke.sh` |
| RA-FIX-I | root-auth 결정 | sync가 옛 하네스 판 그대로인 `herdr-verifier.md`를 사용자 수정으로 보고 갱신하지 않음 | 옛 판이면 새 판으로 바꾸고 사용자 수정은 둠. 전체 smoke 실패 0 | 없음 | `bin/harness`, `tests/smoke.sh` |
| RA-FIX-J | root-auth 결정 | 대기열 대기 안내가 2초마다 찍힘 | 순번·앞 검사가 그대로면 한 번만. 전체 smoke 실패 0 | 없음 | `core/bin/herdr-queue`, `tests/smoke.sh` |
| RA-FIX-K | root-auth 결정 | 검증 요청 때 대기열 혼잡 안내가 없고, 시작 전 요청이 옛 모델로 남음 | 건수 안내, 시작 전 요청은 지금 설정의 모델. 전체 smoke 실패 0 | 없음 | `core/bin/herdr-verify`, `core/hooks/verify-agent.py`, `tests/smoke.sh` |
| RA-FIX-L | root-auth 결정 | 본문에서 `[병합]`·`[배정]`을 언급만 한 글이 받은 지시 장부에 남음 | 말머리로 온 지시만 기록. 전체 smoke 실패 0 | 없음 | `core/hooks/worker-turn.sh`, `tests/smoke.sh` |

### 다음 세션 재개 메모

- 2026-12-12 fix/root-auth 브랜치(worktree `docs/.worktrees/fix-integ`, HEAD는 `git log`로 확인)에서 root-auth `docs/error/` 보고 10건의 결함(RA-FIX-A·B·CD·E)과 macOS 실패(MAC-FIX)를 고쳤다. 전체 `tests/smoke.sh`는 이 기계(macOS bash 3.2)에서 통과 936·실패 0, Codex 독립 리뷰는 4차에서 7ac269e까지 승인했고, 그 뒤 코드 변경(실패 알림 읽기, `verify-agent.py`의 `call_error`)은 6차에서 9aa6eac까지 승인했다. push는 사용자 승인 뒤에 한다.
- 실험으로 확인한 것(Claude Code 2.1.339, 헤드리스): 서브에이전트는 최종 보고를 `SubagentHandback` 호출로 넘기고 그때 SubagentStop 입력에 `last_assistant_message`가 없다. 일반 글로 끝낸 중간 멈춤은 `decision: block`으로 이어 가게 할 수 있고, Handback 뒤의 block은 먹히지 않는다.
- 실제 경로 확인: 스크래치 프로젝트에 이 브랜치를 깔고 Claude Code 2.1.339에서 `herdr-verify` → `herdr-verifier` → 판정 기록(PASS)까지 한 번 돌았다. 429 실패는 실제 기록(kms-ingest 2026-11-30)에서 도구 결과가 아니라 실패 알림(`task-notification`, `status failed`)으로 남았고, 그 기록을 고친 코드가 닫을 대상으로 읽는 것을 확인했다.
- 미확인: Linux bash 5 전체 smoke, 실제 hc 세션에서의 `herdr-clear`(새 폴더의 신뢰 확인 창에서 멈춰 돌리지 못했다. 원격 주소 `machine/tN`과 `HC_TERMINAL_ID`가 같은 꼴인지도 모른다), 실제 세션에서의 돌려보내기(S-L)와 오류 닫기(S-M).
- push 뒤 할 일: root-auth handoff에 `harness-update.md`를 쓰고 Commander가 떠 있으면 `[하네스 수정판]`을 한 번 보낸다. 세션 장부에 터미널 칸이 생겼으니 받는 쪽은 `harness sync` 뒤 `herdr-clear`를 한 번 실제로 돌려 본다.
- 2026-12-18 RA-FIX-F(21f3a9a): 종료 보고 판정을 고쳤다. 고치기 전과 달라지는 동작이 있다. 전에는 경고하다 조용해지는 것은 무관한 Orchestrator 줄의 작업 ID 언급, `A-1` 차단에 `A-1.2`만 알린 경우, `pre-commit` 같은 하이픈 든 낱말, 새 지시의 작업 이름 칸이 빈 채 앞 작업의 늦은 `[완료]`가 찍힌 경우다. 전에는 조용하다 경고하는 것은 `[병합]` 지시의 이름과 `[병합완료]`의 이름이 다른 정상 종료(sm-analysis 장부 1줄), 지시받은 작업의 완료 전달을 장부에서 읽을 수 없는 경우(본문 칸 없는 옛 장부, 300자 뒤의 작업 ID), 다시 쓴 role의 새 터미널이 지시도 보고도 없이 끝난 경우다. 독립 리뷰는 같은 서브에이전트 하나가 여섯 번 봤고(다섯 번 수정 필요, 여섯 번째 승인), Codex 리뷰는 CLI가 멈춰 돌리지 못했다. root-auth는 `harness sync` 뒤 `.agents/project/orchestrator.md`의 "새 워커의 role 이름" 우회를 지워도 된다.
- 후속 후보(고치지 않음): `core/bin/herdr-clean:40`이 reclaim hook 실패를 KEEP 아님으로 읽는다. `tests/smoke.sh`가 `export HOME` 앞 구간에서 실제 `~/.claude/herdr/handoff/own/`·`demo/`에 쓴다. smoke 끝의 단위 시험이 `-B` 없이 돌아 `core/hooks/__pycache__`를 남긴다. 임시 파일을 만들 수 없는 환경의 here-string 자리(`herdr-verify` 432, `herdr-check` 141 등).
- 2026-12-06 light-verify 브랜치에서 KMS-FIX-01(c4d9d2e, V-23 시험 보정 22f5bb7)·KMS-FIX-02(be9ced8)·KMS-FIX-03(73948c9)을 구현했다. 선행 실패와 뮤테이션은 smoke 부분 실행으로 확인했고, 전체 `bash tests/smoke.sh`는 통과 885·실패 0이었고, 독립 리뷰 7건 반영(81a3540) 뒤 다시 통과 894·실패 0이다. main 병합·독립 검증은 메인 세션이 한다. 옛 V-23은 앞 시험(V-01)이 기본 브랜치에 넣은 m.txt와 겹쳐 코드 변경 없이 통과했었다(22f5bb7에서 고침). 전체 smoke의 herdr-timeout 시험은 기계 전체의 `sleep 5`·`sleep 6`을 pgrep으로 보므로, 같은 기계에서 그런 프로세스가 돌면 거짓 실패한다.
- main은 origin보다 5커밋 앞서고 아직 push하지 않았다(사용자 요청은 pull 뒤 push, 조건은 smoke 통과). 푸시 전 main에서 smoke 전체 통과를 확인한다. 직전 실행 871/2 실패는 GNU stat 시험 결함이었고 3e1af30에서 고쳤다(고친 뒤 결과 미확인).
- 분석 근거(읽기만): root-kms-ingest `docs/status/decisions.tsv`(2026-12-05~06 A-01·R-04·R-05·A-03 줄), 그 프로젝트 handoff 폴더의 판정 표(A-01 판정 8회), `docs/status/index.md:199·227·235`.
- 고치지 않고 남긴 것: A-01 검증 반복은 매번 실제 결함이었고, 다시 검증 범위 제한·반복 지적 원칙은 정본에 이미 있다(57f1059, herdr-verify 다시 검증 절). `[배정]` 보충이 원문을 덮던 문제는 정본에서 이미 덧붙이기로 고쳐졌고 root-kms-ingest는 옛 판(dc70261)이라 sync로 해결된다. R-05 알림·기록 불일치는 옛 판 기록만 있어 재현하지 못했다(미확인). 다른 저장소 SHA의 [병합완료] 거절(R-04)은 근거가 부족해 보류했다.
- root-kms-ingest에는 사용자가 sync를 요청할 때만 전달한다(그 프로젝트 파일은 고치지 않는다).
