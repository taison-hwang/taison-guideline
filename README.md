# Taison Guideline

herdr로 개발을 자율주행하는 기본 동작만 담은 하네스다. 사용자가 목표를 주면 세션들이 계획·배정·구현·검증·병합을 이어 가고, 사용자 결정이 필요할 때만 멈춘다. Codex와 Claude Code에서 함께 쓴다.

## 담은 것

| 스킬                         | 내용                                                                                      |
| ---------------------------- | ----------------------------------------------------------------------------------------- |
| `running-herdr-autopilot`  | Commander·Orchestrator·워커 역할, 의존성·맥락 연관도 기반 배정, 서브에이전트 사용 범위 |
| `managing-session-context` | 작업 경계의 `/clear`, 작업 중 auto-compact, 소프트 신호, compact 후 복구                |
| `writing-project-docs`     | 방향 문서, 개발 과정 기록, 작업 계획·상태판, 문서 분할·색인                             |
| `implementing-with-tdd`    | 실패 테스트 먼저 쓰는 TDD 절차, 뮤테이션 확인, 테스트 작성 규칙                          |
| `in-your-own-words`        | 사용자가 `/in-your-own-words`로 부를 때만 목표와 문제를 에이전트 말로 다시 말한다(pstack, MIT) |

그 밖에 세션 실행기·보고 명령·검사 실행기·사용량 집계(`core/bin/`), 역할 주입·컨텍스트·보고 누락 방지·편집 직후 검사 hook(`core/hooks/`), 프로젝트 템플릿(`templates/`)이 있다. 검사 관문과 TDD 절차·뮤테이션 확인 기준은 담지만, 검사 명령 자체(린트 도구, 테스트 러너, 뮤테이션 도구)와 언어별 설정은 담지 않는다. 프로젝트가 `harness.env`의 검사 명령, 프로젝트 지침(`.agents/project/`)의 "뮤테이션", 전용 스킬로 더한다.

컨텍스트 정책의 근거와 검증 결과는 [docs/policy/context-policy.md](docs/policy/context-policy.md), 규칙별 강제 수단과 전제, 독립 검증 시험은 [docs/policy/rules-and-enforcement.md](docs/policy/rules-and-enforcement.md)에 있다.

## 시작

### 1. 필요한 도구 설치

필요한 것: `hc`(herdr-core), `jq`, `git`, `rsync`, `python3`(3.9 이상. 설치기·명령·hook이 모두 쓴다), `claude` 또는 `codex`. 새 프로젝트의 기본 병합 방식(pr)은 `gh`(로그인 필요)와 `codex`도 쓴다. 준비할 것은 아래 "PR로 병합하기"에 있다.

`hc`는 herdr 앱과 따로 설치한다. herdr 앱은 hc(herdr-core) 위의 클라이언트 중 하나일 뿐이라, herdr 앱만 있으면 `hc` 명령이 없다. 실행기·보고 명령·스킬의 세션 띄우기, 라벨, 메시지가 모두 `hc`를 쓴다.

```bash
curl -fsSL https://releases.herdr.dev/core/install.sh | sh   # ~/.local/bin/hc 에 설치된다
hc --version                                                  # 예: hc 0.1.18. 안 나오면 ~/.local/bin 을 PATH에 넣는다
```

### 2. 프로젝트에 하네스 설치

새 프로젝트는 `init`, 이미 설치한 프로젝트는 `sync`로 실행기를 최신으로 맞춘다. 예전 실행기는 herdr 패널에서 `--here`를 거부한다.

```bash
bin/harness init <프로젝트 경로>    # 처음 설치
bin/harness sync <프로젝트 경로>    # 이미 설치한 프로젝트 갱신
```

이미 개발 중인 프로젝트에 `init`해도 있는 파일은 덮어쓰지 않는다. `AGENTS.md`는 내용을 그대로 두고, 하네스 규칙은 `<!-- harness:begin -->`·`<!-- harness:end -->` 두 줄 사이에만 넣는다. 두 줄이 없으면 파일 끝에 붙이니, 다른 곳에 두려면 옮긴다. `sync`는 이 사이만 고친다. 예외는 하나다. `.agents/project/instructions.md`가 없을 때 `## 프로젝트 규칙` 절이 있으면, `init`·`sync`가 그 본문을 그 파일로 한 번 옮긴다(아래 "프로젝트 고유 지침"). `CLAUDE.md`도 그대로 둔다. Claude Code는 `AGENTS.md`를 직접 읽지 않으므로, `CLAUDE.md`에 `@AGENTS.md` 줄이 없으면 하네스가 알려 준다. 그 줄을 넣는다.

하네스 전부터 있던 지침 파일(`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.cursorrules`, 하위 폴더의 지침 등)이 있으면, `init`이 그 목록과 통합 절차를 `docs/status/adopt-instructions.md`에 남긴다. `package.json`·`Makefile`에서 찾은 검사 명령 후보도 함께 적는다. Commander는 사용자의 첫 요청과 함께 이 통합을 Orchestrator에 넘긴다. 겹치는 말은 지우고, 명령·목적·규약은 하네스의 자리로 옮긴다. 하네스 규칙과 부딪히는 줄은 사용자가 정한다. 통합 전에는 진행 방식은 하네스 규칙을, 도메인·코드 규약은 프로젝트 지침을 따른다.

Claude Code는 `.claude/skills`에서만 스킬을 찾는다. 설치기는 보통 그 자리에 `.agents/skills`로 가는 링크를 둔다. 프로젝트가 이미 `.claude/skills`를 폴더로 쓰고 있으면 하네스 스킬을 하나씩 링크한다. 같은 이름의 프로젝트 스킬이 있으면 바꾸지 않고 알린다.

이미 하네스를 설치한 프로젝트는 `bin/harness sync --adopt <폴더>`로 같은 정리를 LLM에 맡길 수 있다. sync를 마친 뒤 루트 지침(`AGENTS.md`의 표시 밖 글, `CLAUDE.md`, `.claude/CLAUDE.md`, `GEMINI.md`, `.cursorrules`, `.github/copilot-instructions.md`)과 지금의 `.agents/project/`·`intent.md`를 읽어, 위 "옮길 곳" 정책(`templates/adopt-instructions.md`)대로 옮긴 초안을 `docs/status/adopt-proposal/`에 쓴다. 원문은 고치지 않는다. 하위 폴더 지침은 옮기지 않고 충돌만 본다.

- LLM은 `claude -p`(fable, 도구 없음), 없으면 `codex exec`(gpt-6.2-astra, 읽기 전용)다. 답은 JSON으로만 받고 파일은 하네스가 쓴다. `HARNESS_ADOPT_CMD`(표준 입력=프롬프트, 표준 출력=답)로 바꿀 수 있고, 시간 제한은 `HARNESS_ADOPT_TIMEOUT`(초, 기본 1200)이다.
- 초안이 쓸 수 있는 곳은 루트 지침 파일, `intent.md`, `.agents/project/`의 다섯 파일, `docs/design/`의 새 파일뿐이다. 하네스 표시 블록을 바꾸거나 `CLAUDE.md`의 `@AGENTS.md`를 지우는 초안은 만들지 않는다.
- `.claude`의 프로젝트 스킬·에이전트와 `.claude/settings.json`·`.codex/hooks.json`에 등록된 하네스 밖 hook도 읽어, 하네스 hook(컨텍스트 알림, compact 복구)·스킬·규칙과 겹치는 것을 "겹치는 자산" 표에 올린다. 이것들은 초안이 바꾸지 않는다. 글로 쓴 우선순위로는 hook과 스킬 호출을 막지 못하므로 사람이 정리한다.
- `README.md`의 충돌 표는 사용자가 정한다. 필요하면 `files/`를 직접 고친 뒤 `bin/harness sync --adopt-apply <폴더>`로 반영한다. 초안을 만든 뒤 원문이 바뀌었으면 반영하지 않는다. 버리려면 초안 폴더를 지운다.

설치한 뒤 다음을 채운다.

- `intent.md`와 `.agents/project/instructions.md`의 "프로젝트 규칙"(아래 "프로젝트 고유 지침")
- `.agents/harness.env`: `HERDR_AUTONOMOUS=1`은 권한 확인 없이 도는 모드다. 운영 자원이나 비밀에 닿는 프로젝트는 0으로 둔다.
- `.agents/harness.env`의 역할별 에이전트·모델(아래)

#### 프로젝트 고유 지침

하네스는 어느 프로젝트에나 같은 동작(역할, 관문, 보고)을 정한다. 그 프로젝트에만 해당하는 지침은 `.agents/project/` 폴더에 쓴다. 이 폴더는 프로젝트의 것이라 `sync`가 고치지 않으므로, 하네스를 갱신해도 프로젝트 지침은 그대로다.

| 파일 | 읽는 쪽 | 내용 |
| --- | --- | --- |
| `instructions.md` | 모든 역할 | 주업무, 검사 명령, 뮤테이션, 실제 동작 확인, 코드·도메인 규약 |
| `commander.md`·`orchestrator.md`·`worker.md` | 그 역할만 | 역할 하나에만 해당하는 지침. 필요할 때만 만든다 |
| `verifier.md` | 독립 검증 | 이 프로젝트에서 검증이 더 볼 항목. 필요할 때만 만든다 |

- 읽히는 길: `AGENTS.md`의 하네스 블록이 이 폴더를 가리키고, 세션 시작 hook(`session-start.sh`)이 `instructions.md`와 자기 역할 파일의 경로를 주입한다. 워커 이름(`worker-1` 등)은 모두 `worker.md`를 읽는다. 독립 검증은 hook을 타지 않으므로 `herdr-verify`가 `instructions.md`와 `verifier.md`의 경로를 검증 프롬프트에 넣는다. 검증받는 변경이 그 파일을 고쳤을 수 있어 그 저장소의 메인 체크아웃 파일을 가리킨다.
- `init`·`sync`는 `instructions.md`가 없을 때 한 번만 만든다. 그때 `AGENTS.md`에 `## 프로젝트 규칙` 절이 있으면(옛 판이 프로젝트 지침을 두던 자리) 그 절의 본문을 `instructions.md`로 옮기고, `AGENTS.md`의 그 절에는 옮긴 곳을 가리키는 한 줄만 남긴다. 절은 다음 1·2단계 제목이나 하네스 표시 앞까지이고, 코드 블록 안의 줄은 제목으로 보지 않는다. 옮긴 본문의 상대 링크(`[설계](docs/design/index.md)`)는 새 위치에서도 맞게 `../../`를 붙인다. 옮긴 내용은 출력으로 알리므로 커밋 전에 `git diff`로 확인한다. 절 이름이 다르면 옮기지 않고 틀만 만드니 직접 옮긴다.
- 하네스 사본(`.agents/skills/`의 하네스 스킬, `.agents/bin/`, `.agents/hooks/`)을 프로젝트에 맞게 고치지 않는다. 다음 `sync`에 지워진다. 바꾸고 싶은 것은 이 폴더에 쓴다. 하네스 규칙과 다르면 진행 방식(역할, 세션, 검사·검증 관문, 보고, 커밋)은 하네스 규칙을, 도메인·코드 규약과 검사 명령은 프로젝트 지침을 따른다.

#### 검사 명령

워커가 고친 코드는 두 관문에서 검사한다. 명령은 프로젝트가 `.agents/harness.env`에 정한다(프로젝트 지침의 "검사 명령"과 맞춘다).

```bash
HERDR_CHECK_CMD="npm run lint && npm run typecheck"               # 전체 검사의 가벼운 단계(잠금 없음)
HERDR_CHECK_HEAVY_CMD="npm test && npm run e2e"                    # 무거운 단계. 공용 대기열 아래서 돈다(비우면 없음)
HERDR_CHECK_FILE_CMD="npx eslint --no-warn-ignored {files}"        # 고친 파일만 빠르게. {files}에 목록이 들어간다
HERDR_CHECK_TIMEOUT=3600                                           # 실행 시간 제한(초). 대기열 대기는 세지 않는다. 넉넉하게
HERDR_CHECK_SKIP_PATHS="docs/* *.md"                               # 이것만 바뀌었으면 앞 PASS를 이어받는다(비우면 안 함)
HERDR_CHECK_AFFECTED_CMD="scripts/affected-check.sh {files}"       # 바뀐 파일에 영향받는 검사만(영향 검사). 끝 코드 4면 전체 검사
HERDR_CHECK_NARROW_CMD="scripts/narrow-check.sh {files}"           # 묶음 검사를 쓸 때만: 작업마다 도는 좁은 검사. 비우면 쓰지 않음
HERDR_CHECK_SCOPE_CMD="scripts/scope-check.sh {files}"             # 묶음과 병합 뒤에 전체 대신 고른 범위만(범위 검사). 비우면 전체 검사
HERDR_CHECK_DOCS_LIGHT=1                                           # 건너뛸 경로만 바뀐 작업의 [완료]는 빠른 파일 검사만(비우면 안 함)
HERDR_CHECK_COMMENT_ONLY_CMD="scripts/comment-only.sh {base} {files}" # 주석만 바뀌었는지 가리는 명령. 끝 코드 0이면 가벼운 단계만
HERDR_LIGHT_MAX_LINES=150                                          # 경량 작업의 바뀐 줄 상한. 넘으면 전체 검사
HERDR_LIGHT_DENY_PATHS="migrations/* */auth/*"                     # 바꾸면 경량으로 볼 수 없는 경로
```

| 관문                               | 언제                                                                                                        | 무엇을                                                                                                                                                                                      | 실패하면                                                                          |
| ---------------------------------- | ----------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------- |
| 셸 명령 직전 (`bash-guard.sh` hook) | Claude가 `Bash`, Codex가 셸 명령을 실행하기 직전(Codex의 도구 이름은 확인하지 않아 모든 도구에 걸고 명령이 있을 때만 본다) | 측정에서 되풀이된 함정: zsh의 따옴표 없는 `=` 낱말(`echo ====`), `timeout`·백그라운드로 감싼 `herdr-report`, 커밋 검사 건너뛰기(`core.hooksPath=/dev/null`, `--no-verify`), `git merge`·`rebase` 출력을 파이프로 넘긴 뒤 `&&`로 잇기, 화면 평문(`herdr pane read`, `--json` 없는 `hc read`)을 jq로 파싱하기. 따옴표 안 글자와 히어독 본문은 보지 않는다 | 실행하지 않고 고치는 방법을 돌려준다 |
| Orchestrator 역할 경계 (`role-guard.py` hook) | `HERDR_ROLE=orchestrator` 세션이 파일을 고치거나(Claude `Edit`·`Write`·`MultiEdit`·`NotebookEdit`, Codex `apply_patch`) 셸 명령을 실행하기 직전 | 워커의 일: `docs/status/`·`docs/progress/`·`~/.claude/herdr/` 밖 편집(셸 쓰기 포함), 검사·테스트·빌드 실행(`herdr-check`·`herdr-verify`의 실행, `make`·`go test`·`npm`·`npx` 등), 병합·rebase·push·worktree 같은 이력 변경, 상태 문서 밖 파일이 든 커밋. 조회(`herdr-check --status-of`, `git log`)와 지시 메시지 안의 명령 이름은 보지 않는다. `HERDR_ROLE_GUARD=0`이면 끈다 | 실행하지 않고 맡길 곳([배정]·[병합])을 돌려준다 |
| 편집 직후 (`check-edit.sh` hook) | Claude가 `Edit`·`Write`·`MultiEdit`·`NotebookEdit`, Codex가 `apply_patch`로 파일을 고칠 때마다 | `HERDR_CHECK_FILE_CMD`로 고친 파일만                                                                                                                                                      | 출력 끝부분을 에이전트에게 돌려줘 그 자리에서 고치게 한다. 편집은 되돌리지 않는다 |
| `[완료]` 보고 (`herdr-report`) | 워커가 `herdr-report "[완료] …"`를 실행할 때 | worktree면 커밋 안 된 변경이 없는지 확인하고 전체 검사. 메인 체크아웃에서 보내면 다른 세션의 변경이 섞여 있으므로 커밋된 HEAD만 보고, PASS 기록이 없으면 검사용 worktree에서 뒤에서 검사한다 | 보고를 보내지 않는다. 통과하면 보고 끝에 `검사 PASS <SHA>`를 붙인다 |
| `[병합완료]` 보고 (`herdr-report`) | 워커가 병합 뒤 `herdr-report "[병합완료] <작업 ID> <SHA> …"`를 실행할 때 | 그 SHA가 메인 체크아웃 HEAD에 들어 있는지 확인하고, 그 SHA의 검사 PASS 기록을 붙인다. 기록이 없으면 그 SHA를 뒤에서 검사한다 | SHA가 들어 있지 않으면 보내지 않는다 |
| `[병합대기]` 보고 (`herdr-report`) | 병합 방식 user에서 워커가 작업 브랜치를 올린 뒤 `herdr-report "[병합대기] <작업 ID> <PR 또는 브랜치> …"`를 실행할 때 | 작업 worktree인지, 커밋 안 된 변경이 없는지, 원격이 있으면 올린 브랜치가 HEAD와 같은지, 코드를 바꿨으면 독립 검증 PASS가 있는지 본다. 전체 검사 PASS 기록이 없으면 뒤에서 전체 검사를 돌린다 | 보내지 않는다 |
| 직접 승인·병합 막기 (`bash-guard.sh` hook) | 병합 방식 pr에서 워커·Orchestrator가 셸 명령을 실행하기 직전 | `gh pr review`의 승인·변경 요청, `gh pr merge`, 같은 일을 하는 `gh api` 쓰기, 기본 브랜치 push, 강제 push. 작업 브랜치의 일반 push, `gh pr create`, 읽기는 막지 않는다 | 실행하지 않고 `herdr-review`를 알려 준다 |
| 병합 전 최종 검토 (`herdr-review`) | 병합 방식 pr에서 리뷰가 승인으로 끝난 뒤, 병합 직전 | GitHub에서 다시 읽은 PR head SHA에 리뷰 승인이 있는지, 그 SHA의 검사 기록과 같은 패치의 독립 검증 PASS가 있는지, 원격 기본 브랜치의 최신 커밋을 담았는지, PR이 열려 있고 충돌이 없는지 본다 | 병합하지 않고 빠진 조건을 알린다(끝 코드 3) |

- 병합 방식(`HERDR_MERGE_MODE`, 비우면 auto): auto는 워커가 검사·검증 PASS 뒤 기본 브랜치에 빨리 감기로 병합한다. approve는 Orchestrator가 `[승인요청]`으로 사용자 승인을 받고 `[병합]`에 `승인: <근거>`를 적어야 한다. 승인 줄 없는 `[병합]` 지시는 role-guard가, 그 뒤의 `[병합완료]`는 `herdr-report`가 막는다. user는 하네스가 기본 브랜치에 커밋·병합하지 않는다. 워커는 브랜치를 원격에 올리고(PR을 열고) `[병합대기]`를 보내며, Orchestrator는 상태 문서를 고치기만 하고 커밋하지 않는다. 병합은 사용자가 한다. 사용자가 병합할 수 있게 `[병합대기]` 관문에서 전체 검사를 거친다. user를 고르면 작업 브랜치 push를 허락한 것이다. pr은 새로 `init`한 프로젝트의 기본값이다. 아래 "PR로 병합하기"를 따른다. 이미 설치한 프로젝트는 `sync`해도 방식이 바뀌지 않는다. 모르는 값이면 병합 보고와 Orchestrator의 커밋·`[병합]` 지시를 막는다.
- 영향 검사(`HERDR_CHECK_AFFECTED_CMD`): 있으면 일반 작업의 `[완료]` 관문은 기본 브랜치와 갈라진 뒤 바뀐 파일(지운 파일 포함)을 넘겨 그 파일에 영향을 받는 검사만 돌리고(`herdr-check --affected <기준>`) `영향 검사 PASS <SHA>`를 붙인다. 전체 검사(전체 회귀)는 `[병합완료]` 뒤 기본 브랜치 HEAD에서 뒤에서 돈다. 프로젝트에 하나씩 차례로 돌고, 차례가 오면 그때의 HEAD를 검사하므로 연달은 병합은 한 번에 덮는다. 실패하면 Orchestrator에 `[진행] <작업 ID> 병합 뒤 전체 검사 FAIL <SHA>`가 간다. 명령이 끝 코드 4(범위를 정할 수 없음: 의존성 목록·빌드 설정 변경 등)를 내면 그 자리에서 전체 검사를 돈다. 고르는 방법은 언어마다 다르다(`templates/harness.env`의 설명). 비우면 관문은 전체 검사다.
- 묶음 검사(`HERDR_CHECK_NARROW_CMD`, 비우면 쓰지 않음): 있으면 일반 작업의 `[완료]` 관문은 영향 검사 대신 이 명령만 돌고(`herdr-check --narrow <기준>`) `좁은 검사 PASS <SHA> · 묶음 검사 전`을 붙인다. Orchestrator는 받아들인 작업을 모아 워커 하나에 `검사 묶음: <작업 ID> <판정 SHA>` 줄로 맡기고, 그 워커가 한 브랜치에 합쳐 `herdr-check --batch <묶음 ID>`를 돌린다. 이 명령은 작업마다 독립 검증 PASS를 받은 패치가 적힌 차례로 그대로 들어 있을 때만 전체 검사를 돈다. 묶음의 `[완료]`는 이 확인으로 새 독립 검증을 대신하고 전체 검사 PASS만 받는다. 급한 작업은 `[배정]`의 `검사 묶음: 제외`로 빼면 영향 검사를 돈다. 좁은 검사 기록은 전체 검사 PASS가 아니다: 따로 병합하면 병합 뒤 전체 검사가 돌고, `[병합대기]`는 전체 검사를 돈다. 이 칸이 있으면 어느 역할이든 전체 검사를 통과한 커밋과 파일이 같거나 건너뛸 경로만 다른 커밋은 조상이 아니어도 그 PASS를 이어받는다(문서 커밋 위로 rebase한 묶음을 다시 검사하지 않는다). 명령의 끝 코드와 결과 파일(`HERDR_SCOPE_RESULT`)의 약속은 `templates/harness.env`에 있다. 이 명령 안의 `herdr-queue run`이 대기열에서 기다린 시간은 `HERDR_CHECK_TIMEOUT`에 세지 않는다.
- 범위 검사(`HERDR_CHECK_SCOPE_CMD`, 비우면 쓰지 않음): 있으면 검사 묶음(`herdr-check --batch`)과 병합 뒤 검사(`herdr-check --merged`)가 전체 검사 대신 이 명령이 고른 범위만 돌고 `범위 검사 PASS <SHA> · 범위: …`를 붙인다. 병합 뒤에는 마지막 덮인 지점부터 기본 브랜치 HEAD까지를 본다. 덮인 지점은 전체 검사 PASS 커밋이거나 덮인 지점부터 자기까지 범위 검사로 이어진 커밋이다. 통과했을 때만 앞으로 가므로 실패·빠짐·강제 종료 뒤의 범위와 `[병합완료]` 없이 든 커밋은 다음 검사에 들어간다. 이미 덮인 커밋을 병합하면 아무것도 돌지 않는다. 명령이 범위를 정하지 못하거나(끝 코드 4), `scope` 줄이 없거나, 시간 제한을 넘기거나, 덮인 지점이 없으면 전체 검사를 돈다. 이 칸이 있으면 전체 검사 명령도 끝 코드 77과 `notrun` 줄로 이 기계에서 못 돌린 것을 알릴 수 있다. 그 기록은 `일부 미실행(통과 아님) <SHA> · 범위: … · 못 돌림: …`이고 `herdr-check`는 끝 코드 77로 끝난다. 묶음의 `[완료]`와 `[병합완료]`는 두 표시로도 가지만, `[병합대기]`와 완료 선언에는 전체 검사 PASS가 필요하다. 명령의 약속은 `templates/harness.env`에 있다.
- 문서만·주석만 바뀐 작업: 기본 브랜치와 갈라진 뒤 바뀐 파일이 모두 `HERDR_CHECK_SKIP_PATHS`면(`HERDR_CHECK_DOCS_LIGHT=1`) `[완료]` 관문은 빠른 파일 검사만 돌고 `문서만 검사 PASS <SHA>`를, 나머지 파일이 주석만 바뀌었다고 `HERDR_CHECK_COMMENT_ONLY_CMD`가 답하면 `HERDR_CHECK_CMD`와 빠른 파일 검사만 돌고 `주석만 검사 PASS <SHA>`를 붙인다. 둘 다 전체 검사 PASS가 아니다: `[병합완료]`는 영향 검사처럼 보내고 병합 뒤 검사가 따로 돌며, `[병합대기]`는 전체 검사를 돈다. 판별 명령이 실패하면 코드가 바뀐 것으로 본다. 독립 검증이 필요한지는 이 기록과 상관없이 정한다. 두 설정을 비우면 쓰지 않는다.
- 경량 작업(`[배정]`에 `등급: 경량`): `[완료]`는 기준과 갈라진 뒤 바뀐 파일 전체에 `HERDR_CHECK_FILE_CMD`만 돌리고(`herdr-check --light`) `가벼운 검사 PASS <SHA>(경량)`을 붙인다. 바뀐 줄이 `HERDR_LIGHT_MAX_LINES`를 넘거나 `HERDR_LIGHT_DENY_PATHS`를 건드리면 전체 검사로 돌린다. 병합 방식 `pr`에서 `HERDR_CHECK_FILE_CMD`가 비어 있을 때도 전체 검사로 돌린다. `[병합완료]`는 영향 검사와 같이 곧바로 보내고 병합 뒤 전체 검사를 뒤에서 돌린다. 문서만 바꾸면 독립 검증을 하지 않고, 코드를 바꾸면 아래 독립 검증을 받는다. 등급은 hook이 `[배정]`에서 읽어 `received.tsv`에 남긴다.
- Orchestrator는 `검사 PASS <SHA>`, `영향 검사 PASS <SHA>`, `문서만 검사 PASS <SHA>`, `주석만 검사 PASS <SHA>`, `좁은 검사 PASS <SHA>`(묶음에 넣을 뿐 따로 병합하지 않는다), `범위 검사 PASS <SHA>`·`일부 미실행(통과 아님) <SHA>`(묶음만), `검사 미설정`(경량은 `가벼운 검사 PASS`)이 붙지 않은 `[완료]`를 받지 않는다. 워커가 쓴 설명이 아니라 이 기록으로 통과를 판단한다.
- 독립 검증(`[배정]`에 `독립 검증: <확인 항목>`이 있거나, `HERDR_VERIFY_CODE=1`(기본)에서 작업 worktree가 문서(`docs/*`, `*.md`) 밖의 파일을 바꿨을 때. 경량은 경량 기준을 넘을 때만): 검증 세션을 따로 두지 않고 워커가 자기 작업마다 검증 서브에이전트(`herdr-verify`)를 띄운다. `HERDR_VERIFIER_*`의 도구·모델·effort로 헤드리스 세션(`codex exec`·`claude -p`)을 그 SHA에 고정한 검증 전용 worktree에서 띄우고(워커가 Claude Code이고 검증 도구가 claude면 Claude Code 내장 Agent. 아래 "검증 수단"), hook이 저장한 `[배정]` 원문과 기본 브랜치와 갈라진 곳부터의 범위만 넘긴다. `[완료]` 관문은 그 패치(`git patch-id`)의 판정 PASS가 있어야 보내고 `독립 검증 PASS <SHA> <기록>`을 붙인다. 판정이 없으면 검사와 함께 뒤에서 돌린다(내장 Agent 조합은 예외: 판정이 없으면 검사도 검증도 시작하지 않고 "먼저 `herdr-verify`"를 안내하며 끝 코드 3으로 거절한다. 검증을 먼저 받고 `[완료]` 때 검사가 돈다. 아래 "검증 수단"). ISSUES면 워커가 직접 받아 고치고, 다음 검증은 앞 기록을 받아 지적 항목만 본다. `HERDR_VERIFY_MAX_ROUNDS`를 넘으면 `[차단]`이다.
- 마지막 PASS 이후 바뀐 파일이 모두 `HERDR_CHECK_SKIP_PATHS`(glob, `*`는 `/`도 넘는다)에 맞으면 검사를 다시 돌리지 않고 그 PASS를 이어받는다. 보고에는 `검사 PASS <SHA> 이어받음 <앞 SHA>`로 붙는다. 파일 이동은 옮기기 전 경로도 보므로 코드를 문서 폴더로 옮겨도 이어받지 않는다. 검사가 그 파일을 읽으면(문서 링크 검사 등) 넣지 않거나 `!<glob>`으로 뺀다(적는 순서와 무관). `HERDR_CHECK_COMMENT_ONLY_CMD`가 있으면 나머지가 주석만 바뀐 때에도 가벼운 단계까지만 돌고 이어받는다.
- 시간 제한은 정상 실행의 가장 긴 시간보다 넉넉하게 둔다. 두 단계의 실행 시간에만 걸고 대기열에서 기다린 시간은 세지 않는다. 넘기면 FAIL로 끊기고, 지난 PASS 중 가장 긴 검사 시간을 함께 알려 준다.
- 무거운 단계는 이 기계의 모든 프로젝트가 함께 쓰는 대기열(`herdr-queue`) 아래서 돈다. 아래 "공용 검사 대기열"을 본다.
- 전체 검사 결과는 HEAD SHA에 묶여 기록된다. 이미 통과한 커밋은 `herdr-check`를 다시 불러도 돌지 않는다. 워커가 먼저 `herdr-check`를 돌려 통과했으면 보고 때 다시 돌리지 않는다. `herdr-check --status-of <SHA>`로 커밋 하나의 기록을 본다. 검사가 오래 걸리면 `herdr-report --bg`로 뒤에서 돌린다(아래 "뒤에서 도는 검사와 쌓기").
- `HERDR_CHECK_CMD`가 비어 있으면 막지 않고 보고에 `검사 미설정`을 붙인다. `HERDR_CHECK_FILE_CMD`가 비어 있으면 편집 hook은 아무것도 하지 않는다. 이 프로젝트 저장소(worktree 포함) 밖의 파일(인계 폴더, 스크래치패드, 다른 저장소)을 고칠 때도 검사하지 않는다.
- 테스트는 편집마다 돌지 않도록 `HERDR_CHECK_FILE_CMD`에 넣지 않는다.
- worktree에는 `node_modules` 같은 설치물이 없을 수 있다. 검사는 고친 파일이 있는 작업 트리에서 돌므로, 검사 명령이 거기서 돌 수 있게 준비하는 것은 프로젝트 몫이다.
- 직접 돌려 보기: `.agents/bin/herdr-check`(전체), `.agents/bin/herdr-check --files <파일>`(빠른 검사), `.agents/bin/herdr-check --status`(지금 HEAD의 기록).
- Codex의 편집 hook은 hook 신뢰가 필요하다. 자율 모드(`HERDR_AUTONOMOUS=1`)는 실행기가 신뢰 확인을 건너뛰고, 아니면 Codex에서 `/hooks`로 한 번 신뢰한다.

#### PR로 병합하기(`HERDR_MERGE_MODE=pr`)

워커가 작업 브랜치를 올리고 PR을 연 뒤 `herdr-review <작업 ID>`를 부르면, PR 에이전트가 PR의 head 커밋에 고정한 worktree에서 변경을 `[배정]` 원문과 견줘 읽는다. 판정은 PR에 실제 승인이나 변경 요청으로 남고, 승인이면 병합 전 최종 검토를 거쳐 그 커밋만 병합 커밋 방식으로 병합한다. 독립 검증 관문은 그대로 있고 PR 리뷰가 더해진다.

준비할 것:

- GitHub 원격(`origin`)과 `gh` 로그인. 이 계정이 PR을 만들고 병합한다. 없으면 이유를 알리고 멈추며, 로컬 병합으로 바꾸지 않는다.
- 별도 리뷰 주체. GitHub에서는 PR 작성자가 자기 PR을 승인할 수 없다. 리뷰용 계정이나 GitHub App을 연결하고, 그 토큰을 출력하는 명령을 `HERDR_REVIEW_TOKEN_CMD`에 적는다. 토큰 값은 `harness.env`에 적지 않는다(커밋되는 파일이다). 없으면 리뷰까지만 돌고, PR에 남기는 단계에서 멈춘 뒤 연결 방법을 알려 준다. 댓글이나 커밋 상태로 대신하지 않는다.
- codex. 정한 모델을 쓸 수 없으면 ERROR로 끝나고 다른 모델로 바꾸지 않는다.

```bash
HERDR_MERGE_MODE=pr
HERDR_PR_REVIEWER_TOOL=codex        # 비우면 이 세 값이다. 도구는 codex만 쓴다
HERDR_PR_REVIEWER_MODEL=gpt-6.3-astra
HERDR_PR_REVIEWER_EFFORT=medium
HERDR_REVIEW_TOKEN_CMD="gh auth token --user <리뷰 계정>"
```

- 시간 제한과 되풀이 상한은 독립 검증의 `HERDR_VERIFY_TIMEOUT`·`HERDR_VERIFY_MAX_ROUNDS`(변경 요청 횟수)·`HERDR_VERIFY_MAX_ERRORS`를 함께 쓴다.
- 리뷰마다 `<handoff>/reviews.tsv`에 한 줄, 지적 전문은 `<handoff>/review/`에 남는다. 독립 검증의 장부와 회차에는 섞이지 않는다.
- Orchestrator가 메인 체크아웃에서 고친 상태 문서는 워커가 `herdr-state-docs carry`로 작업 PR에 싣는다. 병합 뒤 `herdr-state-docs sync`가 메인 체크아웃을 원격에 맞추고, 그 사이 고친 내용은 남긴다.
- GitHub를 쓰지 않는 프로젝트는 `HERDR_MERGE_MODE`를 비우거나 다른 값으로 바꾼다.

#### 역할별 에이전트·모델

Commander, Orchestrator, 워커, 독립 검증 서브에이전트가 쓸 에이전트(codex | claude)와 모델·effort를 `.agents/harness.env`에 정한다. Commander와 Orchestrator는 세션을 띄울 때 도구를 적지 않고 이 값을 따른다. 정하지 않으면 띄우는 세션이 자기와 같은 에이전트를 고르기 쉽다.

```bash
# 템플릿 기본값
HERDR_COMMANDER_TOOL=codex          # --here commander 에서 도구를 생략하면 쓴다
HERDR_COMMANDER_MODEL=gpt-6.1-sol
HERDR_COMMANDER_EFFORT=high
HERDR_ORCHESTRATOR_TOOL=claude
HERDR_ORCHESTRATOR_MODEL=           # 비우면 실행기 기본 표(claude는 fable/medium). claude 별칭은 그 계열의 최신 버전으로 뜬다
HERDR_ORCHESTRATOR_EFFORT=
HERDR_WORKER_TOOL=claude
HERDR_WORKER_MODEL=opus
HERDR_WORKER_EFFORT=medium
HERDR_VERIFIER_TOOL=codex           # 독립 검증 서브에이전트(herdr-verify). 작성자와 다른 도구를 권한다
HERDR_VERIFIER_MODEL=gpt-6.2-astra
HERDR_VERIFIER_EFFORT=high
HERDR_VERIFIER_FALLBACK_TOOL=claude # codex를 쓰지 못할 때(한도, 미설치, 판정 없이 곧바로 끝남)
HERDR_VERIFIER_FALLBACK_MODEL=fable
HERDR_VERIFIER_FALLBACK_EFFORT=medium
HERDR_VERIFY_TIMEOUT=3600           # 검증 한 번의 실행 시간 제한(초). herdr-queue 대기열에서 기다린 시간은 세지 않는다. 넘기면 ERROR(내장 Agent는 아래 합)
HERDR_VERIFY_WAIT_MAX=7200          # 그 검증이 멈춘 대기열에서 기다린 시간의 상한(초). 대기열이 움직이면 새로 잰다. 넘기면 ERROR. 내장 Agent 요청은 둘의 합을 수명으로 쓴다
HERDR_VERIFY_MAX_ROUNDS=3           # [배정]마다 같은 작업을 검증할 수 있는 횟수
HERDR_VERIFY_CODE=1                 # 코드를 바꾼 작업은 경량·줄 없음이어도 검증. 0이면 `독립 검증:` 줄이 있는 일반 작업만
HERDR_MAX_WORKERS=3                 # 워커 수 상한
HERDR_LINKED_PROJECTS=             # Commander가 연락할 수 있는 연동 프로젝트 라벨(공백 구분)
HERDR_ENDREPORT_GRACE=300          # 종료 보고가 Commander에 전달될 때까지 기다리는 초
```

| 값       | 정하는 순서                                                                                |
| -------- | ------------------------------------------------------------------------------------------ |
| 에이전트 | 실행기 인자(`codex`·`claude`) > `HERDR_<역할>_TOOL`. 둘 다 없으면 실행기가 거부한다 |
| 모델     | `HERDR_<역할>_MODEL`(있으면 고정) > `--model` 인자 > 기본 표                           |
| effort   | `HERDR_<역할>_EFFORT`(있으면 고정) > effort 인자 > 기본 표                               |

- harness.env에 모델·effort를 적으면 그 역할의 세션은 늘 그 값으로 뜬다. Orchestrator가 작업에 맞춰 다른 값을 인자로 주면 실행기가 거부한다. 작업마다 Orchestrator가 고르게 하려면 비워 둔다.

- 세션 역할은 `COMMANDER`, `ORCHESTRATOR`, `WORKER`다. 검증 세션(`verifier-*`)은 띄우지 않는다(실행기가 거부한다). `VERIFIER` 설정은 워커가 띄우는 독립 검증 서브에이전트가 쓴다. `HERDR_VERIFIER_TOOL`이 비어 있으면 워커 설정(effort는 high)을 쓴다.
- 검증 서브에이전트는 작성자의 맥락에 묶이지 않게 워커와 다른 도구, 상위 모델과 high effort로 두기를 권한다.
- `*_MODEL`·`*_EFFORT`는 실제 도구가 `*_TOOL`과 같을 때만 쓴다. 다른 도구를 인자로 주면 그 도구의 기본 표를 쓴다(codex 모델 이름이 claude에 넘어가지 않게).
- 검증 도구가 codex인데 쓰지 못하면 `HERDR_VERIFIER_FALLBACK_*`로 바꿔, 그 도구의 최상위 모델·medium 헤드리스 세션(claude는 `claude -p … --model fable --effort medium`. 워커가 Claude Code면 같은 모델·effort의 내장 Agent. 아래 "검증 수단")으로 검증한다. 모델·effort를 비우면 claude는 `fable`, effort는 `medium`이고, 값을 적으면 그 값을 쓴다. 대체 도구는 `claude`만 띄운다. 대체 도구를 비우거나 `codex`로 두면 바꾸지 않는다: codex가 없거나 한도면 띄우지 않고 `[판정] … 검증 보류`로 알리고(횟수·ERROR에 세지 않음), codex가 판정 없이 끝나면 ERROR로 센다. `claude` 밖의 도구를 적었거나 `claude` 명령이 설치돼 있지 않으면 띄우지 않고 `[판정] … 검증 보류`로 알린다(codex가 판정 없이 끝난 뒤에도 같다. 횟수·ERROR에 세지 않음). 쓰지 못하는 경우: 한도가 `HERDR_VERIFIER_LIMIT_PCT` 이상일 때, codex 명령이 없을 때, codex가 판정 없이 곧바로 끝났을 때(로그인·모델 거절 등, 시간 초과는 제외). 마지막 경우는 같은 검증을 대체 도구로 한 번 더 돌리고 codex의 실패는 기록에만 남긴다.
- 검증 수단(사용자 결정 2026-11-27): 워커 세션(`HERDR_TOOL`, 없으면 `HERDR_WORKER_TOOL`)이 Claude Code이고 검증 도구가 `claude`(직접 또는 대체)면 `claude -p`를 띄우지 않고 Claude Code 내장 Agent(`herdr-verifier`)로 검증한다. 다른 조합은 그대로다.

  | 워커 세션 | 검증 도구(직접·대체) | 검증 수단 | 워커가 할 일 |
  | --- | --- | --- | --- |
  | codex·Claude Code | codex | `codex exec` 헤드리스 세션 | 없음 |
  | codex | claude | `claude -p` 헤드리스 세션 | 없음 |
  | Claude Code | claude | Claude Code 내장 Agent `herdr-verifier` | 전경에서 `herdr-verify <작업 ID>`를 부르고(끝 코드 8, `--bg`도 같다), 안내대로 Agent 도구를 `subagent_type "herdr-verifier"`, `prompt "herdr-verify <요청 ID>"` 한 줄로 부른다. 덧붙이지 않는다. 판정이 기록되면 `herdr-report "[완료] …"`를 보낸다. 끝 코드 8이 "이미 돌고 있다"면 부르지 않고 `herdr-verify --status <작업 ID>`로 판정을 본다 |

  - 흐름: 검증은 작성 세션이 전경에서 `herdr-verify <작업 ID>`를 부르는 것으로만 시작한다. `herdr-verify`가 횟수·패치·검증 전용 worktree·프롬프트를 지금과 같이 준비하고(모델·effort는 설정값, effort를 비우면 직접이든 대체든 `medium`. 작성 세션의 메모 `--focus`는 앞 판정이 있을 때만 넘긴다) 요청 파일(`<handoff>/agent-verify/<요청 ID>.json`)을 만든 뒤, 부를 에이전트와 요청 ID를 찍고 끝 코드 8로 바로 끝난다. `--bg`도 뒤로 떼지 않고 똑같이 끝난다. 어떤 스크립트도 세션에 검증 요청을 보내지 않고(`hc send` 없음), 요청의 시작·종료를 기다리며 뒤에 남지 않는다. 스크립트는 Agent를 부를 수 없어 결국 작성 세션이 불러야 하기 때문이다. `[완료]` 관문(`herdr-report`, 전경·`--bg`)은 HEAD 패치의 판정이 없으면 검사·검증을 시작하지 않고 "먼저 `herdr-verify <작업 ID>`"를 표준 출력에 안내하고 끝 코드 3으로 거절한다. 판정 PASS 뒤 다시 보내면 지금처럼 검사를 거쳐 `[완료]`가 간다. ISSUES·BLOCKED면 그 판정과 기록을 안내하고 보내지 않는다. 그래서 이 조합은 검증과 검사가 차례로 돌아(헤드리스 조합은 함께 돈다) 검사 시간만큼 늦어지고, ISSUES 때 Orchestrator로 가던 `[진행]`과 검사 거두기가 없다(검사가 검증 뒤에 돌기 때문). 판정이 없을 때의 거절은 경량 배정에서도 경량 검사보다 먼저 한다. codex를 고른 설정에서 codex가 실패해 대체 claude, 곧 내장 Agent로 넘어가는 경우: 뒤에서 도는 검증(`--bg`로 뗀 실행, `[완료]` 관문이 검사와 함께 띄운 실행)은 요청을 만들지 않고 `[판정] … 검증 보류`(끝 코드 7, 횟수·오류에 세지 않음)로 전경 호출을 안내한 뒤, 끝나면서 검증 worktree를 거둔다(알림을 받은 순간에는 아직 남아 있을 수 있다. hook을 쓸 수 없어 보류할 때도 같다). 뒤에서 작업 잠금을 기다리는 사이 전경 호출이 그 패치의 요청을 만들었으면 그 요청을 안내하지 않고 같은 보류로 전경 호출을 안내한다. 어느 경우에도 Agent 호출문은 보내지 않는다. codex가 도는 사이 재배정되면 대체 요청은 그때의 새 원문으로 만든다. 전경 호출이 만든 그 요청이 열려 있으면(같은 패치·같은 원문, 수명 안) `--bg`와 `[완료]` 관문도 이 조합과 같이 다룬다(뒤로 떼지 않고 그 요청을 안내하거나, 판정이 없다고 거절한다). ISSUES·BLOCKED·ERROR 처리, 횟수(`HERDR_VERIFY_MAX_ROUNDS`)·오류 횟수, 패치 묶음, 앞 기록 넘기기는 헤드리스 세션과 같다.
  - 하네스가 지키는 것: PreToolUse hook(`.agents/hooks/verify-agent.py pre`)이 Agent 호출의 prompt·model·effort를 요청에 준비된 값으로 바꿔 넣는다. prompt가 그 한 줄이 아니면(설명 덧붙임), 모르는·이미 시작한·만료된 요청이면, 서브에이전트 안에서 부르면 거부한다. 사용자 정의 에이전트라 fork가 아닌 새 맥락에서 돈다. 모델·effort는 hook 값이 정의 파일과 세션 effort보다 앞선다. 판정 줄과 기록은 SubagentStop hook(`verify-agent.py stop`)이 에이전트의 마지막 메시지로 만든다(최종 보고를 `SubagentHandback` 호출로 넘기면 그 message). 마지막 메시지의 마지막 줄이 판정 줄이어야 하고, 본문 중간의 판정 문구(앞 기록 인용 등)는 판정이 아니다(받은 프롬프트가 준비된 것과 다르면 ERROR). 일반 글로 끝낸 멈춤은 마지막 줄이 판정 줄이 아니면 끝난 것으로 보지 않는다. SubagentStop은 에이전트가 자기 백그라운드 작업(대기열에 넣은 실행 등)을 기다리며 응답을 끝낼 때도 오기 때문이다. 요청과 검증 worktree를 그대로 두고 "전경에서 끝까지 기다리고, 못 하면 `판정: BLOCKED`로 끝내라"며 돌려보내고(`decision: block`), 뒤에 온 판정 줄을 기록한다. 두 번 돌려보낸 뒤에도 판정 줄 없이 멈추면 ERROR로 닫는다. 최종 보고를 넘긴 멈춤은 실행이 끝난 것이라, 그 마지막 줄이 판정 줄이 아니면 돌려보내지 않고 바로 ERROR로 닫는다. `verdicts.tsv`의 도구 칸은 `claude-agent`, 모델·effort 칸은 서브에이전트 기록의 실제 값이다(기록에 없으면 요청 값). `claude-agent` 줄은 증거(그 작업·패치의 요청, 서브에이전트 기록, 프롬프트 해시, 마지막 메시지)가 맞을 때만 판정으로 본다. 주 세션과 다른 서브에이전트가 기록·`verdicts.tsv`·요청·검증 worktree·서브에이전트 기록을 쓰거나, 주 세션이 hook을 직접 부르는 것을 막는다. codex 실패 뒤 넘어간 요청의 프롬프트도 내장 Agent용으로 다시 만든다.
  - 요청 상태(대기·실행 중·끝남·만료·바뀜)와 그것을 바꾸는 사건(`herdr-verify`의 새 요청·같은 패치·같은 원문 재호출·패치나 원문이 바뀐 뒤의 호출·`--status`, Agent 호출 접수, 에이전트 종료·호출 실패, 실행·수명 상한, `herdr-clean`)은 `core/hooks/verify-agent.py` 머리 주석의 표 한 곳에 적고, 시험 이름의 `[S-x]`가 그 칸이다. 모든 사건은 요청 폴더 잠금 안에서 상태를 다시 읽고 바꾼다. 지키는 것: 접수한 요청은 그 에이전트의 종료·Agent 호출 실패·수명 상한으로만 끝나고 그때 판정 또는 ERROR 줄이 꼭 하나 남는다(다시 부름·`herdr-clean`이 닫거나 검증 폴더를 지우지 않는다. 예외는 Agent 호출이 오류로 끝난 것이 주 세션 기록에 남은 요청으로, 아래 "조기 실패"대로 다시 부를 때 닫는다. 다른 패치나 바뀐 원문의 요청이 돌고 있으면 새 검증을 만들지 않고 보류하고, 그 판정을 볼 `herdr-verify --status --sha <앞 SHA> <작업 ID>`를 알린다). 시작하지 않은 요청을 닫을 때는 줄을 남기지 않는다("횟수·오류에 세지 않음"). 다시 부르면 그때 상태 하나로 안내한다: 시작 전이면 부를 방법, 돌고 있으면 `--status`, 그사이 끝났으면 부르라고 하지 않고 그 판정. 같은 패치·같은 `[배정]` 원문이면 같은 요청을 안내하고, 패치나 원문이 바뀌었으면(재배정) 앞의 시작 전 요청을 줄 없이 닫고 새 원문으로 새 요청을 만든다(Agent에 옛 원문이 넘어가지 않는다). 수명은 사용 기한이라 지나도 저절로 닫히지 않고, 그 요청을 다음에 다루는 호출(다시 부름·Agent 호출·`herdr-clean`)이 줄 없이 닫고 검증 worktree를 거둔다. `[배정]` 원문은 작업 잠금을 쥔 뒤에 읽으므로, 잠금을 기다리는 사이 재배정되어도 옛 원문으로 요청을 만들거나 새 요청을 닫지 않는다. 한계: 전경 `herdr-verify` 둘이 겹쳐 같은 안내를 받고 한쪽이 먼저 부르면, 안내대로 한 다른 호출은 "이미 시작했다, 판정을 기다린다"·"끝났다, `--status`"로 거부된다(판정은 하나만 남는다).
  - 조기 실패: `PreToolUse`는 호출 접수이며 모델 실행 성공을 뜻하지 않는다. quota/429 등으로 Agent 도구 실행이 실패하면 `PostToolUseFailure`의 `session_id`·`tool_use_id`가 맞는 요청만 `done / ERROR`로 닫고 ERROR 한 줄을 남긴다. 정상 `SubagentStop`과 실패 이벤트가 중복돼도 처음 닫힌 결과를 유지하고, 소유 표지가 맞는 worktree만 정리한다. ERROR는 검증 횟수에 세지 않고 오류 횟수에는 남으므로 같은 SHA를 다른 가용 모델로 재개할 때도 이전 기록과 제한을 유지한다. 필수 실패 hook의 관리 등록이 없으면 검증을 보류하므로 먼저 `bin/harness sync <프로젝트 경로>`로 갱신한다. sync는 사용자 hook과 matcher를 보존하면서 정해진 `Agent` 실패 handler를 보장한다. 별도 정규식 엔진으로 사용자 matcher를 해석하지 않으며, 중복 실패 callback도 한 번만 기록한다. `PostToolUseFailure`가 오지 않을 수도 있다(API 사용 한도로 끝난 Agent의 요청이 running으로 남아 수명 동안 새 검증을 막은 사례). 그래서 `herdr-verify`를 다시 부를 때 실행 중인 요청마다 주 세션 기록(transcript)에서 그 `tool_use_id`의 `tool_result`를 찾아, `is_error`이거나 내용이 `Agent terminated early due to an API error`로 시작하거나, Claude Code가 전달한 그 호출의 실패 알림(`<task-notification>`의 `<status>failed</status>`. Agent를 뒤에서 띄우는 판은 실패를 도구 결과가 아니라 이 알림으로 남긴다. 사람이 보낸 글에 인용된 알림은 세지 않는다)이 있으면 같은 형식의 `done / ERROR` 한 줄로 닫고 새 요청을 만든다(패치가 달라도 닫는다. 닫았다고 표준 오류에 알린다. 그 ERROR로 `HERDR_VERIFY_MAX_ERRORS`에 닿으면 새 요청을 만들지 않고 끝 코드 7로 끝난다). 오류가 아닌 결과(정상 결과, 에이전트가 자기 백그라운드 작업을 기다린다는 중간 안내)나 읽을 수 없는 기록으로는 닫지 않는다. `SubagentStart`·`StopFailure`만 보고 다른 요청을 추측해 닫지 않으며, 기록에 오류 결과도 남지 않는 강제 종료는 기존 수명 상한 경로로 처리한다. `herdr-verify --cancel`은 잠금을 쥔 `herdr-verify` 프로세스를 끄는 것이라 내장 Agent 요청을 닫는 데는 쓸 수 없다. 이벤트 계약은 [Claude Code 공식 hook 문서](https://code.claude.com/docs/en/hooks#posttoolusefailure)를 따른다.
  - 쓸 수 없으면(에이전트 정의 `.claude/agents/herdr-verifier.md`나 hook이 없음, `disableAllHooks`) `claude -p`로 돌아가지 않고 `[판정] … 검증 보류`(끝 코드 7, 횟수·오류에 세지 않음)다. `harness sync`가 정의와 hook을 놓는다(고친 정의는 덮어쓰지 않고, 빠진 hook만 합친다).
  - 한계: 검증 에이전트는 워커와 같은 Claude Code 프로세스·사용 한도·권한 모드를 쓰고, 도는 동안 워커 세션이 기다린다. 환경 변수 `CLAUDE_CODE_EFFORT_LEVEL`이 있으면 effort가 그 값으로 바뀔 수 있다(기록의 effort 칸에 드러난다). Bash 막기는 명령 문자열 검사라 돌려 쓰면 빠져나갈 수 있고, 같은 OS 사용자가 hook을 끄거나 서브에이전트 기록까지 꾸미면 하네스는 구분하지 못한다. 헤드리스 세션(`codex`·`claude -p`)의 판정 줄은 이 막기에만 기댄다. 하네스가 도는 Agent를 끊을 수 없어 상한은 요청 수명 하나(`HERDR_VERIFY_TIMEOUT + HERDR_VERIFY_WAIT_MAX`)로 건다. 대기열이 움직이는 동안 기다린 시간은 세지 않는다. 그 기록은 에이전트가 검증 worktree 안에서 `herdr-queue`를 부를 때만 남는다(넘겨 끝난 에이전트의 판정은 채택하지 않고 ERROR. 헤드리스 세션의 시간 초과와 같다). 워커가 그 안에 Agent를 부르지 않으면 요청은 다음에 다루는 호출이 줄 없이 닫는다. 실제 계정 quota를 소진하는 시험은 하지 않는다. 로컬 API fixture로 실제 Claude Code가 실패 이벤트를 내는 경로를 별도로 확인한다.
- 독립 검증은 `timeout` 명령이 없는 기계(macOS 기본 bash 3.2)에서도 돈다. 실행·대기 상한은 `herdr-verify`의 감시 프로세스가 재어 검증 세션을 묶음째 끊고, 감시 프로세스가 죽으면 검증도 끝낸다. 검사 시간 제한(`HERDR_CHECK_TIMEOUT`)과 알림 명령(`HERDR_NOTIFY_CMD`, 20초)은 `timeout` 대신 `herdr-timeout`이 명령의 프로세스 묶음째 끊는다.
- 기본 표: codex는 Commander `gpt-6.1-sol`/high, Orchestrator `gpt-6.2-astra`/medium, 워커 `gpt-6.1-sol`/high, 검증 `gpt-6.2-astra`/high. claude는 Commander `sonnet`/medium, Orchestrator `fable`/medium, 워커 `opus`/medium, 검증 `fable`/high. codex를 쓰지 못할 때의 대체 검증은 claude `fable`/medium.
- Claude 모델의 사용 한도(사용자 결정 2026-12-20): 한도가 실제로 차면(`You've hit your Fable limit`) 멈추지 않고 바로 아래 모델로 이어 간다. 순서는 `fable` → `opus` → `sonnet`이고, Orchestrator와 독립 검증은 `opus`까지만 내린다.
  - 떠 있는 세션: `StopFailure` hook(`model-limit.py`)이 재설정 시각을 `~/.claude/herdr/model-limits/<모델>`에 적고, `herdr-step-down`이 모델 선택 창에서 이 세션만(`s`) 바꾼 뒤 `[모델 전환]`을 보낸다. `/model <이름>`은 사용자의 전역 기본 모델까지 바꾸므로 쓰지 않는다. 입력창에 쓰던 글이 있거나 다른 이유로 바꾸지 못하면 그 글을 그대로 두고 `[차단]`으로 알린다. 세션 안에서 부른 `claude -p`의 한도는 적기만 하고 그 세션을 바꾸지 않는다. 한도가 풀려도 그 세션은 되돌리지 않는다.
  - 새 세션·검증: 한도가 풀릴 때까지 `harness.env`에 적은 모델이라도 아래 모델로 띄운다. 헤드리스 검증이 한도로 끝나면 같은 실행에서 아래 모델로 다시 돌리고, 내장 Agent 검증은 ERROR 한 번으로 남고 다음 `herdr-verify`가 아래 모델로 요청한다.
  - 계정 전체(주간·5시간)의 한도는 모델을 바꿔도 풀리지 않으므로 사용자에게 알리기만 한다. 상태줄과 `--fallback-model`은 모델별 한도를 다루지 못한다(2.1.353 실측, 공식 문서).
- Orchestrator 한도: harness.env에 Orchestrator 모델을 비워 기본값으로 띄울 때, 그 도구의 한도를 `HERDR_ORCHESTRATOR_LIMIT_PCT`(기본 95)% 이상 썼으면 한 단계 아래로 띄운다. codex는 `gpt-6.2-sol`/high, claude는 `opus`/high다. 그보다 아래 모델로는 바꾸지 않는다. 적어 둔 모델은 이 비율과 상관없이 그대로 쓴다. 감시자가 다시 띄울 때도 그때 한도로 다시 고르므로, 한도가 풀리면 기본값으로 돌아간다. 이 판 전에 띄운 Orchestrator는 옛 기본값을 정한 값으로 기록했으므로, 갱신 뒤 한 번 손으로 다시 띄운다. harness.env에 모델을 적어 둔 옛 설치는 `harness sync`가 그 사실을 알린다.
  - codex 한도는 최근 rollout 기록의 `rate_limits`로 읽는다. Claude Code는 한도를 상태줄 명령의 입력으로만 주므로, 상태줄 스크립트가 아래처럼 `~/.claude/herdr/claude-usage.json`에 남겨야 한다. 이 파일이 없거나 재설정 시각이 지났으면 한도를 모르는 것으로 보고 기본값으로 띄운다.

    ```bash
    # 상태줄 스크립트에서 입력을 $input에 읽은 뒤
    if printf '%s' "$input" | jq -e '.rate_limits' >/dev/null 2>&1; then
      mkdir -p ~/.claude/herdr
      printf '%s' "$input" | jq -c --argjson t "$(date +%s)" '{saved_at: $t, rate_limits}' >~/.claude/herdr/claude-usage.json.$$ &&
        mv ~/.claude/herdr/claude-usage.json.$$ ~/.claude/herdr/claude-usage.json
    fi
    ```

- 이미 떠 있는 세션에는 적용되지 않는다. 바꾼 뒤 새로 띄우는 세션부터 쓴다.
- 어떤 명령이 나가는지는 `.agents/bin/herdr-session --dry-run worker-1`처럼 확인한다.

### 3. herdr 패널에서 Commander 띄우기

herdr 화면에서 패널을 하나 열고, 프로젝트 폴더로 가서 실행한다.

```bash
cd <프로젝트 경로>
.agents/bin/herdr-session --here commander          # HERDR_COMMANDER_TOOL을 정해 둔 경우
.agents/bin/herdr-session --here commander codex    # 직접 고를 때(claude도 된다)
```

실행하면 다음이 일어난다.

1. herdr 패널은 hc 터미널이 아니므로 실행기가 `hc run --bg`로 hc 터미널을 새로 열어 `role=commander`, `project=<프로젝트 폴더 이름>` 라벨을 붙이고, 이 패널을 `hc attach`로 거기에 붙인다. 이미 hc 터미널 안에서 실행했다면 새로 열지 않고 지금 터미널에 라벨을 붙인다.
2. 그 안에서 codex(또는 claude)가 프로젝트 폴더를 작업 위치로 해서 뜬다.
3. 새 폴더에서 처음 띄우면 폴더 신뢰 확인 창이 뜬다. codex는 `1. Trust and continue`, claude는 `Yes, I trust this folder`를 골라 한 번 승인한다. 이후 같은 폴더에 뜨는 세션은 묻지 않는다. codex는 이보다 먼저 업데이트 안내를 띄울 수 있다.
4. 이 패널이 보기 패널의 기준이 되고, 패널 이름이 `commander`로 바뀐다.
5. hc 밖에서 감시자(`herdr-watch`)가 함께 뜬다. 아래 "자리를 비웠을 때"를 본다.

Commander는 반드시 이 명령으로 띄운다. 패널에서 그냥 연 claude·codex는 `role=commander` 라벨이 없어 Orchestrator의 보고가 닿지 않는다. 그래서 실행기는 Commander가 없으면 Orchestrator를 띄우지 않는다.

### 4. 목표 말하기

Commander에게 목표를 말한다. Orchestrator가 없으면 Commander가 띄우고, 워커는 Orchestrator가 띄운다. 둘 다 실행기로 띄우므로 사용자가 직접 띄울 필요는 없다.

### 보기 패널

`HERDR_VIEW_PANES=1`(기본)이면 Orchestrator·워커가 뜰 때마다 실행기가 Commander 패널이 있는 탭을 나눠 그 세션을 보여 준다.

```
┌──────────────┬─────────────────┬─────────────┐
│              │ hc:orchestrator │ hc:worker-2 │
│  commander   ├─────────────────┼─────────────┤
│              │ hc:worker-1     │ hc:worker-3 │
└──────────────┴─────────────────┴─────────────┘
```

- 첫 세션은 Commander 패널 오른쪽에 열고, 보기 패널이 늘면 바둑판으로 놓는다. N개면 행은 √N, 열은 N/행을 올림한 수이고 위 행부터 채운다(2개 위아래, 3개 위 2칸·아래 1칸, 4개 2x2, 5개 2·2·1, 9개 3x3). 마지막 행은 덜 찰 수 있고 그 행의 칸이 폭을 나눠 쓴다. 자리는 역할 순서로 정하지 않는다. 패널 이름은 `hc:<role>`이다.
- 나누기만으로 바둑판이 안 되면(4→5, 6→7, 8→9처럼 행이나 열 수가 바뀔 때) 보기 패널 하나(포커스된 것이 있으면 그것)를 남기고 나머지를 닫았다가(아래 닫는 방식) 같은 자리에서 다시 나눠 연다. 표지 없는 `hc:` 패널이 있으면 이 재배치는 하지 않는다(아래). 세션은 계속 돌고 화면만 다시 붙는다. 포커스는 가져가지 않는다. 중간에 끊기면 빠진 패널만 생기고 `herdr-view --all`이 다시 연다. 새 패널의 zsh·bash는 시작 파일에서 바로 `hc attach`로 바뀌므로(새 패널에 `ZDOTDIR`과 `HOME`을 전용 폴더 `~/.cache/herdr/view/zsh`로 주고, 그 폴더의 `.zshenv`·`.bash_profile`·`.bashrc`가 `HOME`을 원래 값으로 되돌린 뒤 `exec -a herdr-view:<role>/hc hc attach <주소>`) 빈 셸이 남지 않고, 이름을 붙이기 전에 끊긴 패널은 다음 호출이 이름을 붙인다. macOS의 zsh와 bash(로그인 셸, `shell_mode = "non_login"`)에서 확인했다.
- 닫는 방식: 실행기가 직접 연 보기 패널의 `hc attach` 프로세스에 종료 신호(SIGTERM)를 보낸다. 그 프로세스는 셸을 대신해 돌므로 끝나면 패널이 스스로 닫히고 hc 세션은 계속 돈다. 실행기가 연 보기 패널은 Commander 탭 안에 있고, 이름이 `hc:<role>`이고, 앞쪽 프로세스가 표지(프로세스 이름 `herdr-view:<role>/hc`)가 붙은 `hc attach <주소>`인 패널이다. 신호를 보내기 직전에 그 PID가 여전히 표지 붙은 `hc attach`인지 `ps`로 다시 보고, 아니면(이미 끝났거나 다른 프로세스) 보내지 않고 다시 놓기를 건너뛴다(끝 코드 0). 재확인과 신호 사이 수 밀리초에 그 프로세스가 끝나고 같은 PID를 다른 프로세스가 받으면 그 프로세스에 신호가 갈 수 있다(실행으로 본 적은 없는 추론. 재확인부터 신호까지 2~3ms를 쟀다). 포커스가 있는 보기 패널, 배치를 정한 뒤 탭의 패널이 바뀌었을 때의 패널은 닫지 않는다. 실행기가 연 패널에서 사용자가 `ctrl+\`로 빠져나오면 그 패널은 스스로 닫히고 실행기는 다른 프로세스에 신호를 보내지 않는다.
- 표지 없는 `hc:` 패널: Commander 탭에 이름이 `hc:<role>`인데 실행기가 연 보기 패널이 아닌 패널(사용자가 셸에서 직접 `hc attach`한 패널, 표지가 없던 이전 실행기가 연 보기 패널, `hc attach`가 끝나고 이름만 남은 셸)이 하나라도 있으면, 닫기가 필요한 재배치는 하지 않는다. 어느 패널도 닫거나 열지 않고(표지 있는 패널도 닫지 않는다) 그 패널 ID와 함께 알린다(끝 코드 0). 이때 세션의 보기 패널은 열리지 않는다. 바둑판으로 놓으려면 알린 패널들을 닫고 `herdr-view --all`을 부른다. 셸에서 직접 `hc attach`한 패널은 `ctrl+\`로 떨어지면 그 셸로 돌아올 뿐 닫히지 않으므로 이어서 `exit`를 친다. 이름만 남은 셸은 `exit`로 닫는다. 표지 없는 패널은 보기 칸으로 세되 닫지도 나누지도 않는다. 그래서 닫기도 그 패널 나누기도 필요 없는 전환(예: 위 행에 표지 없는 패널이 있을 때 아래 행만 나누는 3→4)은 지금처럼 열고, 그 패널을 나눠야만 바둑판이 되면(예: 표지 없는 보기 하나뿐인 1→2) 위처럼 열지 않고 알린다. 표지 없는 패널만 있어도 첫 보기로 보지 않아 기준 패널을 나누지 않는다. PATH의 `hc`가 셸 스크립트 껍데기면 프로세스 이름의 표지가 사라져 실행기가 연 패널도 표지 없는 패널로 보이므로 재배치를 건너뛴다.
- 그 밖의 패널: 기준 패널, 실행기가 연 보기 패널이 아닌 패널, 다른 탭은 닫지도 옮기지도 크기를 바꾸지도 않는다. 그런 패널이 보기 패널 사이에 끼어 있으면 그 자리를 지키며 바둑판이 될 때만 다시 놓고, 안 되면 새 패널만 열고 알린다(끝 코드 0). 예외(사용자 승인): 실행기가 재배치하는 중 마지막 배치 조회와 닫기 사이에 사용자가 같은 탭에서 손으로 나눈 패널은 위치·크기가 바뀔 수 있다(닫히지는 않는다). 실행기는 자기가 연 보기 패널만 닫고, 그 밖의 보기 패널이 있으면 재배치를 건너뛴다.
- 셸 한계(사용자 결정): 중단 뒤 복원(실행기가 나누기·이름 붙이기·닫기 도중 끊겨도 `herdr-view --all` 한 번으로 빈 셸 없이 바둑판으로 돌아옴)은 기본 셸이 zsh·bash일 때만 보장한다. 그 밖의 셸에는 나눈 뒤 `hc attach`를 입력해 붙이므로, 그 사이에 끊기면 빈 셸이 남아 다음 호출이 치우지 않고 기준 패널 폭이 줄 수 있다(macOS의 sh에서 기준 폭 60→30을 실행으로 확인). 로그인 셸이 아닌 sh는 `.profile`을 읽지 않아, 입력하기 전에 끊기면 남은 셸의 HOME이 전용 폴더(`~/.cache/herdr/view/zsh`)다(macOS sh에서 실행 확인. 로그인 sh는 `.profile`이 원래 HOME으로 되돌린다). 이렇게 입력해 붙인 패널은 표지가 없어 그 뒤의 재배치를 건너뛴다. 확인하지 않은 셸: dash·ksh·fish, macOS 밖의 모든 셸.
- 패널은 `hc attach <주소>`로 붙어 세션 크기를 패널에 맞춘다. 보기 전용(`--observe`)은 크기를 바꾸지 않아 화면이 겹쳐 깨지므로 쓰지 않는다. 패널을 클릭해 포커스를 주면 그 세션에 직접 입력할 수 있다. 떨어지려면 `ctrl+\`(패널도 닫힌다).
- 세션이 끝나면 패널도 닫힌다. 남은 패널은 다음에 세션을 띄우거나 `herdr-view --all`을 부를 때 다시 놓는다. 같은 역할의 세션을 다시 쓰면(`/clear` 재사용) 패널을 새로 만들지 않는다. 이름만 `hc:<role>`이고 `hc attach`가 돌지 않는 셸은 보기로 세지 않아 그대로 두고, 닫기와 그 패널 나누기 없이 열 수 있을 때만 새로 연다(위 표지 없는 `hc:` 패널).
- 보기 패널을 닫아도 세션은 계속 돈다. 다시 보려면 Commander가 `herdr-view --all`로 패널이 없는 이 프로젝트 세션을 모두 다시 열고 바둑판으로 놓거나, 아무 패널에서 `hc attach <주소>`를 실행한다. 같은 세션에 두 곳이 붙으면 크기가 마지막에 바꾼 쪽에 맞춰져 다른 쪽 화면이 깨질 수 있다.
- 기준은 `--here`를 실행한 herdr 패널이다. 그 패널을 닫았거나 herdr 밖에서 띄웠으면 보기 패널 없이 백그라운드로만 뜬다.
- 화면이 작으면 `HERDR_MAX_WORKERS`를 줄이거나 `HERDR_VIEW_PANES=0`으로 끈다.

### 토큰 사용량

하네스가 세션과 작업의 연결 정보를 남기고, `herdr-usage`가 Claude transcript와 Codex rollout에서 토큰을 읽어 역할·모델·작업·일자별로 묶는다. 하네스 규칙을 바꾸기 전후를 비교하거나, 역할별 모델 선택이 비용만큼 하는지 볼 때 쓴다.

```bash
.agents/bin/herdr-usage                                 # 역할·모델별
.agents/bin/herdr-usage --by task                       # 작업별
.agents/bin/herdr-usage --by role,day --since 2026-11-09
.agents/bin/herdr-usage --tsv                           # 기계용(탭 구분)
.agents/bin/herdr-usage --errors --since 2026-11-09     # 세션 3개 이상에서 되풀이된 도구 오류(--errors 2로 기준 변경)
.agents/bin/herdr-usage --audit                         # Orchestrator 역할 경계 위반(--audit commander 등 다른 역할, --tsv로 건별)
```

`--audit`는 그 역할 세션의 대화 기록(Claude·Codex)에서 도구 호출마다 `role-guard.py` hook과 같은 규칙으로 범위 밖 편집, 검사·테스트·빌드 실행, 병합·이력 변경을 세고, 막지 않는 코드 파일 직접 읽기는 따로 센다. hook을 넣은 뒤에는 `--since`로 그 뒤 기간을 다시 재서 비교한다.

`--errors`는 오류로 표시된 도구 결과에서 원인 줄을 골라 경로·SHA·숫자를 묶은 모양으로 세고, 세션 N개(기본 3) 이상에서 나온 것만 낸다. Orchestrator가 완료 선언 때 보고 막을 수단을 찾는다. Claude 기록만 읽는다.

| 기록 | 누가 언제 | 내용 |
| --- | --- | --- |
| `~/.claude/herdr/handoff/<프로젝트>/sessions.tsv` | `session-start.sh` hook, 세션 시작·`/clear`·compact마다 | 시각, 역할, 도구, 모델, session_id, 시작 종류, transcript 경로, 터미널(`HC_TERMINAL_ID`) |
| `~/.claude/herdr/handoff/<프로젝트>/reports.tsv` | `herdr-report`, 보고를 보낼 때마다 | 시각, 역할, session_id, 보고 종류, 작업 ID(태그 뒤 첫 낱말), 검사 SHA |

- 대화 본문은 남기지 않는다. 메타데이터만 쓰고, 기록에 실패해도 역할 주입과 보고는 막지 않는다.
- 중복 제거: Claude는 응답 하나가 줄 여러 개로 남아 `message.id`로, Codex는 `response_id`로 센다. 서브에이전트 기록(`<세션>/subagents/`)도 넣는다.
- 열 정의: 입력은 캐시를 뺀 입력, 캐시 쓰기는 5분·1시간 TTL 합, 캐시 읽기는 Codex의 `cached_input_tokens`를 입력에서 떼어 낸 값이다. Codex 출력에는 reasoning이 들어 있다.
- 작업 대응: 같은 세션에서 그 사용 시각 뒤의 첫 보고에 적힌 작업에 붙인다. 마지막 보고 뒤의 사용량은 `(보고 없음)`이다. 작업 ID를 태그 바로 뒤에 쓰는 보고 규칙(`[완료] A-01 …`)을 지켜야 정확하다.
- 비용: `.agents/config/usage-prices.tsv`(USD/MTok, `--prices`로 바꿀 수 있다)에 있는 모델만 API 단가로 환산한다. 들어 있는 모델은 그 파일에 있다(Codex 모델과 Haiku 5.5는 없다). 구독으로 쓰면 실제 청구액이 아니다.
- 장부는 이 기능이 들어간 하네스로 `sync`한 뒤 새로 띄운 세션부터 쌓인다. 장부에 있지만 기록 파일을 찾지 못한 세션은 출력 첫 줄에 "기록 없음"으로 나온다.

### 작업 흐름과 대기

`herdr-flow`는 작업이 어디서 기다렸는지 잰다. 병렬화 규칙을 바꾼 뒤 효과를 볼 때와, 대기 만료를 정할 때 예측 근거로 쓴다.

```bash
.agents/bin/herdr-flow                    # 작업별 흐름, 관문 대기 합계, 역할별 검사 시간
.agents/bin/herdr-flow --since 2026-11-09
.agents/bin/herdr-flow --tsv              # 작업별 흐름만, 초 단위
```

| 구간 | 기준 |
| --- | --- |
| 작업 | 워커가 `[배정]`을 받고 첫 `[완료]`까지 |
| 관문 대기 | 첫 `[완료]`부터 `[병합]`을 받을 때까지(검사·독립 검증·병합 순서) |
| 병합 | `[병합]`을 받고 `[병합완료]`(병합 방식 user면 `[병합대기]`)까지(예전 기록은 그 뒤 마지막 `[완료]`까지) |

기록은 같은 폴더의 `received.tsv`(worker-turn hook이 `[배정]`·`[병합]`을 받은 시각, 등급, 독립 검증 요구), `reports.tsv`(보낸 보고), `verdicts.tsv`(독립 검증의 판정·도구·모델·걸린 시간), `checks.tsv`(`herdr-check`의 결과·실행 시간·공용 대기열에서 기다린 시간, 이어받음은 `INHERIT`)다. 검사는 보고에 적힌 SHA로 작업에 붙인다. 역할별 요약의 '대기열'은 공용 대기열에서 기다린 시간이고, 프로젝트 검사 명령 안에서 직접 잡는 잠금의 대기는 검사 시간에 들어 있다.

### 공용 검사 대기열

테스트·e2e처럼 무거운 검사가 겹치면 같은 기계의 세션이 메모리 부족으로 죽는다. `HERDR_CHECK_HEAVY_CMD`는 이 기계의 모든 프로젝트가 함께 쓰는 대기열(`~/.claude/herdr/heavy`) 아래서 돈다. 린트·타입 검사(`HERDR_CHECK_CMD`)는 기다리지 않는다.

```bash
.agents/bin/herdr-queue                    # 실행·대기 중인 검사, 순번, 경과
.agents/bin/herdr-queue urgent worker-3    # 그 역할의 검사를 맨 앞으로(대기 중이 아니면 다음 검사 한 번)
.agents/bin/herdr-queue drop worker-3 --sha 1a2b3c   # 쓸모없어진 대기 줄을 뺀다(--running이면 실행 중인 줄도). 실패가 아니라 DROPPED로 남는다
.agents/bin/herdr-queue run --role worker-1 -- make test-int   # 무거운 명령을 대기열 아래서 직접 돌린다
.agents/bin/herdr-queue cancel                   # 내 세션($HERDR_PROJECT/$HERDR_ROLE)이 넣은 검사만 멈춘다. pkill -f 패턴으로 멈추지 않는다
```

- 동시에 도는 수는 `HERDR_HEAVY_SLOTS`(기본 1)다. 순서는 급함, 들어온 순이다. 프로세스가 죽은 자리는 다음 검사가 치운다.
- 시작 가드: 자리를 얻은 뒤에도 가용 메모리가 `HERDR_HEAVY_MIN_MEM_GB` 이상, 1분 부하가 `HERDR_HEAVY_MAX_LOAD` 미만이 될 때까지 기다린다(0이면 보지 않음). 가용 메모리는 리눅스 `/proc/meminfo`, macOS `vm_stat`로 읽는다.
- 자리 수와 가드 값은 기다리는 동안에도 `.agents/harness.env`에서 다시 읽는다. 파일을 고치면 대기 중인 검사도 새 값을 따른다.
- 병합 뒤 전체 검사는 그 커밋이 품는(조상인) 앞 커밋의 병합 뒤 검사를 대기 중이든 실행 중이든 거둔다. 실패가 아니라 `SUPERSEDED`로 남는다.
- 기다리는 동안 순번과 앞 검사를 알린다. 시간 제한은 실행에만 걸리므로 대기열 뒤에 있다는 이유로 실패하지 않는다. 시간 초과나 중단 때는 검사 프로세스 묶음째 끝내 고아 검사가 남지 않는다.
- 급함은 Orchestrator가 임계 경로의 검사에만 쓴다.

#### 뒤에서 도는 검사와 쌓기

워커는 `herdr-report --bg "[완료] A-01 …"`로 검사를 뒤에서 돌린다. 지금 HEAD를 역할별 검사용 worktree(`~/.cache/herdr/check/<프로젝트>/<역할>`, 설치물 캐시가 남도록 재사용)에서 검사한다.

1. 곧바로 `[진행] A-01 커밋 <SHA> 검사 중(뒤에서) 예상 최대 13m(지난 PASS 8회 중) · 대기열 2건`이 Orchestrator에 간다. 독립 검증 작업이면 `검사·독립 검증 중(뒤에서) 검사 예상 최대 1m(지난 PASS 20회 중) · 독립 검증 예상 최대 11m(지난 판정 20회 중)`처럼 두 예상을 따로 적고, 검증 서브에이전트가 검사와 함께 돈다(내장 Agent 조합은 예외: 판정 없는 보고는 끝 코드 3으로 거절되므로 검증을 먼저 받는다. 위 "검증 수단").
2. 그동안 워커는 같은 묶음의 다음 작업을 그 커밋 위에 쌓는다. 검사 중인 커밋은 바꾸지 않는다.
3. PASS면 그 SHA로 `[완료] … · 검사 PASS <SHA>`(독립 검증 작업은 `· 독립 검증 PASS <SHA> <기록>`도)가 자동으로 간다. 검사 FAIL이면 `[완료]`는 가지 않고(검증은 끝까지 돌아 판정을 따로 알린다), 워커 세션에 `[검사 FAIL]`과 로그 경로가, Orchestrator에 "고치는 중"이 간다. 판정이 ISSUES·BLOCKED면 검사를 기다리지 않고 바로 워커 세션에 `[판정]`과 기록 경로가 간다. ISSUES면 그 커밋의 검사는 거둔다(`DROPPED`). 같은 역할의 검사는 `herdr_lib.py`의 mkdir 잠금(flock 없는 macOS에서도 걸림)으로 차례로 돈다. 같은 작업·SHA의 뒤 실행은 하나만 돈다. 도는 동안 같은 보고를 다시 보내면 앞 실행의 상태(시작·경과·검사·독립 검증 실행 중 여부)만 `[진행]`으로 가고, 결과는 앞 실행이 한 번 보낸다.

병합은 여전히 커밋마다 검사 PASS와 판정 PASS가 있어야 하고, 워커는 `[병합]`에 적힌 SHA까지만 병합한다. 쌓은 작업을 옮기는 순서는 `worker.md`에 있다.

### 떠나기, 다시 붙기, 끝내기

Commander는 herdr 패널이 아니라 hc 터미널에서 돈다. 그래서 패널을 닫거나 `ctrl+\`로 떨어져도 세션은 계속 돈다.

```bash
hc ls --label "project=<프로젝트 폴더 이름>"                       # 이 프로젝트의 세션 목록. 맨 앞이 주소(예: t3)
hc ls --label "project=<프로젝트 폴더 이름>" --label role=commander  # Commander만
hc attach t3                                                       # 다시 붙기. ctrl+\ 로 떨어진다
hc kill t3                                                         # 세션 끝내기
```

### 자리를 비웠을 때: 알림, 감시자, 메모리

자율주행은 사용자 결정이 필요할 때만 멈춘다. 그 요청이 사용자에게 닿지 않거나 세션이 한꺼번에 죽으면 사용자가 돌아올 때까지 멈춘 채로 있다(ohmystock 2026-11-11~12: 결정 요청이 Commander 없이 파일에만 쌓여 27시간, OOM으로 세션 214개가 한꺼번에 끝남). 하네스는 이렇게 막는다.

| 장치 | 하는 일 | 설정 |
| --- | --- | --- |
| 알림(`herdr-notify`) | Orchestrator의 `[승인요청]`·`[차단]`·`[완료]`와, Commander가 없을 때의 모든 보고를 herdr 화면 알림·데스크톱 알림·`HERDR_NOTIFY_CMD`(휴대폰 푸시 등)로 보낸다. 승인 대기에는 `[승인요청]`, 실제 진행 불가에는 `[차단]`을 쓴다 | `HERDR_NOTIFY`, `HERDR_NOTIFY_CMD`, `HERDR_NOTIFY_TAGS` |
| 전하지 못한 보고 | Commander가 없으면 `herdr-report`가 보고를 `~/.claude/herdr/handoff/<프로젝트>/pending-decisions.md`에 남긴다. Commander가 다시 뜨면 시작하자마자 그 파일을 사용자에게 전한다 | |
| 감시자(`herdr-watch`) | hc 밖의 systemd 사용자 서비스다. Orchestrator가 `holder_lost`·SIGKILL로 끝나면 `재개`와 함께 다시 띄우고, Commander가 없으면 다시 알리고, 처리되지 않은 `[CLEAR 요청]`을 대신 실행한다. 워커의 종료 보고·세션 종료가 Commander에 전달되지 않으면 유예 뒤 `[종료 보고 누락]`을 한 번 보낸다. 세션의 권한 창이 `HERDR_WATCH_PERMISSION`초(기본 600, 0이면 끔) 넘게 떠 있으면 Orchestrator에(없거나 막혀 있으면 사용자에게) `[권한 창]`으로 알리고 `HERDR_WATCH_RENOTIFY`초마다 다시 알린다. 창은 누르지 않는다. 워커가 SIGKILL(OOM 등)·`holder_lost`로 끝났는데 `hc`가 지금 Orchestrator에 알리지 않은 경우(워커를 띄운 Orchestrator가 바뀜) `[워커 종료]`로 한 번 알린다(Orchestrator가 없거나 막혀 있으면 사용자에게). 워커는 다시 띄우지 않는다. 세션도 할 일도 없이 6시간이 지나면 끝난다. sync로 코드가 바뀌면 다음 `--ensure`(세션 실행, `--poll on`) 때 새로 뜬다 | `HERDR_WATCH*`, `HERDR_CLEAR_TIMEOUT`, `HERDR_ENDREPORT_GRACE` |
| 상태 주기 조회(`herdr-watch --poll`) | Commander가 자율주행 목표를 넘기고 켠다. 사용자 입력이 `HERDR_POLL_IDLE`초 없으면 `HERDR_POLL_EVERY`초마다 Commander에 `[상태 조회]`와 바뀐 것(상태판, 결정 요청, 새 보고, 세션 상태)을 보낸다. 사용자 입력 시각은 `commander-input.sh` hook이 남기고, hook 설정 전에 뜬 세션을 위해 보내기 직전 Commander 대화 기록(Claude·Codex)에서 같은 규칙으로 한 번 더 읽는다. hc send로 온 보고·전달(`<hc from>`, herdr-report·herdr-tell 꼬리)과 조회 자신은 세지 않는다. Commander가 일하는 중이면 미루고, 바뀐 것이 없으면 `HERDR_POLL_STALL`초가 지날 때까지 보내지 않는다. 쉼·결정 대기로는 끝나지 않고, Commander가 최종 `[완료]`를 확인한 뒤 `--poll done "<근거>"`로 끝낸다 | `HERDR_POLL_IDLE`, `HERDR_POLL_EVERY`, `HERDR_POLL_STALL` |
| 세션별 cgroup(`herdr-scope`) | 세션·무거운 검사·검증 서브에이전트가 각자 systemd scope에서 돈다. 메모리가 모자라면 가장 큰 것 하나만 끝나고 hc holder와 나머지는 남는다. 세션 상한 기본은 30%다 | `HERDR_SESSION_MEM_MAX`, `HERDR_HEAVY_MEM_MAX` |
| 대기열 밖 무거운 실행 막기 | 하네스 세션이 브라우저 e2e, 경로를 고르지 않은 전체 테스트, 전체 빌드·검사를 `herdr-queue` 밖에서 실행하면 hook(`bash-guard.sh`)이 막는다. 그런 명령을 담은 스크립트(`bash x.sh`, `./x.sh`)도 본다. 집중 실행은 통과한다 | `HERDR_HEAVY_GUARD` |
| 무관한 배정 막기 | 워커가 정리 없이 다른 작업 ID의 `[배정]`을 받으면, 이 세션이 받은 작업을 가리키는 `이어서: <작업 ID>` 줄이 없는 한 hook(`worker-turn.sh`)이 막는다. 앞 작업이 모두 `[병합완료]`·`[병합대기]`면 `/clear` 뒤에 같은 배정을 다시 넣고 Orchestrator에 `[정리]`로, 아니면 정리하지 않고 `[반려]`로 알린다. 막은 뒤 그 세션에서 다른 턴이 시작됐어도 정리하지 않고 `[반려]`한다. 한 입력에 함께 온 다른 메시지는 떼어 이 세션에 다시 넣고 무관한 배정만 `[반려]`한다. 맥락 크기와 compact 횟수는 보지 않는다. 기록은 `<handoff>/requeue.log` | `HERDR_ASSIGN_GATE` |
| 임시 파일을 디스크로 | `/tmp`가 tmpfs(메모리)면 세션의 `GOTMPDIR`·`NODE_COMPILE_CACHE`를 `~/.cache/herdr/tmp`로 옮긴다. 강제 종료로 남은 `go-build*`는 `herdr-clean`이 하루 뒤 지운다 | `HERDR_TMP_ON_DISK` |
| 실행별 임시 자리 | 1이면 `herdr-check`의 검사 명령과 `herdr-verify`의 헤드리스 검증 세션이 `TMPDIR`·`GOTMPDIR`로 `~/.cache/herdr/run-tmp/<프로젝트>/<역할>.<pid>.<무작위>`를 받고(이미 정한 값도 그 실행 동안 덮어쓴다), 끝나면 그 자리만 지운다. 강제 종료로 남은 자리는 다음 실행과 `herdr-clean`이 pid가 죽은 것만 지운다. 돌리기 전에 실제로 써 보고, 쓸 수 없거나 실패한 검사의 자리에 더 쓸 수 없으면 FAIL로 적지 않고 끝 코드 5로 끝낸다(검증은 띄우지 않고 보류한다). 내장 Agent 검증은 환경 변수를 받을 수 없어 검증 worktree 안의 폴더를 지시문으로 알린다. 경로가 길어 그 안에 유닉스 소켓을 만드는 시험은 길이 제한(리눅스 107자, macOS 103자)에 걸릴 수 있다. macOS의 인자 없는 `mktemp`는 `TMPDIR`을 따르지 않고 사용자 임시 폴더(`getconf DARWIN_USER_TEMP_DIR`, `/var/folders/…/T/`)에 만들므로, 그 파일은 이 자리로 가지 않고 끝나도 지워지지 않는다. 옮기려면 검사 명령에서 `mktemp --tmpdir`을 쓴다(리눅스에서도 같다). 기본은 비움(쓰지 않음)이다 | `HERDR_RUN_TMP` |
| 작업 세션 MCP 축소 | Commander가 아닌 세션(Orchestrator·워커·검증)은 claude.ai MCP, Chrome 연동, chrome-devtools-mcp 플러그인 없이 뜬다(`.agents/config/claude-slim-settings.json`). 브라우저 확인은 Playwright를 대기열로 돌린다 | `herdr-session --full` |
| 시작 가드·디스크 가드 | 무거운 검사는 가용 메모리·부하가 기준을 넘을 때까지 기다린다. 디스크 여유가 모자라면 하네스 캐시를 지우고(`herdr-clean`), 그래도 모자라면 검사를 보류한다 | `HERDR_HEAVY_MIN_MEM_GB`, `HERDR_HEAVY_MAX_LOAD`, `HERDR_MIN_DISK_GB` |
| 검증 도구 한도 | codex 명령이 없거나, 쓴 비율이 기준 이상이거나, 판정 없이 곧바로 끝나면(로그인·모델 거절 등, 시간 초과는 제외) 대체 도구(기본 claude fable/medium)로 검증한다. 대체 도구를 쓸 수 없으면(claude 밖의 도구, 미설치) 횟수를 쓰지 않고 알린다. 대체 도구를 비우거나 codex로 두면 codex가 없거나 한도일 때만 그렇게 알리고, 판정 없이 끝나면 ERROR로 센다 | `HERDR_VERIFIER_LIMIT_PCT`, `HERDR_VERIFIER_FALLBACK_*` |

```bash
.agents/bin/herdr-watch --status   # 감시자 상태와 최근 기록(~/.claude/herdr/handoff/<프로젝트>/watch.log)
.agents/bin/herdr-watch --stop     # 감시자를 끈다(다음 Commander·Orchestrator 실행 때 다시 뜬다)
.agents/bin/herdr-watch --poll status   # 상태 주기 조회 설정, 마지막 사용자 입력·조회 시각(끝낸 기록: watch/poll.history)
.agents/bin/herdr-clean --dry-run  # 지울 하네스 캐시와 크기
```

systemd 사용자 관리자가 없는 환경(macOS 등)에서는 cgroup을 나누지 않고, 감시자는 `setsid`로 뜬다. 이때 감시자는 hc holder와 함께 끝날 수 있다.

## 갱신

```bash
bin/harness sync <프로젝트>
```

스킬 5개, 실행기, hook, 단가표, 규칙을 점검한 모델 기록(`reviewed-models.tsv`), `AGENTS.md`의 표시 블록만 덮어쓴다. 프로젝트 지침 폴더(`.agents/project/`), 프로젝트 전용 스킬, `harness.env`, `intent.md`, 문서는 그대로 둔다. 옛 판으로 설치한 프로젝트는 첫 `sync` 때 `AGENTS.md`의 "프로젝트 규칙" 절이 `.agents/project/instructions.md`로 옮겨진다(위 "프로젝트 고유 지침"). 다만 하네스에 새 설정 칸이 생기면 `harness.env` 끝에 설명과 기본값으로 붙이고 그 이름을 알린다. 이미 있는 칸의 값은 바꾸지 않으므로, 새 기본값(예: 검사 시간 제한)을 따를지는 프로젝트가 정한다. 파일은 전역이 아니라 프로젝트 안에 설치되므로, 커밋 전에 `git diff`로 바뀐 내용을 확인한다.

### 하네스 고장 보고와 수정판 전달

프로젝트는 자기 하네스 사본(`.agents/`)을 고치지 않는다. 고장은 여기(하네스 원본)에서 고치고, 프로젝트는 sync로 받는다. 사본만 고치면 다음 sync에 지워지고, 같은 고장을 프로젝트마다 따로 고치게 된다.

1. 고장: 막는 hook(`role-guard`, `guard-kill`)이 오류로 판단하지 못하면, 지키던 동작(편집·git 변경, kill)만 막고 나머지는 통과시킨다. `bash-guard`·`check-edit`는 뒤의 검사 관문이 다시 잡으므로 막지 않고 보고함에도 남기지 않는다. 막는 hook의 고장은 공용 보고함에 남기고, 처음 한 번 사용자에게 알린다. 세션도 하네스가 틀리면 `herdr-harness-report <출처> "<요약>"`으로 남기고, 프로젝트의 `docs/harness-errors/`에 증상·재현·원인을 자세히 기록한다.
2. 보고함: `~/.claude/herdr/harness-inbox/<프로젝트>-<출처>-<키>.md`. 프로젝트, 하네스 판, 역할, 오류 추적과 입력 앞부분이 들어간다. 같은 고장은 다시 남은 시각만 더한다. 출처가 `model-review`인 보고는 고장이 아니라, 규칙의 전제를 점검한 기록(`.agents/config/reviewed-models.tsv`)에 없는 모델로 세션이 떴다는 알림이다(`herdr-harness-report --notice`. 파일 제목과 사용자 알림이 "하네스 알림"이다). 하네스 원본이 `docs/policy/rules-and-enforcement.md`의 "모델이 바뀔 때 재점검"대로 처리한다.
3. 고치기(하네스 원본): 보고를 재현하고, 원인을 고치고, smoke에 시험을 넣고, 병합·푸시한다. 보고 파일의 `처리:` 줄을 `고침 <SHA>`로 바꿔 `harness-inbox/done/`으로 옮긴다.
4. 수정판 알림: 그 프로젝트의 `~/.claude/herdr/handoff/<프로젝트>/harness-update.md`에 새 판, 고친 것, 실행할 명령(`<하네스 경로>/bin/harness sync <프로젝트 경로>`), 바꿔야 할 `harness.env` 값을 적는다. 그 프로젝트 Commander가 떠 있으면 `hc send`로 `[하네스 수정판] <파일 경로>`를 한 번 보낸다. 없으면 다음 시작 때 SessionStart hook이 알린다.
5. 받기(프로젝트): Commander가 Orchestrator에 전하고, Orchestrator가 작업 경계에서 워커에게 sync와 `HARNESS-SYNC` 커밋을 배정한다. 병합되면 알림 파일을 지우고 멈췄던 작업을 다시 배정한다.

프로젝트가 하네스 원본과 다른 기계에서 돌 때: 보고함과 `harness-update.md`는 그 기계의 홈 폴더에만 있어 서로 닿지 않는다. 그때는 이렇게 전한다.

- 보고: 프로젝트 세션은 `herdr-harness-report`로 남긴 뒤, 같은 고장을 프로젝트 저장소의 `docs/harness-errors/<시각>--<주제>.md`에 정리해 커밋한다(형식은 `writing-project-docs`의 "하네스 오류 기록"). 보고함 파일을 그대로 올리지 않는다. 보고함 파일에는 고장 난 hook의 입력이 가림 없이 들어 있어 비밀 값이 섞일 수 있다.
- 수정판: 원본 쪽은 그 저장소의 `docs/harness-errors/`를 읽고 고친 뒤, `harness-update.md`에 쓸 내용(새 판, 고친 것, 실행할 명령, 달라지는 동작)을 사용자에게 전한다. 사용자가 그 기계에서 원본을 받고 Commander에 알린다. 그 기계의 보고함 파일은 그 기계에서 `done/`으로 옮긴다.

## 문제 해결

| 증상                                                                       | 원인과 조치                                                                                                                                                                                                                |
| -------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--here 는 herdr 터미널 안에서만 쓴다`                                   | 예전 실행기다. herdr 패널은 hc 터미널이 아니라서 거부했다. `bin/harness sync <프로젝트 경로>`로 실행기를 갱신한다                                                                                                        |
| `hc(herdr-core)가 없다`                                                  | `hc`가 설치되지 않았거나 PATH에 없다. 위 설치 명령을 실행하고 `hc --version`으로 확인한다                                                                                                                              |
| `command not found: hc`                                                  | 위와 같다. 설치 위치 `~/.local/bin`을 PATH에 넣는다                                                                                                                                                                      |
| `--here`로 띄웠는데 화면이 멈춘 채 아무것도 안 나온다                    | `--bg` 없는 `hc run`으로 띄우던 이전 실행기다(끝날 때까지 기다렸다가 출력만 보여 준다). `bin/harness sync`로 갱신한 뒤 다시 띄운다. 이미 뜬 세션은 `hc attach <주소>`로 붙거나 `hc kill <주소>`로 끝낸다         |
| `커밋 안 된 변경이 있어 [완료]를 보내지 않았다`                          | 워커가 커밋하지 않았거나 작업 트리 밖에서 보고했다. 작업한 worktree에서 커밋한 뒤 다시 보낸다                                                                                                                              |
| `검사가 실패해 [완료]를 보내지 않았다`                                   | `HERDR_CHECK_CMD`가 실패했다. 전체 출력은 `~/.claude/herdr/handoff/<프로젝트>/.<role>.check.log`에 있다                                                                                                                |
| 편집 hook이 돌지 않는다                                                    | `HERDR_CHECK_FILE_CMD`가 비었거나, 프로젝트의 `.claude/settings.json`·`.codex/hooks.json`에 hook이 없다. `init`·`sync`는 이 두 파일이 있으면 덮어쓰지 않고 빠진 하네스 hook만 덧붙인다. JSON으로 읽지 못하면 알리기만 하므로 `core/config/`의 내용을 직접 합친다 |
| 보기 패널이 생기지 않는다                                                  | Commander를 `--here`로 herdr 패널에서 띄워야 기준 패널이 생긴다. 이전 실행기로 띄운 Commander는 기준이 없으니 `bin/harness sync` 뒤 다시 띄운다. 그 패널을 닫았어도 생기지 않는다. `HERDR_VIEW_PANES=1`인지 확인한다 |
| 보기 패널의 화면이 겹치거나 줄이 엉켜 나온다                               | 보기 전용(`--observe`)으로 붙던 이전 실행기다. hc 세션은 200x120으로 그리는데 패널이 작아 깨진다. `bin/harness sync` 뒤 그 패널에서 `ctrl+\`로 떨어지고 `hc attach <주소>`로 다시 붙는다                           |
| `Transcript saving is off — inherited CLAUDE_CODE_CHILD_SESSION marker` | hc 서버를 Claude Code 안에서 띄워 그 세션의 표지가 물려졌다. 실행기가 띄울 때 지우므로 `bin/harness sync` 뒤 새로 띄운 세션에는 없다. 이미 뜬 세션은 기록이 저장되지 않으니 작업 경계에서 다시 띄운다                    |
| Orchestrator를 껐더니 워커도 함께 꺼졌다                                 | hc는 `--outlive-parent` 없이 띄운 터미널을 부모와 함께 끝낸다. 지금 실행기는 항상 붙이므로 `bin/harness sync` 뒤 새로 띄운 세션에는 없다. 이전 실행기로 띄운 워커가 남아 있으면 Orchestrator를 끄기 전에 작업 경계에서 워커를 다시 띄운다 |
| 패널을 닫았더니 Commander가 사라진 것 같다                                 | 세션은 hc 터미널에 남아 있다. `hc ls --label "project=<프로젝트 폴더 이름>"`로 찾아 `hc attach`로 붙는다                                                                                                               |
| `도구를 정하지 못했다`                                                   | 도구 인자가 없고 `.agents/harness.env`의 `HERDR_<역할>_TOOL`도 비어 있다. 값을 채우거나 인자로 `codex`·`claude`를 준다. 예전 `harness.env`에 이 줄이 없으면 `harness sync`가 끝에 빈 칸으로 붙인다                                  |
| codex가 띄운 명령이 hc 밖에서 돈다                                         | 실행기가 codex에 `--no-daemon`을 붙인다. 예전 실행기면 `bin/harness sync`로 갱신한다                                                                                                                                   |
| `거부: <프로젝트>에 Commander(role=commander 라벨)가 없다` | Orchestrator를 띄우려는 세션이 실행기 밖에서 연 Commander다. herdr 패널에서 `.agents/bin/herdr-session --here commander`로 Commander를 다시 띄운다 |
| 결정 요청이 사용자에게 오지 않는다 | `~/.claude/herdr/handoff/<프로젝트>/pending-decisions.md`와 `notify.log`를 본다. 알림 경로가 `없음`이면 `notify-send`·herdr가 없거나 `HERDR_NOTIFY=0`이다. 휴대폰으로 받으려면 `HERDR_NOTIFY_CMD`를 정한다 |
| `[판정] … ERROR` | 검증 도구가 판정 없이 끝났다(도구 거절, 즉시 종료, 시간 초과). 검증 횟수에 세지 않는다. 기록의 stderr로 원인을 본다 |
| 세션이 한꺼번에 끝났다(`holder_lost`) | hc holder가 죽었다. 감시자가 Orchestrator를 다시 띄우므로 `watch.log`를 본다. `journalctl --user`에서 `oomd` 기록으로 OOM인지 확인하고 `HERDR_HEAVY_*` 가드를 조인다 |

## 차기 계획: 월드모델

다음 버전에서는 "월드모델"을 더한다. 아직 만들지 않았고, 방향만 정했다.

- 워커 세션의 컨텍스트 관리는 `/clear` 하나로 한다. 작업 중 auto-compact에 기대지 않는다.
- 프로젝트의 형상(구조와 규약), 상태(작업 계획, 진행 중인 작업, 검사·판정 결과), 진행 맥락(결정과 이유, 남은 일)을 월드모델 한 곳에 둔다.
- 워커는 `/clear` 뒤 새 작업을 시작할 때 월드모델에서 이 셋을 받아 실행한다. 그래서 어느 세션에 배정하든 같은 맥락으로 시작한다.

지금은 이 맥락이 상태판, 작업 계획, 작업 상태 파일, 개발 과정 기록, 세션의 대화에 나뉘어 있다. 그래서 연관 작업은 맥락이 남은 세션에 이어 주고, 작업 중에는 compact로 버틴다. 정할 것(형태, 갱신, 넣기, 작업 크기 등)과 단계는 [docs/roadmap/world-model.md](docs/roadmap/world-model.md)에 있다.

## 구조

```
core/                 프로젝트에 복사되는 원본
  AGENTS.core.md      AGENTS.md 표시 블록에 들어가는 규칙과 스킬 표
  skills/             스킬 5개
  bin/herdr-session   세션 실행기, 세션별 모델 표의 원본
  bin/herdr-report    보고 명령
  bin/herdr-view      보기 패널(herdr 탭을 바둑판으로 나눠 세션에 붙인다. --all: 빠진 패널을 다시 열고 다시 놓는다)
  bin/herdr-check     검사 실행기(가벼운·무거운 단계, 빠른 파일 검사, SHA별 결과 기록)
  bin/herdr-usage     토큰 사용량 집계(세션 장부·보고 경계 + transcript)
  bin/herdr-flow      작업 흐름과 대기 측정(받은 지시·보고·검사 기록)
  bin/herdr-queue     무거운 검사의 공용 대기열(자리·급함·시작 가드·메모리 상한)
  hooks/guard-kill.py 넓은 패턴으로 프로세스를 죽이는 명령(pkill·killall·pgrep→kill)을 막는 Bash 사전 hook
  bin/herdr-requeue   막은 배정의 뒷일: 세션을 정리하고 다시 넣거나 Orchestrator에 반려(hook이 부른다)
  bin/herdr-step-down 사용 한도로 멈춘 Claude Code 세션을 바로 아래 모델로 바꿔 이어 가게 한다(model-limit.py가 부른다)
  hooks/model-limit.py 사용 한도(StopFailure)를 적고 모델 전환을 시작하는 hook
  bin/herdr-verify    독립 검증 서브에이전트(패치별 판정, 도구 한도와 대체 도구, 워커 Claude Code + 검증 claude면 내장 Agent 요청)
  bin/herdr-review    PR 리뷰·승인·최종 검토·병합(병합 방식 pr)
  bin/herdr-state-docs 상태 문서를 작업 PR에 싣고, 병합 뒤 메인 체크아웃을 원격에 맞춘다(병합 방식 pr)
  agents/             Claude Code 서브에이전트 정의(herdr-verifier: 내장 Agent 독립 검증. .claude/agents/에 놓는다)
  bin/herdr-scope     명령을 자기 systemd scope(cgroup)에서 돌린다
  bin/herdr-watch     hc 밖 감시자(Orchestrator 재기동, Commander 부재 알림, CLEAR 대행, 종료 보고 누락, 오래 뜬 권한 창, 워커 비정상 종료, 상태 주기 조회)
  bin/herdr-end-report 종료 보고 누락 감시(herdr-watch가 호출)
  bin/herdr-notify    사용자 알림(herdr 화면, 데스크톱, HERDR_NOTIFY_CMD)
  bin/herdr-tell      Commander → Orchestrator 메시지. 선언된 연동 프로젝트의 Commander에도 보낼 수 있다
  bin/herdr-clear     세션 정리(/clear) 뒤 다음 메시지
  bin/herdr-clean     하네스 캐시 정리(쓰지 않는 검사·검증·PR 리뷰 worktree, 오래된 로그, 남은 go-build 임시 폴더와 실행별 임시 자리)
  hooks/              역할 주입·compact 복구, 소프트 신호, compact 직전 스냅샷, 보고 누락 방지, 편집 직후 검사, 셸 명령 막기, 내장 Agent 검증(verify-agent.py)
  config/             Claude·Codex hook 설정, 사용량 단가표, 규칙을 점검한 모델 기록
templates/            init 때 한 번만 넣는 파일(project/: 프로젝트 고유 지침의 틀. sync도 없을 때 한 번 넣는다)
bin/harness           init, sync
tests/smoke.sh        설치·hook·실행기의 기계적 확인
```

## 전역 지침과의 관계

전역 `operating-herdr-sessions`와 전역 컨텍스트 hook은 진행 중인 다른 프로젝트가 쓰고 있어 바꾸지 않았다. 이 하네스를 설치한 프로젝트에서는 다음과 같이 대체한다.

- 세션이 시작되거나 `/clear`될 때마다 hook이 역할과 읽을 파일 경로를 주입한다. `AGENTS.md`의 안내만으로는 부족했다(시험에서 워커가 전역 스킬을 읽고 옛 규칙으로 일했다).
- 실행기가 `HERDR_CTX_GUARD_OFF=1`로 전역 hook의 알림을 끈다. 그래서 세션은 반드시 실행기로 띄운다.

스킬 이름은 전역 스킬과 겹치지 않게 지었다. Claude Code는 같은 이름이면 개인 스킬을 프로젝트 스킬보다 우선한다.

## 테스트

```bash
tests/smoke.sh
```

실제 Claude Code 설치가 있으면 `python3 tests/test_verify_agent_client.py -v`로 별도 통합 회귀를 실행한다. 임시 프로젝트에 공식 init을 적용하고, 로컬 API 시험 서버만 사용해 quota/조기 종료·정상 판정·같은 SHA Opus 재개를 확인한다. 사용자 계정 quota와 운영 검증 요청은 쓰지 않는다. 실제 클라이언트가 없으면 이 시험은 건너뛰므로 실행 확인으로 보지 않는다.

전역과 실제 세션을 건드리지 않는다. Linux(GNU)와 macOS(BSD) 도구 모두에서 돈다. `hc`는 가짜로 대신하므로 설치하지 않아도 된다. `hc`·`herdr`가 설치돼 있으면 스킬의 "작업별 호출" 표가 실제 사용법과 맞는지 `--help`로만 확인한다. 실제 세션 동작은 [docs/policy/context-policy.md](docs/policy/context-policy.md)의 "검증 결과"처럼 도구 버전이 바뀔 때 다시 확인한다.
