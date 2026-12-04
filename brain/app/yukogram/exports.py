"""Разбор экспорта переписок из Telegram Desktop: JSON, HTML и ZIP-архивы.

Каждый чат превращается в «источник» — словарь с названием, типом
и списком сообщений в едином формате:
    {"t": unix-время, "from": имя, "fid": "user123" или "", "text": текст,
     "media": "photo"/"sticker"/... или "", "emoji": эмодзи стикера, "fwd": переслано?}
"""
from __future__ import annotations

import calendar
import datetime as dt
import hashlib
import io
import json
import re
import time
import zipfile
from pathlib import PurePosixPath

from .config import UserError

CHAT_KINDS = {
    "personal_chat": "private",
    "private_group": "group",
    "private_supergroup": "group",
    "public_supergroup": "group",
}


def make_source(title: str, kind: str, messages: list[dict], origin: str, key: str | None = None,
                peer: str | None = None) -> dict:
    first = messages[0]["t"] if messages else 0
    base = key or f"{title}|{kind}|{first}"
    prefix = "tg-" if origin == "telegram" else "exp-"
    src = {
        "id": prefix + hashlib.sha1(base.encode("utf-8")).hexdigest()[:12],
        "title": title or "Без названия",
        "kind": kind,
        "origin": origin,
        "imported": int(time.time()),
        "messages": messages,
    }
    if peer:
        src["peer"] = str(peer)  # id чата в Telegram — чтобы узнавать собеседника
    return src


def export_peer(ctype: str | None, cid) -> str | None:
    """id чата из экспорта Telegram Desktop → id того же чата, как его видит Yukogram."""
    try:
        cid = int(cid)
    except (TypeError, ValueError):
        return None
    if cid <= 0:
        return None
    if ctype == "personal_chat":
        return str(cid)
    if ctype == "private_group":
        return str(-cid)
    if ctype in ("private_supergroup", "public_supergroup"):
        return f"-100{cid}"
    return None


# --------------------------------------------------------------------------
# JSON (рекомендуемый формат экспорта)
# --------------------------------------------------------------------------

def _flatten(text) -> str:
    if isinstance(text, str):
        return text
    if isinstance(text, list):
        parts = []
        for item in text:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                parts.append(str(item.get("text", "")))
        return "".join(parts)
    return ""


def _json_media(m: dict) -> str:
    mt = m.get("media_type") or ""
    known = {"sticker": "sticker", "voice_message": "voice", "video_message": "videonote",
             "animation": "gif", "video_file": "video", "audio_file": "audio"}
    if mt in known:
        return known[mt]
    if "photo" in m:
        return "photo"
    if "poll" in m:
        return "poll"
    if "location_information" in m or "place_name" in m:
        return "geo"
    if "contact_information" in m:
        return "contact"
    if "file" in m or mt:
        return "file"
    return ""


def _json_ts(m: dict) -> int:
    raw = m.get("date_unixtime")
    if raw:
        try:
            return int(raw)
        except (TypeError, ValueError):
            pass
    raw = m.get("date")
    if raw:
        try:
            return calendar.timegm(dt.datetime.fromisoformat(raw).timetuple())
        except ValueError:
            pass
    return 0


def _chat_from_json(chat: dict) -> dict | None:
    ctype = chat.get("type")
    kind = CHAT_KINDS.get(ctype or "")
    if kind is None and ctype:
        return None  # каналы, боты, «Избранное» — не учимся на них
    msgs = []
    for m in chat.get("messages") or []:
        if not isinstance(m, dict) or m.get("type") != "message":
            continue
        text = _flatten(m.get("text")).strip()
        media = _json_media(m)
        if not text and not media:
            continue
        msgs.append({
            "t": _json_ts(m),
            "from": (m.get("from") or "").strip() or "Удалённый аккаунт",
            "fid": str(m.get("from_id") or ""),
            "text": text,
            "media": media,
            "emoji": m.get("sticker_emoji") or "",
            "fwd": bool(m.get("forwarded_from") or m.get("via_bot") or m.get("saved_from")),
        })
    if not msgs:
        return None
    if kind is None:
        authors = {x["fid"] or x["from"] for x in msgs}
        kind = "private" if len(authors) <= 2 else "group"
    key = f"chat|{chat['id']}" if chat.get("id") is not None else None
    return make_source(chat.get("name") or "Без названия", kind, msgs, "export", key,
                       peer=export_peer(chat.get("type"), chat.get("id")))


def parse_json(data: bytes) -> tuple[list[dict], dict | None]:
    try:
        obj = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        raise UserError("Не получилось прочитать JSON. Это точно экспорт из Telegram Desktop?")
    sources: list[dict] = []
    owner = None
    if isinstance(obj, dict) and isinstance(obj.get("chats"), dict):
        # Полный экспорт аккаунта: «Настройки → Продвинутые → Экспорт данных»
        info = obj.get("personal_information") or {}
        if info.get("user_id"):
            name = " ".join(x for x in (info.get("first_name"), info.get("last_name")) if x).strip()
            owner = {"fid": f"user{info['user_id']}", "name": name}
        for chat in obj["chats"].get("list") or []:
            src = _chat_from_json(chat) if isinstance(chat, dict) else None
            if src:
                sources.append(src)
    elif isinstance(obj, dict) and isinstance(obj.get("messages"), list):
        src = _chat_from_json(obj)  # экспорт одного чата
        if src:
            sources.append(src)
    else:
        raise UserError("В этом JSON нет переписок Telegram")
    return sources, owner


# --------------------------------------------------------------------------
# HTML (формат экспорта по умолчанию)
# --------------------------------------------------------------------------

_DATE_RE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4}) (\d{2}):(\d{2}):(\d{2})(?: UTC([+-])(\d{2}):(\d{2}))?")
_HTML_NAME = re.compile(r"messages(\d*)\.html?", re.I)

_HTML_MEDIA = (("sticker", "sticker"), ("voice", "voice"), ("round", "videonote"),
               ("video_message", "videonote"), ("animated", "gif"), ("gif", "gif"),
               ("video", "video"), ("photo", "photo"), ("audio", "audio"), ("poll", "poll"),
               ("location", "geo"), ("contact", "contact"))


def _html_ts(title: str) -> int:
    m = _DATE_RE.search(title or "")
    if not m:
        return 0
    d, mo, y, h, mi, s = (int(x) for x in m.group(1, 2, 3, 4, 5, 6))
    try:
        ts = calendar.timegm((y, mo, d, h, mi, s, 0, 0, 0))
    except (ValueError, OverflowError):
        return 0
    if m.group(7):
        offset = int(m.group(8)) * 3600 + int(m.group(9)) * 60
        ts = ts - offset if m.group(7) == "+" else ts + offset
    return ts


def _html_media(wrap) -> str:
    bits = [" ".join(wrap.get("class", []))]
    for el in wrap.find_all(True):
        bits.append(" ".join(el.get("class", [])))
        bits.append(el.get("href", ""))
    hay = " ".join(bits).lower()
    for key, kind in _HTML_MEDIA:
        if key in hay:
            return kind
    return "file"


def _html_text(div) -> str:
    for br in div.find_all("br"):
        br.replace_with("\n")
    return div.get_text().strip()


def parse_html(files: list[tuple[str, bytes]]) -> list[dict]:
    from bs4 import BeautifulSoup

    groups: dict[str, list[tuple[int, bytes]]] = {}
    for name, data in files:
        p = PurePosixPath(name.replace("\\", "/"))
        m = _HTML_NAME.fullmatch(p.name)
        if not m:
            continue
        groups.setdefault(str(p.parent), []).append((int(m.group(1) or 1), data))

    sources = []
    for folder, items in groups.items():
        items.sort(key=lambda x: x[0])
        title, msgs, last_from = None, [], None
        for _, data in items:
            soup = BeautifulSoup(data.decode("utf-8", "replace"), "html.parser")
            if title is None:
                head = soup.select_one(".page_header .text")
                title = head.get_text(" ", strip=True) if head else None
            for div in soup.select("div.message"):
                classes = div.get("class", [])
                if "service" in classes:
                    continue
                body = div.find("div", class_="body", recursive=False)
                if body is None:
                    continue
                name_div = body.find("div", class_="from_name", recursive=False)
                if name_div is not None:
                    for span in name_div.find_all("span"):
                        span.decompose()
                    last_from = name_div.get_text(" ", strip=True) or last_from
                if not last_from:
                    continue
                date_div = body.find("div", class_="date")
                text_div = body.find("div", class_="text", recursive=False)
                media_div = body.find("div", class_="media_wrap", recursive=False)
                text = _html_text(text_div) if text_div is not None else ""
                media = _html_media(media_div) if media_div is not None else ""
                if not text and not media:
                    continue
                msgs.append({
                    "t": _html_ts(date_div.get("title", "") if date_div is not None else ""),
                    "from": last_from, "fid": "", "text": text, "media": media, "emoji": "",
                    "fwd": body.find("div", class_="forwarded", recursive=False) is not None,
                })
        if not msgs:
            continue
        kind = "private" if len({m["from"] for m in msgs}) <= 2 else "group"
        if not title:
            title = PurePosixPath(folder).name if folder not in ("", ".") else "Чат"
        sources.append(make_source(title, kind, msgs, "export"))
    return sources


# --------------------------------------------------------------------------
# Точка входа
# --------------------------------------------------------------------------

def parse_zip(data: bytes) -> tuple[list[dict], dict | None]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise UserError("Архив повреждён или это не ZIP")
    sources: list[dict] = []
    owner = None
    html_files = []
    for info in zf.infolist():
        if info.is_dir():
            continue
        low = info.filename.lower()
        if low.endswith(".json"):
            try:
                found, hint = parse_json(zf.read(info))
            except UserError:
                continue
            sources.extend(found)
            owner = owner or hint
        elif _HTML_NAME.fullmatch(PurePosixPath(low.replace("\\", "/")).name):
            html_files.append((info.filename, zf.read(info)))
    sources.extend(parse_html(html_files))
    if not sources:
        raise UserError("В архиве не нашлось переписок Telegram (нужен result.json или messages.html)")
    return sources, owner


def parse_upload(filename: str, data: bytes) -> tuple[list[dict], dict | None]:
    low = filename.lower()
    if low.endswith(".zip"):
        return parse_zip(data)
    if low.endswith(".json"):
        sources, owner = parse_json(data)
    elif low.endswith((".html", ".htm")):
        name = PurePosixPath(low).name
        sources, owner = parse_html([(name if _HTML_NAME.fullmatch(name) else "messages.html", data)]), None
    else:
        raise UserError("Нужен файл экспорта Telegram: result.json, messages.html или ZIP-архив с ними")
    if not sources:
        raise UserError("В файле не нашлось сообщений")
    return sources, owner
