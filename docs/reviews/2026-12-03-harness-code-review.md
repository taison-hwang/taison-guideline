timestamp: 2026-12-03T13:40:00+09:00
topic: harness-code-review
type: review
status: accepted

# 하네스 전체 코드 리뷰 (2026-12-03)

기준 커밋은 `f567694`다. `core/`, `bin/harness`, `templates/`, `tests/`를 읽었다. 감시자·보기 패널 영역과 독립 검증 영역은 서브에이전트 둘에게 나눠 맡겼다. 나머지(설치기, 보고·검사 관문, 대기열, 세션 실행기, hook)는 이 세션이 읽었다. 이 세션의 후보 12건은 하위 모델(sonnet) 서브에이전트가 임시 폴더에서 다시 돌려 모두 재현됐다.

확인 방법 표기:

- **실행 확인**: 임시 폴더(`HOME`을 바꾸고 가짜 hc 사용)에서 돌려 결함을 봤다.
- **추론**: 코드만 읽고 판단했다. 통과도 실패도 아니다.

이 문서를 쓴 때에는 결함을 고치지 않았다. 그 뒤 같은 날 대부분을 고쳐 main에 넣었다. 무엇을 고쳤고 무엇이 남았는지는 맨 아래 "반영 결과" 절에 적었다.

## 요약

| 심각도 | 건수 | 대표 |
| --- | --- | --- |
| 높음 | 4 | macOS에서 휴대폰 알림이 나가지 않음, 감시자 pid 파일이 엉뚱한 PID를 가리킴, 표시 순서가 뒤집히면 AGENTS.md 글이 지워짐, 버려진 잠금을 둘이 함께 쥠 |
| 중간 | 11 | 검사 시간 제한이 macOS에서 안 걸림, 작업 ID 읽는 규칙이 두 곳에서 다름, Orchestrator 경계를 `..`로 넘음 |
| 낮음 | 11 | hook의 잘못 막기·못 막기, 문서의 틀린 기본값 |
| 독립 검증 영역 | 14 (높음 4, 중간 4, 낮음 6) | 작업 ID로 다른 작업의 PASS 끼워 넣기, `--criteria`로 수용 기준 바꾸기, 공백만 바꾼 변경과 `empty` 패치의 판정 다시 쓰기 |

macOS 기본 환경(bash 3.2, `timeout`·`setsid`·`tac` 없음)에서만 드러나는 결함이 많다. smoke는 이 기계의 Homebrew `timeout`을 그대로 써서 이 결함들을 못 잡는다. 고칠 때는 `tests/smoke.sh`의 `mask_path`로 그 명령을 가린 시험을 함께 넣는다.

## 높음

### H-1. `timeout`이 없으면 `HERDR_NOTIFY_CMD` 알림이 통째로 죽는다

- 위치: `core/bin/herdr-notify:36-37`
- 결함: `limit=()`인 채로 `"${limit[@]}" bash -c …`를 펼친다. bash 3.2는 `set -u`에서 빈 배열 펼치기를 오류로 보고 스크립트를 끝낸다.
- 결과: coreutils가 없는 macOS에서는 휴대폰 푸시가 나가지 않는다. `notify.log`도 남지 않고 끝 코드는 1이다. 머리 주석의 "어느 경로가 실패해도 끝 코드는 0"과 어긋난다. 부르는 쪽이 모두 `>/dev/null 2>&1 || true`라 아무도 모른다. 자리를 비운 사용자에게 `[승인요청]`이 닿지 않는다.
- 확인: 실행 확인. 이 세션에서 `/bin/bash -c 'set -u; limit=(); "${limit[@]}" echo ran'`을 돌려 `limit[@]: unbound variable`(rc=127)을 봤다. 리뷰어는 `timeout`을 뺀 PATH로 `herdr-notify`를 돌려 rc=1과 `notify.log` 없음을 봤다.
- 고칠 방향: `${limit[@]+"${limit[@]}"}`로 펼친다. `herdr-verify`가 같은 결함을 이미 이렇게 고쳤다(smoke "timeout 명령이 없는 기계" 시험). `timeout`이 없을 때 시간 제한을 걸 방법(아래 M-1과 같은 도구)도 함께 둔다.

### H-2. 감시자 pid 파일이 실제 감시 루프가 아닌 PID를 가리킨다

- 위치: `core/bin/herdr-watch:380-389`(`--ensure`·`--stop`·`--status`), `:347`(`--loop`)
- 결함: pid 파일은 `--ensure`가 `herdr-detach`의 출력으로 쓴다. 잠금을 못 쥐고 바로 끝난 루프의 PID도 그대로 덮어쓴다. 살아 있는지는 `kill -0`으로만 보고, 그 PID가 감시 루프인지는 보지 않는다. systemd가 없는 macOS가 이 경로를 쓴다.
- 결과:
  - Commander와 Orchestrator를 연달아 띄우면 pid 파일이 이미 끝난 PID를 가리킨다. `--status`는 "없음", `--stop`은 "껐다"고 하지만 실제 루프는 계속 돈다. sync 뒤 `--ensure`도 옛 코드 루프를 끄지 못하고, 새 루프는 잠금에 막혀 끝난다.
  - 재부팅 뒤처럼 그 번호를 다른 프로세스가 쓰면 `--ensure`는 "이미 돈다"로 끝나 감시자가 뜨지 않는다. `--stop`은 그 무관한 프로세스에 SIGTERM을 보낸다.
- 확인: 실행 확인(리뷰어). `--ensure`를 동시에 두 번 부르자 한 번에 재현됐다. pid 파일은 죽은 20979, 잠금을 쥔 루프는 20978이었고 `--stop` 뒤에도 20978이 돌았다. pid 파일에 `sleep 300`의 PID를 넣자 `--stop`이 그 sleep을 죽였다. 이 세션은 380~389줄을 읽어 pid 파일을 쓰는 곳이 `--ensure`뿐인 것을 확인했다.
- 고칠 방향: 루프가 잠금을 쥔 뒤 자기 `$$`를 pid 파일에 쓴다. `--ensure`·`--stop`·`--status`는 신호를 보내기 전에 `ps -o command= -p <pid>`에 `herdr-watch --loop`가 있는지 본다. smoke에 동시 `--ensure` 시험을 넣는다.

### H-3. AGENTS.md의 표시 순서가 뒤집혀 있으면 sync가 사용자 글을 지운다

- 위치: `bin/harness:77-91`(`update_agents_block`)
- 결함: 두 표시가 "있는지"만 보고 순서는 보지 않는다. `<!-- harness:end -->`가 먼저, `<!-- harness:begin -->`이 나중에 있으면 awk가 begin 뒤를 끝까지 건너뛴다.
- 결과: begin 뒤의 사용자 글이 경고 없이 사라진다(끝 코드 0). 표시 줄을 옮기다 순서를 바꾸는 일은 사람 손으로 흔히 생긴다.
- 확인: 실행 확인. `머리 / end / 가운데 / begin / 꼬리 글 KEEP` 순서의 AGENTS.md에 sync를 돌렸다. `grep -c KEEP`이 0이었다.
- 고칠 방향: begin 줄 번호가 end보다 작고 각각 한 번씩만 있는지 보고, 아니면 init의 "한 줄만 있음"처럼 오류로 멈춘다. sync 시험에 뒤집힌 순서와 두 번 나온 표시를 넣는다.

### H-4. 버려진 잠금을 걷는 사이에 두 프로세스가 함께 잠금을 쥔다

- 위치: `core/bin/herdr-lock.sh:9-14`
- 결함: 쥔 프로세스 번호를 읽는 때와 `mv "$lk" "$lk.stale.$$"` 사이에, 다른 대기자가 먼저 걷고 새로 쥘 수 있다. 그러면 뒤따른 `mv`가 살아 있는 새 잠금을 치운다.
- 결과: OOM·SIGKILL 뒤 죽은 PID의 `.lockd`가 남은 상태에서 여럿이 같은 잠금을 기다리면 둘이 함께 들어간다. 이 잠금이 지키는 것은 역할별 검사 worktree(`herdr-report`), 같은 SHA 검사 합치기(`herdr-check`), 감시 루프 하나만 두기(`herdr-watch`), 보기 패널 배치(`herdr-view`)다.
- 확인: 실행 확인(리뷰어). 죽은 PID의 잠금을 두고 6개가 동시에 `herdr_lock`을 부르는 시험을 40번 돌렸다. 10번 겹쳤다. 이 세션은 9~14줄을 읽어 읽기와 `mv` 사이에 다시 확인하는 단계가 없는 것을 봤다.
- 고칠 방향: 걷기를 `mkdir "$lk.reap"` 잠금 안에서 하고, 그 안에서 holder를 다시 읽어 같을 때만 옮긴다. smoke "잠금(flock 없이 mkdir)" 절에 동시 걷기 시험을 넣는다.

## 중간

### M-1. `timeout`이 없으면 `HERDR_CHECK_TIMEOUT`이 가벼운 단계에 걸리지 않는다

- 위치: `core/bin/herdr-check:41-44`(`run_limited`)
- 결함: `timeout` 명령이 없으면 시간 제한 없이 `bash -c`로 돈다. 무거운 단계는 `herdr-queue`가 따로 끊어서 괜찮다. 영향을 받는 것은 `HERDR_CHECK_CMD`, `HERDR_CHECK_FILE_CMD`(편집 hook), `HERDR_CHECK_AFFECTED_CMD`, 경량 검사다.
- 결과: 멈춘 린트·영향 검사가 `[완료]` 관문과 편집 hook을 끝없이 붙잡는다. README의 "넘기면 FAIL로 끊긴다"와 다르다.
- 확인: 실행 확인. `HERDR_CHECK_FILE_CMD="sleep 4; true"`, `HERDR_CHECK_TIMEOUT=1`로 돌렸다. `timeout`이 있는 PATH에서는 1.04초에 rc=1(실패)이었다. `/usr/bin:/bin:/usr/sbin:/sbin`에서는 4.05초 뒤 rc=0(통과)이었다.
- 고칠 방향: `herdr-queue`처럼 새 프로세스 묶음으로 띄우고 시간이 지나면 묶음째 끊는 작은 도구 하나를 `core/bin`에 두고, `herdr-check`·`herdr-notify`가 함께 쓴다.

### M-2. hc 조회가 실패하면 감시자가 "세션 0개"로 읽는다

- 위치: `core/bin/herdr-watch:55`(`live_count`), `:144`, `:181`
- 결함: `hc ls`가 실패하면 `live_count`가 0을 낸다. 같은 파일의 `busy()`는 `|| echo 1`로 반대 방향을 택했다.
- 결과: hc 서버가 잠깐 응답하지 않으면 `check_clear`가 "Orchestrator 없음"으로 보고 `[CLEAR 요청]` 표시를 지운다. `check_commander`는 Commander가 살아 있어도 "Commander 없음" 알림을 보낸다.
- 확인: 실행 확인(리뷰어). 항상 끝 코드 1을 내는 가짜 hc로 `--once`를 돌렸다. clear-request 파일이 사라지고 `notify.log`에 "Commander 없음"이 남았다.
- 고칠 방향: `live_count`가 hc 실패를 끝 코드로 돌려주게 하고, `once`는 그 회차를 건너뛴다.

### M-3. 작업 ID를 읽는 규칙이 hook과 보고 명령에서 다르다

- 위치: `core/hooks/worker-turn.sh:28`, `core/bin/herdr-report:127`(`task_of`)
- 결함: hook은 ID 끝의 구두점부터 자른다(`A-01:` → `A-01`, `v1.2` → `v1`). `herdr-report`는 자르지 않는다.
- 결과:
  - `[완료] A-01: 요약`이면 `herdr-report`가 `A-01:`로 `received.tsv`를 찾아 못 찾는다. `[배정]`의 `등급: 경량`과 `독립 검증:` 요구를 잃는다. `HERDR_VERIFY_CODE=0`이거나 문서만 바꾼 작업이면 Orchestrator가 요구한 독립 검증이 빠진 채 `[완료]`가 간다. (추론)
  - `[배정] v1.2 …`이면 원문이 `assign/<역할>/v1.txt`에 남는다. `herdr-verify v1.2`는 `v1.2.txt`를 찾아 "원문을 찾지 못했다"로 끝난다(`herdr-verify:233`). (추론)
- 확인: 해석 차이는 실행 확인이다. `[배정] A-01: …`에서 `received.tsv`의 task 칸은 `A-01`이었고, `task_of '[완료] A-01: 요약'`은 `A-01:`을 냈다. `[배정] v1.2 …`에서는 `v1`과 `v1.txt`가 남았다. 관문 영향은 추론이다.
- 고칠 방향: ID를 읽는 함수를 한 곳에 두고 두 쪽이 같이 쓴다. ID에 쓸 수 있는 글자(`[A-Za-z0-9._-]`)를 정해 끝의 `:`·`,`만 떼고 `.`은 남긴다.

### M-4. zsh에서 여러 줄 따옴표 안의 `==`를 잘못 막는다

- 위치: `core/hooks/bash-guard.sh:22-29`
- 결함: 따옴표 지우기를 `sed`가 줄마다 한다. 여러 줄에 걸친 `'…'` 안의 `$1 == "x"`가 따옴표 밖으로 보인다.
- 결과: SHELL이 zsh인 세션에서 여러 줄 awk·`python3 -c` 명령이 막힌다. 이번 재현에서도 서브에이전트의 명령이 이 hook에 막혀 스크립트 파일로 돌아갔다.
- 확인: 실행 확인. 여러 줄 awk와 여러 줄 `python3 -c`는 rc=2(막음), 같은 awk를 한 줄로 쓰면 rc=0이었다.
- 고칠 방향: 따옴표 지우기를 명령 전체에 한 번에 한다(`perl -0` 또는 python). `role-guard`의 `shlex` 토큰 나누기를 써도 된다.

### M-5. Orchestrator 경계를 `docs/status/../..`로 넘는다

- 위치: `core/hooks/role-guard.py:73-74`(`allowed_path`)
- 결함: 상대 경로가 `docs/status/`로 시작하면 `..`를 풀기 전에 허용한다.
- 결과: Orchestrator가 `docs/status/../../core/bin/x.sh`를 고치거나 그 경로로 리다이렉트해도 막지 않는다. `herdr-usage --audit`도 같은 규칙이라 세지 않는다.
- 확인: 실행 확인. `allowed_path("docs/status/../../core/bin/x.sh", …)`가 `True`였고, `classify_edit`·`classify_command`는 빈 목록을 냈다.
- 고칠 방향: `os.path.normpath`를 먼저 하고 정규식을 맞춘다.

### M-6. 사용자가 한 번 입력하면 "변동 없음" 상태 조회가 다시 나가지 않는다

- 위치: `core/bin/herdr-watch:256`, `:266`
- 결함: 마지막 조회 뒤 사용자 입력이 있으면 `last=0`으로 되돌린다. 정지 알림 조건이 `last -gt 0`이라, 변동이 생길 때까지 보내지 않는다.
- 결과: 조회가 나간 뒤 사용자가 한마디 하고 자리를 뜨면, 그 뒤 모두 멈춰 있어도 `[상태 조회] …째 변동 없음`이 오지 않는다. README와 `harness.env`의 `HERDR_POLL_STALL` 설명과 다르다.
- 확인: 실행 확인(리뷰어). 조회 10000초 전, 입력 5000초 전, stall 1800에서 `--once`를 두 번 돌려 0건이었다. 입력을 조회보다 앞으로 옮기자 "166분째 변동 없음"이 나갔다.
- 고칠 방향: 간격을 재는 시각과 정지를 재는 시각을 나눈다.

### M-7. 대화 기록에서 사용자 입력을 읽는 보조 경로가 macOS에서 죽는다

- 위치: `core/bin/herdr-watch:239-241`, `:254`
- 결함: 기본 macOS에는 `tac`이 없다. 있어도 기록이 크면 `tac`이 SIGPIPE를 받아, pipefail 때문에 `|| echo 0`까지 돌아 값이 `N\n0`이 된다. 254줄 비교가 구문 오류를 낸다.
- 결과: hook 설정 전에 뜬 Commander에 사용자가 방금 입력했어도 `[상태 조회]`가 끼어든다.
- 확인: 실행 확인(리뷰어). 239KB 기록에서는 `syntax error in expression`, `tac`을 뺀 PATH에서는 `tac: command not found`가 나며 조회가 나갔다.
- 고칠 방향: 역순 고르기를 `jq -s` 한 번이나 `tail -r`로 바꾸고, 결과는 변수에 받아 `${x:-0}`으로 쓴다.

### M-8. 정상으로 정리한 워커가 `[종료 보고 누락]`으로 알려진다

- 위치: `core/bin/herdr-end-report:98-110`, `:119`
- 결함: 세션 종료의 "전달됨" 판단이 종료 시각 뒤의 Orchestrator 보고만 본다. Orchestrator는 보통 보고를 먼저 하고 나중에 `hc kill`한다. 면제는 마지막 `[병합완료]`·`[차단]` 뒤 300초(코드에 박힌 값)뿐이다.
- 결과: 워커가 `[병합완료]`를 보내고 10분 뒤 정리되면 Commander에 "세션 종료: killed … 작업 완료가 아님"이 간다. Commander가 없으면 사용자 알림까지 간다.
- 확인: 실행 확인(리뷰어). 병합완료(1000초 전), Orchestrator 전달(990초 전), killed(400초 전)에서 `[종료 보고 누락]`이 나갔다.
- 고칠 방향: 그 세션의 마지막 워커 보고 뒤에 Orchestrator 전달이 있으면 종료 이벤트를 건너뛴다.

### M-9. 재기동 실패가 몇 분 만에 시간당 상한을 다 쓰고 영구히 멈춘다

- 위치: `core/bin/herdr-watch:93-100`, `:121`
- 결함: 실패한 시도도 상한에 세면서 60초마다 다시 한다. 상한에 닿으면 `handled.<주소>`를 남겨, 한 시간이 지나거나 원인이 풀려도 다시 하지 않는다. 머리 주석의 "한 시간에 N번까지"와 다르다.
- 확인: 실행 확인(리뷰어). `hc run`만 실패하는 가짜 hc로 `--once`를 4번 돌렸다. 3번 시도한 뒤 handled가 남았고, `run`을 고친 뒤에도 다시 시도하지 않았다.
- 고칠 방향: 상한에 닿으면 `handled` 대신 알림 표지만 남기고, 실패한 시도 사이의 간격을 늘린다.

### M-10. 일부 시험이 회귀 검사에 들어 있지 않다

- 위치: `tests/smoke.sh`, `tests/test_end_report.py`, `tests/test_verify_agent_client.py`
- 결함: smoke는 `test_verify_agent_lifecycle.py`만 부른다(2433줄). `test_end_report.py`는 어디서도 돌지 않는다. `test_verify_agent_client.py`는 README가 "실제 Claude Code가 있으면 따로" 돌리라고 적었을 뿐이다.
- 결과: 관문이 `tests/smoke.sh` 하나뿐이라 `herdr-end-report`와 `herdr-tell --project` 규칙이 깨져도 통과한다.
- 확인: 실행 확인. `grep -n 'test_end_report' tests/smoke.sh`가 아무것도 찾지 못했다. 리뷰어가 따로 돌린 `test_end_report.py`는 5건 모두 통과했다.
- 고칠 방향: smoke에 `check … "python3 '$ROOT/tests/test_end_report.py'"`를 넣는다.

### M-11. 하네스 원본에 커밋 안 된 변경이 있어도 판 번호가 깨끗하게 적힌다

- 위치: `bin/harness:45`
- 결함: `harness.version`에 `git rev-parse --short HEAD`만 적는다.
- 결과: 고치던 원본으로 sync한 프로젝트와 깨끗한 판으로 sync한 프로젝트를 구분할 수 없다. 하네스 고장 보고함의 "하네스 판"도 틀린다.
- 확인: 실행 확인. 원본 사본의 `core/bin/herdr-notify`에 한 줄을 더한 뒤 init하자 `harness.version`은 `f567694`였다.
- 고칠 방향: `git status --porcelain -- core templates bin`이 비어 있지 않으면 `+dirty`를 붙인다.

## 낮음

| ID | 위치 | 결함과 결과 | 확인 | 고칠 방향 |
| --- | --- | --- | --- | --- |
| L-1 | `bin/harness:59-75`(`merge_env`) | 템플릿에서 설명 한 묶음 아래 연달아 있는 칸(예: `HERDR_CHECK_CMD`·`FILE_CMD`·`TIMEOUT`)을 새로 붙일 때 둘째 칸부터 설명이 빠진다 | 실행 확인 | 빈 줄을 만날 때까지 설명을 이어 쓴다 |
| L-2 | `core/hooks/bash-guard.sh:37` | `git commit -n`(`--no-verify`의 짧은 꼴)은 막지 않는다 | 실행 확인 | commit에만 `-n`을 더한다(push의 `-n`은 dry-run이라 넣지 않는다) |
| L-3 | `core/hooks/role-guard.py:224-251` | `git --no-pager merge …`처럼 `-C`·`-c` 밖의 전역 옵션이 앞에 오면 이력 변경을 못 본다 | 실행 확인 | 하위 명령 앞의 `-`로 시작하는 낱말을 모두 건너뛴다 |
| L-4 | `core/hooks/guard-kill.py:113` | `kill -1 12345`(그 PID에 SIGHUP)를 "PID -1"로 잘못 막는다. `kill -HUP 12345`는 통과한다 | 실행 확인 | `-1`이 신호 자리(첫 인자)가 아닐 때만 막는다 |
| L-5 | `core/hooks/worker-turn.sh:25` | 글 중간에 인용한 `[배정] X-99`도 배정으로 기록한다(`received.tsv`, `assign/` 원문). 같은 작업의 진짜 원문 뒤에 "보완 배정"으로 붙을 수 있다 | 실행 확인 | 글 맨 앞(`<hc from=…>` 포장 뒤)에서만 찾는다 |
| L-6 | `core/bin/herdr-clean:13` | `--dry-run` 밖의 인자(`--help`, `-n` 오타)를 받으면 실제로 지운다 | 실행 확인(리뷰어) | 모르는 인자는 사용법을 내고 끝 코드 2 |
| L-7 | `README.md:144` | codex Orchestrator 기본 모델을 `gpt-6.1-terra`/medium으로 적었다. 코드는 `gpt-6.2-sol`/high이고, `herdr-session`의 Orchestrator 하한 검사는 terra를 거부한다. README대로 harness.env에 적으면 Orchestrator가 뜨지 않는다 | 실행 확인 | README를 코드 값으로 고친다 |
| L-8 | `README.md:14` | "관문은 담지만 TDD 절차와 뮤테이션 확인 기준은 담지만"으로 문장이 엉켰다 | 읽어 확인 | "검사 관문과 TDD 절차·뮤테이션 기준은 담지만"으로 고친다 |
| L-9 | `core/bin/herdr-watch:303-304`, `:361` | `HERDR_WATCH=0`이면 `--poll on`이 "켰다"고만 하고 아무도 보내지 않는다 | 추론(리뷰어) | 감시자가 꺼져 있으면 경고 한 줄 |
| L-10 | `core/bin/herdr-notify:6`, `templates/harness.env:147` | `HERDR_NOTIFY_CMD` 예시의 `curl -d "$HERDR_NOTIFY_BODY"`는 본문이 `@`로 시작하면 그 파일을 보낸다. 제목의 줄바꿈이 헤더에 끼어들 수 있다 | 추론(리뷰어) | 예시를 `--data-raw`로 바꾸고 제목의 줄바꿈을 공백으로 바꾼다 |
| L-11 | `core/bin/herdr-scope:3`, `:11-14` | 사용법은 `[메모리 상한]`을 생략할 수 있다고 하지만, 생략하면 `--`가 상한으로 읽혀 scope 없이 돈다(Linux만) | 추론(리뷰어) | 사용법에서 대괄호를 빼거나 `--`를 먼저 찾는다 |

## 독립 검증 영역

`herdr-verify`, `verify-agent.py`, 검증 시험을 맡은 리뷰어의 결과다. 리뷰어는 `bin/harness init`으로 만든 가짜 프로젝트, 임시 HOME, 가짜 hc·codex로 재현했다. 이 세션은 V-1~V-4와 V-6이 가리키는 줄(`herdr-verify:57, 69-71, 233-234, 552, 589-590`)을 읽어 코드가 지적과 같은 것을 확인했다. 독립 검증은 `[완료]` 관문이 마지막으로 믿는 확인이라, 아래 높음 4건은 위 H 항목보다 먼저 고칠 만하다.

### 높음

#### V-1. 작업 ID에 줄바꿈·탭을 넣어 다른 작업의 PASS 줄을 끼워 넣을 수 있다

- 위치: `core/bin/herdr-verify:57`(검사 없음), `:589-590`(TSV에 그대로 찍음), `:76-81`(도구 칸이 `claude-agent`가 아니면 증거 없이 판정으로 씀). `core/hooks/verify-agent.py:261-263`도 같다.
- 결함: 작업 ID를 파일 이름으로 쓸 때만 다듬고(`safe`), `verdicts.tsv`에는 그대로 쓴다.
- 결과: 워커가 줄바꿈과 탭을 넣은 작업 ID로 `herdr-verify`를 부르면, 판정이 무엇이든 그 줄 가운데에 다른 작업(T-REAL)의 온전한 PASS 줄이 들어간다. 공식 명령의 인자만으로 된다. README가 인정한 한계(문자열 검사 돌려 쓰기, hook 끄기)와 다르다.
- 확인: 실행 확인(리뷰어). 검증자가 ISSUES를 냈는데 `--status T-REAL`이 NONE에서 PASS로 바뀌었다. `verify-agent.py pre`는 이 명령을 막지 않았다. hook의 `append_tsv` 쪽은 추론이다.
- 고칠 방향: 57줄에서 작업 ID에 탭·줄바꿈·CR·역슬래시가 있으면 거부한다(`awk -v`가 역슬래시를 해석한다). M-3의 ID 규칙과 하나로 묶는다. hook의 `append_tsv`도 칸 안의 탭·줄바꿈을 거부한다.

#### V-2. `--criteria`가 저장된 `[배정]` 원문을 덮는다

- 위치: `core/bin/herdr-verify:233-234`
- 결함: 머리 주석(8줄)은 "`[배정]` 원문이 없을 때 수용 기준"이라고 적는다. 실제로는 원문이 있어도 `--criteria`가 있으면 그 파일만 쓴다. 기준이 어디서 왔는지 기록에 남지 않는다.
- 결과: 작성 세션이 느슨한 기준 파일을 넘겨 PASS를 받으면 `[완료]` 관문이 그 PASS를 그대로 붙인다. README 76줄 "hook이 저장한 `[배정]` 원문만 넘긴다"와도 다르다.
- 확인: 실행 확인(리뷰어). 원문을 저장해 둔 채 `--criteria easy.txt`로 부르자 프롬프트의 원문 절에 그 파일 내용만 들어갔고 끝 코드는 0이었다.
- 고칠 방향: 원문 파일이 있으면 `--criteria`를 거부한다.

#### V-3. 공백만 바꾼 변경은 같은 패치로 보고 앞의 PASS를 다시 쓴다

- 위치: `core/bin/herdr-verify:70`
- 결함: `git patch-id --stable`은 공백을 모두 지우고 해시를 만든다.
- 결과: PASS를 받은 뒤 Python의 `return` 들여쓰기를 바꿔 `if` 밖으로 빼도(동작이 바뀐다) "이미 판정을 받았다: PASS"로 끝나고 검증자를 띄우지 않는다. YAML, Makefile도 같다.
- 확인: 실행 확인(리뷰어). 들여쓰기 커밋 뒤 `--status`가 앞 SHA의 PASS였고 검증은 한 번만 돌았다.
- 고칠 방향: `git diff-tree -p "$base" "$sha" | git patch-id --verbatim`. 리뷰어가 확인한 것은 세 가지다. 들여쓰기 변경을 구분하고, 바이너리 변경도 구분하고, main이 같은 파일의 다른 곳을 바꾼 뒤 rebase해도 값이 같다(시나리오 하나). 옛 git은 `--verbatim`을 몰라 빈 값을 내므로 V-4의 "빈 값이면 오류"와 함께 넣는다. 이미 있는 판정은 patch 값이 달라져 한 번씩 다시 검증받는다.

#### V-4. 패치 값이 `empty`로 뭉쳐 첫 판정이 그 작업의 모든 커밋에 쓰인다

- 위치: `core/bin/herdr-verify:69-71`
- 결함: patch-id 출력이 비면 `patch=empty`로 둔다. 같은 작업의 서로 다른 커밋이 모두 한 패치가 된다.
- 계기: `diff.external` 설정(difftastic 등), `color.ui=always`, 메인 체크아웃에서 한 작업(`base == sha`라 diff가 비고, 검증자가 받는 범위도 빈다).
- 결과: PASS 뒤 전혀 다른 커밋을 올려도 `--status`가 PASS다. 첫 판정이 ISSUES였으면 고친 커밋도 "이미 판정을 받았다: ISSUES"로 막힌다.
- 확인: 실행 확인(리뷰어). 두 설정 모두 TSV의 patch 칸이 `empty`였고 새 커밋 뒤 `--status`가 PASS였다. `git diff-tree -p`는 두 설정을 줘도 정상 값을 냈다. 메인 체크아웃 경우가 `[완료]` 관문까지 가는지는 추론이다.
- 고칠 방향: V-3의 `git diff-tree -p`를 쓴다. 트리 차이가 있는데 patch-id가 비면 끝 코드 2로 끝낸다. `base == sha`면 검증할 범위가 없다고 거절한다.

### 중간

| ID | 위치 | 결함과 결과 | 확인 | 고칠 방향 |
| --- | --- | --- | --- | --- |
| V-5 | `core/config/claude-settings.json:18`, `core/hooks/verify-agent.py:150-162, 210-218`, `core/bin/herdr-verify:494, 505-509` | 검증 worktree는 그 커밋의 체크아웃이라 `.claude/settings.json`과 `.agents/hooks`가 들어 있다. 거기서 뜬 헤드리스 `claude -p` 검증자는 `pre` hook에게 주 세션으로 보인다. 경로에 `/herdr/verify/`가 있어 기록 파일 쓰기, 재현 파일 Write가 막힌다. 워커 codex + 검증 claude 조합에서 판정이 V-6의 느슨한 방식으로만 읽힌다. `.agents/hooks`를 ignore한 저장소(이 저장소)에서는 생기지 않는다 | hook 판단은 실행 확인(리뷰어). `claude -p`가 그 hook을 싣는지는 추론 | 헤드리스 검증 세션에 hook을 끈 검증 전용 설정을 넘긴다 |
| V-6 | `core/bin/herdr-verify:552` | 판정을 기록의 첫 `판정:` 문구에서 줄 위치와 상관없이 읽는다. 검증자가 `작성 세션은 "판정: PASS"라고 주장했지만…` 뒤에 `판정: ISSUES`를 쓰면 PASS가 된다. 내장 Agent 경로는 마지막 줄 전체가 판정 줄일 때만 받는다 | 실행 확인(리뷰어), 줄은 이 세션이 읽어 확인 | 기록 파일은 첫 줄, 마지막 메시지는 비지 않은 마지막 줄이 줄 전체로 판정 줄일 때만 받는다 |
| V-7 | `core/bin/herdr-verify:73-83`, `:127` | 끝난 판정을 `[배정]` 원문과 상관없이 다시 쓴다. 재배정으로 수용 기준을 엄격하게 바꿔도 같은 패치면 앞 PASS를 쓴다. 열린 요청은 원문 해시를 맞추는데(S-F) 끝난 판정은 맞추지 않는다 | 실행 확인(리뷰어) | 마지막 `[배정]` 뒤의 판정만 보거나, TSV에 원문 해시를 남겨 함께 맞춘다. 보완 배정마다 다시 검증할지는 정책 결정이 필요하다 |
| V-8 | `core/bin/herdr-verify:540-556` | 검증 도구가 0이 아닌 끝 코드로 죽어도, 미리 써 둔 기록 파일의 판정을 받는다. 124(시간 초과)만 버린다 | 실행 확인(리뷰어) | 0이 아니면 시간 초과처럼 판정을 버리고 ERROR로 적는다 |

### 낮음

| ID | 위치 | 결함과 결과 | 확인 | 고칠 방향 |
| --- | --- | --- | --- | --- |
| V-9 | `core/bin/herdr-verify:346, 384, 393, 548` | worktree 경로와 `.herdr-verdict.md`가 역할·작업마다 고정이고, 검증자는 자기 프로세스 묶음이라 실행기와 함께 죽지 않는다. 실행기가 `kill -9`로 죽은 뒤 새 SHA로 다시 부르면, 옛 검증자가 쓴 PASS가 새 SHA의 판정이 될 수 있다 | 실행 확인(리뷰어). 새 검증자가 기록을 쓰면 덮여 드물다 | 기록 파일 이름에 실행 표지를 넣고, 버려진 잠금을 걷을 때 옛 묶음을 끝낸다 |
| V-10 | `tests/test_verify_agent_client.py:66, 117, 123, 220` | 실제 HOME에 쓰고 치우지 않는다. `~/.claude/herdr/handoff/lifecycle-*`가 139개, `~/.cache/herdr/verify/lifecycle-*`가 120개 남아 있다 | 코드 읽기와 폴더 수(리뷰어). 시험은 돌리지 않음 | 시험의 `env`에 임시 HOME·`XDG_CACHE_HOME`을 넣는다 |
| V-11 | `core/bin/herdr-verify:352-359` | H-4와 같은 버려진 잠금 걷기 코드를 복사해 쓴다. 겹치면 뒤 실행이 앞 실행의 worktree를 `git worktree remove --force`로 지운다 | `herdr-lock.sh`는 실행 확인, 이 복사본은 추론 | `herdr-lock.sh`를 불러 쓰게 해 H-4 수정 한 번으로 끝낸다 |
| V-12 | `core/bin/herdr-verify:127-133` | 검증 횟수 상한을 잠금 밖에서 센다. `MAX_ROUNDS=1`에서 SHA 둘을 겹쳐 부르면 둘 다 돈다 | 실행 확인(리뷰어) | 잠금을 쥔 뒤 횟수를 다시 센다 |
| V-13 | `core/hooks/verify-agent.py:150-156` | 보호 경로 검사가 대소문자와 링크를 놓친다. macOS 파일 시스템은 대소문자를 구분하지 않아 `…/Verdicts.TSV` Write가 막히지 않는다 | 실행 확인(리뷰어). 링크 경우는 추론 | `realpath(HANDOFF)` 아래인지로 보고, macOS에서는 소문자로 맞춰 비교한다 |
| V-14 | `core/bin/herdr-verify:216`, `core/hooks/verify-agent.py:150-156` | 작성 세션이 검증 에이전트 정의 파일을 고쳐도 막지 않고, 검증 때 대조하지도 않는다 | Edit가 막히지 않는 것은 실행 확인(리뷰어). 판정에 영향이 가는지는 추론 | 정의 파일을 보호 경로에 넣거나, 요청에 정의 해시를 남겨 끝날 때 맞춘다. README의 "고친 정의는 덮어쓰지 않는다"와 함께 정할 정책이다 |

### 검증 시험의 빈 곳

- V-1~V-9와 V-12를 잡는 시험이 smoke에 없다.
- macOS에서는 `[ -r /proc/self/task ]` 묶음(`tests/smoke.sh:1066-1108`)의 검사 7개를 통째로 건너뛴다. 1112줄은 `/proc`이 없으면 "남은 자손 0"을 직접 적어, 1113줄 "남은 자손 없음"은 macOS에서 아무것도 확인하지 않는다. 리뷰어가 그 가운데 둘(timeout 없이 TERM을 무시하는 검증자, 프로세스를 남긴 검증자)을 따로 돌려 통과를 확인했다.
- `tests/smoke.sh:989`의 주석 "판정 줄을 남기지 않으면 BLOCKED"는 실제 동작(ERROR)과 다르다. 같은 말이 `herdr-verify:548` 주석에도 있다.

## 기각한 지적

- 보기 패널: 역할 이름에 공백이 있으면 패널 이름이 잘린다(`herdr-view:427`). `herdr-view`를 부르는 곳은 `herdr-session:250` 하나이고, 그 앞 `herdr-session:79`가 역할 이름을 `^[a-z0-9_-]+$`로 거른다. 정상 경로로는 생기지 않아 결함 목록에 넣지 않았다.

## 읽었지만 문제없다고 본 것

- 보고 관문(`herdr-report`)의 뒤 실행 표지·같은 판정 한 번 보내기: H-07에서 고친 순서(표지 쥐기, 전송 실패 시 넘기기, sent 다시 읽기)를 smoke가 고정하고 있다.
- 공용 대기열(`herdr-queue`): 표 쓰기는 `fcntl.flock` 뮤텍스 안에서 하고, 취소는 PID를 다시 확인한 뒤에만 신호를 보낸다.
- 보기 패널 닫기: 기준 탭, `hc:` 이름, 프로세스 표지, 포커스, 패널 목록 일치, `ps` 재확인을 모두 거친다(리뷰어 실행 확인).
- 세션 실행기(`herdr-session`): Orchestrator 하한, harness.env 값 잠금, 물려받은 Claude 표지 지우기가 코드와 README에서 같다.
- `herdr-usage`: 실제 Claude 기록에서 같은 `message.id` 줄들의 usage가 같아 첫 줄만 세도 빠지는 것이 없었다(리뷰어 실행 확인).

## 고칠 순서 제안

1. V-1~V-4: 독립 검증 판정을 속이거나 잘못 다시 쓰는 길. `[완료]` 관문이 이 판정을 믿으므로 가장 먼저 막는다. V-1은 M-3과 같은 ID 규칙으로 함께 고친다.
2. H-1, M-1: `timeout` 없는 환경의 시간 제한을 한 도구로 풀고, smoke에 `mask_path … timeout` 시험을 넣는다. 알림이 닿지 않으면 자리를 비운 사용자가 `[승인요청]`을 받지 못한다.
3. H-4(V-11 포함), H-2: 잠금 걷기와 감시자 pid. 둘 다 macOS 경로이고 동시 시험으로 재현된다.
4. H-3, M-11, L-1: 설치기. 작은 변경이고 sync 시험에 붙이기 쉽다.
5. M-5, M-4와 낮음의 hook 항목: 관문·경계 hook의 해석 차이.
6. V-5~V-8과 M-2, M-6~M-9: 검증 판정 읽기와 감시자의 판단. 각각 smoke에 시험 하나씩 붙인다.
7. M-10과 검증 시험의 빈 곳: 빠진 시험을 smoke에 넣는다. 다른 수정보다 먼저 해도 된다.

## 이번에 반영한 것: 프로젝트 지침 장치

사용자 요청(2026-12-03): "프로젝트 고유의 지침을 따로 정할 수 있는 장치를 만들고, init·sync 때 그 장치에 반영하고, 하네스가 갱신돼도 프로젝트 지침이 영향을 받지 않게 한다." 형태는 사용자가 골랐다. 전용 폴더와 역할별 파일을 두고, 기존 "프로젝트 규칙" 절은 새 장치로 옮긴다.

- 위치: 커밋 `a6cc09c`. 사용자 승인(2026-12-03)을 받아 리뷰 수정 위로 rebase한 뒤 main에 병합했다.
- 장치: `.agents/project/`. `instructions.md`(모든 역할), `commander.md`·`orchestrator.md`·`worker.md`(그 역할만), `verifier.md`(독립 검증)를 둔다. 셋째부터는 필요할 때만 만든다. sync는 이 폴더를 읽지도 고치지도 않는다. `instructions.md`가 없을 때만 한 번 만든다.
- 옮기기: `instructions.md`가 없을 때 AGENTS.md에 `## 프로젝트 규칙` 절이 있으면, 그 본문을 옮기고 AGENTS.md에는 가리키는 줄만 남긴다. 절은 다음 1·2단계 제목이나 하네스 표시 앞까지다. 코드 블록 안의 `# ` 줄은 제목으로 보지 않는다.
- 읽히는 길: 하네스 블록(`core/AGENTS.core.md`)에 "프로젝트 지침" 규칙을 더했다. 세션 시작 hook이 `instructions.md`와 자기 역할 파일의 경로를 세션에 넣는다. `herdr-verify`는 `verifier.md`가 있으면 메인 체크아웃의 그 파일을 읽으라고 검증 프롬프트에 넣는다.
- 바꾼 파일: `bin/harness`, `core/AGENTS.core.md`, `core/hooks/session-start.sh`, `core/bin/herdr-verify`, `templates/AGENTS.md`, `templates/project/instructions.md`(새 파일), `templates/adopt-instructions.md`, `templates/harness.env`, `core/skills/implementing-with-tdd/SKILL.md`, `README.md`, `tests/smoke.sh`.

확인:

- 실패 먼저: 새 smoke 시험 19개를 구현 전 코드(`git archive HEAD`에 새 `tests/smoke.sh`만 얹은 사본)에 돌렸다. 14개가 실패했다. 통과한 5개는 바뀌면 안 되는 동작(지침 파일이 없으면 넣지 않음 등)이다. 구현 뒤에는 19개 모두 통과했다.
- 뮤테이션: 손으로 넣은 변이 8개(코드 블록 추적 제거, 하네스 표시에서 절을 끝내지 않음, 있는 장치를 다시 만듦, 가리키는 줄을 본문으로 봄, 공백뿐인 절도 옮김, AGENTS.md를 줄이지 않음, hook이 모든 역할 파일을 넣음, hook이 빈 파일도 넣음)를 모두 잡았다. 처음에 살아남은 2개는 시험을 보강해 잡았다.
- 실제 입력: 설치된 프로젝트 4곳(kms-ingest, sm-analysis, myharness, jobtailor)의 `AGENTS.md`·`.agents/` 사본에 새 sync를 돌렸다. 네 곳 모두 "프로젝트 규칙" 본문이 한 줄도 빠지지 않고 옮겨졌다(5·29·9·17줄). 원본은 건드리지 않았다.
- 전체 smoke: 리뷰 수정 위로 rebase한 판에서 통과 785, 실패 0.
- 독립 리뷰: 심각한 결함 없음. 낮은 지적 4건은 아래 "반영 결과"의 남은 일에 적었다.
- 미확인: 실제 hc 세션에서 hook이 주입한 경로를 세션이 읽는지는 보지 않았다(smoke는 가짜 hc를 쓴다).

알아 둘 영향:

- 프로젝트 지침이 늘 맥락에 실리던 AGENTS.md에서, 세션이 읽어야 하는 파일로 옮겨진다. hook은 role이 있는 세션에만 경로를 넣는다. role 없는 세션은 하네스 블록의 "프로젝트 지침" 줄만 보고 스스로 열어야 한다. 독립 검증은 `verifier.md`만 안내받고 `instructions.md`는 안내받지 않는다.
- 이미 설치된 프로젝트는 다음 sync에서 AGENTS.md의 표시 밖이 한 번 바뀐다. HS-1처럼 "표시 밖 변경 0"을 수용 기준으로 둔 sync 작업은 그 기준에 걸린다. 수정판을 알릴 때 `harness-update.md`에 이 한 번의 옮김을 적어야 한다.

## 반영 결과 (2026-12-03)

리뷰 결함을 고친 커밋은 `0f82046`부터 `89145dc`까지다. 커밋 메시지에 리뷰 ID를 적었다. 항목마다 시험을 먼저 smoke에 넣고, 고치기 전 코드에서 실패하는 것을 본 뒤 고쳤다. 전체 smoke는 통과 752, 실패 0이었다(고치기 전 main은 722, 0). 독립 리뷰를 두 번 받아 그 지적도 고쳤다.

고친 것:

- 독립 검증: V-1, V-2, V-3, V-4, V-11. 패치 값은 `git diff-tree -p | git patch-id --verbatim`으로 구한다. 워커의 rebase 뒤 확인도 `herdr-verify --status`로 바꿨다.
- `timeout` 없는 기계: H-1, M-1. 새 `core/bin/herdr-timeout`이 시간 제한을 건다.
- 잠금: H-4.
- 설치기: H-3, M-11, L-1.
- hook과 정리 명령: M-4, M-5, L-2, L-3, L-4, L-6.
- 시험과 문서: M-10, L-7, L-8, 검증 시험의 틀린 주석.

알아 둘 영향:

- 패치 값 계산이 바뀌어, sync 뒤에는 기존 판정이 모두 NONE이 된다. 병합을 기다리는 작업은 다시 검증받아야 한다. 수정판을 알릴 때 `harness-update.md`에 이 점을 적는다.
- 이 저장소의 `.agents/harness.env`는 Orchestrator 모델을 `gpt-6.1-terra`로 적었다. 코드의 하한 검사는 이 값을 거부한다(L-7). 사용자가 정할 값이라 고치지 않았다.

남은 일:

- 감시자 판단: H-2, M-2, M-6~M-9.
- 사용자 정책 결정이 필요한 것: V-7, V-14.
- 그 밖: M-3, V-5, V-6, V-8~V-10, V-12, V-13, L-5, L-9~L-11.
- 무거운 검사는 `HERDR_CHECK_TIMEOUT=0`이나 `10m` 같은 단위를 받지 못한다. 원래 있던 한계다.
- 프로젝트 지침 장치의 낮은 지적: 참조형 링크(`[1]: 경로`)를 고치지 않는다. 닫히지 않은 코드 블록이 있으면 뒤 절까지 옮긴다. 제목 끝에 공백이 붙으면 옮기지 않는다. AGENTS.md가 링크일 때 실패를 알리지 않는다.
- 미확인: 실제 hc 세션에서 도는 것은 확인하지 않았다(smoke는 가짜 hc를 쓴다).
