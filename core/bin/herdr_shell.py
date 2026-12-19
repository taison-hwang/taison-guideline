"""hook이 셸 명령과 도구 호출을 읽을 때 함께 쓰는 것(import 해서 쓴다). 실행 파일이 아니다.

herdr_lib를 가져오지 않는다. hook은 도구 호출마다 뜨므로 가져오는 값이 작아야 하고, herdr_lib는 UTF-8이 아닌 로캘에서
가져올 때 프로세스를 다시 띄워 hook이 표준 입력을 읽은 뒤에는 가져올 수 없다. 이 모듈은 언제 가져와도 된다.
"""
import re
import shlex

SEPARATORS = {";", "&&", "||", "|", "&", "(", ")", "|&", ";;", "{", "}", "!"}
REDIRECTS = {">", ">>", "&>", ">|", "&>>", ">&"}
WRAPPERS = {"timeout", "env", "nohup", "nice", "time", "command", "exec", "sudo", "stdbuf", "ionice"}
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def strip_heredocs(cmd):
    """히어독 본문을 떼어 낸다. (본문 없는 명령, 본문 목록)"""
    bodies = []
    out, lines, i = [], cmd.split("\n"), 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        tags = re.findall(r"<<-?\s*['\"]?([A-Za-z_]\w*)['\"]?", line)
        i += 1
        for tag in tags:
            body = []
            while i < len(lines) and lines[i].strip() != tag:
                body.append(lines[i])
                i += 1
            i += 1
            bodies.append("\n".join(body))
    return "\n".join(out), bodies


def tokens_of(cmd):
    cmd = cmd.replace("\\\n", " ")
    cmd = re.sub(r"\n", " ; ", cmd)
    lex = shlex.shlex(cmd, posix=True, punctuation_chars=";&|()<>{}!")
    lex.whitespace_split = True
    lex.commenters = ""
    return list(lex)


def segments(tokens):
    seg = []
    for t in tokens:
        if t in SEPARATORS or (set(t) <= set(";&|(){}!") and t):
            if seg:
                yield seg
            seg = []
        else:
            seg.append(t)
    if seg:
        yield seg
