"""Настройки, режимы ответа, настройки чатов, журнал и расходы.

Всё хранится в обычных JSON-файлах в папке данных Двойника (см. paths.py) — она общая для всех версий.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import os
import time
from collections import deque
from pathlib import Path

from .paths import data_dir

APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = data_dir()


def data_path(*parts: str) -> Path:
    p = DATA_DIR.joinpath(*parts)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def load_json(p: Path, default):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return copy.deepcopy(default)
    except (OSError, ValueError):
        # Файл испорчен — откладываем его в сторону и начинаем с чистого листа
        try:
            p.rename(p.with_name(p.name + f".broken-{int(time.time())}"))
        except OSError:
            pass
        return copy.deepcopy(default)


def save_json(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


class UserError(Exception):
    """Ошибка, которую можно показать пользователю как есть."""


# --------------------------------------------------------------------------
# Настройки
# --------------------------------------------------------------------------

DEFAULTS: dict = {
    # Telegram (my.telegram.org → API development tools)
    "tg_api_id": "",
    "tg_api_hash": "",
    "tg_phone": "",
    # ИИ
    "llm_provider": "claude_code",      # claude_code (подписка) | anthropic (ключ API) | openai
    "cc_model": "haiku",                # Claude Code: модель для ответов
    "cc_profile_model": "sonnet",       # Claude Code: модель для портрета стиля
    "claude_path": "",                  # путь к claude, если не находится сам
    "effort": "low",                    # уровень усилий модели для ответов
    "profile_effort": "medium",         # уровень усилий для портрета стиля
    "anthropic_key": "",
    "model": "claude-haiku-5-5",         # для ответов
    "profile_model": "claude-sonnet-5-5",  # для разбора стиля (один раз)
    "openai_base": "",
    "openai_key": "",
    "openai_model": "",
    # Подсказки
    "variants": 3,
    "auto_suggest": True,       # сразу предлагать варианты на новое сообщение
    "history_len": 80,          # сколько последних сообщений чата видит ИИ (твоих и собеседников)
    "settings_rev": 0,          # версия настроек — для разовых обновлений старых значений
    "style_polish": True,       # подгонять точки/заглавные под твои привычки
    "consider_person": True,    # учитывать, какой человек собеседник (его карточку и то, как он пишет)
    # Авто
    "wait_typing": 8,           # сек ждать, пока собеседник допишет
    "auto_delay_min": 15,
    "auto_delay_max": 60,
    "auto_typing": True,
    "auto_mark_read": True,
    # Как Двойник печатает — и в авто-ответах, и когда отправляешь из подсказок
    "typing_speed": 15,         # символов в секунду, пока висит «печатает…»
    "typing_max": 8,            # сек — дольше одно сообщение не печатается
    "typing_gap": 1,            # сек паузы между сообщениями одной серии
    "send_typing": False,       # «печатает…» и при отправке из подсказок
    "send_delay_min": 0,        # пауза перед отправкой из подсказок (0 и 0 — сразу)
    "send_delay_max": 0,
    "auto_max_per_hour": 12,
    "auto_pause_on_manual": 20,  # мин тишины после того, как ты сам написал
    "auto_ask_if_unsure": True,
    "groups_only_mentions": True,
    "paused": False,            # общая пауза авто-ответов
    # Прочее
    "owner_name": "",
    "seen_version": "",         # какую версию «Что нового» ты уже видел
    "notify": True,
    "sound": True,
    "theme": "system",          # system | light | dark
}

SECRET_KEYS = ("anthropic_key", "openai_key", "tg_api_hash")

LIMITS = {
    "variants": (1, 5),
    "history_len": (6, 300),
    "wait_typing": (0, 120),
    "auto_delay_min": (0, 3600),
    "auto_delay_max": (0, 3600),
    "auto_max_per_hour": (1, 120),
    "auto_pause_on_manual": (0, 1440),
    "typing_speed": (1, 60),
    "typing_max": (1, 120),
    "typing_gap": (0, 60),
    "send_delay_min": (0, 3600),
    "send_delay_max": (0, 3600),
}

CHOICES = {
    "llm_provider": ("claude_code", "anthropic", "openai"),
    "cc_model": ("haiku", "sonnet", "opus"),
    "cc_profile_model": ("haiku", "sonnet", "opus"),
    "effort": ("auto", "low", "medium", "high", "xhigh", "max"),
    "profile_effort": ("auto", "low", "medium", "high", "xhigh", "max"),
    "theme": ("system", "light", "dark"),
}


def mask(secret: str) -> str:
    if not secret:
        return ""
    return "•" * 8 + secret[-4:]


def _to_bool(v) -> bool:
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes", "on", "да")
    return bool(v)


class Settings:
    def __init__(self) -> None:
        self.file = data_path("settings.json")
        saved = load_json(self.file, {})
        if not isinstance(saved, dict):
            saved = {}
        self.data = {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}
        if saved and int(self.data.get("settings_rev") or 0) < 1:
            # 1.9.0: ИИ видит больше сообщений чата — старое значение по умолчанию (30) поднимаем
            if self.data.get("history_len") == 30:
                self.data["history_len"] = DEFAULTS["history_len"]
            self.data["settings_rev"] = 1
            save_json(self.file, self.data)

    def reload(self) -> None:
        self.__init__()

    def __getitem__(self, key: str):
        return self.data.get(key, DEFAULTS.get(key))

    def get(self, key: str, default=None):
        return self.data.get(key, default)

    def update(self, changes: dict) -> None:
        for key, value in (changes or {}).items():
            if key not in DEFAULTS:
                continue
            base = DEFAULTS[key]
            if key in SECRET_KEYS and isinstance(value, str) and value.startswith("•"):
                continue  # пришла маска — значит, ключ не меняли
            try:
                if isinstance(base, bool):
                    value = _to_bool(value)
                elif isinstance(base, int):
                    value = int(float(value))
                    lo, hi = LIMITS.get(key, (-10**9, 10**9))
                    value = max(lo, min(hi, value))
                else:
                    value = str(value if value is not None else "").strip()
            except (TypeError, ValueError):
                raise UserError(f"Неверное значение для «{key}»")
            if key in CHOICES and value not in CHOICES[key]:
                raise UserError(f"Неверное значение для «{key}»")
            self.data[key] = value
        if self.data["auto_delay_max"] < self.data["auto_delay_min"]:
            self.data["auto_delay_max"] = self.data["auto_delay_min"]
        save_json(self.file, self.data)

    def public(self) -> dict:
        out = dict(self.data)
        for k in SECRET_KEYS:
            out[k] = mask(self.data.get(k, ""))
        return out


# --------------------------------------------------------------------------
# Режимы ответа («как отвечать»)
# --------------------------------------------------------------------------

DEFAULT_TONES = [
    {"id": "me", "emoji": "🎯", "name": "Как я",
     "prompt": "Ответь так, как он сам ответил бы в этой ситуации: та же длина, тот же настрой. "
               "Ничего не приукрашивай и не добавляй вежливости, которой у него нет."},
    {"id": "short", "emoji": "✂️", "name": "Коротко",
     "prompt": "Максимально коротко: одно сообщение, 1–6 слов, но в его манере."},
    {"id": "warm", "emoji": "🤗", "name": "Тепло",
     "prompt": "Дружелюбно и с интересом к собеседнику: прояви участие, можно задать встречный вопрос."},
    {"id": "fun", "emoji": "😂", "name": "С юмором",
     "prompt": "Отшутись или по-доброму подколи — в его чувстве юмора, без злости."},
    {"id": "serious", "emoji": "🧠", "name": "По делу",
     "prompt": "Серьёзно и конкретно: только суть, без шуток и лишних смайлов."},
    {"id": "polite", "emoji": "👔", "name": "Вежливо",
     "prompt": "Для работы и малознакомых людей: вежливо и грамотно, без мата и жаргона, "
               "но живым человеком, а не роботом."},
    {"id": "flirt", "emoji": "😏", "name": "Флирт",
     "prompt": "Лёгкий игривый флирт: уверенно, с намёком и юмором, без пошлости и давления."},
    {"id": "support", "emoji": "🫂", "name": "Поддержать",
     "prompt": "Собеседнику непросто: поддержи искренне и по-человечески, без шаблонных фраз "
               "и без советов, если о них не просили."},
    {"id": "exit", "emoji": "🚪", "name": "Слиться",
     "prompt": "Вежливо закончить разговор, отказаться или перенести — так, чтобы не обидеть "
               "и не оправдываться слишком много."},
    # Режимы для споров (argue): Двойник разбирает слабые места собеседника и никогда не отвечает сам
    {"id": "argue", "emoji": "⚔️", "name": "Переспорить", "argue": True,
     "prompt": "Это спор, и его нужно выиграть. Найди слабое место в словах собеседника — подмену темы, "
               "противоречие, преувеличение, отсутствие доводов — и ответь коротко и уверенно: сильный довод "
               "или встречный вопрос, на который неудобно отвечать. Без оправданий и без длинных простыней: "
               "спокойствие и точность сильнее крика."},
    {"id": "banter", "emoji": "🔥", "name": "Перепалка", "argue": True,
     "prompt": "Словесная перепалка: ответь остро и смешно — подкол, ирония, его же слова, развёрнутые против него. "
               "Быстро и коротко, в его манере и с его словечками. Цель — чтобы последнее слово осталось за ним "
               "и было смешно."},
]

# Режимы, которые были в версиях до 1.6: если пользователь удалил какой-то из них, назад не возвращаем
ORIGINAL_TONE_IDS = ("me", "short", "warm", "fun", "serious", "polite", "flirt", "support", "exit")
ARGUE_TONE_IDS = ("argue", "banter")


class Tones:
    def __init__(self) -> None:
        self.file = data_path("tones.json")
        self.known_file = data_path("tones-known.json")
        existed = self.file.exists()
        self.items: list[dict] = load_json(self.file, DEFAULT_TONES)
        if not isinstance(self.items, list) or not all(isinstance(t, dict) and t.get("id") for t in self.items):
            self.items = copy.deepcopy(DEFAULT_TONES)
        if not any(t.get("id") == "me" for t in self.items):
            self.items.insert(0, copy.deepcopy(DEFAULT_TONES[0]))
        # Новые стандартные режимы появляются у тех, кто обновился, — но только один раз
        known = load_json(self.known_file, None)
        if not isinstance(known, list):
            known = list(ORIGINAL_TONE_IDS) if existed else []
        have = {t["id"] for t in self.items}
        added = [copy.deepcopy(t) for t in DEFAULT_TONES if t["id"] not in known and t["id"] not in have]
        self.items.extend(added)
        for t in self.items:
            if t["id"] in ARGUE_TONE_IDS:
                t["argue"] = True
        if added:
            save_json(self.file, self.items)
        all_known = sorted(set(known) | {t["id"] for t in DEFAULT_TONES})
        if all_known != sorted(set(known)) or not self.known_file.exists():
            save_json(self.known_file, all_known)

    def reload(self) -> None:
        self.__init__()

    def list(self) -> list[dict]:
        return self.items

    def get(self, tone_id: str | None) -> dict:
        for t in self.items:
            if t["id"] == tone_id:
                return t
        return next(t for t in self.items if t["id"] == "me")

    def upsert(self, tone: dict) -> dict:
        name = str(tone.get("name", "")).strip()[:40]
        prompt = str(tone.get("prompt", "")).strip()[:1500]
        emoji = str(tone.get("emoji", "")).strip()[:4] or "💬"
        if not name or not prompt:
            raise UserError("У режима должны быть название и описание")
        tid = str(tone.get("id") or "").strip()
        argue = _to_bool(tone["argue"]) if "argue" in tone else None
        for t in self.items:
            if t["id"] == tid:
                t.update(name=name, prompt=prompt, emoji=emoji)
                if argue is not None and tid != "me":
                    t["argue"] = argue
                break
        else:
            tid = f"c{int(time.time() * 1000)}"
            self.items.append({"id": tid, "emoji": emoji, "name": name, "prompt": prompt, "argue": bool(argue)})
        save_json(self.file, self.items)
        return self.get(tid)

    def delete(self, tone_id: str) -> None:
        if tone_id == "me":
            raise UserError("Режим «Как я» нужен всегда — его можно только отредактировать")
        self.items = [t for t in self.items if t["id"] != tone_id]
        save_json(self.file, self.items)

    def reset(self) -> None:
        self.items = copy.deepcopy(DEFAULT_TONES)
        save_json(self.file, self.items)


# --------------------------------------------------------------------------
# Настройки отдельных чатов
# --------------------------------------------------------------------------

MODES = ("off", "suggest", "auto")


class Chats:
    def __init__(self) -> None:
        self.file = data_path("chats.json")
        self.data: dict[str, dict] = load_json(self.file, {})
        if not isinstance(self.data, dict):
            self.data = {}

    def reload(self) -> None:
        self.__init__()

    def get(self, chat_id: str) -> dict:
        base = {"mode": "off", "tone": "me", "note": "", "name": ""}
        return {**base, **self.data.get(str(chat_id), {})}

    def set(self, chat_id: str, **changes) -> dict:
        cur = self.get(chat_id)
        if changes.get("mode") is not None and changes["mode"] not in MODES:
            raise UserError("Неизвестный режим чата")
        for k in ("mode", "tone", "note", "name"):
            if k in changes and changes[k] is not None:
                cur[k] = str(changes[k])[:1000]
        self.data[str(chat_id)] = cur
        save_json(self.file, self.data)
        return cur

    def all(self) -> dict[str, dict]:
        return self.data


# --------------------------------------------------------------------------
# Журнал и расходы
# --------------------------------------------------------------------------

class Journal:
    """Что делал Двойник: отправил, предложил, пропустил, ошибки."""

    def __init__(self) -> None:
        self.file = data_path("journal.jsonl")
        self.recent: deque = deque(maxlen=600)
        try:
            with open(self.file, encoding="utf-8") as f:
                lines = f.readlines()
            for line in lines[-600:]:
                try:
                    self.recent.append(json.loads(line))
                except ValueError:
                    pass
            if len(lines) > 5000:  # не даём файлу расти бесконечно
                with open(self.file, "w", encoding="utf-8") as f:
                    f.writelines(lines[-3000:])
        except FileNotFoundError:
            pass

    def reload(self) -> None:
        self.__init__()

    def add(self, kind: str, chat_id: str = "", chat: str = "", text: str = "", note: str = "") -> dict:
        entry = {"t": time.time(), "kind": kind, "chat_id": str(chat_id), "chat": chat,
                 "text": text[:2000], "note": note[:500]}
        self.recent.append(entry)
        try:
            with open(self.file, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            pass
        return entry

    def list(self, limit: int = 300) -> list[dict]:
        return list(self.recent)[-limit:][::-1]


# Цены за 1 млн токенов, $ (вход, выход, запись в кэш, чтение из кэша)
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50, 0.125, 0.01),
    "claude-sonnet-5-5": (2.0, 10.0, 2.5, 0.10),
    "claude-opus-5-5": (4.0, 20.0, 5.0, 0.20),
    "claude-fable-5-1": (10.0, 50.0, 12.5, 0.25),
}


class Usage:
    def __init__(self) -> None:
        self.file = data_path("usage.json")
        self.data = load_json(self.file, {"total": 0.0, "days": {}, "calls": 0,
                                          "tokens_in": 0, "tokens_out": 0})
        if not isinstance(self.data, dict) or not isinstance(self.data.get("days"), dict):
            self.data = {"total": 0.0, "days": {}, "calls": 0, "tokens_in": 0, "tokens_out": 0}

    def reload(self) -> None:
        self.__init__()

    def add(self, model: str, usage: dict) -> float:
        inp = int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
        out = int(usage.get("output_tokens") or usage.get("completion_tokens") or 0)
        cw = int(usage.get("cache_creation_input_tokens") or 0)
        cr = int(usage.get("cache_read_input_tokens") or 0)
        p = PRICES.get(model)
        cost = 0.0
        if p:
            cost = (inp * p[0] + out * p[1] + cw * p[2] + cr * p[3]) / 1_000_000
        day = dt.date.today().isoformat()
        d = self.data
        d["total"] = round(d.get("total", 0) + cost, 6)
        d["days"][day] = round(d["days"].get(day, 0) + cost, 6)
        d["calls"] = d.get("calls", 0) + 1
        d["tokens_in"] = d.get("tokens_in", 0) + inp + cw + cr
        d["tokens_out"] = d.get("tokens_out", 0) + out
        if len(d["days"]) > 120:
            for k in sorted(d["days"])[:-90]:
                d["days"].pop(k, None)
        save_json(self.file, d)
        return cost

    def summary(self) -> dict:
        today = dt.date.today().isoformat()
        month = today[:7]
        return {
            "today": round(self.data["days"].get(today, 0.0), 4),
            "month": round(sum(v for k, v in self.data["days"].items() if k.startswith(month)), 4),
            "total": round(self.data.get("total", 0.0), 4),
            "calls": self.data.get("calls", 0),
        }
