# 프로젝트 지침 — taison-guideline

이 프로젝트에만 해당하는 지침이다. 모든 역할이 읽는다. 이 폴더(`.agents/project/`)는 프로젝트의 것이라 `harness sync`가 고치지 않는다.

- 역할 하나에만 해당하는 지침은 같은 폴더의 `commander.md`·`orchestrator.md`·`worker.md`에 쓴다. 독립 검증이 더 볼 항목은 `verifier.md`에 쓴다. 필요할 때만 만든다.
- 하네스 규칙(`AGENTS.md`의 표시 블록, `.agents/skills/`의 하네스 스킬)을 프로젝트에 맞게 바꾸고 싶으면 그 사본을 고치지 않고 여기에 쓴다. 하네스 규칙과 다르면 진행 방식(역할, 세션, 검사·검증 관문, 보고, 커밋)은 하네스 규칙을, 도메인·코드 규약과 검사 명령은 이 지침을 따른다.

## 프로젝트 규칙

- 주업무: Codex·Claude Code의 herdr 세션에서 설치·역할 분리·검사·독립 검증·병합을 일관되게 실행하는 하네스. 사용 절차와 원본 위치는 README.md를 따른다.
- 검사 명령: 전체 회귀는 `tests/smoke.sh`이며 `.agents/harness.env`의 `HERDR_CHECK_HEAVY_CMD`에 둬 공용 대기열을 거친다. `HERDR_CHECK_CMD`·`HERDR_CHECK_FILE_CMD`는 비운다. 타입 검사·별도 린트 명령은 없다.
- 문서만 변경하면 내용·링크·명령 확인만 한다. 코드 검사는 관련 코드 변경이나 구체적인 우려가 있을 때 해당 범위에 한해 실행한다.
- 뮤테이션: 전용 명령 없음. 코드 변경은 TDD 스킬에 따라 선행 실패와 변경 범위의 뮤테이션 확인 근거를 남긴다.
- 실제 동작 확인: 설치는 `bin/harness init <경로>`, 세션은 설치된 `.agents/bin/herdr-session`으로 실행하고 hc 라벨·첫 임무 수신·보고를 확인한다. smoke는 가짜 hc를 쓰므로 실제 세션 확인을 대신하지 않는다.
- 코드 위치 찾기: `rg`·`rg --files`로 찾는다. 원본은 `core/`, 초기 파일은 `templates/`, 설치기는 `bin/harness`, 회귀 검사는 `tests/smoke.sh`다.
- 작업 worktree는 저장소 루트의 `docs/.worktrees/<이름>` 아래 만든다. `/docs/.worktrees/` ignore를 유지한다. 병합한 세션이 미커밋 변경 없음을 확인하고 `git worktree remove`와 `git branch -d`로 정리한다. `-D`·`--force`는 쓰지 않는다. 다른 세션의 worktree는 건드리지 않는다.
- 기존 사용자 변경·미추적 파일을 보존하고 작업별 파일만 명시적으로 stage한다. bootstrap 전 기준은 `~/.claude/herdr/handoff/myharness/TGH-VERIFY-BOOTSTRAP-01/baseline.json`이다.
- 이 복구 작업은 공식 hook·event·API로만 처리한다. 검증 JSON 수동 수정·hook 호출 위조·보호 우회는 금지한다. 독립 검증 PASS 뒤에만 main에 반영하며 원격 push·public 배포와 KMS 코드 수정은 하지 않는다.
