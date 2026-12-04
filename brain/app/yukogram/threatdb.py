"""Что анализатор знает и чему научился — в одном файле sqlite (threats.db в папке данных).

- свежие базы abuse.ch: вредоносные файлы (MalwareBazaar, хэши из ThreatFox), адреса серверов (ThreatFox),
  вредоносные ссылки (URLhaus);
- выученное на своих файлах: хэши, отпечатки TLSH и imphash, Telegram-боты, вебхуки, адреса, «имя + размер»;
- кто уже присылал опасные файлы, отметки «Это вирус» / «Ложная тревога», ±реп, счёт по приметам.

У каждой выученной записи есть отчёт, из которого она выучена, — чтобы «Забыть» и «Ложная тревога» снимали ровно это.
Сюда не попадают ни файлы, ни сообщения — только хэши, адреса и короткие подписи (имя файла, вид угрозы).
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

from . import fuzzy

DAY = 86400
KEEP_SAMPLES = 180 * DAY     # MalwareBazaar
KEEP_SERVERS = 183 * DAY     # ThreatFox: пока адрес «жив» (у них — до 6 месяцев)
KEEP_LINKS = 30 * DAY        # URLhaus
MAX_SAMPLES = 400_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (sha256 TEXT PRIMARY KEY, family TEXT, ftype TEXT, fname TEXT, first_seen INTEGER,
    imphash TEXT, tlsh TEXT, tl INTEGER, source TEXT, added INTEGER);
CREATE INDEX IF NOT EXISTS samples_tl ON samples (tl);
CREATE INDEX IF NOT EXISTS samples_imp ON samples (imphash);
CREATE INDEX IF NOT EXISTS samples_added ON samples (added);
CREATE TABLE IF NOT EXISTS iocs (value TEXT PRIMARY KEY, kind TEXT, family TEXT, source TEXT, first_seen INTEGER,
    last_seen INTEGER, added INTEGER);
CREATE INDEX IF NOT EXISTS iocs_source ON iocs (source);
CREATE TABLE IF NOT EXISTS meta (source TEXT PRIMARY KEY, json TEXT);
CREATE TABLE IF NOT EXISTS learned (id INTEGER PRIMARY KEY AUTOINCREMENT, report_key TEXT, kind TEXT, value TEXT,
    strength TEXT, info TEXT, t INTEGER);
CREATE INDEX IF NOT EXISTS learned_kv ON learned (kind, value);
CREATE INDEX IF NOT EXISTS learned_key ON learned (report_key);
CREATE TABLE IF NOT EXISTS senders (id INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT, name TEXT, contact INTEGER,
    report_key TEXT, t INTEGER);
CREATE INDEX IF NOT EXISTS senders_entity ON senders (entity);
CREATE INDEX IF NOT EXISTS senders_key ON senders (report_key);
CREATE TABLE IF NOT EXISTS marks (sha256 TEXT PRIMARY KEY, mark TEXT, report_key TEXT, t INTEGER);
CREATE TABLE IF NOT EXISTS rep (entity TEXT PRIMARY KEY, kind TEXT, name TEXT, value INTEGER, t INTEGER);
CREATE TABLE IF NOT EXISTS rules (rule TEXT PRIMARY KEY, good INTEGER, bad INTEGER);
"""


def _chunks(values: list, n: int = 400):
    for i in range(0, len(values), n):
        yield values[i:i + n]


class ThreatDB:
    def __init__(self, path: Path | None) -> None:
        """path=None — только в памяти (если файл открыть не вышло): работает до перезапуска."""
        self.path = Path(path) if path else None
        self._lock = threading.RLock()
        if self.path is None:
            self._db = self._open(":memory:")
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._db = self._open(str(self.path))
        except sqlite3.DatabaseError:
            # файл испорчен — откладываем его в сторону и начинаем заново (базы скачаются снова)
            self._move_aside()
            try:
                self._db = self._open(str(self.path))
            except sqlite3.DatabaseError:
                self._db = self._open(":memory:")

    def _move_aside(self) -> None:
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(self.path) + suffix)
            if p.exists():
                try:
                    p.replace(p.with_name(p.name + ".bad"))
                except OSError:
                    try:
                        p.unlink()
                    except OSError:
                        pass

    @staticmethod
    def _open(target: str) -> sqlite3.Connection:
        db = sqlite3.connect(target, check_same_thread=False, timeout=30)
        try:
            db.row_factory = sqlite3.Row
            if target != ":memory:":
                db.execute("PRAGMA journal_mode=WAL")
                db.execute("PRAGMA synchronous=NORMAL")
            db.executescript(SCHEMA)
            db.commit()
        except sqlite3.DatabaseError:
            db.close()
            raise
        return db

    def close(self) -> None:
        with self._lock:
            try:
                self._db.close()
            except sqlite3.Error:
                pass

    def _all(self, sql: str, args=()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args).fetchall()]

    def _one(self, sql: str, args=()) -> dict | None:
        with self._lock:
            r = self._db.execute(sql, args).fetchone()
        return dict(r) if r else None

    # ------------------------------------------------------------------ свежие базы

    def add_samples(self, rows: list[dict], source: str) -> int:
        """Вредоносные файлы (хэш, семейство, тип, имя, когда найден, imphash, TLSH). Повтор — дополняет запись."""
        now = int(time.time())
        data = []
        for r in rows:
            sha = (r.get("sha256") or "").strip().lower()
            if len(sha) != 64:
                continue
            tl = (r.get("tlsh") or "").strip().upper()
            parts = fuzzy.tlsh_parts(tl) if tl else None
            data.append((sha, r.get("family") or "", r.get("ftype") or "", (r.get("fname") or "")[:200],
                         int(r.get("first_seen") or now), (r.get("imphash") or "").lower(), tl if parts else "",
                         parts[1] if parts else None, source, now))
        if not data:
            return 0
        with self._lock:
            self._db.executemany(
                """INSERT INTO samples (sha256, family, ftype, fname, first_seen, imphash, tlsh, tl, source, added)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(sha256) DO UPDATE SET
                     family = COALESCE(NULLIF(excluded.family, ''), family),
                     ftype = COALESCE(NULLIF(excluded.ftype, ''), ftype),
                     fname = COALESCE(NULLIF(excluded.fname, ''), fname),
                     imphash = COALESCE(NULLIF(excluded.imphash, ''), imphash),
                     tlsh = COALESCE(NULLIF(excluded.tlsh, ''), tlsh),
                     tl = COALESCE(excluded.tl, tl),
                     first_seen = MIN(first_seen, excluded.first_seen)""", data)
            self._db.commit()
        return len(data)

    def add_iocs(self, rows: list[dict], source: str) -> int:
        """Адреса злоумышленников: url, host (сайт), ipport. Повтор — продлевает «последний раз видели»."""
        now = int(time.time())
        data = []
        for r in rows:
            v = (r.get("value") or "").strip()
            kind = r.get("kind") or ""
            if not v or kind not in ("url", "host", "ipport"):
                continue
            if kind != "url":
                v = v.lower()
            first = int(r.get("first_seen") or now)
            data.append((v[:500], kind, r.get("family") or "", source, first, int(r.get("last_seen") or first), now))
        if not data:
            return 0
        with self._lock:
            self._db.executemany(
                """INSERT INTO iocs (value, kind, family, source, first_seen, last_seen, added) VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(value) DO UPDATE SET
                     family = COALESCE(NULLIF(excluded.family, ''), family),
                     last_seen = MAX(last_seen, excluded.last_seen),
                     first_seen = MIN(first_seen, excluded.first_seen)""", data)
            self._db.commit()
        return len(data)

    def prune(self, now: int | None = None) -> None:
        """Убрать устаревшее: MalwareBazaar — старше 180 дней, ThreatFox — не виденное 183 дня, URLhaus — старше 30."""
        now = int(now or time.time())
        with self._lock:
            self._db.execute("DELETE FROM samples WHERE first_seen < ?", (now - KEEP_SAMPLES,))
            self._db.execute("DELETE FROM iocs WHERE source != 'urlhaus' AND last_seen < ?", (now - KEEP_SERVERS,))
            self._db.execute("DELETE FROM iocs WHERE source = 'urlhaus' AND first_seen < ?", (now - KEEP_LINKS,))
            n = self._db.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
            if n > MAX_SAMPLES:
                self._db.execute("""DELETE FROM samples WHERE sha256 IN
                                    (SELECT sha256 FROM samples ORDER BY first_seen LIMIT ?)""", (n - MAX_SAMPLES,))
            self._db.commit()

    def sample(self, sha256: str) -> dict | None:
        return self._one("SELECT * FROM samples WHERE sha256 = ?", ((sha256 or "").lower(),))

    def similar(self, tlsh: str, max_dist: int = 60, since: int = 0) -> list[tuple[int, dict]]:
        """Самые похожие вредоносные файлы из базы по TLSH (до 5): [(расстояние, запись)], ближайшие первыми."""
        parts = fuzzy.tlsh_parts(tlsh)
        if parts is None:
            return []
        lv = parts[1]
        rows = self._all("SELECT * FROM samples WHERE tl BETWEEN ? AND ? AND tlsh != '' AND added >= ?",
                         (lv - 4, lv + 4, int(since)))
        out = []
        for r in rows:
            other = fuzzy.tlsh_parts(r["tlsh"])
            if other is None:
                continue
            d = fuzzy.parts_diff(parts, other)
            if d <= max_dist:
                out.append((d, r))
        out.sort(key=lambda x: x[0])
        return out[:5]

    def imphash_families(self, imp: str) -> list[str]:
        if not imp:
            return []
        return [r["family"] for r in self._all(
            "SELECT DISTINCT family FROM samples WHERE imphash = ? AND family != '' LIMIT 10", (imp.lower(),))]

    def ioc_hits(self, urls=(), hosts=(), ipports=(), since: int = 0) -> list[dict]:
        """Какие из адресов есть в базах (ссылки — целиком, сайты и IP:порт — как есть)."""
        out = []
        for kind, values in (("url", list(urls or [])), ("host", [h.lower() for h in hosts or []]),
                             ("ipport", [h.lower() for h in ipports or []])):
            for chunk in _chunks(list(dict.fromkeys(v for v in values if v))):
                marks = ",".join("?" * len(chunk))
                out += self._all(f"SELECT * FROM iocs WHERE kind = ? AND added >= ? AND value IN ({marks})",
                                 (kind, int(since), *chunk))
        return out

    # ------------------------------------------------------------------ служебное

    def set_meta(self, source: str, **fields) -> None:
        with self._lock:
            row = self._db.execute("SELECT json FROM meta WHERE source = ?", (source,)).fetchone()
            cur = json.loads(row[0]) if row else {}
            cur.update(fields)
            self._db.execute("INSERT OR REPLACE INTO meta (source, json) VALUES (?, ?)",
                             (source, json.dumps(cur, ensure_ascii=False)))
            self._db.commit()

    def meta(self) -> dict:
        return {r["source"]: json.loads(r["json"]) for r in self._all("SELECT source, json FROM meta")}

    def counts(self) -> dict:
        with self._lock:
            q = lambda sql: self._db.execute(sql).fetchone()[0]  # noqa: E731
            return {"samples": q("SELECT COUNT(*) FROM samples"),
                    "servers": q("SELECT COUNT(*) FROM iocs WHERE source != 'urlhaus'"),
                    "links": q("SELECT COUNT(*) FROM iocs WHERE source = 'urlhaus'"),
                    "learned": q("SELECT COUNT(DISTINCT report_key) FROM learned"),
                    "marks": q("SELECT COUNT(*) FROM marks"),
                    "rep": q("SELECT COUNT(*) FROM rep")}

    # ------------------------------------------------------------------ выученное

    def learn(self, report_key: str, items: list[tuple[str, str]], strength: str, info: dict) -> list[str]:
        """Запомнить приметы файла (kind, value): sha, tlsh, imphash, bot, webhook, url, host, name_size."""
        now = int(time.time())
        blob = json.dumps(info or {}, ensure_ascii=False)
        ids = []
        with self._lock:
            for kind, value in dict.fromkeys((k, v) for k, v in items if k and v):
                cur = self._db.execute("INSERT INTO learned (report_key, kind, value, strength, info, t) "
                                       "VALUES (?, ?, ?, ?, ?, ?)", (report_key, kind, str(value)[:500], strength, blob, now))
                ids.append(f"L{cur.lastrowid}")
            self._db.commit()
        return ids

    @staticmethod
    def _learned_row(r: dict) -> dict:
        r = dict(r)
        r["ev"] = f"L{r['id']}"
        try:
            r["info"] = json.loads(r.get("info") or "{}")
        except ValueError:
            r["info"] = {}
        return r

    def learned_matches(self, kind: str, values, exclude_key: str = "") -> list[dict]:
        vals = list(dict.fromkeys(str(v) for v in values or [] if v))
        out = []
        for chunk in _chunks(vals):
            marks = ",".join("?" * len(chunk))
            out += self._all(f"SELECT * FROM learned WHERE kind = ? AND report_key != ? AND value IN ({marks})",
                             (kind, exclude_key or "", *chunk))
        return [self._learned_row(r) for r in out]

    def learned_tlsh(self, exclude_key: str = "") -> list[dict]:
        return [self._learned_row(r) for r in self._all(
            "SELECT * FROM learned WHERE kind = 'tlsh' AND report_key != ?", (exclude_key or "",))]

    def learned_keys(self) -> set[str]:
        return {r["report_key"] for r in self._all("SELECT DISTINCT report_key FROM learned")}

    def learned_list(self, limit: int = 30) -> list[dict]:
        """Чему научился: по файлам, новые первыми."""
        rows = self._all("""SELECT report_key, MAX(t) AS t, MAX(info) AS info, MIN(strength) AS strength, COUNT(*) AS n
                            FROM learned GROUP BY report_key ORDER BY t DESC LIMIT ?""", (int(limit),))
        out = []
        for r in rows:
            try:
                info = json.loads(r["info"] or "{}")
            except ValueError:
                info = {}
            out.append({"key": r["report_key"], "t": int(info.get("t") or r["t"]), "strength": r["strength"], "items": r["n"],
                        "name": info.get("name", ""), "kind": info.get("kind", ""), "family": info.get("family", ""),
                        "sender": info.get("sender", ""), "chat": info.get("chat", "")})
        return out

    def forget(self, report_key: str) -> list[str]:
        """Забыть всё, что выучено из этого отчёта (и отметку «присылал вирус»). Возвращает снятые улики."""
        with self._lock:
            ids = [f"L{r[0]}" for r in self._db.execute("SELECT id FROM learned WHERE report_key = ?", (report_key,))]
            ids += [f"S{r[0]}" for r in self._db.execute("SELECT id FROM senders WHERE report_key = ?", (report_key,))]
            self._db.execute("DELETE FROM learned WHERE report_key = ?", (report_key,))
            self._db.execute("DELETE FROM senders WHERE report_key = ?", (report_key,))
            self._db.commit()
        return ids

    def reset_learned(self) -> list[str]:
        """Сбросить обучение: выученное, отметки отправителей, отметки файлов и счёт по приметам (±реп остаётся)."""
        with self._lock:
            ids = [f"L{r[0]}" for r in self._db.execute("SELECT id FROM learned")]
            ids += [f"S{r[0]}" for r in self._db.execute("SELECT id FROM senders")]
            ids += [f"M:{r[0]}" for r in self._db.execute("SELECT sha256 FROM marks")]
            for t in ("learned", "senders", "marks", "rules"):
                self._db.execute(f"DELETE FROM {t}")
            self._db.commit()
        return ids

    # ------------------------------------------------------------------ отправители, отметки, ±реп, приметы

    def flag_sender(self, entity: str, name: str, contact: bool, report_key: str, t: int) -> str:
        with self._lock:
            self._db.execute("DELETE FROM senders WHERE entity = ? AND report_key = ?", (entity, report_key))
            cur = self._db.execute("INSERT INTO senders (entity, name, contact, report_key, t) VALUES (?, ?, ?, ?, ?)",
                                   (entity, name or "", int(bool(contact)), report_key, int(t)))
            self._db.commit()
        return f"S{cur.lastrowid}"

    def sender_flags(self, entity: str, exclude_key: str = "", since: int = 0) -> list[dict]:
        if not entity:
            return []
        rows = self._all("SELECT * FROM senders WHERE entity = ? AND report_key != ? AND t >= ? ORDER BY t DESC",
                         (entity, exclude_key or "", int(since)))
        for r in rows:
            r["ev"] = f"S{r['id']}"
        return rows

    def set_mark(self, sha256: str, mark: str, report_key: str) -> None:
        sha = (sha256 or "").lower()
        if not sha:
            return
        with self._lock:
            if mark:
                self._db.execute("INSERT OR REPLACE INTO marks (sha256, mark, report_key, t) VALUES (?, ?, ?, ?)",
                                 (sha, mark, report_key, int(time.time())))
            else:
                self._db.execute("DELETE FROM marks WHERE sha256 = ?", (sha,))
            self._db.commit()

    def mark_of(self, sha256: str) -> dict | None:
        return self._one("SELECT * FROM marks WHERE sha256 = ?", ((sha256 or "").lower(),)) if sha256 else None

    def set_rep(self, entity: str, kind: str, name: str, value: int) -> None:
        if not entity:
            return
        with self._lock:
            if value:
                self._db.execute("INSERT OR REPLACE INTO rep (entity, kind, name, value, t) VALUES (?, ?, ?, ?, ?)",
                                 (entity, kind or "", name or "", 1 if value > 0 else -1, int(time.time())))
            else:
                self._db.execute("DELETE FROM rep WHERE entity = ?", (entity,))
            self._db.commit()

    def rep_of(self, entity: str) -> int:
        r = self._one("SELECT value FROM rep WHERE entity = ?", (entity,)) if entity else None
        return int(r["value"]) if r else 0

    def rep_list(self) -> list[dict]:
        return self._all("SELECT * FROM rep ORDER BY t DESC")

    def rule_count(self, rules, good: int = 0, bad: int = 0) -> None:
        """Счёт по приметам: верные срабатывания (это вирус) и ложные (ложная тревога)."""
        with self._lock:
            for rule in dict.fromkeys(r for r in rules or [] if r):
                self._db.execute("""INSERT INTO rules (rule, good, bad) VALUES (?, MAX(0, ?), MAX(0, ?))
                                    ON CONFLICT(rule) DO UPDATE SET good = MAX(0, good + ?), bad = MAX(0, bad + ?)""",
                                 (rule, good, bad, good, bad))
            self._db.commit()

    def tune(self) -> dict[str, float]:
        """Поправки весов: примета, которая сработала в двух и больше ложных тревогах, слабеет (но не ниже половины)."""
        out = {}
        for r in self._all("SELECT rule, good, bad FROM rules WHERE bad >= 2"):
            out[r["rule"]] = round(max(0.5, (1 + r["good"]) / (1 + r["good"] + r["bad"])), 3)
        return out
