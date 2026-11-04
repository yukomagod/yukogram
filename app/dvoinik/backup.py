"""Перенос и резервная копия: стиль (а по желанию — всё) в одном zip-файле.

Файл стиля: выученные переписки, портрет, режимы ответа, настройки чатов, карточки собеседников
и обычные настройки (без ключей и без входа в Telegram).
Файл «всё»: плюс ключи, вход в Telegram, журнал и расходы. Это доступ к аккаунту — его надо беречь.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import shutil
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path, PurePosixPath

from . import __version__
from .config import SECRET_KEYS, UserError

FORMAT = 1
MANIFEST = "dvoinik-backup.json"
STYLE_FILES = ("tones.json", "tones-known.json", "chats.json", "people.json")
FULL_FILES = ("settings.json", "telegram.session", "journal.jsonl", "usage.json")
SETTINGS_STYLE = "settings-style.json"
# Эти настройки зависят от компьютера или аккаунта — в файл стиля они не попадают
NOT_PORTABLE = set(SECRET_KEYS) | {"tg_api_id", "tg_phone", "claude_path", "seen_version", "paused", "llm_provider",
                                   "openai_base", "openai_model"}
MAX_TOTAL = 1536 * 1024 * 1024
KEEP_AUTO = 5


def _style_files(data: Path) -> list[tuple[str, Path]]:
    out = []
    style = data / "style"
    if style.is_dir():
        for p in sorted(style.rglob("*")):
            if p.is_file() and not p.name.endswith(".tmp") and ".broken-" not in p.name:
                out.append((p.relative_to(data).as_posix(), p))
    for name in STYLE_FILES:
        if (data / name).is_file():
            out.append((name, data / name))
    return out


def _session_bytes(path: Path) -> bytes:
    """Снимок файла входа в Telegram (это база SQLite — копируем её целостно)."""
    with tempfile.TemporaryDirectory() as tmp:
        dst = Path(tmp) / "s.session"
        try:
            src = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
            out = sqlite3.connect(dst)
            with out:
                src.backup(out)
            out.close()
            src.close()
            return dst.read_bytes()
        except sqlite3.Error:
            return path.read_bytes()


def make_backup(data: Path, full: bool, settings: dict | None = None, style_info: dict | None = None) -> tuple[bytes, str]:
    files: list[str] = []
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for arc, path in _style_files(data):
            try:
                z.write(path, arc)
                files.append(arc)
            except OSError:
                pass
        if full:
            for name in FULL_FILES:
                p = data / name
                if not p.is_file():
                    continue
                try:
                    if name == "telegram.session":
                        z.writestr(name, _session_bytes(p))
                    else:
                        z.write(p, name)
                    files.append(name)
                except OSError:
                    pass
        elif settings:
            portable = {k: v for k, v in settings.items() if k not in NOT_PORTABLE}
            z.writestr(SETTINGS_STYLE, json.dumps(portable, ensure_ascii=False, indent=1))
            files.append(SETTINGS_STYLE)
        manifest = {"app": "dvoinik", "format": FORMAT, "version": __version__, "full": full,
                    "created": dt.datetime.now().isoformat(timespec="seconds"), "files": files,
                    "style": style_info or {}}
        z.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=1))
    name = f"Dvoinik-{'full' if full else 'style'}-{dt.date.today().isoformat()}.zip"
    return buf.getvalue(), name


def auto_backup(data: Path, reason: str = "before-restore") -> Path | None:
    """Копия всех данных перед заменой — в папку backups. Хранятся последние несколько."""
    folder = data / "backups"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        blob, _ = make_backup(data, full=True)
        path = folder / f"{reason}-{time.strftime('%Y%m%d-%H%M%S')}.zip"
        path.write_bytes(blob)
        old = sorted(folder.glob(f"{reason}-*.zip"))
        for p in old[:-KEEP_AUTO]:
            try:
                p.unlink()
            except OSError:
                pass
        return path
    except OSError:
        return None


def _clean_name(name: str) -> str | None:
    name = name.replace("\\", "/")
    if name.endswith("/") or name.startswith("/") or ":" in name:
        return None
    parts = PurePosixPath(name).parts
    if not parts or any(p in ("", ".", "..") for p in parts):
        return None
    return "/".join(parts)


def read_archive(blob: bytes) -> dict:
    """Проверяет архив и возвращает, что в нём есть. Ничего не записывает."""
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        raise UserError("Это не zip-архив. Нужен файл, который сохранил Двойник, или архив папки data.")
    with z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        names = {}
        for i in infos:
            clean = _clean_name(i.filename)
            if clean:
                names[clean] = i
        manifest = None
        if MANIFEST in names:
            try:
                manifest = json.loads(z.read(names[MANIFEST]).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise UserError("Файл Двойника повреждён: не читается его описание")
            if not isinstance(manifest, dict) or manifest.get("app") != "dvoinik":
                raise UserError("Это не файл Двойника")
            if int(manifest.get("format") or 0) > FORMAT:
                raise UserError("Файл сохранён более новой версией Двойника — обнови программу")
        else:
            # Архив старой папки data (например, «data.zip» от версии 1.3) — убираем общую верхнюю папку
            tops = {n.split("/", 1)[0] for n in names}
            if len(tops) == 1 and all("/" in n for n in names):
                top = tops.pop() + "/"
                names = {n[len(top):]: i for n, i in names.items()}
        allowed = {}
        total = 0
        for n, i in names.items():
            top = n.split("/", 1)[0]
            if not (n.startswith("style/") or n in STYLE_FILES or n in FULL_FILES or n == SETTINGS_STYLE):
                continue
            if top == "style" and (n.endswith(".tmp") or ".broken-" in n):
                continue
            total += i.file_size
            if total > MAX_TOTAL:
                raise UserError("Архив слишком большой")
            allowed[n] = i
        if not any(n.startswith("style/") or n in STYLE_FILES or n in FULL_FILES for n in allowed):
            raise UserError("В архиве нет данных Двойника: ни стиля, ни настроек")
        files = {}
        for n, i in allowed.items():
            try:
                files[n] = z.read(i)
            except (zipfile.BadZipFile, OSError, RuntimeError):
                raise UserError(f"Архив повреждён: не читается {n}")
    full = any(n in FULL_FILES for n in files)
    style_settings = None
    if SETTINGS_STYLE in files:
        try:
            style_settings = json.loads(files.pop(SETTINGS_STYLE).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            style_settings = None
    for n in ("settings.json", "tones.json", "chats.json", "people.json", "usage.json"):
        if n in files:
            try:
                json.loads(files[n].decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise UserError(f"Файл {n} в архиве повреждён")
    sources = sum(1 for n in files if n.startswith("style/sources/") and n.endswith(".json"))
    return {"files": files, "manifest": manifest or {}, "full": full, "style_settings": style_settings,
            "has_style": any(n.startswith("style/") for n in files), "sources": sources,
            "session": "telegram.session" in files, "version": (manifest or {}).get("version", "")}


def write_files(data: Path, archive: dict) -> list[str]:
    """Записывает файлы из архива. Стиль заменяется целиком (старые источники убираются)."""
    files: dict[str, bytes] = archive["files"]
    if archive["has_style"]:
        style = data / "style"
        if style.is_dir():
            for p in list(style.rglob("*")):
                if p.is_file():
                    try:
                        p.unlink()
                    except OSError:
                        pass
    written = []
    for n, blob in files.items():
        target = data.joinpath(*n.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_bytes(blob)
        for _ in range(20):  # Windows: файл может быть ненадолго занят антивирусом
            try:
                os.replace(tmp, target)
                break
            except PermissionError:
                time.sleep(0.25)
        else:
            shutil.copyfile(tmp, target)
            tmp.unlink(missing_ok=True)
        written.append(n)
    return written
