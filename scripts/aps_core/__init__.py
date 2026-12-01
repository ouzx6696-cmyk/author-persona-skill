# -*- coding: utf-8 -*-
"""Author Persona Skill v13.0.0 — Pure-stdlib Agent-Native core."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Dict

VERSION = "13.0.0"
SCHEMA_VERSION = "13.0"
SURVEY_SCHEMA_VERSION = "13.0"

REGISTER_AXES = (
    "colloquial_vs_literary",
    "concrete_vs_abstract",
    "camera_vs_intrusive",
    "elliptical_vs_elaborate",
    "restrained_vs_expressive",
)

ERA_ORDER = (
    "开头 (Begin)",
    "发展 (Develop)",
    "成熟 (Mature)",
    "演变 (Evolve)",
    "结尾 (Ending)",
)

ERA_ID_TO_LABEL: Dict[str, str] = {
    "ERA_1": "开头 (Begin)",
    "ERA_2": "发展 (Develop)",
    "ERA_3": "成熟 (Mature)",
    "ERA_4": "演变 (Evolve)",
    "ERA_5": "结尾 (Ending)",
}

ERA_LABEL_TO_ID: Dict[str, str] = {v: k for k, v in ERA_ID_TO_LABEL.items()}

SCENE_MODES = ("daily", "dialogue", "conflict", "emotion")


def atomic_write_text(path: Path, content: str) -> None:
    """Write text atomically using a temporary file and os.replace."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        os.replace(tmp_path, target)
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def atomic_write_json(path: Path, data: Any) -> None:
    """Serialize JSON (UTF-8, pretty-printed) and write atomically."""
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def trim_decimal(value: float, digits: int = 1) -> str:
    """Format a float cleanly without '-0.0' or redundant trailing zeroes."""
    rounded = round(float(value), digits)
    if rounded == 0:
        rounded = 0.0
    if digits <= 0:
        return str(int(round(rounded)))
    formatted = f"{rounded:.{digits}f}"
    if "." in formatted:
        formatted = formatted.rstrip("0").rstrip(".")
    return formatted


__all__ = [
    "VERSION",
    "SCHEMA_VERSION",
    "SURVEY_SCHEMA_VERSION",
    "ERA_ORDER",
    "ERA_ID_TO_LABEL",
    "ERA_LABEL_TO_ID",
    "SCENE_MODES",
    "REGISTER_AXES",
    "atomic_write_text",
    "atomic_write_json",
    "trim_decimal",
]
