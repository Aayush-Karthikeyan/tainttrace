"""Whether TaintTrace runs natively on Windows or in a container.

The container images set this to `container`. It only ever makes TaintTrace stricter: a container
never asks the real model, and it uses fixed addresses inside the private Compose networks.
"""

import os

SETTING = "TAINTTRACE_RUNTIME"


def in_container() -> bool:
    value = os.environ.get(SETTING, "native")
    if value not in ("native", "container"):
        raise ValueError(f"{SETTING} must be native or container.")
    return value == "container"
