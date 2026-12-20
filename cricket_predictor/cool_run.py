"""Heavy jobs (data rebuilds and retrains) run cooler: on 2 processor cores at below-normal priority.

Using every core made a 4-core laptop run hot with the fan loud for 10-15 minutes. With 2 cores the same job takes
about one and a half to two times as long, and the rest of the computer stays responsive. The thread settings only
apply to the job's own processes (LightGBM, NumPy and scikit-learn read them when they start); a value you set
yourself in the environment is kept.
"""
from __future__ import annotations

import os
import subprocess
import sys
from typing import Any

CORES = 2
THREAD_VARS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "LOKY_MAX_CPU_COUNT")


def env() -> dict[str, str]:
    out = dict(os.environ)
    for name in THREAD_VARS:
        out.setdefault(name, str(CORES))
    return out


def popen_kwargs() -> dict[str, Any]:
    """Extra arguments for subprocess.Popen / run: the 2-core environment and, on Windows, below-normal priority."""
    flags = subprocess.BELOW_NORMAL_PRIORITY_CLASS if sys.platform == "win32" else 0
    return {"env": env(), "creationflags": flags}
