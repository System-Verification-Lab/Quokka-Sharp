# config.py

import os
import json

# PATCH
import re
import shlex
from collections import namedtuple
from functools import lru_cache


# Assume binaries are in $HOME/bin.
DEFAULT_CONFIG = {
    "DEBUG": False,
    "TIMEOUT": 300,
    "ToolInvocation": "gpmc -mode=1",
    "D4ToolInvocation": "maxT_static",
    "GetResult": "exact.double.prec-sci.(.+?)\\\\nc s",
    "FPE"       : 1e-12,
    "Precision" : 50
}

def load_config():
    config_path = os.getenv("QUOKKA_CONFIG", None)

    if config_path and os.path.isfile(config_path):
        try:
            with open(config_path, "r") as f:
                user_config = json.load(f)
                return {**DEFAULT_CONFIG, **user_config}
        except Exception as e:
            raise RuntimeError(f"Failed to load config file: {e}")

    return DEFAULT_CONFIG

CONFIG = load_config()

def reload_config():
    """
    Reload CONFIG from `config_path` (if provided) or from env var QUOKKA_CONFIG.
    Returns the updated CONFIG dict.
    """
    global CONFIG
    CONFIG = load_config()
    return CONFIG


# PATCH (All Below)
SolverInfo = namedtuple("SolverInfo", ["name", "mode", "ganak"])
GANAK_MODES = {3, 6, 7, 13}
      # 3 = ordinary polynomials over the rationals (tangent scheme x_j = tan(beta_j/2)),
      # 6 = complex float, 7 = real float, 13 = Laurent polynomials (z-scheme z_j = exp(i beta_j))

@lru_cache(maxsize=None)
def _parse_tool_invocation(inv: str) -> SolverInfo:
    tokens = shlex.split(inv)
    exe = os.path.basename(tokens[0]).lower() if tokens else ""
    name = "ganak" if exe.startswith("ganak") else ("gpmc" if exe.startswith("gpmc") else "unknown")
    mode = None
    for i, tok in enumerate(tokens[1:], start=1):
        m = re.fullmatch(r"--?mode(?:=(\d+))?", tok)          # -mode=1, --mode=6, --mode 6
        if m:
            if m.group(1) is not None:
                mode = int(m.group(1))
            elif i + 1 < len(tokens) and tokens[i + 1].isdigit():
                mode = int(tokens[i + 1])
            break
    if name == "ganak" and mode not in GANAK_MODES:
        raise ValueError(f"Unsupported ganak mode {mode!r} in ToolInvocation {inv!r}; "
                         f"supported: {sorted(GANAK_MODES)}")
    return SolverInfo(name, mode, name == "ganak")

def solver_info() -> SolverInfo:
    """Solver name, mode and the ganak flag, derived from the current CONFIG['ToolInvocation']."""
    return _parse_tool_invocation(CONFIG["ToolInvocation"])

def debug_solver(override=None): #NOTE: used for debugging purposes, has been commented out in the code. Can be removed.
    if not (CONFIG.get("DEBUG") or os.getenv("QUOKKA_DEBUG_SOLVER")):
        return
    try:
        info = solver_info()
        ganak = info.ganak if override is None else override
        print(f"DEBUG - GANAK={ganak} (solver={info.name}, mode={info.mode}, override={override})")
    except ValueError as e:
        print(f"DEBUG - invalid ToolInvocation: {e}")
