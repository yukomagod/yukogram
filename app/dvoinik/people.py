"""Собеседники: как ты пишешь каждому человеку, как пишет он сам и карточка о нём.

Откуда Двойник знает переписку с человеком:
  • из выученных переписок («Мой стиль») — если этот чат там есть;
  • иначе — из последних сообщений чата в Telegram (скачивает сам, когда нужно, и держит в памяти).
Карточки собеседников хранятся в people.json.
"""
from __future__ import annotations

import threading
import time

from .config import data_path, load_json, save_json
from .style import MIN_MINE, StyleModel, analyze_chat

RECENT_LIMIT = 1500       # сколько последних сообщений чата смотреть, если он не выучен
RECENT_TTL = 3 * 3600     # через сколько секунд скачать их заново
CARD_MAX = 4000


def user_id(value) -> str:
    """id человека в Telegram: «user123» из экспорта и «123» из Telegram — один и тот же человек.

    В личке id чата совпадает с id собеседника, поэтому по нему же находятся его сообщения в группах.
    """
    s = str(value or "").strip()
    if s.startswith("user"):
        s = s[4:]
    return s if s.isdigit() and s != "0" else ""


def _merge(sources: list[dict]) -> list[dict]:
    seen, out = set(), []
    for s in sources:
        for m in s.get("messages") or []:
            k = (m.get("t"), (m.get("text") or "")[:40], m.get("media") or "")
            if k in seen:
                continue
            seen.add(k)
            out.append(m)
    out.sort(key=lambda m: m.get("t") or 0)
    return out


class People:
    def __init__(self, style: StyleModel) -> None:
        self.style = style
        self.file = data_path("people.json")
        self.cards: dict[str, dict] = self._load()
        self._recent: dict[str, tuple[float, list]] = {}
        self._models: dict[str, tuple[tuple, dict]] = {}
        self._groups: dict[str, tuple[tuple, list]] = {}
        self._lock = threading.Lock()

    def _load(self) -> dict:
        data = load_json(self.file, {})
        if not isinstance(data, dict):
            return {}
        return {str(k): v for k, v in data.items() if isinstance(v, dict) and isinstance(v.get("card"), str)}

    def reload(self) -> None:
        self.cards = self._load()
        with self._lock:
            self._models.clear()

    # ---- карточки ----

    def card(self, key) -> str:
        return (self.cards.get(str(key)) or {}).get("card", "")

    def card_info(self, key) -> dict:
        c = self.cards.get(str(key)) or {}
        return {"card": c.get("card", ""), "at": c.get("at", 0), "ai": bool(c.get("ai"))}

    def set_card(self, key, text: str, name: str = "", by_ai: bool = False) -> dict:
        key = str(key)
        text = (text or "").strip()[:CARD_MAX]
        if text:
            self.cards[key] = {"card": text, "name": name or (self.cards.get(key) or {}).get("name", ""),
                               "at": time.time(), "ai": by_ai}
        else:
            self.cards.pop(key, None)
        save_json(self.file, self.cards)
        return self.card_info(key)

    # ---- переписка ----

    def needs_recent(self, key: str) -> bool:
        """Нужно ли скачать последние сообщения чата (он не выучен и свежей копии нет)."""
        key = str(key)
        if key.startswith("src:") or self.style.chat_sources(key):
            return False
        rec = self._recent.get(key)
        return rec is None or time.time() - rec[0] > RECENT_TTL

    def set_recent(self, key: str, messages: list[dict]) -> None:
        self._recent[str(key)] = (time.time(), list(messages or []))

    def group_messages(self, key: str) -> list[dict]:
        """Что этот человек писал в общих группах (по выученным перепискам): он там тот же, что и в личке.

        Каждое сообщение — {"t", "chat", "text"}, старые сверху.
        """
        uid = user_id(key)
        if not uid:
            return []
        ver = ("groups", self.style.version)
        with self._lock:
            cached = self._groups.get(uid)
        if cached and cached[0] == ver:
            return cached[1]
        out = []
        for s in list(self.style.sources.values()):
            if s.get("kind") != "group":
                continue
            for m in s.get("messages") or []:
                if user_id(m.get("fid")) != uid or m.get("fwd"):
                    continue
                text = (m.get("text") or "").strip()
                if text:
                    out.append({"t": m.get("t") or 0, "chat": s.get("title", ""), "text": text})
        out.sort(key=lambda m: m["t"])
        with self._lock:
            self._groups[uid] = (ver, out)
        return out

    def messages(self, key: str) -> tuple[list[dict], str, list[str]]:
        """Вся известная переписка с этим чатом, откуда она и из каких выученных источников."""
        key = str(key)
        srcs = self.style.chat_sources(key)
        if srcs:
            return _merge(srcs), "learned", sorted(s["id"] for s in srcs)
        rec = self._recent.get(key)
        if rec and rec[1]:
            return rec[1], "recent", []
        return [], "none", []

    def model(self, key: str, name: str, kind: str) -> dict | None:
        """Разбор переписки с собеседником (тяжёлый — вызывать не из главного потока)."""
        key = str(key)
        msgs, origin, sids = self.messages(key)
        if not msgs:
            return None
        ver = (origin, self.style.version, tuple(sids), self._recent.get(key, (0.0,))[0] if origin == "recent" else 0.0,
               kind)
        with self._lock:
            cached = self._models.get(key)
        if cached and cached[0] == ver:
            return cached[1]
        usual, words, formal = self.style.others(set(sids))
        pm = analyze_chat(msgs, self.style.is_me, name, kind, usual, words, formal)
        pm.update(origin=origin, sources=sids)
        with self._lock:
            self._models[key] = (ver, pm)
            if len(self._models) > 200:
                for k in list(self._models)[:50]:
                    self._models.pop(k, None)
        return pm

    def summary(self, key: str, name: str, kind: str, pm: dict | None, note: str = "") -> dict:
        """То, что показывается в панели «Собеседник»."""
        key = str(key)
        out = {"key": key, "name": name, "kind": kind, "note": note, "origin": "none", "count": 0, "mine": 0,
               "since": 0, "enough": False, "compared": False, "lines": [], "their": [], "words": [],
               "words_kind": "top", "min_mine": MIN_MINE, **self.card_info(key)}
        if kind == "private":
            gm = self.group_messages(key)
            out.update(group_count=len(gm), group_chats=sorted({m["chat"] for m in gm if m["chat"]})[:8])
        if pm:
            out.update(origin=pm["origin"], count=pm["count"], mine=pm["mine"], since=pm["since"],
                       enough=pm["enough"], compared=pm["compared"], lines=pm["lines"], their=pm["their_lines"],
                       words=pm["words"], words_kind=pm["words_kind"])
        return out

    def listing(self) -> list[dict]:
        """Собеседники, которых Двойник знает по выученным перепискам и карточкам (для «Проверки»)."""
        st = self.style.state
        out: dict[str, dict] = {}
        for s in list(self.style.sources.values()):
            key = s.get("peer") or f"src:{s['id']}"
            mine = st.counts.get(s["id"], (0, 0))[1]
            cur = out.get(key)
            if cur:
                cur["mine"] += mine
                continue
            out[key] = {"key": key, "name": s.get("title", ""), "kind": s.get("kind", "private"), "mine": mine,
                        "card": bool(self.card(key))}
        for key, c in self.cards.items():
            if key not in out:
                out[key] = {"key": key, "name": c.get("name") or key, "kind": "private", "mine": 0, "card": True}
            else:
                out[key]["card"] = True
        return sorted(out.values(), key=lambda x: (-x["mine"], x["name"].lower()))
