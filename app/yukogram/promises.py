"""Обещания и напоминания.

Ты (или Yukogram за тебя) написал «завтра скину», «позвоню вечером», «ща гляну» — Yukogram запоминает это и
в нужное время напоминает: «Ты обещал Алене: „завтра скину фотки“». Ещё можно поставить напоминание на любое
сообщение вручную («Напомнить через час / вечером / завтра»).

Всё без ИИ: глагол-обещание от первого лица + когда (через час, вечером, завтра в 8, в пятницу…). Если «когда»
не сказано — через 3 часа; «ща/сейчас/скоро» — через 20 минут.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
import uuid
from pathlib import Path

from .config import atomic_write_text, data_path

# Глаголы, которые сами по себе — обещание («скину», «наберу», «гляну»)
STRONG = ("скину скинем напишу позвоню наберу отправлю пришлю сделаю проверю посмотрю гляну отвечу верну принесу "
          "куплю закину переведу сброшу подумаю узнаю спрошу расскажу покажу заеду зайду подъеду заберу оплачу закажу "
          "найду напомню допишу доделаю отпишусь отпишу маякну отдам перезвоню прочитаю почитаю послушаю созвонимся "
          "обещаю").split()
# Глаголы, которые обещание только вместе со временем («буду в 8», «увидимся завтра»)
WEAK = "буду приду выйду увидимся встретимся встретим подойду освобожусь".split()

DAYS = {"понедельник": 0, "вторник": 1, "среду": 2, "среда": 2, "четверг": 3, "пятницу": 4, "пятница": 4,
        "субботу": 5, "суббота": 5, "воскресенье": 6}
PARTS = {"утром": 10, "утра": 10, "днем": 14, "днём": 14, "дня": 14, "обед": 13, "вечером": 19, "вечера": 19,
         "ночью": 23, "ночи": 23}
NUMS = {"пару": 2, "пары": 2, "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5, "полтора": 1.5}

WORD = r"[a-zа-яё0-9]+"


def _norm(text: str) -> str:
    return " ".join((text or "").lower().replace("ё", "е").split())


def _verb(low: str) -> tuple[str, bool] | None:
    """(глагол, сильный ли) — первый глагол-обещание без «не» перед ним."""
    words = re.findall(WORD, low)
    for i, w in enumerate(words):
        if w in STRONG or w in WEAK:
            if i and words[i - 1] in ("не", "ни", "нет"):
                continue
            return w, w in STRONG
    return None


def _at(base: dt.datetime, hour: float) -> dt.datetime:
    h = int(hour)
    return base.replace(hour=h, minute=int(round((hour - h) * 60)), second=0, microsecond=0)


def when(text: str, now: dt.datetime | None = None) -> tuple[dt.datetime | None, bool]:
    """Когда исполнить обещание из текста: (время или None, сказано ли время явно)."""
    now = now or dt.datetime.now()
    low = _norm(text)
    m = re.search(r"через\s+полчаса", low)
    if m:
        return now + dt.timedelta(minutes=30), True
    m = re.search(r"через\s+(\d+(?:[.,]\d)?|пару|пары|два|две|три|четыре|пять|полтора)?\s*"
                  r"(минут\w*|мин\b|час\w*|дн\w*|день|недел\w*)", low)
    if m:
        raw, unit = m.group(1), m.group(2)
        n = float(raw.replace(",", ".")) if raw and raw[0].isdigit() else NUMS.get(raw or "", 1)
        if unit.startswith("мин"):
            return now + dt.timedelta(minutes=n), True
        if unit.startswith("час"):
            return now + dt.timedelta(hours=n), True
        days = n * 7 if unit.startswith("недел") else n
        return _at(now + dt.timedelta(days=days), 10), True

    day, explicit = now, False
    if re.search(r"\bпослезавтра\b", low):
        day, explicit = now + dt.timedelta(days=2), True
    elif re.search(r"\bзавтра\b", low):
        day, explicit = now + dt.timedelta(days=1), True
    else:
        m = re.search(r"\bв\s+(понедельник|вторник|среду|четверг|пятницу|субботу|воскресенье)\b", low) \
            or re.search(r"\b(понедельник|вторник|среда|четверг|пятница|суббота|воскресенье)\b", low)
        if m:
            ahead = (DAYS[m.group(1)] - now.weekday()) % 7 or 7
            day, explicit = now + dt.timedelta(days=ahead), True
        elif re.search(r"\bна\s+выходных\b", low):
            ahead = (5 - now.weekday()) % 7 or 7
            return _at(now + dt.timedelta(days=ahead), 12), True

    hour = None
    m = re.search(r"\b(?:в|к|около|часов в)\s+(\d{1,2})(?:[:.](\d{2}))?\b(?!\s*(?:мин|час|дн|руб|шт|%))", low)
    if m and 0 <= int(m.group(1)) <= 23:
        hour = int(m.group(1)) + (int(m.group(2) or 0) / 60)
    part = next((PARTS[p] for p in PARTS if re.search(rf"\b{p}\b", low)), None)
    if hour is not None:
        if part and part >= 14 and hour < 12:
            hour += 12  # «в 8 вечера»
        at = _at(day, hour)
        if day.date() == now.date() and at <= now and hour < 12 and hour + 12 <= 22:
            at = _at(day, hour + 12)  # «в 8», сказанное днём, — это 20:00 (а «в 10:30» — уже завтра утром)
        if at <= now:
            at += dt.timedelta(days=1)
        return at, True
    if part is not None:
        at = _at(day, part)
        if at <= now:
            at = at + dt.timedelta(days=1) if day.date() == now.date() and part < 14 else now + dt.timedelta(hours=2)
        return at, True
    if explicit:
        return _at(day, 10), True
    if re.search(r"\b(ща|щас|сейчас|секунду|сек|минуту|минутку|скоро|быстро)\b", low):
        return now + dt.timedelta(minutes=20), True
    if re.search(r"\b(позже|попозже|потом|позднее|на днях)\b", low):
        return now + dt.timedelta(hours=3), True
    return None, False


def detect(text: str, now: dt.datetime | None = None) -> dt.datetime | None:
    """Обещание ли это — и к какому времени. None — не обещание."""
    low = _norm(text)
    if not low or len(low) > 400 or low.endswith("?"):
        return None
    v = _verb(low)
    if not v:
        return None
    now = now or dt.datetime.now()
    at, explicit = when(low, now)
    if not v[1] and not explicit:
        return None  # «буду», «приду» без времени — не обещание
    at = at or now + dt.timedelta(hours=3)
    return max(at, now + dt.timedelta(minutes=10))


class Promises:
    """Список обещаний и напоминаний: data/promises.json."""

    KEEP_DONE_DAYS = 14

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or data_path("promises.json")
        self.items: list[dict] = []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.items = [x for x in data if isinstance(x, dict) and x.get("id")] if isinstance(data, list) else []
        except (OSError, ValueError):
            self.items = []

    def _save(self) -> None:
        cut = time.time() - self.KEEP_DONE_DAYS * 86400
        self.items = [x for x in self.items if x.get("state") == "open" or (x.get("closed") or 0) > cut][-500:]
        atomic_write_text(self.path, json.dumps(self.items, ensure_ascii=False, indent=1))

    def add(self, *, chat: str, chat_name: str, text: str, due: float, kind: str = "promise", by: str = "you",
            msg: int | None = None, who: str = "") -> dict | None:
        text = " ".join((text or "").split())[:300]
        for x in self.items:  # одно и то же дважды не запоминаем
            if x["state"] == "open" and x["chat"] == str(chat) and (
                    (msg and x.get("msg") == msg and x["kind"] == kind)
                    or (x["text"] == text and abs((x.get("made") or 0) - time.time()) < 3600)):
                return None
        item = {"id": uuid.uuid4().hex[:10], "kind": kind, "by": by, "chat": str(chat), "chat_name": chat_name,
                "text": text, "who": who, "msg": msg, "made": time.time(), "due": float(due), "state": "open",
                "notified": False}
        self.items.append(item)
        self._save()
        return item

    def get(self, pid: str) -> dict | None:
        return next((x for x in self.items if x["id"] == pid), None)

    def done(self, pid: str) -> None:
        x = self.get(pid)
        if x:
            x.update(state="done", closed=time.time())
            self._save()

    def remove(self, pid: str) -> None:
        self.items = [x for x in self.items if x["id"] != pid]
        self._save()

    def snooze(self, pid: str, minutes: int) -> None:
        x = self.get(pid)
        if x:
            x.update(due=time.time() + max(1, int(minutes)) * 60, notified=False, state="open")
            self._save()

    def due_now(self) -> list[dict]:
        """Пора напомнить (и ещё не напоминали)."""
        now = time.time()
        out = [x for x in self.items if x["state"] == "open" and not x.get("notified") and x["due"] <= now]
        for x in out:
            x["notified"] = True
        if out:
            self._save()
        return out

    def open(self) -> list[dict]:
        return sorted((x for x in self.items if x["state"] == "open"), key=lambda x: x["due"])

    def recent_done(self) -> list[dict]:
        return sorted((x for x in self.items if x["state"] != "open"), key=lambda x: -(x.get("closed") or 0))[:30]
