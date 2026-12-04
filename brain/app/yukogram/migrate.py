"""Переезд со старых версий.

До версии 1.4 данные лежали в папке data рядом с программой, и новая версия, распакованная
в другую папку, начинала с чистого листа. Теперь данные живут в общей папке (см. paths.py),
а при первом запуске Yukogram сам находит папку data от старой версии и копирует её к себе.
Старую папку он не трогает — только кладёт в неё записку, куда всё переехало.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from collections import deque
from pathlib import Path

INFO_FILE = "migrated.json"
NOTE_FILE = "ПЕРЕНЕСЕНО.txt"
CHECKED_FILE = ".migrate-checked"  # старых версий не нашлось — больше не ищем

# Что не нужно переносить: журналы работы, служебные и временные файлы
SKIP_NAMES = {"log.txt", "log.txt.1", "console.log", "server.json", "control.json", ".tray-hint",
              "claude-code", "backups", INFO_FILE, NOTE_FILE, CHECKED_FILE}
SKIP_SUFFIXES = (".tmp", ".lock")
SKIP_DIRS_SCAN = {"node_modules", "appdata", "windows", "program files", "program files (x86)", "$recycle.bin",
                  "system volume information", "library", "__pycache__", "runtime", "lib", "site-packages"}

HOME_FOLDERS = ("Desktop", "Downloads", "Documents", "Рабочий стол", "Загрузки", "Документы")


def has_user_data(d: Path) -> bool:
    """Есть ли в папке что-то, что жалко потерять."""
    try:
        if (d / "settings.json").is_file() or (d / "telegram.session").is_file():
            return True
        style = d / "style"
        if (style / "profile.md").is_file():
            return True
        return any((style / "sources").glob("*.json"))
    except OSError:
        return False


def _looks_like_app(folder: Path) -> bool:
    try:
        return any((folder / exe).is_file() for exe in ("Yukogram.exe", "Dvoinik.exe")) \
            or any((folder / pkg / "__init__.py").is_file() or (folder / "app" / pkg / "__init__.py").is_file()
                   for pkg in ("yukogram", "dvoinik"))
    except OSError:
        return False


def _is_legacy_data(d: Path) -> bool:
    return d.name.lower() == "data" and _looks_like_app(d.parent) and has_user_data(d)


def app_version(data: Path) -> str:
    """Версия программы, которой принадлежала папка data (если удаётся понять)."""
    for init in [data.parent / sub / pkg / "__init__.py" for pkg in ("yukogram", "dvoinik") for sub in ("app", ".")]:
        try:
            m = re.search(r'__version__\s*=\s*"([^"]+)"', init.read_text(encoding="utf-8"))
        except OSError:
            continue
        if m:
            return m.group(1)
    return ""


def freshness(d: Path) -> float:
    """Когда в папке последний раз что-то менялось (по важным файлам)."""
    files = [d / n for n in ("settings.json", "chats.json", "telegram.session", "journal.jsonl", "usage.json",
                             "tones.json")]
    files += [d / "style" / "profile.md", d / "style" / "owner.json"]
    try:
        files += list((d / "style" / "sources").glob("*.json"))
    except OSError:
        pass
    best = 0.0
    for f in files:
        try:
            best = max(best, f.stat().st_mtime)
        except OSError:
            pass
    return best


def _scan(root: Path, max_depth: int = 3, max_dirs: int = 2000, max_entries: int = 60000) -> list[Path]:
    """Ищет папки data от старых версий не глубже нескольких уровней от root."""
    found: list[Path] = []
    queue: deque = deque([(root, 0)])
    dirs_seen = entries_seen = 0
    while queue and dirs_seen < max_dirs and entries_seen < max_entries:
        folder, depth = queue.popleft()
        dirs_seen += 1
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        entries_seen += len(entries)
        for e in entries:
            try:
                if not e.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            name = e.name
            if name.startswith((".", "$")) or name.lower() in SKIP_DIRS_SCAN:
                continue
            p = Path(e.path)
            if name.lower() == "data":
                if _is_legacy_data(p):
                    found.append(p)
                continue
            if depth + 1 <= max_depth:
                queue.append((p, depth + 1))
    return found


def candidates(app_root: Path, home: Path | None = None) -> list[Path]:
    """Где могла остаться папка data от прошлых версий: рядом с этой версией, на рабочем столе,
    в загрузках и документах (в том числе в OneDrive)."""
    home = home or Path.home()
    out: list[Path] = []
    for d in (app_root / "data", app_root.parent / "data"):
        if _is_legacy_data(d):
            out.append(d)
    roots = [app_root.parent.parent, app_root.parent]
    roots += [home / f for f in HOME_FOLDERS]
    try:
        for od in sorted(home.glob("OneDrive*")):
            roots += [od / f for f in HOME_FOLDERS]
    except OSError:
        pass
    done: set[str] = set()
    for r in roots:
        try:
            key = str(r.resolve()).lower()
        except OSError:
            continue
        if key in done or not r.is_dir():
            continue
        done.add(key)
        out.extend(_scan(r))
    uniq: dict[str, Path] = {}
    for d in out:
        try:
            uniq.setdefault(str(d.resolve()).lower(), d)
        except OSError:
            pass
    return list(uniq.values())


def copy_data(src: Path, dst: Path) -> tuple[int, list[str]]:
    """Копирует папку данных, пропуская журналы и временные файлы. Занятые файлы пропускает."""
    copied, skipped = 0, []
    for root, dirs, files in os.walk(src):
        rel = Path(root).relative_to(src)
        dirs[:] = [d for d in dirs if d not in SKIP_NAMES and not d.startswith(".")]
        for name in files:
            if name in SKIP_NAMES or name.endswith(SKIP_SUFFIXES) or ".broken-" in name:
                continue
            s = Path(root) / name
            t = dst / rel / name
            try:
                t.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(s, t)
                copied += 1
            except OSError:
                skipped.append(str(rel / name))
    return copied, skipped


def run(data_dir: Path, app_root: Path, home: Path | None = None) -> dict | None:
    """Первый запуск в новой папке данных: переносим всё из самой свежей старой папки data."""
    if os.environ.get("YUKOGRAM_NO_MIGRATE") or os.environ.get("DVOINIK_NO_MIGRATE"):
        return None
    if has_user_data(data_dir) or (data_dir / INFO_FILE).exists() or (data_dir / CHECKED_FILE).exists():
        return None
    try:
        here = str(data_dir.resolve()).lower()
    except OSError:
        here = str(data_dir).lower()
    found = [d for d in candidates(app_root, home) if str(d.resolve()).lower() != here]
    if not found:
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
            (data_dir / CHECKED_FILE).write_text(str(int(time.time())), encoding="utf-8")
        except OSError:
            pass
        return None
    src = max(found, key=freshness)
    data_dir.mkdir(parents=True, exist_ok=True)
    copied, skipped = copy_data(src, data_dir)
    info = {"from": str(src), "from_version": app_version(src), "at": time.time(), "files": copied,
            "skipped": skipped, "others": [str(d) for d in found if d != src][:5], "seen": False, "journaled": False}
    tmp = data_dir / (INFO_FILE + ".tmp")
    tmp.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, data_dir / INFO_FILE)
    try:
        (src / NOTE_FILE).write_text(
            "Данные Yukogram переехали в общую папку:\r\n" + str(data_dir) + "\r\n\r\n"
            "Новые версии Yukogram берут стиль, настройки и вход в Telegram оттуда.\r\n"
            "Эту папку можно удалить вместе со старой версией программы.\r\n", encoding="utf-8-sig")
    except OSError:
        pass
    return info


def load_info(data_dir: Path) -> dict | None:
    try:
        with open(data_dir / INFO_FILE, encoding="utf-8") as f:
            info = json.load(f)
        return info if isinstance(info, dict) else None
    except (OSError, ValueError):
        return None


def save_info(data_dir: Path, info: dict) -> None:
    try:
        tmp = data_dir / (INFO_FILE + ".tmp")
        tmp.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, data_dir / INFO_FILE)
    except OSError:
        pass
