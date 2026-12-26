import os, sys
if sys.argv[1:2] == ["pending"]:
    print("WHAT x")
else:
    os.execv(sys.executable, [sys.executable, sys.argv[0] + ".real"] + sys.argv[1:])
