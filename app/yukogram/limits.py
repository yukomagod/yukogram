"""Сколько осталось лимитов ИИ на автоответы.

Подписка Claude (через Claude Code): после каждого ответа Claude Code сообщает, какая доля израсходована
в окнах «5 часов» и «неделя» и когда они обнулятся (событие rate_limit_event в потоке stream-json).
Отдельно запрашивать ничего не нужно — данные приходят вместе с обычными ответами.

Claude API и OpenAI-совместимые сервисы присылают остаток в заголовках каждого ответа
(сколько запросов и токенов ещё можно в текущую минуту). OpenRouter и DeepSeek по ключу говорят, сколько
денег осталось на счету. Модель на этом компьютере (Ollama, LM Studio) — без лимитов.

Из того, как растёт расход от ответа к ответу, считаем, на сколько примерно ответов хватит остатка.
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable, Mapping

from .config import load_json, save_json

WINDOWS = {  # окно → как назвать его по-русски
    "five_hour": "5 часов",
    "seven_day": "Неделя",
    "seven_day_opus": "Неделя · Opus",
    "seven_day_sonnet": "Неделя · Sonnet",
    "seven_day_overage_included": "Неделя · с доплатой",
    "overage": "Доплата",
}
ORDER = list(WINDOWS)
POINTS = 60           # сколько последних замеров держим для оценки «на сколько ответов хватит»
MIN_SPAN = 4          # оценка — не меньше чем по стольким ответам…
MIN_RISE = 0.02       # …и когда расход вырос хотя бы на 2 процентных пункта
MANY = 1000           # «хватит надолго» — больше стольких ответов
BALANCE_EVERY = 300   # остаток денег на счету спрашиваем не чаще раза в 5 минут
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1", "0.0.0.0", "[::1]")


def _num(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None  # NaN — не число


def parse_duration(v: str) -> float | None:
    """Через сколько секунд обнулится: «6m0s», «1h2m3.5s», «20ms», «59» (секунды)."""
    v = (v or "").strip()
    if not v:
        return None
    x = _num(v)
    if x is not None:
        return x
    total, found = 0.0, False
    for amount, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(ms|h|m|s)", v):
        found = True
        total += float(amount) * {"h": 3600, "m": 60, "s": 1, "ms": 0.001}[unit]
    return total if found else None


def parse_reset(v: str, now: float | None = None) -> float | None:
    """Когда обнулится (unix-время): дата RFC 3339 (Claude API) или длительность (OpenAI и похожие)."""
    v = (v or "").strip()
    if not v:
        return None
    now = time.time() if now is None else now
    if re.match(r"^\d{4}-\d{2}-\d{2}T", v):
        import datetime as dt
        try:
            return dt.datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    d = parse_duration(v)
    return now + d if d is not None else None


def is_local(base: str) -> bool:
    try:
        host = (urllib.parse.urlparse(base).hostname or "").lower()
    except ValueError:
        return False
    return host in LOCAL_HOSTS or host.endswith(".local") or host.startswith("192.168.") or host.startswith("10.")


class Limits:
    """Последние известные лимиты по каждому способу подключения ИИ. Можно звать из любого потока."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.lock = threading.Lock()
        raw = load_json(path, {})
        self.data: dict = raw if isinstance(raw, dict) else {}
        self.listener: Callable[[], None] | None = None  # «лимиты обновились» — показать в интерфейсе
        self._balance_t: dict[str, float] = {}

    def _changed(self) -> None:
        try:
            save_json(self.path, self.data)
        except OSError:
            pass
        if self.listener:
            try:
                self.listener()
            except Exception:  # интерфейс не должен ронять ответы
                pass

    # ---------------------------------------------------------------- подписка Claude (Claude Code)

    def claude_code(self, info: dict, now: float | None = None) -> None:
        """rate_limit_info из потока Claude Code: статус, окна 5 часов / неделя, доплата."""
        if not isinstance(info, dict):
            return
        now = time.time() if now is None else now
        windows: dict[str, dict] = {}
        uw = info.get("unifiedWindows")
        if isinstance(uw, dict):
            for wid, w in uw.items():
                if isinstance(w, dict) and _num(w.get("utilization")) is not None:
                    windows[wid] = {"used": _num(w["utilization"]), "resets": _num(w.get("resetsAt"))}
        top = info.get("rateLimitType")
        if top and top not in windows and _num(info.get("utilization")) is not None:
            windows[top] = {"used": _num(info["utilization"]), "resets": _num(info.get("resetsAt"))}
        with self.lock:
            cc = self.data.setdefault("claude_code", {})
            calls = int(cc.get("calls") or 0) + 1
            est = cc.get("est") if isinstance(cc.get("est"), dict) else {}
            for wid, w in windows.items():
                e = est.get(wid) if isinstance(est.get(wid), dict) else {}
                pts = e.get("points") if isinstance(e.get("points"), list) else []
                # новое окно (обнулилось) или расход вдруг стал меньше — считаем заново
                if e.get("resets") != w["resets"] or (pts and w["used"] < pts[-1][1] - 1e-9):
                    pts = []
                pts.append([calls, w["used"]])
                est[wid] = {"resets": w["resets"], "points": pts[-POINTS:]}
            for wid in list(est):
                if wid not in windows and (est[wid].get("resets") or 0) < now:
                    est.pop(wid)  # окно давно обнулилось и больше не приходит
            cc.update({
                "t": now, "calls": calls, "status": str(info.get("status") or ""),
                "limiting": str(top or ""), "resets": _num(info.get("resetsAt")),
                "windows": windows, "est": est,
                "overage": {"status": str(info.get("overageStatus") or ""),
                            "reason": str(info.get("overageDisabledReason") or ""),
                            "using": bool(info.get("isUsingOverage") or info.get("overageInUse")),
                            "resets": _num(info.get("overageResetsAt"))},
                "warn_at": _num(info.get("surpassedThreshold")),
            })
        self._changed()

    @staticmethod
    def per_reply(points: list) -> tuple[float | None, bool]:
        """Сколько окна в среднем уходит на один ответ (доля) и «почти не тратится» (True — хватит надолго)."""
        if len(points) < 2:
            return None, False
        span = points[-1][0] - points[0][0]
        rise = points[-1][1] - points[0][1]
        if span >= MIN_SPAN and rise >= MIN_RISE:
            return rise / span, False
        if span >= 25 and rise < 0.01:
            return None, True  # 25 ответов, а расход не сдвинулся и на процент
        return None, False

    # ---------------------------------------------------------------- Claude API и OpenAI-совместимые

    def headers(self, provider: str, headers: Mapping[str, str], now: float | None = None) -> None:
        """Остаток запросов и токенов из заголовков ответа сервиса ИИ."""
        now = time.time() if now is None else now
        h = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
        counters = []
        if provider == "anthropic":
            kinds = [("requests", "Запросы"), ("tokens", "Токены"), ("input-tokens", "Токены на входе"),
                     ("output-tokens", "Токены на выходе")]
            for kind, name in kinds:
                lim, rem = _num(h.get(f"anthropic-ratelimit-{kind}-limit")), _num(h.get(f"anthropic-ratelimit-{kind}-remaining"))
                if lim and rem is not None:
                    counters.append({"id": kind, "name": name, "limit": lim, "left": rem,
                                     "resets": parse_reset(h.get(f"anthropic-ratelimit-{kind}-reset", ""), now)})
        else:
            for kind, name in (("requests", "Запросы"), ("tokens", "Токены")):
                lim, rem = _num(h.get(f"x-ratelimit-limit-{kind}")), _num(h.get(f"x-ratelimit-remaining-{kind}"))
                if lim and rem is not None:
                    counters.append({"id": kind, "name": name, "limit": lim, "left": rem,
                                     "resets": parse_reset(h.get(f"x-ratelimit-reset-{kind}", ""), now)})
        if not counters:
            return
        with self.lock:
            slot = self.data.setdefault(provider, {})
            slot.update({"t": now, "counters": counters, "calls": int(slot.get("calls") or 0) + 1})
        self._changed()

    def set_balance(self, provider: str, left: float, currency: str, total: float | None = None) -> None:
        with self.lock:
            slot = self.data.setdefault(provider, {})
            slot["balance"] = {"left": round(left, 4), "currency": currency, "total": total, "t": time.time()}
        self._changed()

    def balance_due(self, provider: str) -> bool:
        last = self._balance_t.get(provider, 0.0)
        if time.time() - last < BALANCE_EVERY:
            return False
        self._balance_t[provider] = time.time()
        return True

    # ---------------------------------------------------------------- для интерфейса

    def snapshot(self, settings, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        prov = settings["llm_provider"]
        if prov == "openai" and is_local(settings["openai_base"] or ""):
            return {"provider": prov, "kind": "local", "updated": None}
        with self.lock:
            slot = json.loads(json.dumps(self.data.get(prov) or {}))
        out: dict = {"provider": prov, "kind": "subscription" if prov == "claude_code" else "api",
                     "updated": slot.get("t")}
        if prov == "claude_code":
            wins, best = [], None
            for wid in sorted(slot.get("windows") or {}, key=lambda w: ORDER.index(w) if w in ORDER else 99):
                w = slot["windows"][wid]
                resets = w.get("resets")
                used = w.get("used") or 0.0
                if resets and resets < now:
                    used = 0.0  # окно уже обнулилось, а свежих данных ещё не было
                per, many = self.per_reply(((slot.get("est") or {}).get(wid) or {}).get("points") or [])
                left = None
                if per and resets and resets > now:
                    left = max(0, int(round((1 - used) / per, 3)))  # округление убирает погрешность дробей
                item = {"id": wid, "name": WINDOWS.get(wid, wid), "used": round(used, 4), "resets": resets,
                        "replies_left": left, "many": many or (left is not None and left > MANY)}
                wins.append(item)
                if left is not None and (best is None or left < best):
                    best = left
            status = slot.get("status") or ""
            if status == "rejected" and (slot.get("resets") or 0) < now:
                status = "allowed"  # лимит уже обнулился
            main = slot.get("limiting") if any(w["id"] == slot.get("limiting") for w in wins) else None
            if not main and wins:
                main = max(wins, key=lambda w: w["used"])["id"]
            out.update({"status": status, "windows": wins, "main": main,
                        "replies_left": best, "many": bool(wins) and best is None and all(w["many"] for w in wins),
                        "overage": slot.get("overage") or {}, "resets": slot.get("resets")})
        else:
            counters = []
            for c in slot.get("counters") or []:
                c = dict(c)
                if c.get("resets") and c["resets"] < now:
                    c["left"] = c["limit"]  # минута прошла — снова полный запас
                counters.append(c)
            out.update({"counters": counters, "balance": slot.get("balance")})
        return out


# ------------------------------------------------------------------------ остаток денег на счету

def _get_json(url: str, key: str, timeout: int = 15) -> dict | None:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "User-Agent": "Yukogram"})
    try:
        from .llm import _CTX
        with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
            data = json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def fetch_balance(base: str, key: str) -> tuple[float, str, float | None] | None:
    """Сколько денег осталось у OpenRouter или DeepSeek: (остаток, валюта, всего). None — сервис так не умеет."""
    if not key:
        return None
    host = (urllib.parse.urlparse(base).hostname or "").lower()
    if host.endswith("openrouter.ai"):
        root = base.rstrip("/")
        d = (_get_json(root + "/credits", key) or {}).get("data") or {}
        total, used = _num(d.get("total_credits")), _num(d.get("total_usage"))
        if total is not None and used is not None:
            return max(0.0, total - used), "USD", total
        d = (_get_json(root + "/key", key) or {}).get("data") or {}
        left = _num(d.get("limit_remaining"))
        return (left, "USD", _num(d.get("limit"))) if left is not None else None
    if host.endswith("deepseek.com"):
        d = _get_json("https://api.deepseek.com/user/balance", key) or {}
        infos = d.get("balance_infos") or []
        if infos and isinstance(infos[0], dict):
            left = _num(infos[0].get("total_balance"))
            if left is not None:
                return left, str(infos[0].get("currency") or ""), None
    return None
