"""Защита (Yukogram 2.3.0): что Yukogram помнит о проверках — пометки сообщений, журнал тревог, известные устройства."""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

log = logging.getLogger("yukogram")
LOGIN_KINDS = ("device", "pending", "intruder")  # тревоги о входах: по ним окно показывает плашку «Новый вход»


def _int(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _t(entry) -> float:
    """Когда поставлена пометка (испорченное время — как очень старое)."""
    t = entry.get("t") if isinstance(entry, dict) else 0
    return t if isinstance(t, (int, float)) and not isinstance(t, bool) else 0


class Protect:
    """Хранятся только итоги (без текста сообщений и без кодов входа).

    Запись на диск идёт в потоке таймера: данные меняются и собираются для записи под одним замком, а сам
    файл пишется уже без него — пометки не ждут диск."""

    MARKS = 2000
    ALERTS = 300
    LOGIN_KEEP = 50  # сверх ALERTS: столько старых тревог о входах переживают обрезку журнала
    SAVE_DELAY = 2.0  # сек: запись на диск откладывается и объединяется — сообщения не ждут файл

    def __init__(self, path: Path) -> None:
        self.path = path
        from .config import load_json
        raw = load_json(path, {})
        raw = raw if isinstance(raw, dict) else {}

        def part(key, kind):
            v = raw.get(key)
            return v if isinstance(v, kind) else kind()
        # испорченные записи (не словари) пропускаем — иначе на них спотыкались бы и работа, и сохранение
        self._marks: dict = {str(k): v for k, v in part("marks", dict).items() if isinstance(v, dict)}
        self._alerts: list = [r for r in part("alerts", list) if isinstance(r, dict)]
        self._devices: dict = {str(k): v for k, v in part("devices", dict).items() if isinstance(v, dict)}
        ai = part("ai", dict)
        self._ai = {"day": str(ai.get("day", "")), "n": _int(ai.get("n")), "g": _int(ai.get("g"))}
        self._baseline = raw.get("baseline") is True  # нынешние устройства уже запомнены (полная сверка прошла)
        self._dirty = False
        self._timer: threading.Timer | None = None
        self._lock = threading.RLock()  # данные
        self._disk = threading.Lock()  # запись файла: по очереди (берётся раньше замка данных)

    def save(self) -> None:
        """Что-то изменилось: записать не сразу, а через SAVE_DELAY (не чаще). flush() — записать сейчас."""
        with self._lock:
            self._dirty = True
            if self._timer is None:
                self._timer = threading.Timer(self.SAVE_DELAY, self.flush)
                self._timer.daemon = True
                self._timer.start()

    def flush(self) -> None:
        """Записать на диск всё, что накопилось (при выходе из программы и в тестах).

        Замок записи берётся до чтения «грязного» признака: если запись уже идёт в потоке таймера, ждём её и потом
        смотрим, не осталось ли чего (изменение за время записи или повтор после сбоя). Пишем, пока есть что;
        сбой записи цикл прерывает — повторим при следующем изменении или выходе."""
        with self._disk:
            while True:
                with self._lock:
                    t, self._timer = self._timer, None
                    if t is not None:
                        t.cancel()
                    dirty, self._dirty = self._dirty, False
                if not dirty or not self._write():
                    return

    def _write(self) -> bool:
        """Одна запись (замок записи _disk уже взят вызывающим): под замком данных — лишнее выкинуть и собрать JSON, файл пишется
        уже без него. Сбой не роняет ни таймер, ни выход из программы. True — записалось."""
        from .config import atomic_write_text, safe_json
        with self._lock:
            try:
                if len(self._marks) > self.MARKS:
                    old = sorted(self._marks, key=lambda k: _t(self._marks[k]))
                    for k in old[:len(self._marks) - self.MARKS]:
                        self._marks.pop(k, None)
                if len(self._alerts) > self.ALERTS:
                    # тревоги о входах держим дольше: волна ссылок и разводов не вытесняет неотвеченное устройство
                    old = [r for r in self._alerts[:-self.ALERTS] if r.get("kind") in LOGIN_KINDS]
                    self._alerts[:] = old[-self.LOGIN_KEEP:] + self._alerts[-self.ALERTS:]
                # safe_json: одиночный суррогат (из ответа ИИ, странной ссылки) не мешает записи до конца сеанса
                text = safe_json({"marks": self._marks, "alerts": self._alerts, "devices": self._devices,
                                  "ai": self._ai, "baseline": self._baseline}, indent=1)
            except Exception as e:  # noqa: BLE001
                self._dirty = True
                log.warning("Защита: итоги проверок не собрались для записи (%s)", type(e).__name__)
                return False
        try:
            atomic_write_text(self.path, text)
        except Exception as e:  # noqa: BLE001
            with self._lock:
                self._dirty = True  # не записалось — попробуем при следующем изменении или выходе
            log.warning("Защита: итоги проверок не записались на диск (%s)", type(e).__name__)
            return False
        return True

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
            old = self._marks.get(k)
            if isinstance(old, dict) and old.get("dismissed"):
                d["dismissed"] = True  # вердикт ИИ позже «Закрыть» плашку не возвращает
            self._marks[k] = d
            self.save()

    def dismiss(self, cid, mid) -> None:
        k = self._key(cid, mid)
        with self._lock:
            m = self._marks.get(k)
            if not isinstance(m, dict):
                m = self._marks[k] = {"t": int(time.time())}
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

    def alerts(self, n: int = 50, kinds=None) -> list[dict]:
        """Последние n тревог, новые первыми; kinds — только эти виды (из всего журнала, а не из последних n)."""
        with self._lock:
            rows = self._alerts if kinds is None else [r for r in self._alerts if r.get("kind") in kinds]
            return [dict(r) for r in reversed(rows[-n:])] if n > 0 else []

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

    def baselined(self) -> bool:
        with self._lock:
            return self._baseline

    def set_baseline(self) -> None:
        with self._lock:
            if not self._baseline:
                self._baseline = True
                self.save()

    def flag_device(self, h, name: str) -> bool:
        """Ставит отметку на устройстве (например, «о нём уже тревожили»). True — поставлена только что."""
        with self._lock:
            d = self._devices.get(str(h))
            if d is None:
                d = self._devices[str(h)] = {"first_seen": int(time.time()), "trusted": False, "info": {}}
            if d.get(name):
                return False
            d[name] = True
            self.save()
            return True

    def device_flag(self, h, name: str) -> bool:
        with self._lock:
            return bool((self._devices.get(str(h)) or {}).get(name))

    def trust(self, h, yes: bool = True) -> None:
        with self._lock:
            d = self._devices.get(str(h))
            if d is not None and d.get("trusted") != bool(yes):
                d["trusted"] = bool(yes)
                self.save()

    # ---- расход ИИ ----

    def ai_today(self) -> int:
        """Сколько раз сегодня спрашивали Claude (всего)."""
        with self._lock:
            return self._ai["n"] if self._ai["day"] == time.strftime("%Y-%m-%d") else 0

    def ai_groups_today(self) -> int:
        """Из них — о сообщениях в группах."""
        with self._lock:
            return self._ai["g"] if self._ai["day"] == time.strftime("%Y-%m-%d") else 0

    def ai_used(self, group: bool = False) -> str:
        """Ещё одна проверка Claude. Возвращает день, на который она записана (для ai_refund)."""
        day = time.strftime("%Y-%m-%d")
        with self._lock:
            if self._ai["day"] != day:
                self._ai = {"day": day, "n": 0, "g": 0}
            self._ai["n"] += 1
            if group:
                self._ai["g"] += 1
            self.save()
        return day

    def ai_refund(self, day: str, group: bool = False) -> None:
        """Claude не ответил (сбой, нет Claude Code): попытка возвращается в потолок того дня, на который записана."""
        with self._lock:
            if self._ai["day"] != day:
                return  # день уже сменился — новый счёт не трогаем
            self._ai["n"] = max(0, self._ai["n"] - 1)
            if group:
                self._ai["g"] = max(0, self._ai["g"] - 1)
            self.save()
