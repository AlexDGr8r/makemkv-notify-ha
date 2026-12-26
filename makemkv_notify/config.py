"""Loads settings and checks that MakeMKV writes the log the watcher needs."""

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

CONFIG_PATH = Path.home() / ".config/makemkv-notify/config.json"
MAKEMKV_SETTINGS_PATH = Path.home() / "Library/MakeMKV/settings.conf"


class ConfigError(Exception):
    pass


def load_webhook_url(path: Path = CONFIG_PATH) -> str:
    try:
        url = json.loads(path.read_text(encoding="utf-8"))["webhook_url"]
    except FileNotFoundError:
        raise ConfigError(f"{path} does not exist; see the README for its format")
    except (ValueError, KeyError, TypeError):
        raise ConfigError(f'{path} must be a JSON object with a "webhook_url"')
    if not isinstance(url, str) or not _is_webhook_url(url):
        raise ConfigError(
            f"webhook_url in {path} must look like http://<host>:8123/api/webhook/<id>"
        )
    return url


def _is_webhook_url(url: str) -> bool:
    parts = urlsplit(url)
    return (
        parts.scheme in ("http", "https")
        and bool(parts.hostname)
        and re.fullmatch(r"/api/webhook/[^/]+", parts.path) is not None
    )


def is_debug_logging_enabled(path: Path = MAKEMKV_SETTINGS_PATH) -> bool:
    try:
        settings = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return False
    return re.search(r'^\s*app_ShowDebug\s*=\s*"1"', settings, re.MULTILINE) is not None
