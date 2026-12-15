#!/usr/bin/env python3
# Commander가 사용자 입력을 받은 시각을 남긴다(UserPromptSubmit). herdr-watch --poll이 이 시각으로 무입력 시간을 잰다.
# 사용자 입력이 아닌 것: 에이전트 세션이 hc send로 보낸 글(<hc from="…">로 감싸 들어온다), herdr-report 보고와
# herdr-tell 전달(끝에 "(<역할> <t> · … MM-DD HH:MM)"·"(<보낸 쪽> YYYY-MM-DD HH:MM 보냄)"을 붙인다. 셸에서 보내면
# 감싸지 않는다), 감시자의 [상태 조회], 도구가 넣는 글(<environment_context>, <command-name> 등 <로 시작하는 것).
#   commander-input.sh --classify   stdin {"prompt": …}가 사용자 입력이면 끝 코드 0(감시자가 대화 기록을 읽을 때 같은 규칙을 쓴다)
# 이름은 설치된 프로젝트의 hook 설정(.claude/settings.json, .codex/hooks.json)이 부르는 경로라 .sh를 그대로 둔다.
import json
import os
import re
import sys
import time

SPACE = " \t\n\r\v\f"
TELL = re.compile(r"\([a-z][a-z0-9-]* [^ ]* ·.*[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}\)[" + SPACE + "]*$")
SENT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2} 보냄\)[" + SPACE + "]*$")


def is_user(prompt):
    prompt = prompt.lstrip(SPACE)
    head = prompt[:200]
    if not head or head.startswith(("<", "[상태 조회]", "# AGENTS.md")):
        return False
    tail = prompt[-200:].replace("\n", " ")
    return not (TELL.search(tail) or SENT.search(tail))


def prompt_of(raw):
    try:
        p = json.loads(raw).get("prompt")
    except (ValueError, AttributeError):
        return ""
    return p if isinstance(p, str) else ("" if p is None else json.dumps(p, ensure_ascii=False))


def main():
    read = lambda: prompt_of(sys.stdin.buffer.read().decode("utf-8", "replace"))
    if sys.argv[1:2] == ["--classify"]:
        sys.exit(0 if is_user(read()) else 1)
    project = os.environ.get("HERDR_PROJECT", "")
    if os.environ.get("HERDR_ROLE") != "commander" or not project or not is_user(read()):
        return
    d = os.path.join(os.path.expanduser("~"), ".claude", "herdr", "handoff", project)
    try:
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, ".commander.input"), "w") as f:
            f.write("%d\n" % int(time.time()))
    except OSError:
        pass


if __name__ == "__main__":
    main()
