"""Своя копия переписки: Yukogram сохраняет каждое сообщение, которое видит, — и потом показывает удалённые
и изменённые (как было до правки).

Telegram удалённое не хранит, поэтому видно только то, что пришло, пока Yukogram был включён (или было в
открытой переписке). Хранится в data/archive.db (SQLite), фото из личек — в data/archive/.
Обычные сообщения старше archive_days удаляются (они и так есть в Telegram); удалённые и изменённые —
остаются, пока их не убрать.

Номера сообщений в личках и обычных группах общие на весь аккаунт, поэтому Telegram, сообщая об удалении
там, не пишет, из какого чата, — ищем по номеру. В супергруппах номера свои, там чат известен.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from pathlib import Path

from .config import data_path

log = logging.getLogger("yukogram")

PHOTO_MAX = 2_500_000  # байт: фото больше — не сохраняем

SCHEMA = """
CREATE TABLE IF NOT EXISTS msgs (
    chat TEXT NOT NULL, id INTEGER NOT NULL, t INTEGER NOT NULL, out INTEGER NOT NULL DEFAULT 0,
    who TEXT NOT NULL DEFAULT '', sid TEXT NOT NULL DEFAULT '', text TEXT NOT NULL DEFAULT '',
    media TEXT NOT NULL DEFAULT '', emoji TEXT NOT NULL DEFAULT '', fwd INTEGER NOT NULL DEFAULT 0,
    dur INTEGER NOT NULL DEFAULT 0, ttl INTEGER NOT NULL DEFAULT 0,
    deleted INTEGER NOT NULL DEFAULT 0, edits TEXT NOT NULL DEFAULT '', edited INTEGER NOT NULL DEFAULT 0,
    photo TEXT NOT NULL DEFAULT '', chat_name TEXT NOT NULL DEFAULT '',
    reply_to INTEGER NOT NULL DEFAULT 0, fwd_name TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (chat, id)
);
CREATE INDEX IF NOT EXISTS msgs_id ON msgs(id);
CREATE INDEX IF NOT EXISTS msgs_deleted ON msgs(deleted) WHERE deleted > 0;
CREATE INDEX IF NOT EXISTS msgs_edited ON msgs(edited) WHERE edited > 0;
CREATE INDEX IF NOT EXISTS msgs_chat_t ON msgs(chat, t);
"""


def is_channel(chat: str) -> bool:
    """Супергруппа/канал: у них свои номера сообщений (id чата начинается с -100)."""
    return str(chat).startswith("-100")


class Archive:
    def __init__(self, path: Path | None = None, media_dir: Path | None = None) -> None:
        self.path = path or data_path("archive.db")
        self.media_dir = media_dir or data_path("archive")
        self._lock = threading.Lock()
        self.db = sqlite3.connect(str(self.path), check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        """Своя копия от прошлой версии: недостающие колонки добавляем (старые записи — с пустыми значениями)."""
        have = {r[1] for r in self.db.execute("PRAGMA table_info(msgs)").fetchall()}
        for name, decl in (("reply_to", "INTEGER NOT NULL DEFAULT 0"), ("fwd_name", "TEXT NOT NULL DEFAULT ''")):
            if name in have:
                continue
            try:
                self.db.execute(f"ALTER TABLE msgs ADD COLUMN {name} {decl}")
            except sqlite3.OperationalError as e:
                if "duplicate column" not in str(e).lower():  # второй Yukogram успел добавить её первым — это не беда
                    raise

    def close(self) -> None:
        with self._lock:
            self.db.close()

    # ---- запись ----

    @staticmethod
    def _row(chat: str, m: dict, chat_name: str) -> tuple:
        return (str(chat), int(m["id"]), int(m.get("t") or time.time()), int(bool(m.get("out"))), m.get("who") or "",
                str(m.get("sid") or ""), m.get("text") or "", m.get("media") or "", m.get("emoji") or "",
                int(bool(m.get("fwd"))), int(m.get("dur") or 0), int(m.get("ttl") or 0), int(m.get("reply_to") or 0),
                str(m.get("fwd_name") or ""))

    def add(self, chat: str, msgs: list[dict], chat_name: str = "") -> dict[int, dict]:
        """Сохраняет сообщения. Если сохранённое раньше отличается текстом — это правка (могла случиться, пока
        Yukogram был выключен): прошлый текст уходит в историю правок. Возвращает {id: {"edits": [...]}} для
        сообщений этого списка, у которых есть правки."""
        msgs = [m for m in msgs if m.get("id")]
        if not msgs:
            return {}
        chat = str(chat)
        ids = [int(m["id"]) for m in msgs]
        with self._lock:
            known = {r[0]: (r[1], r[2], r[3]) for r in self._query(
                f"SELECT id, text, edits, deleted FROM msgs WHERE chat=? AND id IN ({','.join('?' * len(ids))})",
                [chat, *ids])}
            self.db.execute("BEGIN")
            try:
                for m in msgs:
                    mid = int(m["id"])
                    old = known.get(mid)
                    if old is None:
                        self.db.execute(
                            "INSERT OR IGNORE INTO msgs (chat, id, t, out, who, sid, text, media, emoji, fwd, dur, ttl, "
                            "reply_to, fwd_name, chat_name) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (*self._row(chat, m, chat_name), chat_name))
                        continue
                    text = m.get("text") or ""
                    if text != old[0] and (text or not m.get("media")):
                        edits = _edits(old[1])
                        edits.append({"t": int(m.get("edit_t") or time.time()), "text": old[0]})
                        self.db.execute("UPDATE msgs SET text=?, edits=?, edited=? WHERE chat=? AND id=?",
                                        (text, json.dumps(edits[-20:], ensure_ascii=False),
                                         int(time.time()), chat, mid))
                        known[mid] = (text, json.dumps(edits), old[2])
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise
        return {mid: {"edits": _edits(v[1])} for mid, v in known.items() if v[1]}

    def edit(self, chat: str, m: dict, chat_name: str = "") -> dict | None:
        """Сообщение изменили. Возвращает {"id", "text", "edits"}, если текст правда поменялся."""
        before = self.get(chat, m["id"])
        res = self.add(chat, [m], chat_name)
        if before is None or (m.get("text") or "") == before["text"]:
            return None
        return {"id": int(m["id"]), "text": m.get("text") or "", "edits": res.get(int(m["id"]), {}).get("edits", [])}

    def delete(self, chat: str | None, ids: list[int]) -> list[dict]:
        """Сообщения удалили. chat=None — Telegram не сказал, из какого чата (лички и обычные группы).
        Возвращает удалённые сообщения, которые у нас были (с чатом), — чтобы показать их сразу."""
        ids = [int(i) for i in ids]
        if not ids:
            return []
        now = int(time.time())
        q = ",".join("?" * len(ids))
        with self._lock:
            if chat is not None and is_channel(chat):
                where, args = f"chat=? AND id IN ({q}) AND deleted=0", [str(chat), *ids]
            else:
                where, args = f"chat NOT LIKE '-100%' AND id IN ({q}) AND deleted=0", ids
            rows = self._rows(f"SELECT * FROM msgs WHERE {where}", args)
            if rows:
                self.db.execute(f"UPDATE msgs SET deleted=? WHERE {where}", [now, *args])
        for r in rows:
            r["deleted"] = now
        return rows

    def set_photo(self, chat: str, mid: int, mime: str, data: bytes) -> bool:
        """Сохраняет фото сообщения (чтобы его было видно, даже если сообщение удалят)."""
        if not data or len(data) > PHOTO_MAX:
            return False
        ext = ".png" if mime == "image/png" else ".webp" if mime == "image/webp" else ".jpg"
        name = f"{str(chat).replace('-', 'm')}_{int(mid)}{ext}"
        self.media_dir.mkdir(parents=True, exist_ok=True)
        (self.media_dir / name).write_bytes(data)
        with self._lock:
            self.db.execute("UPDATE msgs SET photo=? WHERE chat=? AND id=?", (name, str(chat), int(mid)))
        return True

    def photo(self, chat: str, mid: int) -> tuple[str, bytes] | None:
        row = self.get(chat, mid)
        if not row or not row["photo"]:
            return None
        p = self.media_dir / row["photo"]
        if not p.is_file() or p.parent != self.media_dir:
            return None
        mime = "image/png" if p.suffix == ".png" else "image/webp" if p.suffix == ".webp" else "image/jpeg"
        return mime, p.read_bytes()

    # ---- чтение ----

    def _query(self, sql: str, args) -> list[tuple]:
        return self.db.execute(sql, list(args)).fetchall()

    def _rows(self, sql: str, args) -> list[dict]:
        cur = self.db.execute(sql, list(args))
        names = [c[0] for c in cur.description]
        out = []
        for r in cur.fetchall():
            d = dict(zip(names, r))
            d["edits"] = _edits(d.get("edits"))
            d["out"] = bool(d["out"])
            d["fwd"] = bool(d["fwd"])
            out.append(d)
        return out

    def get(self, chat: str, mid: int) -> dict | None:
        with self._lock:
            rows = self._rows("SELECT * FROM msgs WHERE chat=? AND id=?", [str(chat), int(mid)])
        return rows[0] if rows else None

    def latest(self, chat: str, limit: int = 50) -> list[dict]:
        """Последние сохранённые сообщения чата (старые сверху) — окно показывает их, пока Telegram подключается."""
        with self._lock:
            return self._rows("SELECT * FROM msgs WHERE chat=? ORDER BY t DESC, id DESC LIMIT ?",
                              [str(chat), int(limit)])[::-1]

    def deleted_in(self, chat: str, since: int = 0, limit: int = 300) -> list[dict]:
        """Удалённые сообщения чата начиная с времени since — чтобы вставить их в переписку."""
        with self._lock:
            return self._rows("SELECT * FROM msgs WHERE chat=? AND deleted>0 AND t>=? ORDER BY t DESC, id DESC LIMIT ?",
                              [str(chat), int(since), int(limit)])[::-1]

    def recent(self, kind: str = "all", q: str = "", chat: str = "", limit: int = 300) -> list[dict]:
        """Удалённые и изменённые по всем чатам, свежие сверху. kind: all | deleted | edited."""
        where = ["(deleted>0 OR edited>0)" if kind == "all" else "deleted>0" if kind == "deleted" else "edited>0"]
        args: list = []
        if chat:
            where.append("chat=?")
            args.append(str(chat))
        if q.strip():
            where.append("(text LIKE ? OR edits LIKE ? OR who LIKE ? OR chat_name LIKE ?)")
            like = "%" + q.strip().replace("%", "").replace("_", "") + "%"
            args += [like] * 4
        with self._lock:
            return self._rows(f"SELECT * FROM msgs WHERE {' AND '.join(where)} "
                              "ORDER BY MAX(deleted, edited) DESC LIMIT ?", [*args, int(limit)])

    def search(self, q: str, chat: str = "", limit: int = 200) -> list[dict]:
        """Поиск по всему, что сохранено (и удалённое тоже)."""
        if not q.strip():
            return []
        like = "%" + q.strip().replace("%", "").replace("_", "") + "%"
        where, args = "(text LIKE ? OR edits LIKE ?)", [like, like]
        if chat:
            where += " AND chat=?"
            args.append(str(chat))
        with self._lock:
            return self._rows(f"SELECT * FROM msgs WHERE {where} ORDER BY t DESC LIMIT ?", [*args, int(limit)])

    def count_deleted(self, start: float, end: float) -> int:
        with self._lock:
            return self._query("SELECT COUNT(*) FROM msgs WHERE deleted>=? AND deleted<?", [int(start), int(end)])[0][0]

    def stats(self) -> dict:
        with self._lock:
            total, deleted, edited = self._query(
                "SELECT COUNT(*), SUM(deleted>0), SUM(edited>0) FROM msgs", [])[0]
        size = 0
        try:
            size = self.path.stat().st_size + sum(p.stat().st_size for p in self.media_dir.glob("*") if p.is_file())
        except OSError:
            pass
        return {"messages": total or 0, "deleted": deleted or 0, "edited": edited or 0, "bytes": size}

    # ---- уборка ----

    def forget(self, chat: str, mid: int) -> None:
        """Убрать сохранённое сообщение совсем (например, удалённое, которое больше не нужно видеть)."""
        row = self.get(chat, mid)
        with self._lock:
            self.db.execute("DELETE FROM msgs WHERE chat=? AND id=?", (str(chat), int(mid)))
        if row and row["photo"]:
            try:
                (self.media_dir / row["photo"]).unlink()
            except OSError:
                pass

    def known_edits(self, chat: str, ids: list) -> dict[int, dict]:
        """Правки уже сохранённых сообщений — только чтение (для чата, где сохранять выключили)."""
        ids = [int(i) for i in ids or [] if i]
        out: dict[int, dict] = {}
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            with self._lock:
                rows = self._query(f"SELECT id, edits FROM msgs WHERE chat=? AND edits!='' AND id IN "
                                   f"({','.join('?' * len(chunk))})", [str(chat), *chunk])
            for mid, raw in rows:
                if _edits(raw):
                    out[int(mid)] = {"edits": _edits(raw)}
        return out

    def clear_chat(self, chat: str) -> int:
        """Стереть всё сохранённое из одного чата (и его фото). Возвращает, сколько сообщений стёрто."""
        with self._lock:
            photos = [r[0] for r in self._query("SELECT photo FROM msgs WHERE chat=? AND photo!=''", [str(chat)])]
            n = self.db.execute("DELETE FROM msgs WHERE chat=?", (str(chat),)).rowcount
        for name in photos:
            try:
                (self.media_dir / name).unlink()
            except OSError:
                pass
        return n

    def prune(self, days: int) -> int:
        """Обычные сообщения старше days дней — удаляются (они есть в Telegram). Удалённые и изменённые
        остаются."""
        cutoff = int(time.time()) - int(days) * 86400
        with self._lock:
            photos = [r[0] for r in self._query(
                "SELECT photo FROM msgs WHERE t<? AND deleted=0 AND edited=0 AND photo!=''", [cutoff])]
            n = self.db.execute("DELETE FROM msgs WHERE t<? AND deleted=0 AND edited=0", (cutoff,)).rowcount
        for name in photos:
            try:
                (self.media_dir / name).unlink()
            except OSError:
                pass
        return n

    def clear(self) -> None:
        with self._lock:
            self.db.execute("DELETE FROM msgs")
        for p in self.media_dir.glob("*"):
            try:
                p.unlink()
            except OSError:
                pass


def _edits(raw) -> list[dict]:
    if isinstance(raw, list):
        return raw
    if not raw:
        return []
    try:
        v = json.loads(raw)
        return v if isinstance(v, list) else []
    except ValueError:
        return []
