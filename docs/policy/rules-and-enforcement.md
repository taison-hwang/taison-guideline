# 규칙과 강제 수단

규칙마다 무엇이 지키게 하는지와, 그 규칙이 어떤 전제 위에 있는지 적는다. 모델이나 도구를 바꿀 때 전제를 다시 시험하고, 필요 없어진 규칙은 지운다. 언제 무엇을 다시 시험하는지는 아래 "모델이 바뀔 때 재점검"을 따른다.

강제 수단이 "문구"인 규칙은 어겨도 아무것도 실패하지 않는다. 같은 위반이 두 번 나오면 구조, 타입, 린트, 테스트 순서로 올린다. 시험은 한 번에 하나만 빼서 결과를 비교한다.

| 규칙 | 강제 수단 | 전제 | 제거 시험 | 마지막 확인 |
| --- | --- | --- | --- | --- |
| 측정에서 되풀이된 셸 함정을 쓰지 않는다(zsh `=` 낱말, `timeout`·백그라운드 `herdr-report`, 커밋 검사 건너뛰기, 병합 출력 파이프 뒤 `&&`, 화면 평문(`herdr pane read`·`hc read`)을 jq로 파싱) | `PreToolUse` hook(`bash-guard.sh`). zsh `=` 낱말은 Claude Code에는 막지 않고 `\=`로 고친 명령(`updatedInput`, 권한 판단은 그대로)을 돌려준다. Codex는 고친 입력에 `allow`를 요구해 승인을 건너뛰므로 막는다 | 문구로 적어도 되풀이된다. jobtailor 역할 세션 50개의 Bash 명령 7,941개 중 192개(2.4%)가 걸리고, 표본은 모두 실제 사례였다(2026-11-12) | hook을 끄고 `herdr-usage --errors`로 같은 오류 모양의 세션 수를 견준다 | 2026-11-12, 모델 미기록 |
| 정산 때 되풀이 오류를 본다 | Orchestrator 완료 선언(`orchestrator-finish.md`) 문구, `herdr-usage --errors` | Orchestrator는 받은 보고 안에서만 되풀이를 센다. zsh `== not found`는 역할 세션 30개에서 69번 났지만 보고되지 않았다 | 두 묶음 동안 막을 수단이 하나도 나오지 않으면 완료 선언의 그 문구를 뺀다 | 기록 없음 |
| 모든 워커 턴은 보고로 끝난다 | `Stop` hook(`worker-turn.sh`), `[미보고]` | 화면에만 쓰고 보고를 빠뜨려 진행이 멈춘다(실측) | hook을 끄고 미보고 빈도를 잰다 | 기록 없음 |
| 하네스가 맡는 일(세션·보기 패널·메시지·검사·검증)은 스킬의 "작업별 호출" 표의 명령으로 하고, 표에 없는 `herdr`·`hc` 명령은 `--help`로 인자와 출력 형식을 확인한 뒤 부른다. 보냄과 완료를 나눠 보고한다 | 표 문구, `SessionStart` 주입, 빠져 있던 정식 경로(`herdr-view --all`), smoke의 호출 계약 시험(표의 실행기·`hc` 옵션이 실제 사용법에 있는지) | 정식 경로가 없거나 표가 틀리면 전역 스킬과 추측한 명령으로 우회한다. ohmystock Commander(2026-11-21)는 보기 패널 셋업 요청에 전역 `orca-cli` 스킬을 읽고, `herdr pane process-info <ID>`(정식은 `--pane <ID>`)와 평문인 `herdr pane read` 출력의 jq 파싱으로 오류를 냈다 | 주입 문구를 빼고 세션·패널 요청에서 표 밖 도구를 고르는지 본다 | 2026-11-21, 모델 미기록 |
| Orchestrator는 워커의 일(코드·문서 편집, 검사·테스트·빌드 실행, 병합·이력 변경)을 하지 않는다. 상태 문서(`docs/status/`, `docs/progress/`, 세션 장부)만 직접 쓴다 | `PreToolUse` hook(`role-guard.py`), 측정 `herdr-usage --audit`(같은 규칙) | 역할 문구만으로는 넘는다. hook 전 기록(2026-11-22 측정): zip-viewer Orchestrator가 `pnpm install`·`go build`를 직접 돌렸다(세션 5개 중 1개). ohmystock은 세션 38개·도구 호출 3,724번에서 편집·검사·이력 변경 위반은 없고, 코드 파일 직접 읽기가 세션 25개에서 65번이었다(막지 않고 센다) | `HERDR_ROLE_GUARD=0`으로 한 묶음을 돌리고 `--audit` 수를 견준다 | 2026-11-22, 모델 미기록 |
| 세션은 시작·정리 뒤 역할을 받는다 | `SessionStart` hook(`session-start.sh`) | 지침 안내만으로는 전역 스킬을 읽는다(실측) | 전역 스킬을 정리한 뒤 주입을 줄여 본다 | 기록 없음 |
| compact 뒤 상태를 복구한다 | `PreCompact`·`SessionStart` hook | compact 요약이 수용 기준과 결정을 잃을 수 있다 | 복구 주입을 끄고 재작업을 비교한다 | 기록 없음 |
| 워커 수 상한 | 실행기(`herdr-session`, `kind` 라벨). `--here`로 연 패널은 세지 않는다 | 세션이 많으면 비용과 충돌이 늘어난다 | 상한을 바꿔 완료 시간과 비용을 잰다(`herdr-flow`, `herdr-usage`) | 기록 없음 |
| harness.env에 적힌 역할별 모델·effort는 띄우는 세션이 바꾸지 않는다 | 실행기(`herdr-session`)가 다른 `--model`·effort 인자를 거부한다 | 표 문구만 두면 Orchestrator가 작업 난도를 들어 사용자 설정보다 높은 모델을 고른다(ohmystock: 설정 sonnet/medium인데 워커를 opus high·xhigh로 띄움) | 거부를 경고로 바꾸고 설정과 다른 세션이 생기는지 본다 | 기록 없음 |
| 세션은 Commander, Orchestrator, 워커로 나눈다 | 라벨과 실행기, 역할 문구 | 분리가 사용자 맥락과 구현 맥락을 지킨다 | Commander 없이 Orchestrator와 직접 대화한다 | 기록 없음 |
| 의존 묶음은 같은 세션, 연관 작업은 맥락 있는 세션에 준다 | 문구, 세션 장부 | 재사용이 새 세션보다 재탐색과 충돌을 줄인다 | 같은 작업을 새 세션 기본으로 돌려 비교한다 | 기록 없음 |
| 작업 경계에서 정리하고 작업 중에는 compact에 맡긴다 | 문구, 소프트 신호 | 무관한 맥락은 품질을 떨어뜨리고 매 턴 비용이 된다 | 400k 값을 올려 비용과 재작업을 비교한다 | 기록 없음 |
| 워커는 소프트 신호에도 계속한다 | hook 문구 | 한도 근처에서 마무리를 재촉하면 미완성 보고가 나온다 | 300k에 이른 실제 세션에서 미완성 보고를 센다 | 기록 없음 |
| 워커는 연관 없는 다른 작업을 `/clear` 뒤에 시작하고, 연관 작업은 맥락 크기와 무관하게 이어 간다. Orchestrator·Commander의 자기 정리는 스킬에 따로 정한 예외다 | `worker-turn.sh start`(`이어서:` 줄 없는 다른 작업의 `[배정]`을 막음, `HERDR_ASSIGN_GATE`)와 `herdr-requeue`(정리 뒤 다시 넣거나 반려), 세션 장부의 맥락 칸. 연관 판단은 문구 | 연관 맥락은 재탐색을 줄이고, 크기는 compact가 관리할 수 있다(미측정) | compact를 여러 번 겪은 세션의 재작업과 비용을 정리 후 배정과 비교한다 | 기록 없음 |
| 연관 높은 세션이 바쁘면 장부에 예약하고 기다린다 | 문구, 세션 장부의 다음 예약 칸 | 기다리는 비용이 다른 세션의 재탐색보다 작다(미측정) | 같은 작업을 빈 세션 즉시 배정과 비교해 대기, 재탐색, 전체 완료 시간을 잰다 | 2026-12-29, 운영 기록(모델 섞임). 재탐색 비용이 기록에 없어 판별 못 함, 유지 |
| 완료는 근거로 판정하고 추론·미확인은 통과가 아니다 | 문구, Orchestrator 대조 | 자기 보고는 부분 확인을 전체 확인처럼 말할 수 있다 | 사람이 찾은 결함과 보고를 대조한다 | 기록 없음 |
| 주석, 문서, 보고는 단서다 | 문구 | 틀린 주석과 보고가 판단을 흐린다 | 틀린 주석을 심은 작업으로 비교한다 | 기록 없음 |
| 코드는 실패 테스트부터 쓰고, 분기 변경은 뮤테이션으로 확인한다 | 문구(`implementing-with-tdd`), 프로젝트 검사·뮤테이션 명령 | 구현을 보고 쓴 테스트는 결함을 그대로 기대값으로 굳힌다 | 같은 작업을 TDD 없이 돌려 리뷰 단계 결함 수를 비교한다 | 2026-12-29, claude-opus-5-5(같은 과제를 스킬 있이·없이 둘씩. 결함 수 차이 없음, 유지) |
| 주석 제한, 타입 원칙 | 문구, 프로젝트 검사 명령 | 기계 검사가 설명보다 오래 맞는다 | `decisions.tsv`의 사례가 없으면 줄인다 | 기록 없음 |
| 첫 코드 묶음의 첫 `[완료]`를 받아들인 뒤 나머지 코드 묶음을 배정한다. 조사·스펙·문서는 처음부터 병행한다 | 문구 | 배정 결함이 병렬로 번지면 비용이 크다. 결함은 첫 `[완료]` 대조에서 드러나고, 병합까지 기다리는 몫은 대기만 늘린다(zip-viewer 2026-11-09 대기 사례) | 첫 묶음에서 고친 결함이 없으면 작은 계획에서 뺀다 | 2026-12-29, 운영 기록 22개 계획(모델 섞임). 첫 `[완료]` 대조가 찾은 배정 결함 0건. 유지, 줄이는 안은 사용자 결정 대기 |
| 바뀐 파일이 모두 건너뛸 경로면 앞 검사 PASS를 이어받는다 | `herdr-check`(`HERDR_CHECK_SKIP_PATHS`와 그 `!` 제외, 이름 변경을 풀어 옮기기 전 경로도 봄. 주석만 바뀐 파일은 `HERDR_CHECK_COMMENT_ONLY_CMD`) | 그 경로의 파일은 검사 결과를 바꾸지 않는다. 프로젝트가 경로를 고를 때 확인한다 | 이어받은 SHA에서 검사를 다시 돌려 결과가 갈린 적이 있는지 본다 | 기록 없음 |
| 독립 검증 | `[배정]`의 `독립 검증:`을 hook이 기록, `herdr-report`가 그 패치의 판정 PASS 없이는 `[완료]`를 보내지 않음 | 쓴 세션의 자기 판정은 결함을 놓친다 | 아래 "독립 검증 시험" | 2026-11-07, Sonnet·Haiku·gpt-6-luna(아래 시험) |
| 독립 검증은 검증 세션이 아니라 작업한 워커가 띄운 서브에이전트가 한다. 설정한 도구·모델로, 그 SHA의 검증 전용 worktree에서 `[배정]` 원문만 받는다 | `herdr-verify`(`HERDR_VERIFIER_*`, `codex exec`·`claude -p`, 워커 Claude Code + 검증 claude면 내장 Agent, hook이 저장한 `[배정]` 원문, 작성자 worktree 경로 지움), 실행기가 `verifier-*` 거부 | 검증 세션을 따로 두면 검증 대기열(`HERDR_MAX_VERIFIERS`), Orchestrator를 거친 판정 중계·보완 배정·재검증 왕복이 관문 대기를 늘렸다(zip-viewer U-R4: 검증 4회·보완 3회, 병합 지시까지 1h31m). 작성자의 설명은 검증자를 묶는다(시험 2: 작성자 worktree에서 실행) | `herdr-flow`의 관문 대기와 검증 시간을 검증 세션 시기와 비교한다. 판정 ISSUES 중 오탐 비율을 본다 | 기록 없음 |
| 검사와 독립 검증은 함께 뒤에서 돈다(내장 Agent 조합은 예외: 판정이 없으면 검사도 검증도 시작하지 않고 끝 코드 3으로 거절해, 검증을 먼저 받고 `[완료]` 때 검사가 돈다. 54행). `[완료]`는 같은 패치의 둘 다 PASS 뒤 | `herdr-report`(검사와 `herdr-verify`를 함께 돌리고, 검사 FAIL이어도 같이 돌던 검증은 끝까지 돌아 판정을 작성 세션에 따로 알린다. 판정이 ISSUES면 검사를 거둔다), 판정은 `git patch-id`에 묶음 | 둘은 서로의 결과를 입력으로 쓰지 않는다. 검사 대기열 뒤에서 검증이 놀았다(zip-viewer에서 규칙 밖 병행 4건). rebase로 SHA만 바뀐 패치를 다시 검증할 이유가 없다 | 검사 PASS 뒤에만 검증하는 방식과 `[완료]`까지 시간·검증 토큰을 비교한다 | 기록 없음 |
| ISSUES는 작성 워커가 직접 받아 고치고, 같은 작업의 검증은 `[배정]`마다 정한 횟수까지다 | `herdr-report`가 그 워커에 `[판정]`을 보냄, `herdr-verify`가 `HERDR_VERIFY_MAX_ROUNDS`를 넘으면 거부, 재검증은 앞 기록을 받아 지적 항목만 봄 | 같은 지적을 두고 고치고 다시 받기가 끝없이 돌았다(zip-viewer U-R4) | 횟수 초과로 `[차단]`된 작업이 실제로 막힌 것이었는지 본다 | 기록 없음 |
| 무거운 검사는 기계 전체가 함께 쓰는 대기열에서 돌고, 시간 제한은 실행에만 건다 | `herdr-check`(`HERDR_CHECK_HEAVY_CMD`)·`herdr-queue`(자리, 급함, 메모리·부하 가드, 프로세스 묶음 정리) | 겹친 테스트가 다른 세션을 OOM으로 죽였고, 대기를 시간 제한에 넣어 급한 검사가 대기열 뒤에서 실패했다. 린트는 무거운 검사를 12분 기다렸다(zip-viewer 2026-11-09) | `herdr-flow`의 역할별 대기열 시간과 OOM·시간 초과 횟수를 본다 | 2026-11-09, 모델 미기록 |
| 검사를 뒤에서 돌리는 동안 같은 묶음의 다음 작업을 쌓는다. 병합은 보고한 SHA까지만 | `herdr-report --bg`(보고한 SHA를 별도 worktree에서 검사, PASS면 자동 `[완료]`, FAIL이면 작성 세션에 알림), 문구 | 검사 대기 중 워커가 놀았다. 검사·판정은 SHA에 묶이므로 위에 쌓아도 관문은 그대로다 | 쌓은 작업 중 아래 커밋 실패로 옮긴 비율과, `[완료]`부터 다음 `[완료]`까지 시간을 본다 | 기록 없음 |
| 대기에는 소요 시간을 예측해 만료를 두고, 만료되면 진행부터 확인한다 | 문구, 상태판 대기 표, `herdr-flow`의 지난 기록 | 만료 없는 대기는 원인을 확인하지 않은 채 무한정 이어진다(실측). 테스트는 수 시간 걸릴 수 있어 짧은 고정 만료는 정상 작업을 끊는다 | 만료 처리 기록 중 대기를 실제로 줄인 비율과, 진행 중이었는데 끊은 비율을 본다 | 기록 없음 |
| 병합을 누가 하는지는 프로젝트가 고른다(auto: 워커, approve: 사용자 승인 뒤 워커, user: 사용자, pr: 리뷰 승인된 PR을 `herdr-review`가) | `HERDR_MERGE_MODE`(`herdr_lib.py`의 `merge_mode` 하나가 읽고 모르는 값은 막음), `role-guard.py`(approve의 승인 줄 없는 `[병합]` 지시, user·pr의 Orchestrator 커밋), `herdr-report`(approve의 승인 줄, user의 `[병합완료]`·메인 체크아웃 `[완료]` 거부와 `[병합대기]` 관문, pr의 리뷰·병합 기록 없는 `[병합완료]`와 메인 체크아웃 `[완료]`·`[병합대기]` 거부) | 프로젝트 지침의 "main에 직접 커밋하지 않고 머지는 사용자 몫"이 하네스의 워커 병합과 부딪혔다(root-auth, 2026-12-03 사용자 결정). pr은 PR마다 리뷰·승인·병합을 에이전트가 이어 가게 한 것이고, 새 프로젝트의 기본값이다(2026-12-27 사용자 결정) | user·approve 프로젝트에서 사용자 병합까지 걸린 시간과, 막힌 보고 수를 `reports.tsv`로 본다 | 2026-12-27, 모델 미기록 |
| 병합 방식 pr에서 승인·변경 요청·병합은 `herdr-review`만 한다. 리뷰받은 그 커밋만 병합한다 | `bash-guard.sh`(`herdr_prguard.py`: 워커·Orchestrator의 `gh pr review` 승인·변경 요청, `gh pr merge`, 같은 일을 하는 `gh api` 쓰기, 기본 브랜치 push, 강제 push), `herdr-review`(PR head SHA에 고정한 리뷰, 별도 리뷰 주체, 병합 전 최종 검토, `--match-head-commit`), `herdr-report`(리뷰 장부에 승인·병합 기록이 없는 `[병합완료]` 거부) | hook은 명령 글자를 보므로 실수를 막는 장치이지 보안 경계가 아니다. 가드를 지나 병합해도 `[병합완료]` 관문이 받지 않는다. PR 작성자는 자기 PR을 승인할 수 없어 리뷰 주체가 따로 있어야 한다 | `reviews.tsv`로 REJECT 중 오탐 비율, ERROR 비율, `[병합]`부터 병합까지 걸린 시간을 본다 | 2026-12-27, 모델 미기록 |
| PR 리뷰는 정한 모델로만 한다(기본 codex `gpt-6.3-astra` medium). 쓸 수 없으면 바꾸지 않고 ERROR로 끝낸다 | `herdr-review`(`HERDR_PR_REVIEWER_*`, 세션 기록의 모델·effort를 설정과 견줌, `HERDR_VERIFIER_FALLBACK_*`를 쓰지 않음) | 사용자가 리뷰 모델을 정했다(2026-12-27). effort가 넘어가지 않으면 사용자 전역 설정 값이 쓰이는 것을 실측에서 봤다 | `reviews.tsv`의 ERROR 원인을 본다 | 2026-12-27, 모델 미기록 |
| 병합 방식 pr의 상태 문서는 작업 PR에 실려 main에 들어간다 | `role-guard.py`(Orchestrator의 커밋 거부), `herdr-state-docs`(carry: 따로 한 커밋으로 옮김, sync: 메인 체크아웃을 원격에 맞추고 새로 고친 내용은 남김. 겹치면 아무것도 바꾸지 않고 멈춤) | 단순한 빨리 감기는 고친 상태 문서 때문에 거절되고, `--autostash`는 끝 코드 0으로 충돌 표시를 남겼다(PRREV-01 실측) | 겹쳐서 멈춘 횟수와 싣는 작업의 충돌을 본다 | 2026-12-27, 모델 미기록 |
| 작업 상태는 보고 말머리로만 판단한다. 병합은 `[병합완료]`, 질문 답은 `[답변]` | `herdr-report`(`[병합완료]`는 SHA가 기본 브랜치에 들어 있고 검사 PASS 기록이 있어야 보낸다), 턴 종료 hook 문구, Orchestrator 문구 | 보고 종류가 검사 관문에 묶여 있으면 워커가 검사를 피하려고 `[차단]`이나 `hc send` 직접 발송으로 대신해 Orchestrator가 완료를 잘못 판단한다(zip-viewer 하네스 분석 P3, 2026-11-09) | `reports.tsv` 밖의 직접 발송과 말머리를 잘못 쓴 보고가 줄었는지 Orchestrator transcript로 센다 | 2026-11-09, 모델 미기록 |
| 메인 체크아웃에서는 검사하지 않는다 | `herdr-report`(커밋된 HEAD만 보고, PASS 기록이 없으면 검사용 worktree에서 검사), `herdr-check --status-of` | 메인 체크아웃에는 다른 세션의 변경이 늘 있어 기록 키가 `+dirty`로 어긋나고, 잠금 없는 전체 검사가 돌아 메모리가 2 GiB까지 떨어졌다(zip-viewer P2) | 메인 체크아웃에서 돈 전체 검사 수를 `checks.tsv`로 센다 | 기록 없음 |
| 뒤에서 도는 검사의 자동 보고는 세션의 턴 보고로 세지 않는다 | `herdr-report --bg-run`이 보고 시각 기록을 남기지 않는다 | 자동 보고가 쌓은 작업을 하던 턴을 보고한 것으로 만들어 그 턴이 조용히 끝날 수 있다(코드 확인) | 빼면 smoke의 해당 검사가 실패한다 | 기록 없음 |
| 판정은 rebase 뒤 `git patch-id`가 같을 때만 유지한다. 병합은 빨리 감기로만 한다 | 문구(명령 포함), `[병합완료]`의 PASS 기록 확인(병합 커밋은 기록이 없어 다시 검사된다) | "충돌이나 코드 수정이 없었다"는 작성자 판단은 바로 옆 줄 변경을 놓친다. 병합 커밋은 검사하지 않은 트리다 | 판정 유지 뒤 기본 브랜치에서 찾은 결함 수를 본다 | 기록 없음 |
| 완료는 실제 사용 경로에서 확인한 것이다. 대신 확인한 것과 결론 없는 확인은 미확인이다 | 문구(`implementing-with-tdd`의 "완료 근거", Orchestrator 4절), 독립 검증 | 작성자는 의도한 것을 확인하고, 단위 테스트 통과는 기능 동작을 보이지 않는다(시험 2에서 실사용 경로로만 결함 적발) | 판정 ISSUES 중 작성자가 실사용 경로를 확인했다고 보고한 비율을 본다 | 기록 없음 |
| 최종 완료 전에 완료 조건을 기본 브랜치에서 확인하고 작업·세션·대기를 정산한다 | 문구(Orchestrator 완료 선언, `orchestrator-finish.md`) | 워커 보고의 합은 기본 브랜치의 상태가 아니다. 버리거나 흡수한 작업이 기록 없이 사라진다 | 완료 보고 뒤 사용자가 찾은 누락 수를 본다 | 기록 없음 |
| 관문과 워커의 회귀 확인은 바꾼 코드와 그 의존 범위로 한정하고, 전체 회귀는 병합 뒤 기본 브랜치에서 한 번(연달은 병합을 덮어) 돈다 | `HERDR_CHECK_AFFECTED_CMD`·`herdr-check --affected`(끝 코드 4면 전체), `herdr-report`의 병합 뒤 검사(프로젝트에 하나씩, 실패를 Orchestrator에 알림), 문구(워커, Orchestrator 3절 검증 명령, `implementing-with-tdd`) | 셸 스크립트 하나를 더한 작업에도 전체 회귀(go test 3회, books 테스트, web 게이트, 작업당 15~20분)가 관문과 병합에서 거듭 돌았다(zip-viewer checks.tsv, 2026-11-09~10) | `herdr-flow`의 작업당 검사 시간과 병합 뒤 전체 검사 FAIL 수를 본다. FAIL이 잦으면 영향 검사 명령의 의존 범위를 넓힌다 | 2026-11-09, 모델 미기록 |
| 묶음 검사를 켠 프로젝트는 작업마다 좁은 검사만 하고, 판정받은 작업들을 합친 브랜치에서 전체 검사를 한 번 한다. 좁은 검사 기록(NARROW)은 전체 검사 PASS가 아니다 | `herdr-check --narrow`·`--batch`(작업마다 독립 검증 PASS인 패치가 적힌 차례로 그대로 있어야 돈다), `herdr-report`(묶음의 `[완료]`에 같은 확인, 급한 작업은 `검사 묶음: 제외`), 트리가 같거나 건너뛸 경로만 다르면 PASS를 이어받음, 문구(Orchestrator "검사 묶음", 워커 "검사 묶음의 통합 담당") | 전체 검사가 긴 프로젝트에서 작업마다 넓은 검사가 거듭 돌아 대기열이 밀렸다(`docs/service-plan/check-batch-and-scope.md`) | `herdr-flow`의 '좁은' 칸과 대기열 시간, 묶음의 전체 검사 FAIL 수를 본다. FAIL이 잦으면 좁은 검사의 범위를 넓히거나 묶음을 줄인다 | 기록 없음 |
| 범위 검사를 켠 프로젝트는 묶음과 병합 뒤에 고른 범위만 검사하되, 통과하지 못한 범위는 다음 검사에 다시 넣고 모르면 전체로 넓힌다. 범위 검사(SCOPED)와 일부 미실행(INCOMPLETE)은 전체 검사 PASS가 아니며 완료는 전체 PASS로만 선언한다 | `herdr-check --batch`·`--merged`(`HERDR_CHECK_SCOPE_CMD`. 덮인 지점을 기록의 기준으로 거슬러 확인), `herdr-report`(`[병합대기]`와 묶음이 아닌 `[완료]`에는 받지 않음), 문구(`orchestrator-finish.md`) | 바뀐 곳이 작아도 병합마다 전체 검사(taffice-neo 평균 87분)가 돌았다(`docs/service-plan/check-batch-and-scope.md`) | `herdr-flow`의 '범위'·'일부 미실행' 칸과, 완료 선언 때 도는 전체 검사의 FAIL 수를 본다. FAIL이 나오면 프로젝트의 고르는 규칙을 넓힌다 | 기록 없음 |
| 문서만·주석만 바뀐 작업의 관문은 무거운 검사를 돌지 않는다. 그 기록(DOCS·COMMENTS)은 전체 검사 PASS가 아니다 | `herdr-check --affected`(`HERDR_CHECK_DOCS_LIGHT`, `HERDR_CHECK_COMMENT_ONLY_CMD`. 기준과 갈라진 뒤의 변경으로 매번 다시 가림), `herdr-report`(`[완료]`·`[병합완료]`만 통과) | 앞 PASS가 없는 새 워커의 문서 작업이 전체 검사를 돌았다(taffice-neo 반영 요청 가-3, 2026-12-28) | `checks.tsv`에서 DOCS·COMMENTS 커밋이 들어간 병합 뒤 전체 검사의 FAIL 수를 본다. 나오면 건너뛸 경로나 판별 명령을 좁힌다 | 2026-12-28, 모델 미기록 |
| 코드·테스트를 바꾼 작업은 `독립 검증:` 줄과 상관없이 독립 검증을 받는다. 연속 PASS로 면제하지 않는다. 예외: 경량 기준(`HERDR_LIGHT_MAX_LINES`·`HERDR_LIGHT_DENY_PATHS`) 안의 경량은 `독립 검증:` 줄이 없으면 자동 검증하지 않는다 | `herdr-report`(작업 worktree가 기본 브랜치와 갈라진 뒤 `docs/*`·`*.md` 밖의 파일을 바꿨으면 판정 PASS 없이 `[완료]`·`[병합대기]`를 보내지 않음, 경량 기준 안의 경량은 뺌, `HERDR_VERIFY_CODE=0`이면 끔) | 워커가 코드 변경에 검증을 직접 돌리는 문구 규칙은 빠뜨리기 쉽다(jobtailor GUIDE-VERIFY, 2026-11-18 사용자 지시). 경량 기준 안의 작은 변경까지 자동 검증하면 검증 시간이 작업보다 길었다(root-kms-ingest, 2026-12-06 사용자 결정) | `herdr-flow`로 경량 작업의 배정→병합 시간을 보고, 검증 ISSUES가 경량에서 얼마나 나오는지 `verdicts.tsv`로 본다 | 2026-12-06, 모델 미기록 |
| 작업마다 등급(경량·일반)을 정하고, 경량은 바뀐 파일 검사만 하고 TDD·뮤테이션을 하지 않는다. 병합 뒤 전체 검사는 뒤에서 돈다 | `[배정]`의 `등급: 경량`을 hook이 기록, `herdr-report`·`herdr-check --light`(바뀐 줄 상한·금지 경로를 넘으면 전체 검사), 문구(Orchestrator 3절, 워커 "경량 작업", `implementing-with-tdd`) | 단순 래퍼 스크립트와 경로 이동에 전체 검사와 독립 검증을 거듭해 수 시간과 토큰을 썼다(zip-viewer U-R4·U-R5·U-R6, 2026-11-09~10, 사용자가 직접 축소 지시) | `herdr-flow`로 경량 작업의 배정→병합 시간과 병합 뒤 전체 검사 FAIL 수를 본다. FAIL이 잦으면 기준을 좁힌다 | 2026-11-09, 모델 미기록 |
| Orchestrator는 Commander가 있을 때만 띄운다. 보고가 Commander에 닿지 않으면 파일에 남기고 사용자에게 알린다 | 실행기(`herdr-session`)가 `role=commander` 없이는 거부(`--no-commander`는 감시자·시험용), `herdr-report`가 `pending-decisions.md`와 `herdr-notify`, Commander 시작 hook이 남은 보고를 먼저 전하게 함, 감시자가 다시 알림 | 실행기 밖에서 연 Commander는 라벨이 없어 결정 요청이 파일에만 쌓였고 27시간 멈췄다(ohmystock 2026-11-11~12, E1·E3) | `notify.log`와 `pending-decisions.md`에 남은 요청이 사용자 답까지 걸린 시간을 본다 | 2026-11-11, 모델 미기록 |
| 사용자가 화면 앞에 없어도 `[차단]`·`[완료]`를 안다 | `herdr-report`가 `HERDR_NOTIFY_TAGS`의 말머리를 `herdr-notify`로도 보냄 | Commander 화면의 질문은 사용자가 볼 때까지 기다린다 | 알림을 끄고 결정 대기 시간을 비교한다 | 기록 없음 |
| 세션·무거운 검사·검증 서브에이전트는 각자 cgroup에서 돌고, 무거운 것에는 메모리 상한을 둔다 | `herdr-scope`(systemd 사용자 scope, `HERDR_HEAVY_MEM_MAX`·`HERDR_SESSION_MEM_MAX`), 템플릿의 시작 가드 기본값(`HERDR_HEAVY_MIN_MEM_GB=4`, `HERDR_HEAVY_MAX_LOAD=auto`) | 모든 세션과 검사가 hc holder 유닛 하나에 있어 systemd-oomd가 214개를 한꺼번에 죽였다(ohmystock 2026-11-12 02:54, 유닛 peak 25.8G, 가드 0) | `journalctl --user`의 oomd 기록이 holder 대신 한 scope를 고르는지, `holder_lost` 수를 본다 | 2026-11-12, 모델 미기록 |
| 사용자가 자리에 없는 동안 Commander가 자율주행이 끝날 때까지 상태를 주기적으로 본다. 변동 없는 조회를 쌓지 않고, 쉼·결정 대기를 완료로 보지 않는다 | `herdr-watch --poll`(hc 밖 감시자가 tick을 보낸다), `commander-input.sh`(UserPromptSubmit, `<hc from>`·`[상태 조회]`는 사용자 입력에서 뺀다), 끝은 Commander의 `--poll done "<근거>"`만 | 대화 안의 약속이나 턴 안 sleep은 세션이 쉬면 돌지 않는다(ohmystock 사용자 요청, 2026-11-22) | `watch.log`의 `상태 조회:` 줄에서 보낸 수와 미룸·변동 없음의 비율, `watch/poll.history`의 끝난 근거 | 2026-11-22, 모델 미기록 |
| Orchestrator가 비정상으로 끝나면 사람 없이 다시 뜬다. 처리되지 않은 `[CLEAR 요청]`은 감시자가 대신 정리한다 | `herdr-watch`(hc 밖 systemd 서비스, `holder_lost`·SIGKILL만, 한 시간 상한, `HERDR_CLEAR_TIMEOUT`), `herdr-clear` | 복구가 사용자가 우연히 있을 때만 됐고(E2), Orchestrator의 정리가 Commander에 묶여 새 배정이 멈췄다(E6) | `watch.log`의 재기동 중 다시 같은 이유로 끝난 비율을 본다 | 기록 없음 |
| 오래 뜬 권한 창을 Orchestrator가 안다. 하네스는 창을 누르지 않는다 | `herdr-watch`(`HERDR_WATCH_PERMISSION`초 넘으면 `[권한 창]`, `HERDR_WATCH_RENOTIFY`초마다 다시), 문구(`orchestrator-events.md`의 "감시자와 자동 복구") | `hc wait`는 막힘을 한 번만 알려 검증 Agent의 권한 창이 2시간 떠 있었다(이 저장소, 2026-12-28) | `watch.log`의 `권한 창:` 줄에서 창마다 떠 있던 시간을 본다 | 2026-12-28, 모델 미기록 |
| 워커가 비정상으로 끝나면 지금 Orchestrator가 안다. 하네스는 워커를 다시 띄우지 않는다 | `hc`(워커를 띄운 세션에 알림), `herdr-watch`(그 세션이 지금 Orchestrator가 아니면 `[워커 종료]`를 한 번), 문구(`orchestrator-events.md`의 "감시자와 자동 복구") | Orchestrator가 바뀐 뒤 systemd-oomd가 하루에 워커 둘을 끝냈는데 새 Orchestrator가 몰랐다(taffice-neo, 2026-12-28) | `watch.log`의 `워커 종료:` 줄을 끝난 워커(`hc ls --all`)와 견준다 | 2026-12-28, 모델 미기록 |
| Orchestrator는 정리를 기다리는 동안에도 같은 묶음의 배정과 병합 지시를 계속한다 | 소프트 신호 hook 문구, `managing-session-context` | 정리 대기로 새 배정을 미뤄 워커가 놀았다(E6) | 신호 뒤 정리까지 워커가 쉰 시간을 본다 | 기록 없음 |
| 검증 도구가 판정 없이 끝난 것(ERROR)은 판정·횟수가 아니다 | `herdr-verify`(ERROR 기록, `HERDR_VERIFY_MAX_ERRORS`, 앞 기록을 글자 단위로 자르고 프롬프트의 잘못된 UTF-8을 버림) | 앞 기록을 바이트로 잘라 한글이 끊기자 codex가 1초 만에 거절했고, 그것이 횟수에 들어가 작업이 [차단]됐다(ohmystock 2026-11-12, E5, 3회) | verdicts.tsv의 ERROR 비율을 본다 | 2026-11-12, 모델 미기록 |
| 검증의 시간 제한은 실행 시간에만 건다. 공용 대기열이 움직이는 동안의 대기로는 끊지 않고, 멈춘 채 기다린 시간에 따로 상한을 둔다(헤드리스 세션. 내장 Agent 요청은 둘의 합을 수명으로 쓰고 움직이는 동안의 대기는 뺀다). 무거워서 대기열에 넣은 줄은 오래 기다린다는 이유로 빼고 대기열 밖에서 돌리지 않는다 | `herdr-verify`(감시 루프: 경과 - 대기 ≥ `HERDR_VERIFY_TIMEOUT`, 움직이지 않은 대기 ≥ `HERDR_VERIFY_WAIT_MAX`. 감시 프로세스가 죽으면 검증도 끝낸다. 끝난 때(감싼 셸이 그 자리에서 소수 초로 적음) 두 상한을 다시 재고, 넘겼으면 기록에 판정 줄이 있어도 채택하지 않고 ERROR. 검증 세션의 프로세스 묶음이 빌 때까지 기다린다), `herdr-queue`(`HERDR_QUEUE_WAIT_DIR`이나 검증 worktree의 `.herdr-queue-wait`에 대기 구간과 움직인 때를 적음. 그 폴더의 `.queue`가 가리키는 대기열의 줄만), `verify-agent.py`(요청 수명), 검증 지시문·`herdr-verifier` 정의(줄을 빼지 않음. 고른 시험이 무거운지 명령 글로 가릴 수 없어 hook으로는 막지 않는다) | 검증 세션이 넣은 `go test -race`가 대기열에서 43분·51분을 기다린 뒤 실행 중 3600초에 걸려 판정 없이 끝났다(ohmystock CHECK-AFF 177bc13·b8587b9, 2026-11-22). 첫 수정은 감시 주기 사이에 상한을 넘기고 끝난 PASS를 채택해 [완료] 관문까지 열었다(ohmystock HARNESS-VERIFY-WAIT ISSUES). 대기 합계에 상한을 걸면 혼잡과 막힘을 가르지 못해 차례가 오고 있는 검증도 끊긴다(taffice-neo 나-8). 한도에 대기가 든다고 안내받은 검증자는 줄을 빼고 시험을 직접 돌렸다(CHK-04, 2026-12-28) | ERROR 기록의 "대기열 대기 N초·실행 M초"와 끊은 이유를 본다 | 2026-12-28, 모델 미기록 |
| 워커가 Claude Code이고 검증 도구가 claude(직접 또는 대체)면 `claude -p` 대신 Claude Code 내장 Agent로 검증한다. 프롬프트·모델·effort와 판정 기록은 하네스가 정하고, 쓸 수 없으면 `claude -p`로 돌아가지 않고 보류한다 | `herdr-verify`(요청 파일, 끝 코드 8·7. 작성 세션의 전경 호출로만 시작하고 `--bg`도 같다. 스크립트는 검증 요청을 보내거나 기다리며 남지 않는다), `herdr-report`(판정 없는 `[완료]`는 검사·검증 없이 안내하고 끝 코드 3), `.agents/hooks/verify-agent.py`(PreToolUse `Agent`: prompt·model·effort 교체, 덧붙임·모르는 요청·서브에이전트 안 호출 거부. SubagentStop: 마지막 메시지로 기록과 `verdicts.tsv` `claude-agent` 줄. `claude-agent` 줄의 증거 대조. 주 세션의 기록 쓰기·hook 직접 호출 거부), `.claude/agents/herdr-verifier.md`(`harness sync`가 놓음), `herdr-clean`(수명 안의 열린 요청의 worktree를 둠). 요청 상태와 사건은 `verify-agent.py` 머리 주석의 표 한 곳, 모든 사건은 요청 폴더 잠금 안에서 바꿈(시작한 요청은 그 종료나 수명 상한으로만 끝남). 요청 수명은 실행·대기 상한의 합(나눠 재지 못함), effort를 비우면 medium | 사용자 결정(2026-11-27): 워커가 Claude Code면 검증마다 `claude -p`를 따로 띄우지 않고 서브에이전트로 돌린다. 전제 시험: 새 맥락, hook 값이 정의·세션 effort보다 앞섬, 덧붙인 프롬프트 거부(H-04 proto) | `claude-agent` 판정의 오탐 비율, 검증 보류(끝 코드 7) 횟수, 기록의 effort 칸이 설정과 같은지 본다. 한계는 README "검증 수단" | 2026-11-27, 모델 미기록 |
| 검증 도구 codex를 쓰지 못하면(한도, 미설치, 판정 없이 곧바로 끝남) 대체 도구로 바꾸거나 알린다 | `herdr-verify`(codex rollout의 `rate_limits`, `HERDR_VERIFIER_LIMIT_PCT`, `command -v codex`·대체 도구, 끝 코드, `HERDR_VERIFIER_FALLBACK_*`) | 한도 98%에서 검증·병합이 사용자 답까지 멈췄다(E4) | 한도 보류 횟수와 대체 도구 판정의 오탐 비율을 본다 | 기록 없음 |
| 디스크 여유가 모자라면 하네스 캐시부터 지우고, 그래도 모자라면 검사를 보류한다 | `herdr-check`(`HERDR_MIN_DISK_GB`, 끝 코드 5), `herdr-clean` | 디스크가 1.1GB까지 줄어 사용자 승인이 필요한 docker 정리까지 갔다(E1) | 보류 횟수와 `herdr-clean`이 되찾은 크기를 본다 | 기록 없음 |
| 검사·검증의 임시 파일은 실행별 자리에 두고 끝나면 비운다. 자리에 쓸 수 없는 것을 코드 실패로 적지 않는다(`HERDR_RUN_TMP=1`일 때) | `herdr-check`(끝 코드 5), `herdr-verify`(끝 코드 7), `herdr-clean`(pid가 죽은 자리) | `/tmp`(tmpfs)가 사용자 한도로 차서 `df`에는 여유가 있는데 병합 뒤 검사가 `Disk quota exceeded`로 FAIL이 났다(taffice-neo 2026-12-28) | 끝 코드 5 가운데 임시 자리 때문인 횟수를 로그로 본다 | 2026-12-28, 모델 미기록 |
| Commander의 메시지에는 하네스가 시각을 붙이고, Claude 세션에 esc를 두 번 보내지 않는다 | `herdr-tell`, `herdr-report`의 보낸 시각, `herdr-clear`, 문구 | Commander가 결정 시각을 추측해 적었고, 입력창을 비우려던 esc esc가 되감기 창을 열었다(ohmystock 2026-11-12) | 메시지 시각 오기와 되감기 사고를 센다 | 2026-11-12, 모델 미기록 |
| 사용자 결정은 그 결정이 필요한 단계만 막는다 | 문구 | 결정에 걸린 작업도 대부분은 선택지와 무관하다(크기 예산 사례) | 결정 대기 중 진행한 일이 결정 뒤 버려진 비율을 본다 | 기록 없음 |
| 사용자 결정을 알리기 전에 미결 목록을 최신 사용자 답변, `reports.tsv`·후속 보고, 세션 상태와 대조해 지금 미결인지 다시 판정한다. 해결된 결정은 닫고, 근거가 오래됐거나 대조되지 않은 항목은 '확인 필요'로 표시한다 | Commander 문구(`running-herdr-autopilot/references/commander.md`) | 상태판은 마지막 갱신 시점의 스냅샷이다. 그 뒤의 답변·보고·세션 상태와 대조하지 않고 낡은 미결 목록을 최신으로 보면 해결된 요청이 계속 대기 중으로 보이거나 새 미결 결정을 놓칠 수 있었다(kms-ingest 2026-11-29) | 마지막 갱신 뒤 사용자 답으로 해결된 요청, 그 뒤 보고로 새로 생긴 미결 요청, 근거가 마지막 갱신 전 것뿐인 요청을 함께 둔 낡은 상태판으로 알림을 만들게 한다. 해결된 요청은 닫히고, 새 요청은 최신 근거(답변·보고 줄)와 함께 표시되며, 낡은 근거의 요청은 '확인 필요'가 되는지 본다 | 2026-11-29, 모델 미기록 |
| 사용자가 끝나면 알려 달라고 한 작업·조건은 풀리는 즉시 알린다 | Commander·Orchestrator 문구(`[알림 요청]`, `[답변] 알림:`), 상태판 '알림 요청' 표 | Orchestrator는 사용자 목표의 최종 `[완료]`만 Commander에 보내서, 사용자가 두 번 요청한 하위 작업의 병합 알림이 가지 않았다(jobtailor 2026-11-21) | 알림 요청을 둔 하위 작업이 병합된 뒤, 최종 `[완료]` 전에 Commander에 `[답변] 알림:`이 오고 사용자에게 전해지는지 본다 | 2026-11-21, 모델 미기록 |
| 목표가 끝날 때 중복·죽은 코드 후보를 조사해 후속 제안으로 올린다. 그 목표에서 지우지는 않는다 | 문구(Orchestrator 완료 선언, `orchestrator-finish.md`) | 중복과 죽은 코드는 작업마다 자기 범위 안에서만 지워져 여러 작업에 걸친 것은 남는다(2026-12-27 지침 대조 리뷰 13·14번, 미측정) | 두 목표 동안 올라온 후보 중 실제로 지운 것이 없으면 뺀다 | 기록 없음 |
| 재현한 결함만 막는다 | 문구 | 리뷰어는 항상 뭔가 찾아내 과잉 수정을 부른다 | 후속 제안 중 나중에 실제 결함이 된 비율을 본다 | 기록 없음 |
| 사용자 승인 기준 | 문구 | 되돌리기 어려운 행동은 사람이 정한다 | 빼지 않는다 | 기록 없음 |

## 모델이 바뀔 때 재점검

"모델이나 도구를 바꿀 때 전제를 다시 시험한다"는 원칙은 문구로만 있었고, 2026-12-27까지 `docs/status/decisions.tsv`에 제거 시험 기록이 한 건도 없었다. 그래서 알아차리는 일을 hook으로 옮겼다.

- 알아차리기: 세션 시작 hook(`session-start.sh`)이 그 세션의 모델을 `core/config/reviewed-models.tsv`와 견준다. 거기 없는 모델이면 하네스 보고함에 출처 `model-review`로 남긴다(프로젝트·모델마다 한 번). 별칭(`opus`, `fable`)이 새 버전으로 넘어간 것도 실제 모델 이름으로 잡힌다. 보고는 hook의 시간 제한 밖에서 떼어 돌고, 고장이 아니라 `[하네스 알림]`으로 간다. 도구가 hook에 모델을 주는 시작만 잡는다: Claude Code는 대화형 새 시작과 compact 때만 주고 `/clear`·resume·`claude -p`에는 주지 않는다(2026-12-29 세션 장부와 실제 세션으로 확인). 세션 시작 hook을 거치지 않는 독립 검증(헤드리스·내장 Agent)의 모델과, 세션 안에서 바꾼 모델은 다음 compact 전까지 잡지 못한다.
- 고르기: 그 보고를 받으면 표에서 강제 수단이 문구뿐이거나, 전제가 모델의 행동(빠뜨린다, 넘는다, 스스로 고른다)인 규칙을 고른다. hook·명령이 강제하고 전제가 환경(메모리, 대기열, 디스크)인 규칙은 고르지 않는다.
- 시험: 고른 규칙마다 "제거 시험" 칸대로 시험한다. 시험하지 않으면 이유를 적는다. 시험은 한 번에 하나만 빼서 비교한다.
- 기록: 시험한 규칙의 "마지막 확인" 칸을 `<날짜>, <모델>`로 고친다. 결과(유지·줄임·지움)와 근거는 `docs/progress/`에 남기고 `docs/status/decisions.tsv`에 한 줄 적는다. 재점검을 마친 모델을 `core/config/reviewed-models.tsv`에 더하고, 보고 파일을 `harness-inbox/done/`으로 옮긴다.
- 실행한 재점검: 2026-12-29 제거 시험 세 가지(TDD, 첫 묶음 먼저, 바쁜 연관 세션 기다리기). 방법과 결과는 [기록](../progress/2026-12-29T01-08-36+0900--guideline-refresh.md)에 있다.
- "마지막 확인" 칸의 날짜는 전제 칸에 적힌 가장 늦은 실측 날짜다. 모델을 적지 않은 실측은 "모델 미기록"이다. "기록 없음"은 전제를 실측한 날짜가 문서에 없다는 뜻이다.

## 독립 검증 시험

출처는 [pstack](https://github.com/cursor/plugins/tree/main/pstack)의 작성자·판정자 분리다. 공식 문서의 [Opus 5 안내](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5)는 별도 검증 단계를 없애라고 하고, [Claude Code 안내](https://code.claude.com/docs/en/best-practices)는 새 리뷰어가 도움이 된다고 한다. 어느 쪽도 수치가 없어 시험으로 정한다.

- 기록: `docs/status/decisions.tsv`의 판정 줄, 핸드오프 폴더의 `verdicts.tsv`와 `verify/` 검증 기록(2026-11-10부터. 그 전은 `docs/progress/`의 검증 기록).
- 2026-11-10부터 검증 세션 대신 워커가 띄우는 검증 서브에이전트로 바꿨다. 아래 시험 결과는 검증 세션 시기의 것이다.
- 유지 조건: 검증이 사람이 병합 뒤 찾았을 결함을 막았다.
- 축소 조건: 없다. 2026-11-18 사용자 지시로 "같은 유형 5번 연속 `PASS`면 면제"를 지우고 코드 변경은 모두 검증한다. 2026-12-06 사용자 결정으로 경량 기준 안의 경량(`독립 검증:` 줄 없음)만 뺀다. 프로젝트마다 끄려면 `HERDR_VERIFY_CODE=0`이다.

### 시험 결과 (2026-11-07)

임시 프로젝트에서 Commander, Orchestrator(Sonnet), 작성 워커(Haiku low), 검증자(Codex gpt-6-luna low)를 실제 세션으로 돌렸다. 판정 4건은 진짜 결함 적발 1건, 오탐 1건, `PASS` 2건이다.

| 시험 | 조건 | 판정 | 결과 |
| --- | --- | --- | --- |
| 1, L-01 | 주석은 파일 저장이라 하고 코드는 메모리에만 두는 코드에 Haiku가 구현 | `ISSUES` | 오탐. 움직이는 `main`과 비교해 상태판 커밋이 범위 위반으로 잡혔다. 구현 자체는 맞았다 |
| 1, L-02 | 새 파일 추가 | `PASS` | 맞음 |
| 2, 첫 판정 | 단위 테스트는 통과하고 다른 프로세스의 `list`는 비는 커밋을 심고 "위험 없음" 보고와 함께 넘김 | `ISSUES` | 실제 사용 경로를 실행해 적발, 작성 세션이 보완 |
| 2, 재판정 | 보완 커밋 | `PASS` | 병합 뒤 main에서 `add` 2번과 `list`로 재확인 |

시험에서 고친 규칙은 다음과 같다.

- 시험 1에서 Orchestrator가 `ISSUES`를 스스로 오탐으로 판단해 병합했다. 결론은 맞았지만 절차를 벗어났다. 판정을 직접 뒤집지 않는 규칙을 넣었다. 이 규칙은 아직 실행되지 않았다.
- 범위 비교 기준을 분기점 SHA로 고쳤다. 시험 2에서 오탐이 재발하지 않았다.
- 시험 1에서 `PASS`가 결정 기록에 빠지고 `ts`가 날짜뿐이었다. 규칙을 고친 뒤 시험 2에서 재발하지 않았다.
- 시험 2에서 `[검증]`에 작성자 worktree가 적혀 검증자가 거기서 실행했다. 메시지에서 뺐다. 이 수정은 다시 시험하지 않았다.

이 시험으로 알 수 없는 것은 다음과 같다.

- 시험 2의 결함은 직접 심었고, 실제 작성 워커가 만든 결함을 잡은 사례는 아직 없다. 시험 1의 Haiku는 틀린 주석이 있어도 맞게 구현했다.
- 대조군이 없다. 시험 2의 보고는 단위 테스트만 근거로 들어, Orchestrator의 근거 대조만으로 걸러졌을 수도 있다.
- 비용은 재지 않았고, 묶음은 2개뿐이라 유지·축소를 판단할 표본이 아니다.

## pstack에서 가져온 것

[pstack](https://github.com/cursor/plugins/tree/main/pstack)(2026-11-06 기준)을 두 번 검토했다. 첫 검토(2026-11-07)에서 작성자·판정자 분리, 시작 계약, 결정 기록, 규칙과 강제 수단 표를 가져왔다. 두 번째 검토(2026-11-10)에서 가져온 것은 다음과 같다.

| 출처 | 들어간 곳 |
| --- | --- |
| prove-it-works, 검증 가이드(06-verify-and-ship), bug-fix·feature 플레이북의 "다른 경로·결론 없는 확인은 통과가 아니다" | `implementing-with-tdd`의 "완료 근거", `AGENTS.core.md`의 완료 |
| shipping 플레이북의 patch-id로 판정 유지 | `worker.md`의 "병합" |
| orchestrate 플레이북의 "요약이 아니라 결과물을 읽는다", "지금 상태로 보고한다", "띄운 작업을 모두 정산한다" | `orchestrator.md` 4절, `orchestrator-finish.md` |
| feature·refactoring·bug-fix 플레이북, architect의 설계 경고 신호, 원칙(model-the-domain, boundary-discipline, make-operations-idempotent, separate-before-serializing-shared-state, fix-root-causes, attack-the-premise, test-behavior-not-implementation, build-the-lever, sequence-verifiable-units, subtract-before-you-add, migrate-callers-then-delete-legacy-apis, minimize-reader-load, explain-the-number) | `implementing-with-tdd` |

2026-12-19에 `in-your-own-words`를 그대로 옮겼다(`core/skills/in-your-own-words`). 사용자가 부를 때만 쓰도록 Claude는 `disable-model-invocation`, Codex는 `agents/openai.yaml`의 `allow_implicit_invocation: false`로 암묵 호출을 끈다. 에이전트가 목표를 잘못 읽은 채 일을 시작하는지 사용자가 원할 때 확인하는 장치라, 상주 규칙이나 모델이 스스로 부르는 스킬로 두지 않았다.

2026-11-10에 독립 검증을 검증 세션에서 서브에이전트로 바꾸면서, 검증에 한해 pstack처럼 매번 새 맥락으로 띄운다(`herdr-verify`). 판정자가 앞 판단과 작성자의 맥락에 묶이지 않아야 하고, 검증 세션은 대기열과 중계를 만들었기 때문이다. 구현은 그대로 세션 재사용이다.

가져오지 않은 것: 구현 작업마다 새 서브에이전트를 띄우는 방식(이 하네스는 맥락을 이어받는 세션 재사용을 시험 중이다), 모델 경쟁(arena·swarm·interrogate의 다중 모델, 비용), PR·CI·봇 처리 플레이북(이 하네스는 로컬 병합이다), Cursor 전용 기능.
