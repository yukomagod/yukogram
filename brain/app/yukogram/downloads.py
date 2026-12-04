"""Скачивание вложений на диск: папка «Загрузки\\Yukogram», имена без запретных знаков и повторов, перенос
недокачанного в готовое, пометка Windows «скачано из интернета», «Показать в папке»."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from . import filecheck, outbox
from .config import DATA_DIR

# Пометка «скачано из интернета» (Zone.Identifier, зона 3 — интернет), как у браузера
ZONE_TEXT = "[ZoneTransfer]\r\nZoneId=3\r\nHostUrl=https://t.me/\r\n"

_SEP = re.compile(r"[\\/]")
# Знаки, которые Windows в имени не принимает (как в outbox), и знаки направления текста: имя «фото», U+202E,
# «gpj.exe» Проводник показал бы как «фотоexe.jpg»
_BAD = re.compile(r'[\x00-\x1f<>:"|?*\u200e\u200f\u202a-\u202e\u2066-\u2069]')


def folder(demo: bool) -> Path:
    """Папка загрузок: «Загрузки\\Yukogram» (известная папка Windows «Загрузки»), в демо — downloads в данных демо,
    никогда не настоящие «Загрузки». Папку не создаёт — это делает тот, кто в неё пишет."""
    return DATA_DIR / "downloads" if demo else filecheck.downloads_dir() / "Yukogram"


def safe_name(name: str) -> str:
    """Имя для папки загрузок. Знаки пути (/ и \\) — « - », а не обрезка по ним, как у outbox.safe_name: «Группа —
    24/7.mp3» так и остаётся «Группа — 24 - 7.mp3»; части вроде «..» и пустые — мимо. Дальше — outbox.safe_name: без
    запретных знаков, CON и NUL, не длиннее 200 знаков. Выйти из папки нельзя: знаков пути в имени не остаётся."""
    parts = (_BAD.sub("", p).strip(". ") for p in _SEP.split(str(name or "")))
    return outbox.safe_name(" - ".join(p for p in parts if p))


def disk_name(kind: str, mime: str, name: str) -> str:
    """Имя файла на диске (до «(N)»): safe_name, а у фото, видео, голосового, гифки и кружка — ещё и расширение медиа.
    Имя им даёт отправитель, и «Фото.jpg.scr» или «clip.mp4.exe» спрятали бы программу за картинкой: расширение не
    из медиа заменяется расширением по типу, а нет такого среди медиа — по виду. Файл и музыка — с именем как есть:
    рискованное имя проверяет антивирус."""
    from .tg import _EXT, _KIND_EXT
    safe = safe_name(name)
    if kind in ("file", "audio") or filecheck.category_of(filecheck.ext_of(safe), "") == "media":
        return safe
    ext = _EXT.get(str(mime or "").lower(), "")
    if filecheck.category_of(ext, "") != "media":
        ext = _KIND_EXT[kind]
    return safe_name(os.path.splitext(safe)[0] + ext)


def unique_name(folder: Path, name: str, taken=()) -> str:
    """Свободное имя в папке: само name, иначе «имя (2).ext», «имя (3).ext»… Занятые — файлы папки (если она есть)
    и taken (имена заданий, которые ещё качаются); без регистра, как в Windows."""
    try:
        busy = {n.lower() for n in os.listdir(folder)}
    except OSError:
        busy = set()
    busy |= {str(n).lower() for n in taken}
    stem, ext = os.path.splitext(name)
    cand, n = name, 1
    while cand.lower() in busy:
        n += 1
        cand = f"{stem} ({n}){ext}"
    return cand


def finish(tmp: Path, folder: Path, name: str) -> Path:
    """Докачанное (tmp, «.part» в той же папке) — под готовое имя. Имя заняли, пока качали, — следующее «(N)».
    Существующий файл не перезаписывается никогда."""
    for _ in range(50):
        dest = folder / name
        if not os.path.lexists(dest):
            try:
                os.rename(tmp, dest)
                return dest
            except FileExistsError:  # имя заняли в этот самый миг
                pass
        name = unique_name(folder, name)
    raise OSError("не нашлось свободного имени")


def mark_of_web(path: Path) -> None:
    """Пометка Windows «скачано из интернета», как у браузера: Windows и Office предупредят при открытии. Не Windows
    или диск без NTFS (FAT32, флешка) — без пометки, молча."""
    if os.name != "nt":
        return
    try:
        with open(str(path) + ":Zone.Identifier", "w", encoding="utf-8", newline="") as f:
            f.write(ZONE_TEXT)
    except OSError:
        pass


def reveal(path: Path, select: bool = True) -> None:
    """«Показать в папке»: Проводник с выделенным файлом (select) или сама папка. Файл не открывается никогда: что не
    папка — только выделяется."""
    path = Path(path)
    whole = not select and path.is_dir()  # открыть саму папку
    if os.name == "nt":
        if whole:
            os.startfile(str(path))
        else:
            subprocess.Popen(f'explorer.exe /select,"{path}"')
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)] if whole else ["open", "-R", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path if whole else path.parent)], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
