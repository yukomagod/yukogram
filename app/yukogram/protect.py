"""Защита (Yukogram 2.3.0): что Yukogram помнит о проверках — пометки сообщений, журнал тревог, известные устройства."""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

log = logging.getLogger("yukogram")


class Protect:
    """Хранятся только итоги (без текста сообщений и без кодов входа).

    Запись на диск идёт в потоке таймера, поэтому данные меняются и записываются только под одним замком."""

    MARKS = 2000
    ALERTS = 300
    SAVE_DELAY = 2.0  # сек: запись на диск откладывается и объединяется — сообщения не ждут файл

    def __init__(self, path: Path) -> None:
        self.path = path
        from .config import load_json
        raw = load_json(path, {})
        raw = raw if isinstance(raw, dict) else {}
        self._marks: dict = raw.get("marks") if isinstance(raw.get("marks"), dict) else {}
        self._alerts: list = raw.get("alerts") if isinstance(raw.get("alerts"), list) else []
        self._devices: dict = raw.get("devices") if isinstance(raw.get("devices"), dict) else {}
        ai = raw.get("ai") if isinstance(raw.get("ai"), dict) else {}
        try:
            n = int(ai.get("n", 0) or 0)
        except (TypeError, ValueError):
            n = 0
        self._ai = {"day": str(ai.get("day", "")), "n": n}
        self._dirty = False
        self._timer: threading.Timer | None = None
        self._lock = threading.RLock()

    def save(self) -> None:
        """Что-то изменилось: записать не сразу, а через SAVE_DELAY (не чаще). flush() — записать сейчас."""
        with self._lock:
            self._dirty = True
            if self._timer is None:
                self._timer = threading.Timer(self.SAVE_DELAY, self.flush)
                self._timer.daemon = True
                self._timer.start()

    def flush(self) -> None:
        """Записать на диск, если есть что (при выходе из программы и в тестах)."""
        with self._lock:
            t, self._timer = self._timer, None
            if t is not None:
                t.cancel()
            if not self._dirty:
                return
            self._dirty = False
            self._write()

    def _write(self) -> None:
        from .config import save_json
        if len(self._marks) > self.MARKS:
            old = sorted(self._marks, key=lambda k: self._marks[k].get("t", 0))
            for k in old[:len(self._marks) - self.MARKS]:
                self._marks.pop(k, None)
        del self._alerts[:-self.ALERTS]
        try:
            save_json(self.path, {"marks": self._marks, "alerts": self._alerts, "devices": self._devices,
                                  "ai": self._ai})
        except Exception as e:  # noqa: BLE001 — запись не должна ронять ни таймер, ни выход из программы
            self._dirty = True  # не записалось — попробуем при следующем изменении или выходе
            log.warning("Защита: итоги проверок не записались на диск (%s)", type(e).__name__)

    # ---- пометки сообщений ----

    @staticmethod
    def _key(cid, mid) -> str:
        return f"{cid}:{mid}"

    def mark(self, cid, mid) -> dict | None:
        """Копия пометки (правки копии хранилище не меняют)."""
        with self._lock:
            m = self._marks.get(self._key(cid, mid))
            return {k: list(v) if isinstance(v, list) else v for k, v in m.items()} if isinstance(m, dict) else None

    def set_mark(self, cid, mid, data: dict) -> None:
        k = self._key(cid, mid)
        d = dict(data)
        d.setdefault("t", int(time.time()))
        with self._lock:
            if (self._marks.get(k) or {}).get("dismissed"):
                d["dismissed"] = True  # вердикт ИИ позже «Закрыть» плашку не возвращает
            self._marks[k] = d
            self.save()

    def dismiss(self, cid, mid) -> None:
        with self._lock:
            m = self._marks.setdefault(self._key(cid, mid), {"t": int(time.time())})
            if not m.get("dismissed"):
                m["dismissed"] = True
                self.save()

    # ---- журнал тревог ----

    def alert(self, kind: str, text: str, **data) -> dict:
        row = {"t": int(time.time()), "kind": kind, "text": text, **data}
        with self._lock:
            self._alerts.append(row)
            self.save()
        return dict(row)

    def alerts(self, n: int = 50) -> list[dict]:
        with self._lock:
            return [dict(r) for r in reversed(self._alerts[-n:])] if n > 0 else []

    # ---- устройства ----

    def devices(self) -> dict[str, dict]:
        return self._devices

    def see_device(self, h, info: dict | None = None) -> bool:
        """True — устройство раньше не встречалось."""
        h = str(h)
        with self._lock:
            new = h not in self._devices
            if new:
                self._devices[h] = {"first_seen": int(time.time()), "trusted": False, "info": dict(info or {})}
                self.save()
            elif info and self._devices[h].get("info") != info:
                self._devices[h]["info"] = dict(info)
                self.save()
        return new

    def trust(self, h, yes: bool = True) -> None:
        with self._lock:
            d = self._devices.get(str(h))
            if d is not None and d.get("trusted") != bool(yes):
                d["trusted"] = bool(yes)
                self.save()

    # ---- расход ИИ ----

    def ai_today(self) -> int:
        with self._lock:
            return self._ai["n"] if self._ai["day"] == time.strftime("%Y-%m-%d") else 0

    def ai_used(self) -> None:
        day = time.strftime("%Y-%m-%d")
        with self._lock:
            if self._ai["day"] != day:
                self._ai = {"day": day, "n": 0}
            self._ai["n"] += 1
            self.save()
