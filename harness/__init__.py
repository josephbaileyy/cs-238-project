"""Recovery-experiment harness (issue #6). See harness/README.md."""

import os
from pathlib import Path

# mini-SWE-agent prints a banner and loads ~/.config/mini-swe-agent/.env on import.
# That file could hold an API key we never meant to use, so point it at an empty
# directory inside the cache and keep the import quiet.
_cfg = Path(os.environ.get("CS238_CACHE", Path.home() / ".cache" / "cs238")) / "mini-swe-agent-config"
_cfg.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("MSWEA_GLOBAL_CONFIG_DIR", str(_cfg))
os.environ.setdefault("MSWEA_SILENT_STARTUP", "1")
os.environ.setdefault("MSWEA_COST_TRACKING", "ignore_errors")  # our ledger prices calls, not litellm
