"""Настройки, режимы ответа, настройки чатов, журнал и расходы.

Всё хранится в обычных JSON-файлах в папке данных Yukogram (см. paths.py) — она общая для всех версий.
"""
from __future__ import annotations

import contextlib
import copy
import datetime as dt
import json
import logging
import os
import re
import tempfile
import time
from collections import deque
from pathlib import Path

from . import secure
from .paths import data_dir

DATA_DIR = data_dir()
log = logging.getLogger("yukogram")


def data_path(*parts: str) -> Path:
    p = DATA_DIR.joinpath(*parts)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _replace(tmp: str, p: Path) -> None:
    for attempt in range(10):  # Windows: файл может быть ненадолго занят антивирусом или поиском
        try:
            os.replace(tmp, p)
            return
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.05 * (attempt + 1))


def atomic_write(p: Path, write, binary: bool = False) -> None:
    """Запись «всё или ничего»: временный файл рядом, сброс на диск, потом замена одним шагом.

    Если программа упадёт или выключится свет посреди записи, останется прежняя версия файла,
    а не обрывок. write(f) пишет содержимое в открытый временный файл.
    """
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=str(p.parent))
    try:
        with (os.fdopen(fd, "wb") if binary else os.fdopen(fd, "w", encoding="utf-8", newline="")) as f:
            write(f)
            f.flush()
            os.fsync(f.fileno())
        _replace(tmp, p)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def atomic_write_text(p: Path, text: str) -> None:
    atomic_write(p, lambda f: f.write(text))


def atomic_write_bytes(p: Path, data: bytes) -> None:
    atomic_write(p, lambda f: f.write(data), binary=True)


# Одиночный суррогат (половинка эмодзи из битого текста, странная ссылка, ответ ИИ) нельзя записать в UTF-8:
# в ответах окну, событиях и файлах он заменяется на «�», а не роняет запрос или запись
_LONE_SURROGATE = re.compile("[" + chr(0xD800) + "-" + chr(0xDFFF) + "]")


def no_surrogates(text: str) -> str:
    return _LONE_SURROGATE.sub("\N{REPLACEMENT CHARACTER}", text)


def safe_json(obj, **kw) -> str:
    """json.dumps (ensure_ascii=False), который всегда можно записать в UTF-8."""
    return no_surrogates(json.dumps(obj, ensure_ascii=False, **kw))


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
    atomic_write(p, lambda f: json.dump(data, f, ensure_ascii=False, indent=1))


class UserError(Exception):
    """Ошибка, которую можно показать пользователю как есть."""


# --------------------------------------------------------------------------
# Настройки
# --------------------------------------------------------------------------

# Когда Yukogram зовёт тебя, а не отвечает сам (это видит ИИ; список можно менять в настройках)
ESCALATE_TOPICS_DEFAULT = """деньги: долги, займы, переводы, оплата, цены
встречи, время, планы и обещания
здоровье, болезни, врачи
юридические вопросы, документы, договоры
сильные эмоции: слёзы, обида, ссора, горе, признания
просьбы о помощи"""

# Слова, при которых авто-режим никогда не отвечает сам — проверяются без ИИ, до отправки
ESCALATE_WORDS_DEFAULT = ("займ, занять, одолж, в долг, деньг, денег, перевед, перевести, скинь на карту, "
                          "номер карты, данные карты, cvv, cvc, пин-код, код из смс, код подтверждения, "
                          "парол, кредит")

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
    "see_photos": True,         # показывать ИИ фото из свежих сообщений собеседника
    "hear_voice": True,         # расшифровывать голосовые и кружки (средствами Telegram) и давать ИИ текст
    "see_videos": True,         # смотреть видео, гифки и кружки: кадры — ИИ, речь — расшифровкой
    "see_stickers": True,       # смотреть стикеры: ИИ видит саму картинку, а не только эмодзи
    "react_on": True,           # ставить реакции, если ты сам так делаешь
    "stickers_on": True,        # отвечать твоими стикерами
    # Авто
    "wait_typing": 8,           # сек ждать, пока собеседник допишет
    "auto_delay_min": 15,
    "auto_delay_max": 60,
    "auto_typing": True,
    "auto_mark_read": True,
    # Как Yukogram печатает — и в авто-ответах, и когда отправляешь из подсказок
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
    # Контроль и безопасность
    "escalate_topics": ESCALATE_TOPICS_DEFAULT,  # о чём ИИ всегда зовёт тебя
    "escalate_words": ESCALATE_WORDS_DEFAULT,    # слова, при которых авто не отвечает сам (проверка без ИИ)
    "daily_max_calls": 300,     # сколько запросов к ИИ в день Yukogram делает сам (0 — без лимита)
    "limit_guard": True,        # «Беречь лимит»: неделя Claude ≥ 95% — ИИ сам не работает до сброса (по кнопке — можно)
    "limit_warn_reset": "",     # когда обнулялась неделя, о 90% которой уже предупредили (метка времени)
    "limit_guard_reset": "",    # то же для записи в журнале о включённом «Беречь лимит»
    "journal_days": 30,         # сколько дней хранить журнал
    "journal_texts": True,      # хранить в журнале тексты сообщений (иначе — только что и почему)
    "backup_dir": "",           # куда ещё класть ежедневную копию стиля (папка OneDrive, флешка)
    # Прочее
    "owner_name": "",
    "seen_version": "",         # какую версию «Что нового» ты уже видел
    "notify": True,
    "sound": True,
    "theme": "system",          # system | light | dark
    # Своя копия переписки: удалённые и изменённые сообщения
    "archive_on": True,         # сохранять сообщения, чтобы видеть удалённые и как было до правки
    "archive_mode": "all",      # all — во всех чатах (кроме выключенных в самом чате) | only — только в выбранных
    "archive_photos": True,     # сохранять фото из личек (и исчезающие)
    "archive_days": 90,         # сколько дней хранить обычные сообщения (удалённые и изменённые — всегда)
    "notify_deleted": False,    # уведомлять, когда кто-то удалил сообщение
    # Оформление (как в Telegram, но настраивается больше)
    "ui_accent": "#3390ec",     # главный цвет
    "ui_wall": "doodle",        # фон чата: doodle | dawn | sea | mint | sunset | solid | image | none
    "ui_wall_color": "#c8d7c2", # цвет фона, если ui_wall = solid
    "ui_font": 15,              # размер текста сообщений
    "ui_radius": 16,            # скругление пузырей
    "ui_bubble": "tint",        # мои сообщения: tint (оттенок главного цвета) | green (как в Telegram) | solid
    "ui_compact": False,        # плотный список чатов
    "ui_avatars": True,         # настоящие фото профилей
    "ui_seconds": False,        # время сообщений с секундами
    "ui_media": True,           # фото, стикеры и обложки видео прямо в чате (картинками)
    "ui_scale": 100,            # масштаб интерфейса, %
    "ui_rail": True,            # папки слева
    "ui_motion": "full",        # анимации: full — все | light — лёгкие | off — без анимаций
    # Проверка присланных файлов: вирус, троян, стиллер — или безопасно
    "filecheck_auto": True,     # проверять присланные файлы сразу
    "filecheck_where": "groups",  # private — только лички | groups — лички и группы | all — и каналы
    "filecheck_max_mb": 50,     # файлы больше — только по началу и по имени
    "filecheck_notify": True,   # уведомлять, если прислали опасный файл
    "filecheck_defender": True, # проверять ещё и Защитником Windows
    "vt_key": "",               # ключ VirusTotal (по желанию): туда уходит только хэш файла
    "learn_feeds": True,        # раз в сутки брать свежие базы вирусов abuse.ch (нужен ключ)
    "abuse_key": "",            # личный ключ abuse.ch (auth.abuse.ch): только скачивание списков, файлы никуда не уходят
    # Защита: ссылки, вход в аккаунт, разводы в переписке
    "protect_links": True,      # проверять ссылки в сообщениях (на этом компьютере, без сети)
    "protect_account": True,    # следить за входами в аккаунт Telegram
    "protect_scam": True,       # антимошенник: правила в личках и группах
    "protect_scam_ai": True,    # подозрительное по правилам дочитывает Claude
    "protect_ai_daily": 30,     # не больше стольких проверок Claude в день (группам — половина)
    "service_chat_purged": False,  # служебный чат 777000 (коды входа) стёрт из своей копии переписки (один раз)
    "ui_enter": "suggest",      # Enter в поле: suggest — Yukogram сформулирует | send — отправить как есть
    # Как Premium, только локально
    "ghost": False,             # режим призрака
    "ghost_read": True,         #   …не отмечать прочитанным
    "ghost_typing": True,       #   …не показывать «печатает…»
    "ghost_offline": True,      #   …не появляться в сети
    "streamer": False,          # режим стримера: имена и тексты размыты, пока не наведёшь
    "filters": "",              # фильтры: слово или /регулярка/ — с новой строки
    "filters_skip": True,       # на скрытые фильтром сообщения Yukogram не отвечает
    # Обещания, сводка, стиль
    "promises_on": True,        # замечать обещания («завтра скину») и напоминать
    "digest_on": True,          # сводка за день — уведомлением
    "digest_time": "21:00",     # во сколько
    "digest_last": "",          # за какой день сводка уже была
    "auto_learn": True,         # раз в сутки докачивать новые сообщения выученных чатов
    "auto_learn_last": "",      # когда докачивали
    # Уведомления о сообщениях и тихие часы
    "msg_notify": "smart",      # off | smart (★, упоминания, ключевые слова) | all
    "notify_words": "",         # ключевые слова: сообщение с ними — уведомление (через запятую)
    "quiet_on": False,          # тихие часы
    "quiet_from": "23:00",
    "quiet_to": "08:00",
    "quiet_auto": False,        # в тихие часы чаты с подсказками — как «Авто»
    "quiet_last_morning": "",   # за какое утро «пока ты спал» уже было
    "keep_awake": "auto",       # не давать ПК засыпать: auto (пока есть чаты с «Авто») | always | off
}

SECRET_KEYS = ("anthropic_key", "openai_key", "tg_api_hash", "vt_key", "abuse_key")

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
    "daily_max_calls": (0, 100000),
    "journal_days": (1, 3650),
    "archive_days": (1, 3650),
    "ui_font": (12, 22),
    "ui_radius": (4, 24),
    "ui_scale": (80, 160),
    "filecheck_max_mb": (1, 200),
    "protect_ai_daily": (1, 200),
}

# Предельная длина текстовых настроек
TEXT_LIMITS = {"escalate_topics": 2000, "escalate_words": 2000, "backup_dir": 500, "filters": 2000,
               "notify_words": 500}

CHOICES = {
    "llm_provider": ("claude_code", "anthropic", "openai"),
    "cc_model": ("haiku", "sonnet", "opus"),
    "cc_profile_model": ("haiku", "sonnet", "opus"),
    "effort": ("auto", "low", "medium", "high", "xhigh", "max"),
    "profile_effort": ("auto", "low", "medium", "high", "xhigh", "max"),
    "theme": ("system", "light", "dark", "night"),
    "ui_wall": ("doodle", "dawn", "sea", "mint", "sunset", "solid", "image", "none"),
    "ui_bubble": ("tint", "green", "solid"),
    "ui_enter": ("suggest", "send"),
    "ui_motion": ("full", "light", "off"),
    "filecheck_where": ("private", "groups", "all"),
    "archive_mode": ("all", "only"),
    "msg_notify": ("off", "smart", "all"),
    "keep_awake": ("auto", "always", "off"),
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
    """Настройки. В памяти ключи лежат как есть, на диске (Windows) — зашифрованы DPAPI, см. secure.py."""

    def __init__(self) -> None:
        self.file = data_path("settings.json")
        saved = load_json(self.file, {})
        if not isinstance(saved, dict):
            saved = {}
        # Ключи, которые не расшифровались: файл перенесли с другого компьютера или из-под другого пользователя
        self.secret_errors: list[str] = []
        self._undecrypted: dict[str, str] = {}  # их не стираем с диска, пока не введут новые
        plain_on_disk = False
        for k in SECRET_KEYS:
            v = saved.get(k)
            if secure.is_protected(v):
                try:
                    saved[k] = secure.unprotect(v)
                except secure.SecureError as e:
                    log.warning("Не расшифровался %s из settings.json: %s", k, e)
                    saved[k] = ""
                    self.secret_errors.append(k)
                    self._undecrypted[k] = v
            elif isinstance(v, str) and v:
                plain_on_disk = True
        self.data = {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}
        dirty = False
        if saved and int(self.data.get("settings_rev") or 0) < 1:
            # 1.9.0: ИИ видит больше сообщений чата — старое значение по умолчанию (30) поднимаем
            if self.data.get("history_len") == 30:
                self.data["history_len"] = DEFAULTS["history_len"]
            self.data["settings_rev"] = 1
            dirty = True
        if plain_on_disk and secure.available():
            dirty = True  # до 1.10 ключи лежали открытым текстом — шифруем
        if dirty:
            self._save()

    def _save(self) -> None:
        disk = dict(self.data)
        for k in SECRET_KEYS:
            if disk.get(k):
                self._undecrypted.pop(k, None)
                if secure.available():
                    try:
                        disk[k] = secure.protect(disk[k])
                    except secure.SecureError as e:  # не вышло — сохраняем как раньше, но не теряем ключ
                        log.warning("Не получилось зашифровать %s: %s", k, e)
            elif k in self._undecrypted:
                disk[k] = self._undecrypted[k]
        save_json(self.file, disk)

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
                    if key in TEXT_LIMITS:
                        value = value[:TEXT_LIMITS[key]]
            except (TypeError, ValueError):
                raise UserError(f"Неверное значение для «{key}»")
            if key in CHOICES and value not in CHOICES[key]:
                raise UserError(f"Неверное значение для «{key}»")
            if key in ("ui_accent", "ui_wall_color") and not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                raise UserError("Цвет — в виде #3390ec")
            if key in ("digest_time", "quiet_from", "quiet_to") and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
                raise UserError("Время — в виде 21:00")
            if key == "backup_dir" and value and not os.path.isabs(os.path.expandvars(os.path.expanduser(value))):
                raise UserError("Для копии нужен полный путь к папке, например D:\\Копии или папка в OneDrive")
            self.data[key] = value
        if self.data["auto_delay_max"] < self.data["auto_delay_min"]:
            self.data["auto_delay_max"] = self.data["auto_delay_min"]
        self._save()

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
    {"id": "mend", "emoji": "🤝", "name": "Улучшение отношений",
     "prompt": "Цель — не выиграть разговор, а сделать отношения с собеседником теплее и крепче. Пойми, что "
               "собеседник сейчас чувствует и чего ждёт (смотри его карточку и последние сообщения), и ответь так, "
               "чтобы ему стало спокойнее и приятнее: признай его чувства и то, в чём он прав; если он обижен — без "
               "оправданий и «но» признай свою часть и скажи, что изменишь; вспомни, что для него важно; предложи "
               "шаг навстречу — созвониться, увидеться, помочь, — но конкретное время и обещания не назначай. "
               "Без лести, сюсюканья и громких клятв: искренне и тепло, в обычной манере владельца — та же длина "
               "сообщений, те же словечки."},
    # Режимы для споров (argue): Yukogram разбирает слабые места собеседника и никогда не отвечает сам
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

    # Удалённые и правки в этом чате: "" — как везде (по общему правилу), "on" — да, "off" — нет
    ARCHIVE_KEYS = ("keep_deleted", "keep_photos", "notify_deleted")

    def get(self, chat_id: str) -> dict:
        base = {"mode": "off", "tone": "me", "note": "", "name": "", "star": False, "keep_deleted": "",
                "keep_photos": "", "notify_deleted": ""}
        return {**base, **self.data.get(str(chat_id), {})}

    def set(self, chat_id: str, **changes) -> dict:
        cur = self.get(chat_id)
        if changes.get("mode") is not None and changes["mode"] not in MODES:
            raise UserError("Неизвестный режим чата")
        for k in ("mode", "tone", "note", "name"):
            if k in changes and changes[k] is not None:
                cur[k] = str(changes[k])[:1000]
        if changes.get("star") is not None:
            cur["star"] = bool(changes["star"]) and str(changes["star"]).lower() not in ("0", "false", "")
        for k in self.ARCHIVE_KEYS:
            if changes.get(k) is not None:
                v = str(changes[k])
                if v not in ("", "on", "off"):
                    raise UserError("Непонятное значение — нужно «как везде», «да» или «нет»")
                cur[k] = v
        self.data[str(chat_id)] = cur
        save_json(self.file, self.data)
        return cur

    def all(self) -> dict[str, dict]:
        return self.data


# --------------------------------------------------------------------------
# Журнал и расходы
# --------------------------------------------------------------------------

class Journal:
    """Что делал Yukogram: отправил, предложил, пропустил, ошибки — и почему.

    Каждая запись — JSON: время, что произошло, чат, текст, пояснение и подробности для разбора
    (режим чата, тон, кто собеседник, что сработало). Старше journal_days дней — удаляется,
    при journal_texts=False тексты сообщений не сохраняются вовсе.
    """

    MAX_LINES = 3000

    def __init__(self, settings=None) -> None:
        self.settings = settings
        self.file = data_path("journal.jsonl")
        self.recent: deque = deque(maxlen=600)
        self._pruned = ""
        self.prune()

    def reload(self) -> None:
        self.__init__(self.settings)

    def _days(self) -> int:
        return int(self.settings["journal_days"]) if self.settings else DEFAULTS["journal_days"]

    def _texts(self) -> bool:
        return bool(self.settings["journal_texts"]) if self.settings else True

    def prune(self, strip_texts: bool = False) -> None:
        """Убирает записи старше срока хранения (и тексты, если их больше не хранят)."""
        self._pruned = dt.date.today().isoformat()
        try:
            with open(self.file, encoding="utf-8") as f:
                lines = f.readlines()
        except FileNotFoundError:
            self.recent.clear()
            return
        except OSError:
            return
        border = time.time() - self._days() * 86400
        keep, changed = [], False
        for line in lines:
            try:
                e = json.loads(line)
            except ValueError:
                changed = True
                continue
            if not isinstance(e, dict) or float(e.get("t") or 0) < border:
                changed = True
                continue
            if (strip_texts or not self._texts()) and e.get("text"):
                e["text"] = ""
                changed = True
            keep.append(e)
        if len(keep) > self.MAX_LINES:  # не даём файлу расти бесконечно
            keep = keep[-self.MAX_LINES:]
            changed = True
        self.recent.clear()
        self.recent.extend(keep[-600:])
        if changed:
            try:
                atomic_write_text(self.file, "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in keep))
            except OSError:
                pass

    def add(self, kind: str, chat_id: str = "", chat: str = "", text: str = "", note: str = "", **meta) -> dict:
        if self._pruned != dt.date.today().isoformat():
            self.prune()
        entry = {"t": time.time(), "kind": kind, "chat_id": str(chat_id), "chat": chat,
                 "text": text[:2000] if self._texts() else "", "note": note[:500]}
        for k, v in meta.items():  # подробности: mode, tone, partner, trigger, model…
            if v is None or v == "":
                continue
            entry[k] = v if isinstance(v, (bool, int, float)) else str(v)[:200]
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
        if not isinstance(d.get("calls_days"), dict):
            d["calls_days"] = {}
        d["calls_days"][day] = int(d["calls_days"].get(day, 0)) + 1
        d["tokens_in"] = d.get("tokens_in", 0) + inp + cw + cr
        d["tokens_out"] = d.get("tokens_out", 0) + out
        for key in ("days", "calls_days"):
            if len(d[key]) > 120:
                for k in sorted(d[key])[:-90]:
                    d[key].pop(k, None)
        save_json(self.file, d)
        return cost

    def calls_today(self) -> int:
        days = self.data.get("calls_days")
        return int(days.get(dt.date.today().isoformat(), 0)) if isinstance(days, dict) else 0

    def summary(self) -> dict:
        today = dt.date.today().isoformat()
        month = today[:7]
        return {
            "today": round(self.data["days"].get(today, 0.0), 4),
            "month": round(sum(v for k, v in self.data["days"].items() if k.startswith(month)), 4),
            "total": round(self.data.get("total", 0.0), 4),
            "calls": self.data.get("calls", 0),
            "calls_today": self.calls_today(),
        }
