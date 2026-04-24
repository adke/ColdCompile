"""Unified settings store.

Source-of-truth priority (lowest to highest):
    1. Hardcoded defaults in the code that reads the env var.
    2. `.env` file (seed values, read at startup; never written by the UI).
    3. `backend/data/settings.json` (user edits from the Settings page).

Resolved values are pushed into `os.environ` so modules that use `os.environ[...]`
(`nodes.py`, `contact_providers.py`, `email_verifier.py`, `serper_client.py`)
work unchanged.
"""

from __future__ import annotations

import json
import logging
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from dotenv import dotenv_values

from backend.core.paths import (
    CREDENTIALS_PATH,
    ENV_PATH,
    RESUME_PATH,
    SETTINGS_PATH,
    TOKEN_PATH,
)

logger = logging.getLogger(__name__)

# Mapping of UI key name -> environment variable name.
KEY_TO_ENV: dict[str, str] = {
    "tavily": "TAVILY_API_KEY",
    "hunter": "HUNTER_API_KEY",
    "serper": "SERPER_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "myemailverifier": "MYEMAILVERIFIER_API_KEY",
}

MODEL_TO_ENV: dict[str, str] = {
    "ollama": "OLLAMA_MODEL",
    "openrouter_email": "OPENROUTER_EMAIL_MODEL",
}

_DEFAULT_MODELS: dict[str, str] = {
    "ollama": "gemma3:latest",
    "openrouter_email": "google/gemma-4-31b-it",
}


@dataclass
class SettingsState:
    api_keys: dict[str, str] = field(default_factory=dict)
    models: dict[str, str] = field(default_factory=dict)
    runtime: dict[str, Any] = field(default_factory=dict)


_state = SettingsState()


def _last4(s: str) -> str:
    return s[-4:] if s else ""


def _read_env_file() -> dict[str, str]:
    if not ENV_PATH.exists():
        return {}
    return {k: (v or "") for k, v in dotenv_values(ENV_PATH).items()}


def _read_settings_file() -> dict:
    if not SETTINGS_PATH.exists():
        return {}
    try:
        data = json.loads(SETTINGS_PATH.read_text())
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("[settings] Failed to read %s: %s", SETTINGS_PATH, e)
        return {}


def _write_settings_file(data: dict) -> None:
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(SETTINGS_PATH)
    try:
        SETTINGS_PATH.chmod(stat.S_IRUSR | stat.S_IWUSR)
    except OSError:  # pragma: no cover - filesystem dependent
        pass


def _apply_to_environ() -> None:
    for ui_key, env_name in KEY_TO_ENV.items():
        val = _state.api_keys.get(ui_key)
        if val:
            os.environ[env_name] = val
    for ui_key, env_name in MODEL_TO_ENV.items():
        val = _state.models.get(ui_key)
        if val:
            os.environ[env_name] = val


def load() -> None:
    """Load settings from disk (.env seed + settings.json overlay) into memory + environ."""
    env_vals = _read_env_file()
    settings = _read_settings_file()

    _state.api_keys = {}
    for ui_key, env_name in KEY_TO_ENV.items():
        seeded = env_vals.get(env_name, "") or os.environ.get(env_name, "")
        override = (settings.get("api_keys") or {}).get(ui_key)
        _state.api_keys[ui_key] = override if override else seeded

    _state.models = {}
    for ui_key, env_name in MODEL_TO_ENV.items():
        seeded = env_vals.get(env_name, "") or os.environ.get(env_name, "") or _DEFAULT_MODELS[ui_key]
        override = (settings.get("models") or {}).get(ui_key)
        _state.models[ui_key] = override if override else seeded

    _state.runtime = {
        "auto_start_scheduler": False,
        "resume_path": str(RESUME_PATH),
        **(settings.get("runtime") or {}),
    }

    _apply_to_environ()
    logger.info(
        "[settings] loaded: %d keys (%d seeded from .env)",
        sum(1 for v in _state.api_keys.values() if v),
        sum(1 for k in KEY_TO_ENV.values() if env_vals.get(k)),
    )


def _persist() -> None:
    payload = {
        "api_keys": {k: v for k, v in _state.api_keys.items() if v},
        "models": dict(_state.models),
        "runtime": dict(_state.runtime),
    }
    _write_settings_file(payload)


def update_keys(new_keys: dict[str, Optional[str]]) -> None:
    """Apply partial API key updates. None/empty values are ignored (use None to skip)."""
    for key, value in new_keys.items():
        if key not in KEY_TO_ENV:
            continue
        if value is None:
            continue
        _state.api_keys[key] = value
    _apply_to_environ()
    _persist()


def update_models(new_models: dict[str, Optional[str]]) -> None:
    for key, value in new_models.items():
        if key not in MODEL_TO_ENV:
            continue
        if value is None or value == "":
            continue
        _state.models[key] = value
    _apply_to_environ()
    _persist()


def set_auto_start(value: bool) -> None:
    _state.runtime["auto_start_scheduler"] = bool(value)
    _persist()


def should_auto_start() -> bool:
    return bool(_state.runtime.get("auto_start_scheduler", False))


def resume_path() -> Path:
    custom = _state.runtime.get("resume_path")
    if custom:
        p = Path(custom)
        if p.is_absolute():
            return p
        return RESUME_PATH.parent / p
    return RESUME_PATH


def gmail_status() -> dict:
    has_creds = CREDENTIALS_PATH.exists()
    has_token = TOKEN_PATH.exists()
    return {
        "credentials_uploaded": has_creds,
        "connected": has_creds and has_token,
    }


def save_credentials_json(data: bytes) -> None:
    CREDENTIALS_PATH.write_bytes(data)
    try:
        CREDENTIALS_PATH.chmod(stat.S_IRUSR | stat.S_IWUSR)
    except OSError:  # pragma: no cover
        pass


def delete_token() -> None:
    if TOKEN_PATH.exists():
        TOKEN_PATH.unlink()


def save_resume(data: bytes, filename: str) -> Path:
    target = RESUME_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(target)
    _state.runtime["resume_filename"] = filename
    _state.runtime["resume_path"] = str(target)
    _persist()
    return target


def redacted() -> dict:
    """Shape for GET /api/settings — never exposes raw secrets."""
    api_keys = {
        ui_key: {"present": bool(value), "last4": _last4(value or "")}
        for ui_key, value in _state.api_keys.items()
    }
    return {
        "api_keys": api_keys,
        "models": dict(_state.models),
        "resume": {
            "filename": _state.runtime.get("resume_filename") or resume_path().name,
            "exists": resume_path().exists(),
            "size_bytes": resume_path().stat().st_size if resume_path().exists() else 0,
        },
        "gmail": gmail_status(),
        "runtime": {"auto_start_scheduler": should_auto_start()},
    }
