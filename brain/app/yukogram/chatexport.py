"""Выгрузка чатов: всё, что Yukogram скачал для стиля, — читаемыми .txt в одном zip (плюс удалённые и изменённые).

Один файл на чат: дата, время, кто (ты — «Я»), текст; фото, стикеры и голосовые — пометками в скобках.
Плюс «_список чатов.txt» (по числу сообщений) и «_удалённые и изменённые.txt» из своей копии переписки.
"""
from __future__ import annotations

import datetime as dt
import io
import re
import zipfile

MEDIA = {"photo": "фото", "sticker": "стикер", "voice": "голосовое", "video": "видео", "videonote": "кружок",
         "gif": "гифка", "audio": "аудио", "file": "файл", "document": "файл", "geo": "геолокация", "location": "место",
         "contact": "контакт", "poll": "опрос", "dice": "кубик", "other": "вложение"}


def _safe(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", name or "").strip(" .")[:80] or "чат"


def _line(m: dict, me_label: str = "Я") -> str:
    t = dt.datetime.fromtimestamp(m.get("t") or 0)
    who = me_label if (m.get("me") or m.get("out")) else (m.get("from") or m.get("who") or "?")
    parts = []
    if m.get("fwd"):
        parts.append("[переслано]")
    if m.get("media"):
        e = m.get("emoji") or ""
        parts.append(f"[{MEDIA.get(m['media'], m['media'])}{' ' + e if e else ''}]")
    if m.get("text"):
        parts.append(m["text"])
    return f"[{t:%H:%M}] {who}: {' '.join(parts)}"


def chat_text(src: dict) -> tuple[str, int]:
    msgs = sorted(src.get("messages") or [], key=lambda m: (m.get("t") or 0, m.get("id") or 0))
    kind = "личка" if src.get("kind") == "private" else "группа"
    lines = [f"{src.get('title') or 'Без названия'} — {kind}, сообщений: {len(msgs)}", ""]
    day = None
    for m in msgs:
        d = dt.datetime.fromtimestamp(m.get("t") or 0).date()
        if d != day:
            day = d
            lines += ["", f"——— {d:%d.%m.%Y} ———"]
        lines.append(_line(m))
    return "\n".join(lines) + "\n", len(msgs)


def archive_text(rows: list[dict]) -> str:
    lines = ["Удалённые и изменённые сообщения (своя копия переписки Yukogram)", ""]
    for r in sorted(rows, key=lambda r: r.get("t") or 0):
        head = f"{dt.datetime.fromtimestamp(r.get('t') or 0):%d.%m.%Y} · {r.get('chat_name') or 'чат'}"
        mark = []
        if r.get("deleted"):
            mark.append(f"удалено {dt.datetime.fromtimestamp(r['deleted']):%d.%m %H:%M}")
        if r.get("edits"):
            mark.append("изменено")
        lines.append(f"{head} — {', '.join(mark)}")
        lines.append("  " + _line(r, "Ты"))
        for e in r.get("edits") or []:
            lines.append(f"    было: {e.get('text') or ''}")
        lines.append("")
    return "\n".join(lines) + "\n"


def build_zip(sources: list[dict], archive_rows: list[dict] | None = None) -> tuple[bytes, int, int]:
    """(zip, сколько чатов, сколько сообщений)."""
    buf = io.BytesIO()
    used: set[str] = set()
    rows = []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for src in sources:
            text, n = chat_text(src)
            base = name = _safe(src.get("title") or "")
            k = 2
            while name.lower() in used:
                name, k = f"{base} ({k})", k + 1
            used.add(name.lower())
            z.writestr(f"{name}.txt", "﻿" + text)
            ts = [m.get("t") or 0 for m in src.get("messages") or []]
            first = dt.datetime.fromtimestamp(min(ts)).strftime("%d.%m.%Y") if ts else ""
            last = dt.datetime.fromtimestamp(max(ts)).strftime("%d.%m.%Y") if ts else ""
            rows.append((n, name, "личка" if src.get("kind") == "private" else "группа", first, last))
        rows.sort(reverse=True)
        total = sum(r[0] for r in rows)
        index = ["Чаты, скачанные Yukogram для обучения стилю", f"Всего чатов: {len(rows)}, сообщений: {total}", ""]
        index += [f"{r[0]:>8}  {r[1]}  ({r[2]}, {r[3]} — {r[4]})" for r in rows]
        z.writestr("_список чатов.txt", "﻿" + "\n".join(index) + "\n")
        if archive_rows:
            z.writestr("_удалённые и изменённые.txt", "﻿" + archive_text(archive_rows))
    return buf.getvalue(), len(rows), total
