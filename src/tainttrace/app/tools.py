"""Project-specific folders for PostgreSQL and Node.js.

An environment variable wins. Otherwise the ignored file .local/app/tools.json supplies the same
setting, so a new terminal keeps using the chosen programs. A setting that cannot be used is an
error. It never falls back to another installed version without saying so.
"""

import json
import os
from pathlib import Path

CONFIG = Path(".local/app/tools.json")
POSTGRES, NODE = "TAINTTRACE_PG_BIN", "TAINTTRACE_NODE_BIN"


class ToolProblem(ValueError):
    """The tool configuration cannot be used."""


def chosen_folder(name: str) -> Path | None:
    """Return the configured folder, or None when nothing is configured."""
    if value := os.environ.get(name):
        return Path(value)
    try:
        settings = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        raise ToolProblem(f"{CONFIG} cannot be read as JSON.") from error
    if not isinstance(settings, dict) or not settings.keys() <= {POSTGRES, NODE}:
        raise ToolProblem(f"{CONFIG} may only contain {POSTGRES} and {NODE}.")
    value = settings.get(name)
    if value is None:
        return None
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ToolProblem(f"{name} in {CONFIG} must be an absolute folder path.")
    return Path(value)
