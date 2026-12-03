# shellcheck shell=bash
# 병합 방식(HERDR_MERGE_MODE) 읽기. herdr-report와 role-guard가 같은 규칙을 쓴다.
#   merge_mode <harness.env>   auto|approve|user를 낸다. 빈 값·칸 없음은 auto. 모르는 값이면 알리고 끝 코드 2
# 모르는 값을 auto로 읽지 않는다: user를 잘못 적은 프로젝트에서 워커가 main에 병합하면 되돌리기 어렵다.
merge_mode() {
  local m
  # set +u: 부르는 셸이 set -u면 harness.env의 앞 줄에서 읽기가 멈춰 user를 빈 값(auto)으로 읽는다
  m="$(set +u; unset HERDR_MERGE_MODE; [[ -f "$1" ]] && . "$1" >/dev/null 2>&1; printf '%s' "${HERDR_MERGE_MODE:-}")"
  case "${m:-auto}" in
    auto | approve | user) printf '%s' "${m:-auto}" ;;
    *) echo "harness.env의 HERDR_MERGE_MODE=$m 는 모르는 값이다(auto|approve|user). 고친 뒤 다시 한다." >&2; return 2 ;;
  esac
}
