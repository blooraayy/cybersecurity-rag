from __future__ import annotations

import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def load_env_file(path: Path | None = None) -> None:
    """Load simple KEY=VALUE settings without overriding process variables."""
    env_file = path or PROJECT_ROOT / ".env"
    if not env_file.exists():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def setting(name: str, default: str | None = None, required: bool = False) -> str:
    load_env_file()
    value = os.environ.get(name, default)
    if required and not value:
        raise RuntimeError(f"Set {name} in the environment or project .env file.")
    return value or ""


def corpus_path() -> Path:
    configured = setting("CORPUS_PATH")
    if configured:
        path = Path(configured)
        return path if path.is_absolute() else PROJECT_ROOT / path
    return PROJECT_ROOT / "data" / "processed" / "corpus_incibe_filtrado_enriquecido.jsonl"


def raw_source_path() -> Path:
    configured = setting("RAW_SOURCE_PATH")
    if configured:
        path = Path(configured)
        return path if path.is_absolute() else PROJECT_ROOT / path
    return PROJECT_ROOT / "data" / "raw" / "resultados.json"


def golden_set_path() -> Path:
    configured = setting("GOLDEN_SET_PATH")
    if configured:
        path = Path(configured)
        return path if path.is_absolute() else PROJECT_ROOT / path
    return PROJECT_ROOT / "data" / "sample" / "golden_set.jsonl"
