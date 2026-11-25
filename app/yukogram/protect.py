"""Защита (Yukogram 2.3.0): что Yukogram помнит о проверках — пометки сообщений, журнал тревог, известные устройства."""
from __future__ import annotations

import time
from pathlib import Path


class Protect:
    """Хранятся только итоги (без текста сообщений и без кодов входа)."""

    MARKS = 2000
    ALERTS = 300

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

    def save(self) -> None:
        from .config import save_json
        if len(self._marks) > self.MARKS:
            old = sorted(self._marks, key=lambda k: self._marks[k].get("t", 0))
            for k in old[:len(self._marks) - self.MARKS]:
                self._marks.pop(k, None)
        del self._alerts[:-self.ALERTS]
        try:
            save_json(self.path, {"marks": self._marks, "alerts": self._alerts, "devices": self._devices,
                                  "ai": self._ai})
        except OSError:
            pass

    # ---- пометки сообщений ----

    @staticmethod
    def _key(cid, mid) -> str:
        return f"{cid}:{mid}"

    def mark(self, cid, mid) -> dict | None:
        return self._marks.get(self._key(cid, mid))

    def set_mark(self, cid, mid, data: dict) -> None:
        d = dict(data)
        d.setdefault("t", int(time.time()))
        self._marks[self._key(cid, mid)] = d
        self.save()

    def dismiss(self, cid, mid) -> None:
        m = self._marks.setdefault(self._key(cid, mid), {"t": int(time.time())})
        m["dismissed"] = True
        self.save()

    # ---- журнал тревог ----

    def alert(self, kind: str, text: str, **data) -> dict:
        row = {"t": int(time.time()), "kind": kind, "text": text, **data}
        self._alerts.append(row)
        self.save()
        return row

    def alerts(self, n: int = 50) -> list[dict]:
        return list(reversed(self._alerts[-n:])) if n > 0 else []

    # ---- устройства ----

    def devices(self) -> dict[str, dict]:
        return self._devices

    def see_device(self, h, info: dict | None = None) -> bool:
        """True — устройство раньше не встречалось."""
        h = str(h)
        new = h not in self._devices
        if new:
            self._devices[h] = {"first_seen": int(time.time()), "trusted": False, "info": dict(info or {})}
        elif info:
            self._devices[h]["info"] = dict(info)
        self.save()
        return new

    def trust(self, h, yes: bool = True) -> None:
        d = self._devices.get(str(h))
        if d is not None:
            d["trusted"] = bool(yes)
            self.save()

    # ---- расход ИИ ----

    def ai_today(self) -> int:
        return self._ai["n"] if self._ai["day"] == time.strftime("%Y-%m-%d") else 0

    def ai_used(self) -> None:
        day = time.strftime("%Y-%m-%d")
        if self._ai["day"] != day:
            self._ai = {"day": day, "n": 0}
        self._ai["n"] += 1
        self.save()
