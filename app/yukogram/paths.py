"""Где Yukogram хранит данные.

Данные лежат не рядом с программой, а в общей папке пользователя — поэтому каждая новая версия сразу
видит твой стиль, настройки и вход в Telegram:
  Windows: %LOCALAPPDATA%\\Yukogram\\data
  macOS:   ~/Library/Application Support/Yukogram/data
  Linux:   ~/.local/share/yukogram/data
Раньше программа называлась «Двойник», и папка — Dvoinik. На Windows её переносит Yukogram.exe при первом
запуске. Если старая папка есть, а новой ещё нет (запуск без лаунчера), Yukogram работает в старой — ничего
не теряется и не раздваивается.
Переменная окружения YUKOGRAM_DATA задаёт другую папку (старое имя переменных, DVOINIK_…, тоже понимается).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

NAME = "Yukogram"
LEGACY = "Dvoinik"  # прежнее имя программы — его папку и переменные ещё можно встретить


def env(name: str, default: str = "") -> str:
    """YUKOGRAM_<name>, а если её нет — DVOINIK_<name> (так переменные называл прежний лаунчер)."""
    return os.environ.get("YUKOGRAM_" + name) or os.environ.get("DVOINIK_" + name) or default


def base_for(name: str) -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / name
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / name
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / name.lower()


def default_base() -> Path:
    new, old = base_for(NAME), base_for(LEGACY)
    if not (new / "data").exists() and (old / "data").is_dir():
        return old  # данные ещё не переехали из папки «Двойника» — работаем там же
    return new


def default_data_dir() -> Path:
    return default_base() / "data"


def data_dir() -> Path:
    custom = env("DATA")
    return Path(custom).expanduser() if custom else default_data_dir()
