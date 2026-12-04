"""Исходящие вложения: временные файлы загрузок и раскладка по альбомам.

Окно присылает каждый файл отдельным запросом; здесь он ложится во временную папку, а потом уходит в Telegram
(фото или файлом, альбомами до 10 штук).
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
import secrets
import time
from pathlib import Path
from typing import AsyncIterator

from .config import UserError

MAX_FILE = 2000 * 2**20           # обычный аккаунт
MAX_FILE_PREMIUM = 4000 * 2**20   # Telegram Premium
PHOTO_MAX = 10 * 2**20            # фото тяжелее Telegram сжимает плохо — шлём файлом
ALBUM = 10                        # в одном альбоме не больше десяти

_NAME_LIMIT = 200
_BAD_CHARS = re.compile(r'[\x00-\x1f<>:"|?*]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
_ID = re.compile(r"[0-9a-f]{16}")
_PHOTO_MIME = {"image/jpeg", "image/png", "image/webp"}
_VIDEO_MIME = {"video/mp4", "video/webm", "video/quicktime", "video/x-matroska"}


def safe_name(name: str) -> str:
    """Имя файла без путей и знаков, которые Windows не принимает."""
    name = re.split(r"[\\/]", name or "")[-1]
    name = _BAD_CHARS.sub("", name).strip(". ")
    dot = name.rfind(".")
    stem, ext = (name[:dot], name[dot:]) if dot > 0 and len(name) - dot <= 20 else (name, "")
    stem = stem.rstrip(". ")
    if stem.upper() in _RESERVED:
        stem += "_"
    stem = stem[:max(1, _NAME_LIMIT - len(ext))].rstrip(". ")
    return (stem + ext) if stem else "файл"


def kind_of(mime: str, name: str, size: int, compress: bool) -> str:
    """Как отправлять: "photo", "video", "audio" или "file"."""
    mime = (mime or "").lower() or (mimetypes.guess_type(name)[0] or "")
    if compress and mime in _PHOTO_MIME and size <= PHOTO_MAX:
        return "photo"
    if compress and mime in _VIDEO_MIME:
        return "video"
    if mime.startswith("audio/"):
        return "audio"
    return "file"


def plan_groups(items: list[dict], compress: bool) -> list[list[dict]]:
    """Раскладка по сообщениям: фото+видео, аудио и файлы — три отдельных альбома, каждый не длиннее ALBUM.

    compress уже учтён в kind_of; параметр оставлен для ясности вызова.
    """
    baskets: dict[str, list[dict]] = {}
    for it in items:
        key = "media" if it["kind"] in ("photo", "video") else ("audio" if it["kind"] == "audio" else "file")
        baskets.setdefault(key, []).append(it)
    return [b[i:i + ALBUM] for b in baskets.values() for i in range(0, len(b), ALBUM)]


def caption_limit(premium: bool) -> int:
    """Сколько знаков влезает в подпись."""
    return 4096 if premium else 1024


class Uploads:
    """Временная папка загрузок: <id>.bin — сами данные, <id>.json — имя, тип и размер."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def _paths(self, uid: str) -> tuple[Path, Path]:
        return self.folder / f"{uid}.bin", self.folder / f"{uid}.json"

    def _finish(self, uid: str, name: str, mime: str, size: int) -> dict:
        meta = {"id": uid, "name": safe_name(name), "mime": mime or "", "size": size}
        self._paths(uid)[1].write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        return meta

    async def save(self, chunks: AsyncIterator[bytes], name: str, mime: str, max_bytes: int) -> dict:
        """Принять файл по кускам. На слишком большом, пустом или оборванном файле своё стирает."""
        uid = secrets.token_hex(8)
        data_path = self._paths(uid)[0]
        size = 0
        try:
            with open(data_path, "wb") as f:
                async for chunk in chunks:
                    size += len(chunk)
                    if size > max_bytes:
                        raise UserError(f"Файл больше {max_bytes // 2**20} МБ — Telegram такой не примет")
                    f.write(chunk)
            if size == 0:
                raise UserError("Файл пустой")
            return self._finish(uid, name, mime, size)
        except BaseException:
            self.drop(uid)
            raise

    def add_bytes(self, data: bytes, name: str, mime: str) -> dict:
        """Положить уже готовые данные (например, переупакованную голосовую запись)."""
        uid = secrets.token_hex(8)
        self._paths(uid)[0].write_bytes(data)
        return self._finish(uid, name, mime, len(data))

    def get(self, uid: str) -> dict | None:
        """Сведения о загрузке плюс "path"; None, если такой нет."""
        if not isinstance(uid, str) or not _ID.fullmatch(uid):
            return None
        data_path, meta_path = self._paths(uid)
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not data_path.is_file():
            return None
        return {**meta, "path": str(data_path)}

    def drop(self, uid: str) -> None:
        if not isinstance(uid, str) or not _ID.fullmatch(uid):
            return
        for p in self._paths(uid):
            try:
                p.unlink()
            except OSError:
                pass

    def sweep(self, max_age: float = 6 * 3600, keep=()) -> int:
        """Стереть загрузки старше max_age секунд (по времени изменения файла данных), кроме id из keep
        (они сейчас уходят); вернуть сколько."""
        cutoff = time.time() - max_age
        n = 0
        for p in self.folder.glob("*.bin"):
            try:
                if _ID.fullmatch(p.stem) and p.stem not in keep and p.stat().st_mtime < cutoff:
                    self.drop(p.stem)
                    n += 1
            except OSError:
                continue
        return n
