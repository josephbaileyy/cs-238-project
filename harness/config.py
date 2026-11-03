"""Load harness/config/*.toml and mini-SWE-agent's published prompt templates."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

import yaml
import minisweagent

HARNESS_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG = HARNESS_DIR / "config" / "pilot.toml"
MINI_YAML = Path(minisweagent.package_dir) / "config" / "mini.yaml"


@dataclass(frozen=True)
class Templates:
    system: str
    instance: str              # mini.yaml instance template + our environment note
    reset_instance: str        # instance + current-state note, for "reset context"
    observation: str
    format_error: str
    continue_after_submit: str


def load(path: Path = DEFAULT_CONFIG) -> dict:
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    cfg["_path"] = str(path)
    return cfg


def templates(cfg: dict) -> Templates:
    mini = yaml.safe_load(MINI_YAML.read_text())
    instance = mini["agent"]["instance_template"].rstrip() + "\n" + cfg["prompts"]["environment_note"]
    return Templates(
        system=mini["agent"]["system_template"],
        instance=instance,
        reset_instance=instance.rstrip() + "\n" + cfg["prompts"]["reset_note"],
        observation=mini["model"]["observation_template"],
        format_error=mini["model"].get("format_error_template", "{{ error }}"),
        continue_after_submit=cfg["prompts"]["continue_after_submit"],
    )
