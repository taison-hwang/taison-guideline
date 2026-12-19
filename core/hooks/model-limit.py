#!/usr/bin/env python3
"""Claude Code StopFailure(rate_limit): 사용 한도로 턴이 끝났을 때 세션이 그대로 멈춰 있지 않게 한다(사용자 결정 2026-12-20).

모델 하나의 한도면 재설정 시각을 적고 herdr-step-down으로 이 세션을 바로 아래 모델로 바꿔 이어 간다. 계정 전체의 한도는 모델을 바꿔도
풀리지 않으므로 사용자에게 알린다. --fallback-model은 한도 오류에 듣지 않아(공식 문서 model-config) 쓰지 못한다.
"""
import json
import os
import subprocess
import sys

sys.dont_write_bytecode = True
BIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin")
sys.path.insert(0, BIN)
import herdr_lib as h  # noqa: E402


def error_params(transcript):
    """기록의 마지막 API 오류에 붙은 값. 옛 판(2.1.330)은 limit_model을 적지 않고, hook이 먼저 돌아 아직 없을 수도 있다"""
    found = {}
    try:
        with open(transcript, "rb") as f:
            f.seek(max(0, os.path.getsize(transcript) - 200000))
            for line in f:
                if b'"isApiErrorMessage"' in line:
                    try:
                        found = json.loads(line).get("apiErrorParams") or {}
                    except ValueError:
                        pass
    except OSError:
        pass
    return found if isinstance(found, dict) else {}


def main():
    data = h.hook_input()
    if data.get("error") != "rate_limit":
        return
    message = h.jq_text(data.get("last_assistant_message"))
    params = error_params(h.jq_text(data.get("transcript_path")))
    family = h.limited_model(message) or (h.model_family(str(params.get("limit_model"))) if params.get("limit_kind") == "model" else None)
    role, project, terminal = (os.environ.get(k, "") for k in ("HERDR_ROLE", "HERDR_PROJECT", "HC_TERMINAL_ID"))
    if family:
        reset = (params.get("rate_limit_info") or {}).get("resetsAt")
        h.note_model_limit(family, reset if isinstance(reset, int) else None)
    if not role or not project:
        return
    if not family:
        subprocess.run([BIN + "/herdr-notify", "[차단] %s 사용 한도" % role, "%s: %s" % (project, message[:200])],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif terminal:
        subprocess.run([BIN + "/herdr-detach", "--append", os.path.join(h.handoff(project), "step-down.log"), BIN + "/herdr-step-down", family],
                       stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    h.fail_open(main)
