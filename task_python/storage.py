# storage.py — TASK (Teacher Advanced Scheduling Key)
# Replaces browser localStorage with a local JSON file.
# Provides a simple singleton AppState that persists between API calls.

from __future__ import annotations

import json
import logging
from pathlib import Path

from constants import STORAGE_FILE
from models import AppState, Constraint

logger = logging.getLogger(__name__)

_DATA_PATH = Path(STORAGE_FILE)

# Module-level singleton — the live application state.
_state: AppState | None = None


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_state() -> AppState:
    """Return the live AppState, loading from disk if not yet initialised."""
    global _state
    if _state is None:
        _state = _load()
    return _state


def save_state() -> None:
    """Serialise the current state to disk."""
    global _state
    if _state is None:
        return
    try:
        _DATA_PATH.write_text(
            _state.model_dump_json(indent=2),
            encoding="utf-8",
        )
    except OSError as exc:
        logger.warning("Failed to save state: %s", exc)


def reset_state() -> AppState:
    """Wipe all data and return a fresh default AppState."""
    global _state
    _state = _default_state()
    if _DATA_PATH.exists():
        _DATA_PATH.unlink()
    save_state()
    return _state


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _load() -> AppState:
    if not _DATA_PATH.exists():
        logger.info("No save file found — starting with default state.")
        return _default_state()

    try:
        raw = _DATA_PATH.read_text(encoding="utf-8")
        data = json.loads(raw)
        state = AppState.model_validate(data)

        # Purge any retired constraint type that may exist in saved data
        state.constraints = [
            c for c in state.constraints
            if c.type != "max_subjects_per_day"
        ]

        logger.info(
            "State loaded: %d teacher(s), %d section(s), %d schedule slot(s).",
            len(state.teachers),
            len(state.sections),
            len(state.schedule),
        )
        return state

    except (json.JSONDecodeError, ValueError) as exc:
        logger.warning("Corrupt save file (%s) — resetting to defaults.", exc)
        return _default_state()


def _default_state() -> AppState:
    state = AppState()
    # Ensure built-in school-wide constraints are always present
    existing_ids = {c.id for c in state.constraints}
    for c in _default_constraints():
        if c.id not in existing_ids:
            state.constraints.append(c)
    return state


def _default_constraints() -> list[Constraint]:
    return [
        Constraint(id=3, teacherId="ALL", type="max_per_day", max=6),
        Constraint(id=4, teacherId="ALL", type="max_per_week", max=28),
    ]
