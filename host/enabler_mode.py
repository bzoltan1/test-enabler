"""Mode selection for the Python host tools (see host/common.sh, "mode").

Import before reading sys.argv: it removes "--mode MODE" / "--mode=MODE"
from sys.argv, so the tools' own argument handling never sees it.

  MODE      "unit" (default) or "functional"
  RES       the mode's results directory
"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DIRS = {"unit": "results", "functional": "results-functional"}


def _take_mode(argv):
    mode = None
    out = [argv[0]] if argv else []
    it = iter(argv[1:])
    for a in it:
        if a == "--":
            out += [a] + list(it)
            break
        if a == "--mode":
            mode = next(it, "")
        elif a.startswith("--mode="):
            mode = a.split("=", 1)[1]
        else:
            out.append(a)
    argv[:] = out
    return mode


_flag = _take_mode(sys.argv)
_env_mode = os.environ.get("ENABLER_MODE")
MODE = _flag or _env_mode or "unit"
if MODE not in _DIRS:
    sys.exit(f"unknown mode {MODE!r} (unit or functional)")
# host/common.sh exports ENABLER_RESULTS for its mode. A tool run directly
# (host/costs.py --mode functional) uses the mode's default directory.
if os.environ.get("ENABLER_RESULTS") and _flag in (None, _env_mode):
    RES = os.environ["ENABLER_RESULTS"]
else:
    RES = os.path.join(HERE, _DIRS[MODE])
os.environ["ENABLER_MODE"] = MODE
