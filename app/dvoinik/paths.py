"""Где Двойник хранит данные.

С версии 1.4 данные лежат не рядом с программой, а в общей папке пользователя — поэтому
каждая новая версия сразу видит твой стиль, настройки и вход в Telegram:
  Windows: %LOCALAPPDATA%\\Dvoinik\\data
  macOS:   ~/Library/Application Support/Dvoinik/data
  Linux:   ~/.local/share/dvoinik/data
Переменная окружения DVOINIK_DATA задаёт другую папку.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def default_base() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "Dvoinik"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Dvoinik"
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "dvoinik"


def default_data_dir() -> Path:
    return default_base() / "data"


def data_dir() -> Path:
    custom = os.environ.get("DVOINIK_DATA")
    return Path(custom).expanduser() if custom else default_data_dir()
