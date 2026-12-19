timestamp: 2026-12-19T17:00:00+09:00
topic: refactor-review
type: review
status: accepted

# 리팩터링 리뷰와 남은 결함 (2026-12-19)

기준 커밋은 `9348c1d`다. `core/bin`, `core/hooks`, `bin/`을 서브에이전트 여섯이 묶음별로 읽고, 같은 에이전트가 자기 묶음을 리팩터링했다. 리팩터링은 동작을 바꾸지 않는 것만 했다. 읽는 중에 찾은 결함은 고치지 않고 이 문서에 모았다. 예외 하나는 `herdr-timeout`의 조기 종료로, perl에서 Python으로 옮기면서 따로 고쳤다(아래 "고친 것").

확인 방법 표기는 [2026-12-03 리뷰](2026-12-03-harness-code-review.md)와 같다.

- **실행 확인**: 임시 폴더나 함수 단위 탐침으로 돌려 결함을 봤다.
- **추론**: 코드만 읽고 판단했다. 통과도 실패도 아니다.

## 먼저 볼 것

| 번호 | 무엇 | 왜 먼저인가 |
| --- | --- | --- |
| G-1~G-3 | 셸 예약어 뒤 명령, `bash -lc`, 옵션 붙은 래퍼를 hook 세 개가 못 본다 | Orchestrator 경계·kill 막기·판정 기록 보호를 한 줄로 지난다 |
| V-1 | 판정 줄 하나에 판정이 둘이면 원장이 깨지고 `--status`가 PASS를 낸다 | `[완료]` 관문이 열릴 수 있다 |
| L-1 | `herdr_lib`를 쓰지 않는 명령은 UTF-8이 아닌 로캘에서 죽는다 | `herdr-flow`·`herdr-end-report`가 Traceback으로 끝난다 |

## 고친 것

- `herdr-timeout`: 초 단위 시계로 마감을 재서 제한보다 최대 1초 일찍 끊었다. 제한 1초에 0.5초 만에 124가 났다. 실행 확인(perl 판과 이식판 모두). 단조 시계로 바꿨다. `tests/test_process_tools.py`의 `test_제한보다_일찍_끊지_않는다`가 고친다.

## 리팩터링한 것

브랜치 `refactor/clean-code`에 있다. 단계마다 고치기 전 코드에서 통과하는 특성 테스트를 먼저 두고, 커밋 하나에 목적 하나로 옮겼다.

| 묶음 | 한 일 |
| --- | --- |
| `herdr-timeout`, `herdr-detach` | perl에서 Python으로 옮겼다. 두 파일의 exec 부분은 `core/bin/herdr_exec.py`가 든다 |
| `herdr-session`, `herdr-usage`, `herdr-view`, `herdr-watch` | 227줄 `main`을 단계로 나누고 도구별 분기 네 곳을 `TOOLS` 표로 모았다. `check_orchestrator`·`poll_cmd`를 나누고 보기 패널의 전역 출력 변수를 반환값으로 바꿨다 |
| `herdr-clean`, `herdr-clear`, `herdr-flow`, `herdr-end-report`, `herdr-harness-report`, `herdr_lib.py` | 긴 `main`을 단계 함수로 나누고 다시 구현한 `cksum`을 지웠다. `herdr_lib.py`는 하는 일별 절로 다시 놓았다 |
| `herdr-report`, `herdr-check`, `herdr-queue` | 모듈 수준 관문을 말머리별 함수와 `main`으로 옮기고 보고 하나를 `Job`으로 넘긴다. 대기열의 하위 명령은 표로 고른다 |
| `herdr-verify`, `verify-agent.py` | 보류로 끝내는 아홉 곳을 `hold` 하나로, "ERROR로 닫기" 세 벌을 `settle`·`record_error`로 모았다. `run_agent`를 단계로 나누고 실행 결과 전역 여섯을 `Outcome`으로 넘긴다 |
| hook 아홉 개 | `classify_command`(130줄)을 명령별 함수와 이름 표 `RULES`로 나눴다. 셸 명령 쪼개기는 `core/bin/herdr_shell.py`로 옮겼다. role-guard는 Orchestrator가 아닌 세션에서 import 앞에 끝난다(호출당 약 80ms에서 33ms) |
| `bin/harness`, `bin/harness-adopt` | 임시 파일에 쓰고 바꿔 넣는 세 벌을 `replace_file`로 모으고 `init`·지침 옮기기·설정 합치기를 이름 붙은 함수로 나눴다 |
| 파일을 가로지르는 중복 | `h.main_root`, `h.handoff`, `h.show_usage(USAGE)`, `h.fail_open`, `h.env_file_zero`, `h.LEDGERS`·`h.ledger_append`·`h.col`, `h.is_user_prompt`, `h.rm`·`h.nonempty`로 모았다. 감시자는 사용자 입력 판정에 hook을 프로세스로 띄우지 않는다 |
| 관문 파일의 중복 | `herdr-report`·`herdr-verify`에 같던 실행 래퍼 `run`·`call`·`git`을 `h.capture`·`h.call`·`h.capture_git`으로, 세 장부의 머리 줄과 붙여 쓰기를 `h.ledger_append`로, 사용법을 `USAGE` 상수로 옮겼다. 경로 글자나 오류 처리가 바이트로 달라지는 것(`dir_` 조립, `--git-common-dir` 비교, `find_role`, `verify-agent.py`의 `EDIT_TOOLS`·장부 머리 줄)은 두고 어긋나면 실패하는 시험을 뒀다 |

`tests/test_*.py`는 3개에서 18개가 됐고, `tests/smoke.sh`가 파일 이름으로 찾아 17개(시험 277개)를 돌린다(`test_verify_agent_client.py`는 I-9 때문에 뺀다). 리팩터링 전에 smoke가 돌리던 것은 2개(52개)다.

## 리팩터링으로 달라진 동작

구현과 따로 띄운 리뷰어 여덟이 리팩터링 전 판(`9348c1d`)과 뒤 판에 같은 입력을 넣어 끝 코드·출력·남긴 파일을 견줬다. 찾은 차이 가운데 아래는 되돌리지 않고 두었다. 모두 실행 확인이다.

- **`herdr-timeout`**: 제한보다 일찍 끊지 않는다(위 "고친 것"). 띄우는 명령의 SIGPIPE·SIGXFSZ를 기본값으로 되돌린다. 부른 쪽이 그 신호를 무시하고 있었어도 되돌린다. 실행하지 못했을 때 perl 경고 줄(`Can't exec …`)이 없어지고 `실행하지 못했다: …` 한 줄만 남는다.
- **`herdr-watch`**: handoff 폴더를 다른 명령과 같이 `h.handoff`로 찾는다. `HOME`이 없으면 지금 폴더 아래 상대 경로 대신 계정 홈 아래를 쓴다. `HOME`이 빈 값이면 `/.claude` 아래가 되어 일반 계정에서는 시작하다 `PermissionError`로 끝난다(다른 명령은 전부터 그랬다). 대화 기록에 짝 없는 surrogate(`\ud800`)가 있으면 매 주기 "감시 오류"를 남기고 상태 조회를 건너뛰던 것이 정상 처리된다. 깨진 UTF-8 바이트가 길게 이어진 기록은 사용자 입력 판정이 달라질 수 있다.
- **`herdr-usage`**: 읽을 수 없는 단가표를 줘도 단가표를 쓰지 않는 `--audit`·`--errors`는 Traceback 없이 끝난다.
- **`herdr-report`**: 메인 체크아웃의 `[완료]`가 `git status`를 한 번만 부른다. 두 조회 사이에 트리가 깨끗해지는 경합에서만 안내 한 줄이 더 나온다.
- **`herdr-verify`**: 요청 파일을 읽지 못할 때 표준 오류의 `jq: error` 줄이 아홉에서 일곱으로 준다. 안내와 끝 코드 7은 같다.
- **`verify-agent.py`**: `close`가 `finished`를 기록을 쓴 뒤에 잰다. 읽는 코드는 없다.
- **`role-guard.py`**: Orchestrator가 아닌 세션에서 `herdr_lib`를 가져오지 않는다. `harness.env`가 UTF-8이 아니면 Traceback과 끝 코드 1(막지 않음)로 끝나던 것이 제대로 막는다(G-14의 한 갈래가 없어진다).
- **`guard-kill.py`**: kill이 없는 명령에는 git을 띄우지 않는다. 그런 명령에서 `cwd`가 잘못된 입력이 남기던 고장 보고가 없어진다.
- **`bash-guard.sh`**: `harness.env`의 `HERDR_HEAVY_GUARD=0` 뒤 공백으로 `\xa0` 같은 유니코드 공백도 받는다.
- **`session-start.sh`**: `pending-decisions.md`·`harness-update.md`·역할 지침 파일 자리에 폴더가 있으면 파일이 있는 것처럼 안내한다.
- **`herdr-tell`, `herdr-view`**: 저장소가 파일 시스템 루트면 빈 프로젝트 이름으로 가지 않고 "프로젝트를 정하지 못했다"(끝 코드 2)로 끝난다(추론, 실행하지 않음).
- **`h.write`·`h.append`와 hook의 장부 쓰기**: surrogateescape로 읽은 바이트(`\udcff`)가 든 글에서 `UnicodeEncodeError`로 죽지 않고 원래 바이트를 쓴다.
- **`bin/harness`**: 임시 파일의 권한 바꾸기가 실패하면 그 파일을 치운다(추론, 재현하지 못함).
- **hook 시작 시간**: `herdr_lib.py`가 늘어 이를 가져오는 hook이 호출당 약 1.4ms 늦다.

리뷰어가 찾아 리팩터링 전 동작으로 되돌린 것은 다음이다. 각각 실패하는 테스트를 먼저 두었다.

- `herdr-check`: 시간 초과 안내가 FAIL 기록보다 먼저 나가, 출력이 닫힌 파이프면 기록이 남지 않았다.
- `verify-agent.py`: 요청 파일의 `id`가 null이면 `pending`이 열린 요청으로 치지 않아 `herdr-verify`가 보류하지 않았다.
- `herdr-clean`: "둔다" 줄이 잠금 풀기 앞에 나가, 닫힌 파이프에 쓰다 죽으면 잠금 폴더가 남았다.
- `herdr-timeout`·`herdr-detach`: `#!` 없는 실행 파일을 sh로 돌리지 않았고, 빈 명령 이름에 Traceback과 끝 코드 1을 냈다.
- `guard-kill.py`: `pk\ill`처럼 따옴표를 풀어야 pkill이 되는 명령은 이 worktree로 좁힌 패턴인데도 막았다.
- `herdr_lib`의 `ledger_append`: 장부 자리가 FIFO처럼 위치를 물을 수 없는 파일이면 머리 줄과 행을 쓰지 못했다.

## 남은 결함

### hook (셸 명령 해석)

- **G-1. 셸 예약어 뒤 명령을 못 본다.** 실행 확인. `if true; then git push; fi`, `for i in 1; do git push; done`이 role-guard에서 걸리지 않는다. `then pkill node`는 guard-kill을, `if true; then rm x; fi`는 verify-agent의 쓰기 판정을 지난다. 구획의 첫 낱말이 `then`·`do`가 된다(`core/hooks/role-guard.py`의 `classify_command`, `core/hooks/guard-kill.py`의 `verdict`).
- **G-2. `bash -lc '…'`처럼 묶은 옵션.** 실행 확인. 세 hook이 `"-c" in args`만 본다. `bash -lc 'git push origin main'`, `bash -lc 'pkill -f herdr'`가 지난다. Codex의 셸 호출이 `["bash","-lc",…]` 꼴인지는 미확인이다.
- **G-3. 래퍼의 옵션과 빠진 래퍼.** 실행 확인. role-guard는 `nice -n 5 git push`, `sudo -u x git push`, `env -u X git push`, `timeout -s KILL 5 git push`, `setsid git push`, `xargs git push`, `eval 'git push'`를 놓친다. guard-kill은 `sudo -u root pkill -f herdr`, `env -i pkill node`, `xargs pkill …`를 놓친다. `merge_acts`는 `timeout 5 git commit -m x`, `bash -c 'git commit -m x'`를 놓쳐 병합 방식 규칙이 걸리지 않는다. verify-agent의 쓰기 판정은 `timeout 5 tee x`, `setsid cp a x`를 놓친다.
- **G-4. apply_patch의 `*** Move to:`를 role-guard가 보지 않는다.** 실행 확인. 상태 문서를 고치면서 코드 경로로 옮기는 패치가 지난다.
- **G-5. apply_patch의 `command`가 목록이면 role-guard가 `TypeError`를 낸다.** 실행 확인. 고장 처리로 막히고 매번 보고함에 쌓인다. Codex가 목록을 보내는지는 미확인이다.
- **G-6. `make -n` 예외가 성립하지 않는다.** 실행 확인. `make -n`이 검사 실행으로 막힌다.
- **G-7. 인자 없는 `git stash`가 조회로 지난다.** 실행 확인. `git stash push`는 막힌다.
- **G-8. worktree 안에서 상대 경로 `docs/status/…`는 지나고 절대 경로는 막힌다.** 실행 확인.
- **G-9. `git commit <경로>`의 경로를 보지 않는다.** 실행 확인. 스테이징이 비어 있으면 코드 파일 커밋이 지난다.
- **G-10. verify-agent가 표준 입력을 읽은 뒤 role-guard를 거쳐 `herdr_lib`를 가져온다.** 추론. UTF-8이 아닌 로캘이면 hook이 다시 떠 빈 입력을 받고 0으로 끝난다.
- **G-11. Codex 셸 도구 이름.** 미확인. `core/config/codex-hooks.json`은 guard-kill만 `^Bash$`로 건다. 이름이 Bash가 아니면 guard-kill은 Codex에서 돌지 않는다.
- **G-12. bash-guard는 `<<`가 든 줄 뒤를 보지 않는다.** 실행 확인. here-string(`<<<`) 다음 줄과 heredoc이 끝난 뒤 줄의 `git commit --no-verify`가 지난다.
- **G-13. worker-turn은 등급을 배정 머리 2000바이트에서만 찾는다.** 추론. 놓치면 일반 등급이 되어 더 무거운 관문 쪽이다.
- **G-14. role-guard의 최상위 `herdr_lib` import.** 실행 확인. `herdr_lib.py`가 깨지면 끝 코드 1로 끝나 편집을 막지 못하고 보고함에도 남지 않는다.

### 독립 검증

- **V-1. 판정 줄 하나에 판정이 둘 이상이면 원장이 깨진다.** 실행 확인. 기록 첫 줄이 `판정: PASS`, `판정: ISSUES`를 함께 담으면 `verdicts.tsv` 줄이 쪼개지고 `herdr-verify --status`가 `PASS <sha> `를 낸다. `판정: ISSUES (앞 판정: PASS 뒤 회귀)` 같은 자연스러운 줄도 같은 길을 탄다. 관문이 열리는지는 추론이다. 판정을 하나만 받을지, 둘 이상이면 ERROR로 볼지 정해야 한다.
- **V-2. 작업 잠금을 기다린 검증이 기다리기 전의 횟수와 앞 판정으로 돈다.** 실행 확인. 둘째도 "1회째"로 찍히고 `[다시 검증]` 구획이 없다. `HERDR_VERIFY_MAX_ROUNDS`를 한 번 넘길 수 있다(추론).
- **V-3. `--sha`로 없는 커밋을 줘도 "커밋을 찾지 못했다: HEAD"라고 한다.** 실행 확인.
- **V-4. 수명 상한으로 닫힌 요청의 ERROR 안내 숫자가 0이다.** 추론.
- **V-5. 요청 파일을 읽지 못해도 "다른 패치의 요청으로 바뀌었다"고 안내한다.** 추론.
- **V-6. handoff 폴더를 만들지 못해도 멈추지 않는다.** 추론.
- **V-7. UTF-8이 아닌 작업 ID는 내장 Agent 판정이 조회되지 않을 수 있다.** 추론.
- **V-8. Python 3.13 이상에서 시간 초과 경로가 표준 오류에 `DeprecationWarning`을 찍는다.** 실행 확인(3.14). `herdr-verify`의 `stopped_by`와 `queue_waited`가 `re.split`의 `maxsplit`을 위치 인자로 넘긴다. 리팩터링 전에도 같다.

### 보고·검사·대기열

- **R-1. `herdr-report`의 `bash_pattern`이 bash `case`와 다르게 맞춘다.** 실행 확인. `HERDR_LIGHT_DENY_PATHS`에 `[[:alpha:]]` 같은 POSIX 문자 클래스를 쓰면 금지 경로가 맞지 않아 경량 관문이 열린 쪽으로 틀린다. `HERDR_CHECK_SKIP_PATHS`는 진짜 bash를 쓴다.
- **R-2. 전경 `[완료]`가 검사 끝 코드 7(대기열에서 빠짐·거둠)을 실패로 알린다.** 추론.
- **R-3. `claim_run`의 낡은 표지 걷기에 경쟁이 있다.** 추론. `h.lock`이 쓰는 `.reap` 확인이 없다.
- **R-4. `herdr-check`의 기록 줄이기가 다른 프로세스가 덧붙인 줄을 잃을 수 있다.** 추론. 틀린 PASS는 생기지 않는다.
- **R-5. `herdr-queue`의 `--supersede`와 `drop --running`이 PID 재사용을 확인하지 않고 TERM을 보낸다.** 추론.
- **R-6. 칸이 빠진 대기열 표 하나가 목록 조회를 죽인다.** 실행 확인. 손으로 만든 파일에서만 생긴다.
- **R-7. 급함 표시 파일 이름 `<프로젝트>__<역할>`이 `__`가 든 이름에서 겹친다.** 추론.

### 감시자·보기 패널·실행기·사용량

- **W-1. 잘못 적은 도구 이름이 effort로 넘어간다.** 실행 확인. `herdr-session --dry-run orchestrator gemini`가 끝 코드 0으로 `--effort gemini`를 낸다.
- **W-2. 재기동 중지 보고가 Commander에 가지 않는다.** 코드에 `commander = ""`로 고정돼 있다. Commander가 살아 있으면 알림이 없고 감시자가 스스로 끝나지 않는다(추론).
- **W-3. 대화 기록의 틀린 줄 하나가 그 뒤 사용자 입력을 모두 버린다.** 추론. 사용자가 방금 입력했는데도 `[상태 조회]`를 보낼 수 있다.
- **W-4. "같은 때 끝난 세션"에 죽은 Orchestrator 자신과 hc kill로 끝낸 세션이 들어간다.** 추론.
- **W-5. `--poll on --idle ""`가 통과한다.** 추론.
- **W-6. `HERDR_WATCH_INTERVAL`이 0이거나 숫자가 아니면 쉬지 않고 돈다.** 추론.
- **W-7. `herdr-session --dry-run`이 폴더를 만든다.** /tmp가 tmpfs일 때.
- **W-8. 상태 조회 한 번에 hook 프로세스를 200개까지 띄운다.** 추론.
- **W-9. `herdr-usage --tsv`는 단가를 모르는 모델이 섞인 줄의 `cost_usd`를 빈칸으로 낸다.** 추론. 단가를 아는 모델의 비용까지 함께 빠지고, 빈칸의 뜻이 머리 고지와 다르다.

### 작은 명령과 공용 모듈

- **L-1. `herdr_lib`를 쓰지 않는 명령은 UTF-8이 아닌 로캘에서 죽는다.** 실행 확인(`LC_ALL=C PYTHONUTF8=0`). `herdr-flow`는 출력에서, `herdr-end-report`는 `reports.tsv`를 읽다 끝난다.
- **L-2. 장부에 잘못된 UTF-8 바이트가 하나 있으면 `herdr-flow`·`herdr-usage`·`herdr-end-report`가 Traceback으로 끝난다.** 실행 확인.
- **L-3. `herdr-tell --help`가 Orchestrator에 "--help"를 보낸다.** 실행 확인.
- **L-4. `herdr-clear`의 모르는 옵션·`--help`·값 없는 `--send`가 문구 없이 끝 코드 2로 끝난다.** 실행 확인.
- **L-5. `herdr-end-report`는 `labels`가 null이면 `AttributeError`로 죽고, `main`의 모든 `KeyError`를 "환경 변수 없음"으로 보고한다.** 실행 확인(가짜 hc). 실제 hc에서 나는지는 추측이다.
- **L-6. `herdr-queue`의 `alive`는 EPERM을 살아 있는 것으로 본다.** `herdr_lib`의 `alive`는 반대이고 이유가 적혀 있다.
- **L-7. `herdr-end-report`는 Commander가 둘이면 `hc ls` 순서의 마지막에 보낸다.** 추론.
- **L-8. `herdr-harness-report`가 자리를 잡은 뒤 다시 열어 쓰는 사이 다른 프로세스의 줄이 지워질 수 있다.** 추론.
- **L-9. `herdr-clean`은 find가 실패하면 "최근 파일 없음"으로 읽어 지운다.** 추론.
- **L-10. `core/hooks/__pycache__`가 남는다.** `tests/test_verify_agent_lifecycle.py`가 hook을 모듈로 읽으며 바이트코드를 쓴다. gitignore와 rsync 제외 대상이라 배포에는 섞이지 않는다.

### 설치기와 검사

- **I-1. smoke가 505줄의 `export HOME` 전까지 실제 HOME에 쓴다.** 실행 확인. `~/.claude/herdr/handoff/demo/notify.log`와 `handoff/own/`이 바뀐다. 머리 주석은 "전역을 건드리지 않는다"고 한다. smoke 둘을 함께 돌리면 이 구간이 겹친다.
- **I-2. `herdr-session`이 SIGPIPE를 무시한 채 세션 도구로 exec한다.** 원리는 실행 확인(`python3 → os.execvp(bash)`에서 `yes | head -1`의 끝 코드가 141이 아닌 1). 실제 영향은 미확인이다.
- **I-3. `herdr-scope`의 사용법은 메모리 상한을 생략할 수 있다고 하지만 생략하면 `--`를 상한으로 읽는다.** 추론. 지금 호출처는 모두 값을 넘긴다.
- **I-4. `bin/harness init`이 `graft/` 아래 지침 파일을 기존 지침으로 적는다.** 실행 확인. 목록 순서도 `os.scandir` 순서라 파일 시스템에 따라 달라진다.
- **I-5. `bin/harness-adopt`의 Traceback 경로.** `HARNESS_ADOPT_TIMEOUT=abc`면 `ValueError`(실행 확인). codex가 `-o` 파일을 쓰지 않으면 `AttributeError`(추론).
- **I-6. `check_md_links.py`에 없는 파일을 주면 Traceback으로 끝난다.** 실행 확인.
- **I-7. `test_check_md_links.py`(23개)를 smoke가 부르지 않는다.** 실행 확인(직접 돌리면 통과).
- **I-8. README의 필요한 것 목록에 `jq`가 남아 있다.** `core`·`bin`에는 jq 호출이 없고 smoke와 스킬 문서의 예시만 쓴다.
- **I-9. `tests/test_verify_agent_client.py`가 기준 커밋에서도 17개 실패하고 smoke가 부르지 않는다.** 실행 확인(9348c1d, 8298f49). 시험이 메인 체크아웃에 바로 커밋한 뒤 `herdr-verify`를 불러 "이 커밋은 기본 브랜치에 이미 들어 있어 검증할 범위가 없다"(끝 코드 2)로 끝난다. 시험이 작업 브랜치를 만들지 않는다. 가짜 HOME도 쓰지 않아, 돌릴 때마다 실제 `~/.claude/herdr/handoff/` 아래에 빈 `lifecycle-<12자리>/verify` 폴더 17개를 남긴다(실행 확인. 이번 작업 중 생긴 119개는 지웠다). 그래서 smoke의 `tests/test_*.py` 실행에서 이 파일을 뺐다.
- **I-10. `herdr-end-report`는 `since` 파일 값이 0 이하이고 재배정 없는 워커 `[완료]` 줄이 있으면 `AttributeError`로 죽는다.** 실행 확인(리팩터링 전후 같음).

## 남은 구조 과제

리뷰어가 동작과 무관하게 짚은 것 가운데 이번에 하지 않은 것이다. 모두 읽어서 판단했다(추론).

- **`herdr-view`의 `grid`**: 117줄에 클로저 여섯이 남았다. 뒤에서 대입되는 `all_regs`를 바깥 변수로 읽고, 계획을 줄 글로 냈다가 `make_plan`이 다시 낱말로 쪼갠다. 전역 `OPENED`·`EXPECT`·`QUEUE`·`PANES`도 남았다.
- **`herdr-report`의 `gate_done`**: 60줄이고 끝나는 방식이 글 반환, `refuse`, `sys.exit(0)`, `sys.exit(3)` 넷이다. `light_label`·`checked_label`처럼 값을 내는 이름의 함수가 프로세스를 끝낸다. `tell_author_once`는 smoke가 함수를 떼어 돌려 전역 `task`·`bg_sha`를 읽는 모양으로 묶여 있다.
- **`herdr-verify`**: 최상위 문장 90여 개가 함수 정의 사이에 흩어져 있고 `Outcome`으로 넘기는 값과 전역으로 읽는 값이 섞였다. smoke가 `jq_r`와 지역 변수 `key`를 소스에서 찾아 그 주변을 바꾸지 못했다.
- **`verify-agent.py`의 `_role_guard()`**: 쓰는 이름 다섯이 모두 `herdr_shell`에 있는데 role-guard.py 전체를 읽는다. 직접 가져오면 로더와 재수출이 없어지지만 G-10의 동작이 함께 바뀌어 따로 해야 한다.
- **`role-guard.py`의 `scan`**: 필드 여섯인 변경 가능한 묶음을 규칙 함수들이 고친다. `check_run`·`file_edits`는 표로 이름을 가른 뒤 안에서 다시 이름으로 나눈다.
- **`herdr_lib`를 쓰지 않는 네 명령**(`herdr-clear`·`herdr-flow`·`herdr-end-report`·`herdr-usage`): 프로젝트 이름과 handoff 경로 계산을 각자 든다. 합치려면 L-1(UTF-8 다시 실행)을 함께 정해야 한다.
- **`tests/smoke.sh`**: 가짜 `herdr`·`ps`·`kill` 약 190줄과 내용이 같은 도우미가 남았다. 소스를 글자로 찾는 검사(`h.lock(wt, pid=me)`, `tell_author_once`, `jq_r`)가 구조 변경을 막는다.

## 언어 분류

| 대상 | 판단 | 이유 |
| --- | --- | --- |
| `core/bin/herdr-scope`(bash 27줄) | 셸로 둔다 | 분기 둘, 끝은 모두 `exec`인 진입점이다 |
| `core/bin/herdr-timeout`, `herdr-detach`(perl) | Python으로 옮겼다 | fork·신호·프로세스 묶음을 다루는 로직이다. perl 의존이 없어진다 |
| `core/hooks/*.sh` 7개 | 이름 그대로, 내용은 Python | 설치된 프로젝트의 hook 설정이 이름을 가리킨다 |
| `tests/smoke.sh`(bash 3411줄) | 셸로 둔다 | 리팩터링의 동작 고정 수단이다. 대부분 실행 파일을 환경을 바꿔 부르고 출력을 grep하는 명령 조합이다. 대역(가짜 `herdr`·`ps`·`kill` 약 190줄)과 내용이 같은 도우미는 따로 줄일 수 있다 |
| `docs/dreaming-by-fable/scripts/*.sh` 2개 | 셸로 둔다 | `claude -p`를 한 번 부르는 10줄짜리다 |
| 그 밖의 Python 실행 파일 | 그대로 | 명령 나열뿐인 파일이 없다 |
