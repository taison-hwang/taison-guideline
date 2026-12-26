import builtins, io, os, re, subprocess, sys
_open = builtins.open
def _race(path, mode="r", *a, **k):
    on, mark = os.environ.get("RACE_ON", ""), os.environ.get("RACE_MARK", "")
    if on and mark and "b" in mode and "r" in mode and re.search(r"agent-verify/[^/]*\.json$", str(path)) and not os.path.exists(mark):
        f = sys._getframe(1)
        while f is not None and not (f.f_code.co_name == "jq_r" and f.f_locals.get("key") == on.lstrip(".")):
            f = f.f_back
        if f is not None:
            data = _open(path, mode, *a, **k).read()
            _open(mark, "w").close()
            subprocess.run(["bash", os.environ["RACE_DO"], str(path)])
            return io.BytesIO(data)
    return _open(path, mode, *a, **k)
builtins.open = _race
