import builtins, io, os, re, time
_open = builtins.open
def _alive(p):
    try:
        os.kill(int(p), 0)
        return True
    except (OSError, ValueError):
        return False
def _hold(path, mode="r", *a, **k):
    if re.search(r"[.]sent-[0-9a-f]{12}[.]out$", str(path)) and "r" in mode and "+" not in mode:
        try:
            os.mkdir("@DIR@/first")
        except OSError:
            return _open(path, mode, *a, **k)
        for _ in range(150):
            try:
                t = _open(path, "rb").read().split(b"\n")
            except OSError:
                t = []
            if b"sent" in t and not _alive(t[0]):
                break
            time.sleep(0.2)
        _open("@DIR@/held", "w").close()
        return io.BytesIO(b"")
    return _open(path, mode, *a, **k)
builtins.open = _hold
