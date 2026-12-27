"""Mode selection for the Python host tools (see host/common.sh, "mode").

Import before reading sys.argv: it removes "--mode MODE" / "--mode=MODE"
from sys.argv, so the tools' own argument handling never sees it.

  MODE      "unit" (default), "functional" or "integration"
  RES       the mode's results directory
"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DIRS = {"unit": "results", "functional": "results-functional",
         "integration": "results-integration"}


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


def _conf():
    """KEY=VALUE from enabler.conf, without executing it (no shell)."""
    path = os.environ.get("ENABLER_CONF") or os.path.join(HERE, "enabler.conf")
    out = {}
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, _, v = line.partition("=")
                k = k.strip()
                if k.startswith("export "):
                    k = k[len("export "):].strip()
                v = v.strip().strip("'\"")
                if k and v:
                    out.setdefault(k, v)
    except OSError:
        pass
    return out


_flag = _take_mode(sys.argv)
_env_mode = os.environ.get("ENABLER_MODE")
_conf_vars = _conf()
# The data locations the conf names, so a tool run directly (host/costs.py)
# finds the same directories the shell wrappers use. A real environment
# variable always wins.
for _k in ("ENABLER_DATA", "ENABLER_DATA_FUNCTIONAL", "ENABLER_RESULTS_FUNCTIONAL",
           "ENABLER_DATA_INTEGRATION", "ENABLER_RESULTS_INTEGRATION"):
    if _k in _conf_vars:
        os.environ.setdefault(_k, _conf_vars[_k])
MODE = _flag or _env_mode or _conf_vars.get("ENABLER_MODE") or "unit"
if MODE not in _DIRS:
    sys.exit(f"unknown mode {MODE!r} (unit, functional or integration)")
# host/common.sh exports ENABLER_RESULTS for its mode. A tool run directly
# (host/costs.py --mode functional) uses the mode's default directory.
if os.environ.get("ENABLER_RESULTS") and _flag in (None, _env_mode):
    RES = os.environ["ENABLER_RESULTS"]
else:
    RES = os.path.join(HERE, _DIRS[MODE])
os.environ["ENABLER_MODE"] = MODE
