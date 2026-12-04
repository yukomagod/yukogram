"""Подключение к Telegram через Telethon — твой аккаунт, как ещё одно устройство.

Сессия хранится в data/telegram.session. Это доступ к аккаунту — никому не отдавай этот файл.
"""
from __future__ import annotations

import asyncio
import inspect
import contextlib
import datetime as dt
import logging
import platform
import random
import re
import time

from . import exports
from .config import UserError, data_path
from .reacts import sticker_emoji
from .style import media_label

log = logging.getLogger("yukogram.tg")

SERVICE_CHAT = 777000  # служебный чат «Telegram», откуда приходят коды входа — его не трогаем никогда
# Окно уже показывает чаты (из снимка), а Telegram ещё подключается — что сказать на действие, которому он нужен
# (решили мы: сказать сразу, а не держать отправку до подключения — набранный текст остаётся в поле)
CONNECTING_TEXT = "Telegram ещё подключается — подожди несколько секунд"
NOT_CONNECTED_TEXT = "Сначала подключи Telegram в настройках"


def not_ready_text(state: str, error: str = "") -> str:
    """Почему сейчас нельзя то, для чего нужен Telegram: подключается, нет связи (её текст) или не подключён."""
    if state == "connecting":
        return CONNECTING_TEXT
    if state == "error":
        return error or "Нет связи с Telegram — Yukogram подключится сам, как только сможет"
    return NOT_CONNECTED_TEXT


def _telethon_client():
    from telethon import TelegramClient
    return TelegramClient


def is_link_preview(m) -> bool:
    """У сообщения не вложение, а превью ссылки (картинка и иногда видео — то, что Telegram взял по ссылке).
    Это не то, что прислал человек, и по ссылкам Yukogram не ходит: такое не смотрим и не качаем."""
    return type(getattr(m, "media", None)).__name__ == "MessageMediaWebPage"


def media_kind(m) -> tuple[str, str]:
    if is_link_preview(m):
        return "", ""  # текст со ссылкой; превью ссылки — не вложение
    if getattr(m, "sticker", None):
        emoji = ""
        try:
            emoji = (m.file.emoji or "") if m.file else ""
        except Exception:
            pass
        return "sticker", emoji[:2]
    for attr, kind in (("video_note", "videonote"), ("voice", "voice"), ("gif", "gif"), ("video", "video"),
                       ("photo", "photo"), ("audio", "audio"), ("poll", "poll"), ("geo", "geo"),
                       ("contact", "contact"), ("dice", "dice"), ("document", "file")):
        if getattr(m, attr, None):
            if kind == "file" and _image_mime(m):
                return "photo", ""  # картинку прислали файлом — для Yukogram это тоже фото
            return kind, ""
    if getattr(m, "media", None) is not None and not getattr(m, "web_preview", None):
        return "other", ""
    return "", ""


def _name(entity) -> str:
    if entity is None:
        return ""
    from telethon import utils
    try:
        return utils.get_display_name(entity) or ""
    except Exception:
        return ""


CHECKPOINT_EVERY = 3000  # сообщений: столько скачал — сохранил на диск (прерывание стоит не больше этого)

IMAGE_MIMES = ("image/jpeg", "image/png", "image/webp")
IMAGE_MAX_BYTES = 4_500_000  # больше — Claude не примет (у него предел 5 МБ на картинку)
PHOTO_MAX_SIDE = 1600        # фото берём в размере не больше этого: ИИ хватает, а запрос легче


def _image_mime(m) -> str:
    """mime картинки, присланной файлом (jpeg/png/webp), или ''."""
    try:
        f = m.file
        mime = (getattr(f, "mime_type", "") or "").lower() if f else ""
    except Exception:
        return ""
    return mime if mime in IMAGE_MIMES and not getattr(m, "sticker", None) else ""


def image_mime(data: bytes) -> str:
    """Тип картинки по первым байтам (Telegram не всегда говорит, в каком виде отдал превью)."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return ""


STICKER_MAX_BYTES = 1_000_000  # обычный стикер (webp) скачиваем целиком, если не больше этого


def can_post(ent, kind: str) -> bool:
    """Можно ли тебе писать в этот чат: в канал — только создателю и админам с правом публиковать."""
    if kind != "channel":
        return True
    rights = getattr(ent, "admin_rights", None)
    return bool(getattr(ent, "creator", False) or (rights and getattr(rights, "post_messages", False)))


def _event_kind(event) -> str:
    if event.is_private:
        return "private"
    return "channel" if event.is_channel and not event.is_group else "group"


def status_text(status) -> str:
    """«в сети», «был(а) 12.05 в 14:30», «был(а) недавно»… — как показывает Telegram."""
    name = type(status).__name__ if status is not None else ""
    if name == "UserStatusOnline":
        return "в сети"
    if name == "UserStatusOffline" and getattr(status, "was_online", None):
        t = status.was_online.astimezone()
        now = dt.datetime.now().astimezone()
        when = f"сегодня в {t:%H:%M}" if t.date() == now.date() else f"{t:%d.%m} в {t:%H:%M}"
        return f"был(а) {when}"
    return {"UserStatusRecently": "был(а) недавно", "UserStatusLastWeek": "был(а) на этой неделе",
            "UserStatusLastMonth": "был(а) в этом месяце"}.get(name, "")


def _duration(m) -> int:
    try:
        return int(getattr(m.file, "duration", 0) or 0) if m.file else 0
    except Exception:
        return 0


_CODE_HINT = re.compile(r"код\s+для\s+входа|login\s+code", re.I)
_LOGIN_HINT = re.compile(r"новый\s+вход|new\s+login", re.I)
_CODE_RE = re.compile(r"(?<!\d)\d{4,8}(?!\d)")


def classify_service(text) -> str:
    """Что за сообщение пришло от «Telegram» (777000): "code" — код входа, "login" — уведомление о новом входе,
    "" — прочее. Текст не сохраняется и никуда не передаётся."""
    t = text if isinstance(text, str) else ""
    if _CODE_HINT.search(t):
        return "code"
    return "login" if _LOGIN_HINT.search(t) else ""


def find_login_code(text) -> str:
    """Код входа (4–8 цифр) из текста сообщения Telegram или "". Не логировать."""
    t = text if isinstance(text, str) else ""
    if not _CODE_HINT.search(t):
        return ""
    m = _CODE_RE.search(t)
    return m.group(0) if m else ""


def _msg_links(m) -> tuple[list[dict], list[list[dict]]]:
    """Ссылки из текста сообщения (по размеченным частям) и кнопок под ним; ничего не бросает."""
    links: list[dict] = []
    try:
        for ent, text in m.get_entities_text() or []:
            name = type(ent).__name__
            if name == "MessageEntityUrl":
                links.append({"url": text, "text": text, "via": "url"})
            elif name == "MessageEntityTextUrl" and getattr(ent, "url", ""):
                links.append({"url": ent.url, "text": text, "via": "text"})
    except Exception:
        pass
    buttons: list[list[dict]] = []
    try:
        markup = getattr(m, "reply_markup", None)
        if type(markup).__name__ == "ReplyInlineMarkup":
            for row in markup.rows:
                line = []
                for b in row.buttons:
                    bd = button_dict(b)
                    line.append(bd)
                    if bd.get("url"):
                        links.append({"url": bd["url"], "text": bd["text"], "via": "button"})
                if line:
                    buttons.append(line)
    except Exception:
        pass
    return links, buttons


async def _call(cb, arg) -> None:
    """Вызывает обработчик (обычный или async) и дожидается его."""
    res = cb(arg)
    if inspect.isawaitable(res):
        await res


def msg_dict(m, who: str = "") -> dict:
    kind, emoji = media_kind(m)
    d = {
        "id": m.id,
        "out": bool(getattr(m, "out", False)),
        "t": int(m.date.timestamp()) if getattr(m, "date", None) else int(time.time()),
        "who": who,
        "text": getattr(m, "raw_text", "") or "",
        "media": kind,
        "emoji": emoji,
        "fwd": bool(getattr(m, "fwd_from", None)),
        "sid": str(getattr(m, "sender_id", "") or ""),
    }
    if kind in ("voice", "videonote", "audio", "video"):
        d["dur"] = _duration(m)
    if kind == "file":
        d["file"] = file_brief(m)
    d.update(media_fields(m, kind))
    try:  # ответ на сообщение этого же чата; сообщение в теме форума, ответ из другого чата и на историю — не ответ
        rt = getattr(m, "reply_to", None)  # у своего, собранного Telethon из короткого ответа, — из запроса (Input…)
        if type(rt).__name__ in ("MessageReplyHeader", "InputReplyToMessage") and getattr(rt, "reply_to_msg_id", None) \
                and not getattr(rt, "reply_to_peer_id", None) \
                and not (getattr(rt, "forum_topic", False) and not getattr(rt, "reply_to_top_id", None)):
            d["reply_to"] = int(rt.reply_to_msg_id)
    except Exception:
        pass
    if d["fwd"]:
        d["fwd_name"] = _fwd_name(m)  # сам не падает: что не разобралось — ""
    try:
        if getattr(m, "pinned", None):
            d["pinned"] = True
    except Exception:
        pass
    try:  # реакции со счётчиками и та, что поставил ты
        rs = getattr(m, "reactions", None)
        reactions, mine = reaction_list(rs)
        if reactions:
            d["reactions"] = reactions
        if mine:
            d["my_reaction"] = mine
        if getattr(rs, "min", False):  # счётчики без отметки «твоя» — своя отметка остаётся прежней
            d["reactions_min"] = True
    except Exception:
        pass
    try:  # оформление, которое правка обычным текстом сотрёт
        if any(type(e).__name__ in _STYLE_ENTITIES for e in getattr(m, "entities", None) or []):
            d["styled"] = True
    except Exception:
        pass
    ttl = getattr(getattr(m, "media", None), "ttl_seconds", None)
    if ttl:
        d["ttl"] = int(ttl)  # исчезающее фото или видео
    try:  # «изменено» — кроме сообщений, где Telegram просит его не показывать
        if getattr(m, "edit_date", None) and not getattr(m, "edit_hide", False):
            d["edit_t"] = int(m.edit_date.timestamp())
    except Exception:
        pass
    try:  # входящее от бота (в группе тоже): ИИ Yukogram не отвечает и не ставит реакцию на такие сообщения
        if not d["out"] and getattr(getattr(m, "sender", None), "bot", False):
            d["from_bot"] = True
    except Exception:
        pass
    try:  # опрос: вопрос, варианты и итоги (poll_dict)
        if kind == "poll":
            p = _poll_of(m)
            if p:
                d["poll"] = p
    except Exception:
        pass
    try:  # клавиатура бота под полем ввода (keyboard_dict)
        kb = keyboard_dict(getattr(m, "reply_markup", None))
        if kb:
            d["keyboard"] = kb
    except Exception:
        pass
    links, buttons = _msg_links(m)
    if links:
        d["links"] = links
    if buttons:
        d["buttons"] = buttons
    return d


def file_brief(m) -> dict:
    """Имя, размер и тип присланного файла — для карточки файла в переписке."""
    doc = getattr(m, "document", None)
    name = ""
    try:
        name = (m.file.name or "") if m.file else ""
    except Exception:
        pass
    return {"name": name or "файл", "size": int(getattr(doc, "size", 0) or 0),
            "mime": str(getattr(doc, "mime_type", "") or ""), "doc": str(getattr(doc, "id", "") or "")}


def input_media(item: dict, file, thumb=None):
    """Загруженный файл + описание из элемента отправки (см. send_media) -> то, что принимает send_file."""
    import os
    from telethon import types, utils
    kind, name = item.get("kind") or "file", item.get("name") or "файл"
    if kind == "photo":
        return types.InputMediaUploadedPhoto(file)
    attrs = [] if kind == "voice" else [types.DocumentAttributeFilename(name)]
    mime = item.get("mime") or "application/octet-stream"
    if kind == "video" and item.get("w") and item.get("h"):
        attrs.append(types.DocumentAttributeVideo(duration=float(item.get("dur") or 0), w=int(item["w"]),
                                                  h=int(item["h"]), supports_streaming=True))
    elif kind == "audio":
        attrs.append(types.DocumentAttributeAudio(duration=int(round(item.get("dur") or 0)),
                                                  title=os.path.splitext(name)[0]))
    elif kind == "voice":
        mime = "audio/ogg"
        wave = item.get("wave")
        attrs.append(types.DocumentAttributeAudio(
            duration=int(round(item.get("dur") or 0)), voice=True,
            waveform=utils.encode_waveform(wave) if wave else None))
    return types.InputMediaUploadedDocument(file, mime_type=mime, attributes=attrs, thumb=thumb,
                                            force_file=kind == "file")


def _who(ent) -> dict:
    """Кто это: имя, @username, в контактах ли, не пометил ли его Telegram как мошенника."""
    if ent is None:
        return {}
    kind = "user" if type(ent).__name__ == "User" else ("channel" if getattr(ent, "broadcast", False) else "group")
    return {"name": _name(ent), "username": getattr(ent, "username", "") or "", "id": str(getattr(ent, "id", "") or ""),
            "kind": kind, "contact": bool(getattr(ent, "contact", False)), "bot": bool(getattr(ent, "bot", False)),
            "scam": bool(getattr(ent, "scam", False)), "fake": bool(getattr(ent, "fake", False)),
            "verified": bool(getattr(ent, "verified", False))}


def _pick_size(photo, limit: int = PHOTO_MAX_SIDE):
    """Самый крупный размер фото, у которого большая сторона не больше limit (None — брать как есть)."""
    best = None
    for s in getattr(photo, "sizes", None) or []:
        w, h = getattr(s, "w", 0) or 0, getattr(s, "h", 0) or 0
        if not w or not h or max(w, h) > limit:
            continue
        if best is None or w * h > best.w * best.h:
            best = s
    return best


class VoiceUnavailable(UserError):
    """Telegram не расшифровал голосовое. premium=True — без Telegram Premium (кончились бесплатные)."""

    def __init__(self, message: str, premium: bool = False) -> None:
        super().__init__(message)
        self.premium = premium


def _msg_key(m: dict) -> tuple:
    return (int(m.get("t") or 0), str(m.get("fid") or ""), (m.get("text") or "")[:80], m.get("media") or "")


def merge_messages(old: list[dict], extra: list[dict]) -> tuple[list[dict], int]:
    """Выученные сообщения + новые, без повторов (по id из Telegram, а у старых — по времени, автору и тексту).

    Возвращает (все сообщения по времени, сколько добавилось)."""
    ids = {m["id"] for m in old if m.get("id")}
    keys = {_msg_key(m) for m in old}
    out, added = list(old), 0
    for m in extra:
        k = _msg_key(m)
        if (m.get("id") and m["id"] in ids) or k in keys:
            continue
        out.append(m)
        keys.add(k)
        if m.get("id"):
            ids.add(m["id"])
        added += 1
    out.sort(key=lambda m: int(m.get("t") or 0))
    return out, added


_merge_messages = merge_messages


def _with_ids(src: dict, existing: dict | None = None) -> dict:
    """Запоминает, до какого сообщения переписка уже скачана, — в следующий раз качаются только новые."""
    msgs = src.get("messages") or []
    ids = [m["id"] for m in msgs if m.get("id")]
    src["last_id"] = max(ids) if ids else int((existing or {}).get("last_id") or 0)
    src["first_id"] = msgs[0]["id"] if msgs and msgs[0].get("id") else 0
    return src


def typing_seconds(text: str, pace: dict | None = None) -> float:
    """Сколько «печатать» сообщение: по длине и скорости, не дольше максимума, с живым разбросом."""
    pace = pace or {}
    speed = max(1.0, float(pace.get("speed") or 15))
    top = max(1.0, float(pace.get("max") or 8))
    return min(top, max(0.8, len(text) / speed)) * random.uniform(0.85, 1.2)


def gap_seconds(pace: dict | None = None) -> float:
    """Пауза между сообщениями одной серии."""
    gap = float((pace or {}).get("gap", 0.5))
    return gap * random.uniform(0.8, 1.25) if gap > 0 else 0.0


class FloodWait(UserError):
    """Telegram просит подождать (Flood Control): seconds — сколько."""

    def __init__(self, seconds: int) -> None:
        self.seconds = int(seconds or 0)
        super().__init__(f"Telegram просит подождать {self.seconds} сек перед следующей попыткой")


def _flood(e) -> FloodWait:
    return FloodWait(getattr(e, "seconds", 0) or 0)


def _slow_mode(e) -> UserError:
    """Медленный режим группы (SlowModeWaitError): следующее сообщение Telegram примет через e.seconds сек. Это не
    «подожди» для всего аккаунта (FloodWait) — только для этого чата."""
    return UserError(f"В этом чате медленный режим: следующее можно отправить через {e.seconds} сек")


AUTH_DEAD = ("Telegram завершил вход Yukogram: сеанс отключили на телефоне, он устарел или им пользуются "
             "с двух компьютеров сразу. Войди заново: Настройки → Telegram.")
ACCOUNT_DEAD = "Telegram пишет, что аккаунт удалён или заблокирован — Yukogram отключился от него."


def auth_dead(e) -> bool:
    """Ошибка значит, что вход в Telegram больше не действует (а не просто пропала связь)."""
    if e is None:
        return False
    from telethon import errors
    if isinstance(e, errors.SessionPasswordNeededError):  # это шаг входа, а не потерянный вход
        return False
    # Мёртвый вход — это 401 (UnauthorizedError) и «ключ занят двумя клиентами». Остальные потомки AuthKeyError
    # (FRESH_RESET_AUTHORISATION_FORBIDDEN, FRESH_CHANGE_*_FORBIDDEN, PHONE_PASSWORD_FLOOD…) и неизвестные 406 — отказы.
    kinds = tuple(k for k in (getattr(errors, "UnauthorizedError", None), getattr(errors, "AuthKeyDuplicatedError", None),
                              getattr(errors, "AuthKeyNotFound", None)) if k)
    if kinds and isinstance(e, kinds):
        return True
    buf = getattr(errors, "InvalidBufferError", None)
    return bool(buf and isinstance(e, buf) and getattr(e, "code", None) == 404)


def _account_dead(e) -> bool:
    from telethon import errors
    kinds = tuple(k for k in (getattr(errors, "UserDeactivatedError", None),
                              getattr(errors, "UserDeactivatedBanError", None)) if k)
    return bool(kinds) and isinstance(e, kinds)


# «Печатает…» и похожее: человек сейчас что-то готовит в чат. Остальные действия (реакции на эмодзи, звонок,
# игра, импорт истории) к ответу отношения не имеют.
_NOT_TYPING = ("SendMessageCancelAction", "SendMessageEmojiInteraction", "SendMessageEmojiInteractionSeen",
               "SpeakingInGroupCallAction", "SendMessageGamePlayAction", "SendMessageHistoryImportAction")


def typing_active(action) -> bool:
    return type(action).__name__ not in _NOT_TYPING


def typing_chat(update) -> str | None:
    """id чата (как у сообщений) из события «печатает…»."""
    name = type(update).__name__
    if name == "UpdateUserTyping":
        return str(update.user_id)
    if name == "UpdateChatUserTyping":
        return str(-update.chat_id)
    if name == "UpdateChannelUserTyping":
        return str(-1000000000000 - update.channel_id)
    return None


class TG:
    """Обёртка над Telethon. on_message(info, msg) вызывается на каждое новое сообщение."""

    CONNECT_TIMEOUT = 45  # сек на подключение, дальше — повтор позже

    def __init__(self, settings, on_message, on_status) -> None:
        self.settings = settings
        self.on_message = on_message
        self.on_status = on_status
        self.on_typing = None  # (chat_id, печатает ли) — собеседник печатает / записывает голосовое
        self.on_edited = None  # (info, msg) — сообщение изменили
        self.on_deleted = None  # (chat_id или None, [id]) — сообщения удалили
        self.on_service = None  # (kind) — "code" / "login": в служебном чате пришёл код или уведомление о входе
        self.on_auth = None  # (dict) — в аккаунт вошло новое устройство
        self.on_flags = None  # (chat_id, {поле: значение}) — закреп / архив / звук / «непрочитано» поменялись с телефона;
        #                       (None, {}) — список и папки поменялись, перечитай
        self.on_reactions = None  # (чат, номер, реакции, своя, min) — реакции на сообщение поменялись
        self.on_pins = None  # (чат, [номера], закреплены ли) — сообщения закрепили или открепили
        self.client = None
        self.state = "no_creds"
        self.error = ""
        self.me: dict | None = None
        self._phone = ""
        self._chats: dict[str, dict] = {}  # id → {name, kind, entity}
        self._dialogs_cache: tuple[float, list] = (0.0, [])
        self._start_lock = asyncio.Lock()
        self._retry_task: asyncio.Task | None = None
        self._retry_n = 0
        self._watch_task: asyncio.Task | None = None
        # Расшифровки голосовых, которые Telegram делает не сразу: id расшифровки → ожидание / готовый текст
        self._tr_wait: dict[int, asyncio.Future] = {}
        self._tr_done: dict[int, str] = {}
        # Стикеры и гифки: документы по id (из них потом отправляем), наборы и кеш панели на 10 минут
        self._docs: dict[str, object] = {}
        self._sets: dict[str, tuple[int, int]] = {}
        self._panel_cache: tuple[float, dict] | None = None
        self._docs_owner = ""  # чьи они (id аккаунта): вошёл другой — прежние забываем
        # Папки Telegram (кеш на 5 минут) и «заблокирован ли» (чат → (время, ответ)) — тоже у каждого аккаунта свои
        self._folders_cache: tuple[float, list[dict]] | None = None
        self._blocked: dict[str, tuple[float, bool]] = {}
        # Контакты: что знаем о людях за этот запуск (id → запись; None — «не контакт») и чьё это (id аккаунта)
        self._contacts_known: dict[str, dict | None] = {}
        self._contacts_owner = ""
        # Сообщения, которые окно проигрывает кусками: (чат, номер) → (когда спросили, сообщение Telethon или None)
        self._media_cache: dict[tuple[str, int], tuple[float, object]] = {}
        self.on_poll = None  # (чат, номер, опрос) — итоги опроса поменялись
        self._polls: dict[int, dict] = {}  # что видело окно: id → {"poll", "where", "chosen", "correct", "solution"}
        self._bot_cache: dict[str, tuple[float, dict]] = {}  # команды и описание ботов: чат → (когда спросили, ответ)

    # ---- состояние ----

    def status(self) -> dict:
        return {"state": self.state, "error": self.error, "me": self.me,
                "phone": self._phone or self.settings["tg_phone"]}

    def _set(self, state: str, error: str = "") -> None:
        self.state, self.error = state, error
        self.on_status(self.status())

    def ready(self) -> bool:
        return self.state == "ready" and self.client is not None

    def _require(self) -> None:
        if not self.ready():
            raise UserError(not_ready_text(self.state, self.error))

    def chat_info(self, chat_id: str) -> dict:
        info = self._chats.get(str(chat_id))
        if not info:
            return {"name": str(chat_id), "kind": "private"}
        return {"name": info["name"], "kind": info["kind"], "can_post": info.get("can_post", True),
                "joined": info.get("joined", True), "username": info.get("username", ""),
                "bot": bool(info.get("bot")), "deleted": bool(info.get("deleted"))}

    # ---- запуск и вход ----

    async def start(self, retry: bool = False) -> None:
        if not retry:
            self._retry_n = 0  # запуск вручную — счёт попыток заново
        async with self._start_lock:
            await self._start()

    def _cancel_retry(self) -> None:
        t = self._retry_task
        if t is not None and t is not asyncio.current_task() and not t.done():
            t.cancel()
        self._retry_task = None

    def _schedule_retry(self) -> int:
        """Нет сети (например, компьютер только включился) — пробуем снова сами, всё реже."""
        delay = min(120, 10 * 2 ** min(self._retry_n, 4))
        self._retry_n += 1
        self._cancel_retry()

        async def later() -> None:
            await asyncio.sleep(delay)
            if self.state == "error" and self._retry_task is asyncio.current_task():
                self._retry_task = None
                await self.start(retry=True)
        self._retry_task = asyncio.create_task(later())
        return delay

    async def _start(self) -> None:
        api_id = str(self.settings["tg_api_id"]).strip()
        api_hash = str(self.settings["tg_api_hash"]).strip()
        await self.stop()
        if not api_id or not api_hash:
            self._set("no_creds")
            return
        if not api_id.isdigit():
            self._set("no_creds", "api_id — это число, проверь его на my.telegram.org")
            return
        from . import __version__
        self._set("connecting")
        try:
            # Telethon загружается секунду-другую: в потоке, чтобы окно в это время уже показывало чаты из снимка
            TelegramClient = await asyncio.to_thread(_telethon_client)
        except Exception as e:  # noqa: BLE001 — программа установлена не целиком
            log.warning("Telethon не загрузился: %s", type(e).__name__)
            self._set("error", "Не загрузилась библиотека Telegram — переустанови Yukogram.")
            return
        try:
            self.client = TelegramClient(
                str(data_path("telegram")), int(api_id), api_hash,
                device_model="Yukogram (ПК)", system_version=f"{platform.system()} {platform.release()}".strip(),
                app_version=f"Yukogram {__version__}", lang_code="ru", system_lang_code="ru", flood_sleep_threshold=30,
                # связь пропала (сон, смена сети) — переподключаться без ограничения попыток
                connection_retries=None, retry_delay=5, auto_reconnect=True,
            )
        except Exception as e:  # файл входа повреждён — откладываем его, чтобы можно было войти заново
            log.warning("Файл входа в Telegram не читается: %s", e)
            self.client = None
            broken = data_path("telegram.session")
            try:
                broken.rename(broken.with_name(f"telegram.session.broken-{int(time.time())}"))
            except OSError:
                pass
            self._set("error", "Файл входа в Telegram повреждён. Нажми «Попробовать снова» и войди заново.")
            return
        try:
            await asyncio.wait_for(self.client.connect(), timeout=self.CONNECT_TIMEOUT)
            authorized = await self.client.is_user_authorized()
        except Exception as e:
            if auth_dead(e):
                await self._session_dead(e)
                return
            if isinstance(e, (asyncio.TimeoutError, TimeoutError, ConnectionError, OSError)):
                log.warning("Telegram connect failed: %s", str(e) or type(e).__name__)
                delay = self._schedule_retry()
                self._set("error", f"Нет связи с Telegram — проверь интернет. Yukogram попробует снова сам через {delay} сек.")
                return
            log.warning("Telegram connect failed: %s", e)
            self._set("error", f"Нет связи с Telegram: {e or type(e).__name__}")
            return
        if authorized:
            try:
                await self._ready()
            except Exception as e:
                if not auth_dead(e):
                    raise
                await self._session_dead(e)
        else:
            self._set("need_phone")

    def _cancel_watch(self) -> None:
        t = self._watch_task
        if t is not None and t is not asyncio.current_task() and not t.done():
            t.cancel()
        self._watch_task = None

    async def stop(self) -> None:
        self._cancel_retry()
        self._cancel_watch()
        if self.client is not None:
            try:
                await self.client.disconnect()
            except Exception:
                pass
        self.client = None
        self.me = None
        self._media_cache.clear()
        self._polls.clear()
        self._bot_cache.clear()

    async def _session_dead(self, e) -> None:
        """Вход больше не действует: отключаемся, откладываем файл входа и просим войти заново.

        Никаких повторных попыток — с мёртвым входом они бесполезны и только злят Telegram."""
        dead_account = _account_dead(e)
        log.warning("Telegram отключил вход Yukogram: %s", type(e).__name__)
        client = self.client
        await self.stop()
        if client is not None:
            try:
                client.session.close()
            except Exception:
                pass
        self._chats.clear()
        self._dialogs_cache = (0.0, [])
        stamp = int(time.time())
        for name in ("telegram.session", "telegram.session-journal"):
            p = data_path(name)
            if p.exists():
                try:
                    p.rename(p.with_name(f"{name}.revoked-{stamp}"))
                except OSError as err:
                    log.warning("Не получилось отложить %s: %s", name, err)
        self._set("need_phone", ACCOUNT_DEAD if dead_account else AUTH_DEAD)

    async def _guard(self, coro):
        """Выполняет запрос к Telegram; если оказалось, что вход больше не действует, — честно говорит об этом."""
        try:
            return await coro
        except Exception as e:
            if auth_dead(e):
                await asyncio.shield(self._session_dead(e))  # внешняя отмена не обрывает закрытие сеанса
                raise UserError(ACCOUNT_DEAD if _account_dead(e) else AUTH_DEAD) from e
            raise

    async def _watch(self, client) -> None:
        """Сторож связи: Telethon сам переподключается после сна и смены сети, но если он сдался
        или Telegram забыл ключ входа — Yukogram узнаёт об этом сразу, а не при следующей отправке."""
        err = None
        try:
            await client.disconnected
        except asyncio.CancelledError:
            raise
        except Exception as e:
            err = e
        if self.client is not client:
            return  # это мы сами отключились
        self._watch_task = None
        if auth_dead(err):
            await self._session_dead(err)
            return
        log.warning("Связь с Telegram потеряна: %s", type(err).__name__ if err else "отключение")
        delay = self._schedule_retry()
        self._set("error", f"Связь с Telegram потеряна. Yukogram переподключится сам через {delay} сек.")

    async def _ready(self) -> None:
        from telethon import events, types
        me = await self.client.get_me()
        self.me = {"id": me.id, "name": _name(me), "username": me.username or "",
                   "premium": bool(getattr(me, "premium", False))}
        self.client.add_event_handler(self._on_new, events.NewMessage())
        self.client.add_event_handler(self._on_transcribed, events.Raw(types.UpdateTranscribedAudio))
        self.client.add_event_handler(self._on_typing, events.Raw((types.UpdateUserTyping, types.UpdateChatUserTyping,
                                                                   types.UpdateChannelUserTyping)))
        self.client.add_event_handler(self._on_new_auth, events.Raw(types.UpdateNewAuthorization))
        self.client.add_event_handler(self._on_edit, events.MessageEdited())
        self.client.add_event_handler(self._on_delete, events.MessageDeleted())
        self.client.add_event_handler(self._on_chat_update, events.Raw((
            types.UpdateNotifySettings, types.UpdateDialogPinned, types.UpdatePinnedDialogs,
            types.UpdateDialogUnreadMark, types.UpdateFolderPeers, types.UpdatePeerBlocked,
            types.UpdateDialogFilter, types.UpdateDialogFilters, types.UpdateDialogFilterOrder)))
        self.client.add_event_handler(self._on_reactions, events.Raw(types.UpdateMessageReactions))
        self.client.add_event_handler(self._on_pins, events.Raw((types.UpdatePinnedMessages,
                                                                 types.UpdatePinnedChannelMessages)))
        self.client.add_event_handler(self._on_poll, events.Raw(types.UpdateMessagePoll))
        self._retry_n = 0
        try:
            await self.dialogs(force=True)
        except Exception as e:
            if auth_dead(e):
                raise
            log.exception("Не удалось загрузить список чатов")
        self._cancel_watch()
        self._watch_task = asyncio.create_task(self._watch(self.client))
        self._set("ready")

    async def send_code(self, phone: str) -> None:
        from telethon import errors
        phone = "+" + re.sub(r"\D", "", phone or "")
        if len(phone) < 8:
            raise UserError("Введи номер полностью, с кодом страны: +972…")
        if self.client is None:
            await self.start()
        if self.client is None:
            raise UserError(self.error or "Сначала укажи api_id и api_hash")
        try:
            await self.client.send_code_request(phone)
        except errors.PhoneNumberInvalidError:
            raise UserError("Telegram не принял номер — проверь, что он с кодом страны")
        except errors.ApiIdInvalidError:
            raise UserError("api_id или api_hash не подходят — перепроверь их на my.telegram.org")
        except errors.PhoneNumberBannedError:
            raise UserError("Этот номер заблокирован в Telegram")
        except errors.FloodWaitError as e:
            raise _flood(e)
        self._phone = phone
        self.settings.update({"tg_phone": phone})
        self._set("need_code")

    async def sign_in(self, code: str) -> None:
        from telethon import errors
        if self.client is None:
            raise UserError("Сначала запроси код")
        try:
            await self.client.sign_in(phone=self._phone, code=re.sub(r"\D", "", code or ""))
        except errors.SessionPasswordNeededError:
            self._set("need_password")
            return
        except errors.PhoneCodeInvalidError:
            raise UserError("Неверный код — проверь сообщение от Telegram")
        except errors.PhoneCodeExpiredError:
            self._set("need_phone")
            raise UserError("Код устарел — запроси новый")
        except errors.FloodWaitError as e:
            raise _flood(e)
        await self._ready()

    async def sign_in_password(self, password: str) -> None:
        from telethon import errors
        if self.client is None:
            raise UserError("Сначала запроси код")
        try:
            await self.client.sign_in(password=password)
        except errors.PasswordHashInvalidError:
            raise UserError("Неверный облачный пароль")
        except errors.FloodWaitError as e:
            raise _flood(e)
        await self._ready()

    async def logout(self) -> None:
        if self.client is not None:
            try:
                await self.client.log_out()  # Telethon сам удалит файл сессии
            except Exception:
                pass
        self.client = None
        self.me = None
        self._chats.clear()
        self._dialogs_cache = (0.0, [])
        await self.start()

    # ---- чаты и сообщения ----

    async def dialogs(self, force: bool = False) -> list[dict]:
        if not force:
            self._require()
        elif self.client is None:
            raise UserError("Telegram не подключён")
        ts, cached = self._dialogs_cache
        if not force and time.time() - ts < 8:
            return cached
        return await self._guard(self._load_dialogs())

    async def _load_dialogs(self) -> list[dict]:
        out = []
        async for d in self.client.iter_dialogs(limit=300):
            ent = d.entity
            if d.is_user and (getattr(ent, "is_self", False) or getattr(ent, "deleted", False) or d.id == SERVICE_CHAT):
                continue
            kind = "private" if d.is_user else "channel" if (d.is_channel and not d.is_group) else "group"
            flags = self._dialog_flags(d)
            m = d.message
            last = ""
            if m is not None:
                mk, emoji = media_kind(m)
                last = (getattr(m, "raw_text", "") or "")
                if mk:
                    last = f"{media_label(mk, emoji)} {last}".strip()
            item = {"id": str(d.id), "name": d.name or "Без имени", "kind": kind, "unread": d.unread_count,
                    "last": " ".join(last.split())[:120], "last_out": bool(getattr(m, "out", False)),
                    "t": int(d.date.timestamp()) if d.date else 0, "can_post": can_post(ent, kind),
                    "username": getattr(ent, "username", None) or "", "verified": bool(getattr(ent, "verified", False)),
                    "bot": bool(getattr(ent, "bot", False)), **flags}
            out.append(item)
            self._chats[item["id"]] = {"name": item["name"], "kind": kind, "entity": d.input_entity,
                                       "can_post": item["can_post"], "joined": True, "username": item["username"],
                                       "bot": item["bot"], "rights": msg_rights(ent, kind), **flags}
        self._dialogs_cache = (time.time(), out)
        return out

    async def _peer(self, chat_id: str):
        info = self._chats.get(str(chat_id))
        if info:
            return info["entity"]
        try:
            return await self._guard(self.client.get_input_entity(int(chat_id)))
        except (ValueError, TypeError):
            await self.dialogs(force=True)
            info = self._chats.get(str(chat_id))
            if info:
                return info["entity"]
            raise UserError("Не нашёл этот чат в Telegram")

    async def go_offline(self) -> None:
        """Режим призрака: Yukogram не держит тебя «в сети»."""
        from telethon import functions
        if not self.ready():
            return
        await self._guard(self.client(functions.account.UpdateStatusRequest(offline=True)))

    async def mark_read(self, chat_id: str) -> None:
        """Отметить чат прочитанным (в режиме призрака — только по кнопке)."""
        self._require()
        peer = await self._peer(chat_id)
        await self._guard(self.client.send_read_acknowledge(peer))

    async def file_meta(self, chat_id: str, msg_id: int) -> dict | None:
        """Присланный файл и откуда он: имя, размер, кто прислал, откуда переслан, первое ли это сообщение."""
        peer, m = await self._message(chat_id, msg_id)
        if m is None or not getattr(m, "document", None) or is_link_preview(m):
            return None
        meta = {**file_brief(m), "text": getattr(m, "raw_text", "") or "", "out": bool(getattr(m, "out", False)),
                "t": int(m.date.timestamp()) if getattr(m, "date", None) else 0}
        try:
            meta["sender"] = _who(await m.get_sender())
        except Exception:
            meta["sender"] = {}
        fwd = getattr(m, "forward", None)
        if fwd is not None:
            src = None
            for getter in ("get_chat", "get_sender"):
                try:
                    src = await getattr(fwd, getter)()
                except Exception:
                    src = None
                if src is not None:
                    break
            info = _who(src) if src is not None else {"name": getattr(fwd, "from_name", "") or "скрытый отправитель"}
            info["t"] = int(fwd.date.timestamp()) if getattr(fwd, "date", None) else 0
            info["post"] = int(getattr(fwd, "channel_post", 0) or 0)
            meta["fwd"] = info
        try:  # было ли в этом чате что-нибудь раньше — или файл пришёл первым же сообщением
            earlier = await self._guard(self.client.get_messages(peer, limit=1, max_id=int(msg_id)))
            meta["first"] = not earlier
        except Exception:
            meta["first"] = False
        return meta

    async def file_bytes(self, chat_id: str, msg_id: int, max_bytes: int) -> bytes | None:
        """Сам файл — в память, не на диск (None — если он больше max_bytes)."""
        _, m = await self._message(chat_id, msg_id)
        doc = getattr(m, "document", None) if m is not None else None
        if doc is None or int(getattr(doc, "size", 0) or 0) > max_bytes:
            return None
        return await self._guard(self.client.download_media(m, file=bytes))

    async def file_head(self, chat_id: str, msg_id: int, n: int = 1 << 16) -> bytes:
        """Начало файла — чтобы узнать настоящий тип, не скачивая всё."""
        _, m = await self._message(chat_id, msg_id)
        doc = getattr(m, "document", None) if m is not None else None
        if doc is None:
            return b""
        out = b""
        async for chunk in self.client.iter_download(doc, request_size=n, limit=1):
            out += bytes(chunk)
        return out[:n]

    async def message_text(self, chat_id: str, msg_id: int) -> str:
        _, m = await self._message(chat_id, msg_id)
        return (getattr(m, "raw_text", "") or "") if m is not None else ""

    async def avatar_bytes(self, chat_id: str) -> bytes | None:
        """Маленькое фото профиля чата (или None, если его нет)."""
        self._require()
        peer = await self._peer(chat_id)
        data = await self._guard(self.client.download_profile_photo(peer, file=bytes, download_big=False))
        return bytes(data) if data else None

    async def history(self, chat_id: str, limit: int = 30, offset_id: int = 0, add_offset: int = 0,
                      search: str = "") -> list[dict]:
        """Сообщения чата, старые сверху. offset_id — только старше этого сообщения (листать назад);
        add_offset < 0 — захватить и столько новее (переписка вокруг сообщения); search — поиск по тексту."""
        self._require()
        peer = await self._peer(chat_id)
        info = self._chats.get(str(chat_id), {})
        kw = {"limit": limit, "offset_id": int(offset_id or 0), "add_offset": int(add_offset or 0)}
        if search:
            kw["search"] = search
        msgs = await self._guard(self.client.get_messages(peer, **kw))
        out = []
        for m in reversed(list(msgs)):
            if getattr(m, "action", None) is not None:
                continue
            who = "" if m.out else (_name(getattr(m, "sender", None)) or info.get("name", ""))
            self._note_poll(chat_id, m)
            out.append(msg_dict(m, who))
        return out

    def _remember(self, ent) -> dict:
        """Чат или человек из поиска: запоминаем, чтобы его можно было открыть и читать без подписки."""
        from telethon import types, utils
        pid = str(utils.get_peer_id(ent))
        if isinstance(ent, types.User):
            kind = "private"
        elif isinstance(ent, types.Channel) and not getattr(ent, "megagroup", False):
            kind = "channel"
        else:
            kind = "group"
        known = self._chats.get(pid)
        # бот: писать ему можно и без переписки — «Запустить» шлёт /start
        joined = bool(known and known.get("joined")) or (kind == "private" and bool(getattr(ent, "bot", False)))
        name = _name(ent) or "Без имени"
        if not known or not joined:
            self._chats[pid] = {"name": name, "kind": kind, "entity": utils.get_input_peer(ent),
                                "can_post": can_post(ent, kind) if joined else False, "joined": joined,
                                "username": getattr(ent, "username", None) or "", "rights": msg_rights(ent, kind),
                                "bot": bool(getattr(ent, "bot", False)), "deleted": bool(getattr(ent, "deleted", False))}
        return {"id": pid, "name": name, "kind": kind, "username": getattr(ent, "username", None) or "",
                "joined": joined, "members": getattr(ent, "participants_count", None),
                "verified": bool(getattr(ent, "verified", False)), "bot": bool(getattr(ent, "bot", False))}

    async def search_global(self, q: str, limit: int = 20) -> list[dict]:
        """Поиск по всему Telegram: открытые каналы и группы, люди по имени или @username."""
        from telethon import functions, types
        self._require()
        q = q.strip().lstrip("@")
        if len(q) < 2:
            return []
        res = await self._guard(self.client(functions.contacts.SearchRequest(q=q, limit=limit)))
        users = {u.id: u for u in res.users}
        chats = {c.id: c for c in res.chats}
        out, seen = [], set()
        for p in list(res.my_results) + list(res.results):
            if isinstance(p, types.PeerUser):
                ent = users.get(p.user_id)
            elif isinstance(p, types.PeerChannel):
                ent = chats.get(p.channel_id)
            else:
                ent = chats.get(getattr(p, "chat_id", None))
            if ent is None or getattr(ent, "is_self", False):
                continue
            if isinstance(ent, types.User) and ent.id == SERVICE_CHAT:
                continue  # служебный чат «Telegram» не показываем никогда
            item = self._remember(ent)
            if item["id"] not in seen:
                seen.add(item["id"])
                out.append(item)
        return out

    # ---- защита: входы в аккаунт ----

    async def _on_new_auth(self, event) -> None:
        try:
            if self.on_auth is None:
                return
            ts = getattr(event, "date", None)
            await _call(self.on_auth, {"hash": str(getattr(event, "hash", "")),
                          "unconfirmed": bool(getattr(event, "unconfirmed", False)),
                          "date": int(ts.timestamp()) if hasattr(ts, "timestamp") else int(ts or time.time()),
                          "device": getattr(event, "device", "") or "",
                          "location": getattr(event, "location", "") or ""})
        except Exception:
            log.exception("Не получилось разобрать новый вход")

    async def _account(self, request):
        """Запрос защиты аккаунта (account.*): мёртвый вход — как у всех (_guard), «подожди» от Telegram — FloodWait
        с временем ожидания, как в остальном tg.py, а не сырой FloodWaitError."""
        from telethon import errors
        try:
            return await self._guard(self.client(request))
        except errors.FloodWaitError as e:
            raise _flood(e)

    async def authorizations(self) -> list[dict]:
        """Устройства, на которых открыт этот аккаунт."""
        from telethon import functions
        self._require()
        res = await self._account(functions.account.GetAuthorizationsRequest())

        def ts(v) -> int:
            return int(v.timestamp()) if hasattr(v, "timestamp") else int(v or 0)
        out = []
        for a in res.authorizations:
            unconfirmed = bool(getattr(a, "unconfirmed", False))
            out.append({"hash": str(a.hash), "device": a.device_model or "",
                        "app": " ".join(x for x in (a.app_name, a.app_version) if x),
                        "official": bool(a.official_app), "country": a.country or "", "region": a.region or "",
                        "ip": a.ip or "", "active": ts(a.date_active), "created": ts(a.date_created),
                        "current": bool(a.current), "pending": bool(a.password_pending),
                        "unconfirmed": unconfirmed})
        return out

    async def reset_authorization(self, h) -> None:
        """Завершает чужой сеанс. Ошибки Telegram (например, слишком свежий вход) пробрасываются как есть,
        «подожди» — FloodWait."""
        from telethon import functions
        self._require()
        await self._account(functions.account.ResetAuthorizationRequest(hash=int(h)))

    async def password_enabled(self) -> bool:
        """Включён ли облачный пароль (двухэтапная проверка)."""
        from telethon import functions
        self._require()
        return bool((await self._account(functions.account.GetPasswordRequest())).has_password)

    async def report_and_block(self, cid: str, user_id) -> dict:
        """Блокирует человека; в личном чате с ним ещё и жалуется на спам. Что получилось: {"blocked", "reported"}."""
        from telethon import functions
        self._require()
        res = {"blocked": False, "reported": False}
        try:
            who = await self._guard(self.client.get_input_entity(int(user_id)))
        except Exception as e:
            log.warning("Не нашёл собеседника для блокировки: %s", type(e).__name__)
            return res
        try:  # сначала блокировка: она не зависит от жалобы
            await self._guard(self.client(functions.contacts.BlockRequest(id=who)))
            res["blocked"] = True
        except Exception as e:
            log.warning("Блокировка не удалась: %s", type(e).__name__)
        if str(cid) == str(user_id):  # жалоба на спам — только в личном чате с этим человеком, не на группу
            try:
                await self._guard(self.client(functions.messages.ReportSpamRequest(peer=who)))
                res["reported"] = True
            except Exception as e:
                log.warning("Жалоба не отправилась: %s", type(e).__name__)
        return res

    async def latest_login_code(self) -> str:
        """Код входа из последних сообщений служебного чата или "" (кода там нет). Только в памяти: не логируется и не
        хранится. «Подожди» от Telegram — FloodWait с временем ожидания, мёртвый вход — как у всех (_guard), другой
        сбой — «не смог прочитать служебный чат»: «кода нет» говорится, только когда чат прочитан."""
        from telethon import errors
        self._require()

        async def read() -> str:
            async for m in self.client.iter_messages(SERVICE_CHAT, limit=5):
                code = find_login_code(getattr(m, "raw_text", "") or "")
                if code:
                    return code
            return ""
        try:
            return await self._guard(read())
        except errors.FloodWaitError as e:
            raise _flood(e) from None
        except UserError:
            raise
        except Exception as e:  # текст ошибки может нести код: в журнал — только её вид, исходную ошибку не цепляем
            log.warning("Служебный чат не прочитан: %s", type(e).__name__)
            raise UserError("Не смог прочитать служебный чат Telegram — попробуй ещё раз чуть позже") from None

    async def profile(self, peer_id: str) -> dict:
        """Профиль человека, группы или канала: то, что Telegram показывает всем (или тебе — по настройкам человека)."""
        from telethon import functions, types, utils
        self._require()
        peer = await self._peer(peer_id)
        ent = await self._guard(self.client.get_entity(peer))
        pid = str(utils.get_peer_id(ent))
        out = {"id": pid, "name": _name(ent) or "Без имени", "username": getattr(ent, "username", None) or "",
               "verified": bool(getattr(ent, "verified", False)), "joined": bool(self._chats.get(pid, {}).get("joined"))}
        if isinstance(ent, types.User):
            full = await self._guard(self.client(functions.users.GetFullUserRequest(ent)))
            fu = full.full_user
            out.update(kind="private", bio=fu.about or "", phone=f"+{ent.phone}" if ent.phone else "",
                       status=status_text(ent.status), premium=bool(getattr(ent, "premium", False)),
                       bot=bool(ent.bot), deleted=bool(getattr(ent, "deleted", False)), common=int(getattr(fu, "common_chats_count", 0) or 0),
                       contact=bool(getattr(ent, "contact", False)))
        elif isinstance(ent, types.Channel):
            full = await self._guard(self.client(functions.channels.GetFullChannelRequest(ent)))
            fc = full.full_chat
            out.update(kind="group" if ent.megagroup else "channel", bio=fc.about or "",
                       members=getattr(fc, "participants_count", None), online=getattr(fc, "online_count", None))
        else:
            full = await self._guard(self.client(functions.messages.GetFullChatRequest(ent.id)))
            fc = full.full_chat
            parts = getattr(getattr(fc, "participants", None), "participants", None) or []
            out.update(kind="group", bio=getattr(fc, "about", "") or "", members=len(parts) or None)
        return out

    async def join(self, chat_id: str) -> None:
        """Подписаться на открытый канал или вступить в открытую группу."""
        from telethon import errors, functions
        self._require()
        peer = await self._peer(chat_id)
        try:
            await self._guard(self.client(functions.channels.JoinChannelRequest(peer)))
        except errors.FloodWaitError as e:
            raise _flood(e)
        except errors.RPCError as e:
            raise UserError(f"Telegram не дал подписаться: {e}")
        self._dialogs_cache = (0.0, self._dialogs_cache[1])
        await self.dialogs(force=True)

    async def send_scheduled(self, chat_id: str, text: str, when: float) -> dict:
        """Отложенное сообщение — его отправит сам Telegram в нужное время (даже если компьютер выключен)."""
        from telethon import errors
        self._require()
        peer = await self._peer(chat_id)
        at = dt.datetime.fromtimestamp(when, tz=dt.timezone.utc)  # без часового пояса Telethon считал бы время UTC
        try:
            m = await self._guard(self.client.send_message(peer, text, parse_mode=None, schedule=at))
        except errors.FloodWaitError as e:
            raise _flood(e)
        except errors.RPCError as e:
            raise UserError(f"Telegram не запланировал сообщение: {e}")
        return {"id": m.id, "text": text, "t": int(when)}

    async def scheduled(self, chat_id: str) -> list[dict]:
        """Отложенные сообщения в чате (в Telegram)."""
        from telethon import functions
        from telethon import errors
        self._require()
        info = self.chat_info(chat_id)
        if info.get("kind") == "channel" and not info.get("can_post"):
            return []  # в чужом канале отложенных у тебя быть не может, а Telegram на такой запрос ругается
        peer = await self._peer(chat_id)
        try:
            res = await self._guard(self.client(functions.messages.GetScheduledHistoryRequest(peer=peer, hash=0)))
        except errors.RPCError:
            return []
        out = []
        for m in getattr(res, "messages", None) or []:
            if getattr(m, "date", None):
                out.append({"id": m.id, "text": getattr(m, "message", "") or "", "t": int(m.date.timestamp())})
        return sorted(out, key=lambda x: x["t"])

    async def cancel_scheduled(self, chat_id: str, ids: list[int]) -> None:
        from telethon import functions
        self._require()
        peer = await self._peer(chat_id)
        await self._guard(self.client(functions.messages.DeleteScheduledMessagesRequest(peer=peer,
                                                                                         id=[int(i) for i in ids])))

    async def react(self, chat_id: str, msg_id: int, emoji: str) -> None:
        """Поставить реакцию на сообщение."""
        from telethon import errors, functions, types
        self._require()
        peer = await self._peer(chat_id)
        try:
            await self._guard(self.client(functions.messages.SendReactionRequest(
                peer=peer, msg_id=int(msg_id), reaction=[types.ReactionEmoji(emoticon=emoji)])))
        except errors.FloodWaitError as e:
            raise _flood(e)
        except errors.RPCError as e:
            raise UserError(f"Telegram не поставил реакцию: {e}")

    async def _sticker_doc(self, ref: tuple):
        """Твой стикер по сообщению, где ты его отправлял: (чат, id) → документ стикера или None."""
        peer = await self._peer(ref[0])
        src = await self._guard(self.client.get_messages(peer, ids=int(ref[1])))
        return src.document if src is not None and getattr(src, "sticker", None) else None

    async def send(self, chat_id: str, messages: list[str], typing: bool = False, mark_read: bool = True,
                   reply_to: int | None = None, pace: dict | None = None, abort=None,
                   stickers: dict | None = None) -> list[dict]:
        """pace — как печатать: {"speed": симв/сек, "max": сек на сообщение, "gap": сек между сообщениями}.

        abort() — проверяется перед каждым сообщением серии: если вернул True (например, нажали «пауза»
        или выключили «Авто»), остальные сообщения не уходят. Возвращает то, что успело уйти."""
        from telethon import errors
        self._require()
        peer = await self._peer(chat_id)
        if mark_read and not (abort and abort()):
            try:
                await self.client.send_read_acknowledge(peer)
            except Exception:
                pass
        sent = []
        for i, text in enumerate(messages):
            if abort and abort():
                break
            if i:
                await asyncio.sleep(gap_seconds(pace))
            emo = sticker_emoji(text)
            doc = None
            if emo is not None:  # «[стикер 😂]» — твой стикер с этим эмодзи; нет такого — пропускаем
                ref = (stickers or {}).get(emo)
                try:
                    doc = await self._sticker_doc(ref) if ref else None
                except Exception as e:
                    log.info("Стикер %s не нашёлся: %s", emo, e)
                if doc is None:
                    continue
            if typing:
                pause = 1.0 if doc is not None else typing_seconds(text, pace)
                try:
                    async with self.client.action(peer, "sticker" if doc is not None else "typing"):
                        await asyncio.sleep(pause)
                except errors.RPCError:
                    await asyncio.sleep(pause)
            if abort and abort():  # пока «печатал», всё могло измениться
                break
            try:
                # первое сообщение — ответом (reply) на выбранное, остальные — следом
                if doc is not None:
                    m = await self.client.send_file(peer, doc, reply_to=reply_to if not sent else None)
                else:
                    m = await self.client.send_message(peer, text, parse_mode=None,
                                                       reply_to=reply_to if not sent else None)
            except errors.FloodWaitError as e:
                raise _flood(e)
            except errors.SlowModeWaitError as e:
                raise _slow_mode(e) from e
            except errors.RPCError as e:
                if auth_dead(e):
                    await self._session_dead(e)
                    raise UserError(ACCOUNT_DEAD if _account_dead(e) else AUTH_DEAD) from e
                raise UserError(f"Telegram не отправил сообщение: {e}")
            sent.append(msg_dict(m))
        return sent

    # ---- фото и голосовые ----

    async def _message(self, chat_id: str, msg_id: int):
        self._require()
        peer = await self._peer(chat_id)
        m = await self._guard(self.client.get_messages(peer, ids=int(msg_id)))
        return peer, m

    async def _attached(self, chat_id: str, msg_id: int):
        """Сообщение — только если у него настоящее вложение (не превью ссылки), иначе None."""
        _, m = await self._message(chat_id, msg_id)
        return None if m is None or is_link_preview(m) else m

    async def photo_bytes(self, chat_id: str, msg_id: int) -> tuple[str, bytes] | None:
        """Фото из сообщения — (mime, байты) в размере не больше PHOTO_MAX_SIDE, или None, если фото нет."""
        m = await self._attached(chat_id, msg_id)
        return await self._photo_of(m) if m is not None else None

    async def sticker_bytes(self, chat_id: str, msg_id: int) -> tuple[str, bytes] | None:
        """Стикер картинкой: обычный — сам файл (webp), анимированный и видео — его превью от Telegram."""
        m = await self._attached(chat_id, msg_id)
        return await self._sticker_of(m) if m is not None else None

    async def preview_bytes(self, chat_id: str, msg_id: int, blurry: bool = False) -> tuple[str, bytes] | None:
        """Картинка для окна чата: фото, стикер или обложка видео, гифки, кружка, файла — что есть.
        blurry — годится и крошечная размытая миниатюра (когда ничего лучше нет)."""
        m = await self._attached(chat_id, msg_id)
        if m is None:
            return None
        if getattr(m, "photo", None) or _image_mime(m):
            return await self._photo_of(m)
        if getattr(m, "sticker", None):
            return await self._sticker_of(m)
        return await self._thumb_image(m, blurry=blurry)

    async def _thumb_image(self, m, blurry: bool = True) -> tuple[str, bytes] | None:
        """Картинка-превью документа от Telegram: сначала лучшая обычная, потом остальные обычные, потом размытая
        миниатюра. Только то, что правда картинка (не контур и не видео), иначе None — и в журнал, что там было."""
        from telethon import types
        doc = getattr(m, "document", None)
        thumbs = list(getattr(doc, "thumbs", None) or []) if doc is not None else []
        still = sorted((t for t in thumbs if isinstance(t, (types.PhotoSize, types.PhotoCachedSize))),
                       key=lambda t: -((getattr(t, "w", 0) or 0) * (getattr(t, "h", 0) or 0)))
        order = still + ([t for t in thumbs if isinstance(t, types.PhotoStrippedSize)] if blurry else [])
        for t in order:
            try:
                data = await self._guard(self.client.download_media(m, bytes, thumb=t))
            except UserError:
                raise
            except Exception as e:  # одно превью не скачалось — пробуем следующее
                log.info("Превью %s не скачалось: %s", getattr(t, "type", "?"), e)
                continue
            data = bytes(data or b"")
            mime = image_mime(data)
            if mime and len(data) <= IMAGE_MAX_BYTES:
                return mime, data
        if doc is not None and (blurry or not thumbs):
            log.info("У вложения нет картинки-превью (%s): %s", getattr(doc, "mime_type", "") or "?",
                     ", ".join(f"{type(t).__name__}:{getattr(t, 'type', '')}" for t in thumbs) or "превью нет")
        return None

    async def _sticker_of(self, m) -> tuple[str, bytes] | None:
        if not getattr(m, "sticker", None):
            return None
        doc = m.document
        if (getattr(doc, "mime_type", "") or "").lower() == "image/webp" and (doc.size or 0) <= STICKER_MAX_BYTES:
            data = bytes(await self._guard(self.client.download_media(m, bytes)) or b"")
            mime = image_mime(data)
            if mime and len(data) <= IMAGE_MAX_BYTES:
                return mime, data
        return await self._thumb_image(m)  # анимированный или видеостикер — его кадр

    async def _photo_of(self, m) -> tuple[str, bytes] | None:
        if getattr(m, "photo", None):
            size = _pick_size(m.photo)
            # размер передаём буквой ("x", "y"…): объект PhotoSizeProgressive Telethon молча не скачает
            data = await self._guard(self.client.download_media(m, bytes, thumb=size.type if size else None))
            mime = "image/jpeg"
        elif _image_mime(m):
            size = getattr(m.file, "size", 0) or 0
            if size > IMAGE_MAX_BYTES:
                return None
            data, mime = await self._guard(self.client.download_media(m, bytes)), _image_mime(m)
        else:
            return None
        if not data or len(data) > IMAGE_MAX_BYTES:
            return None
        return mime, bytes(data)

    async def transcribe(self, chat_id: str, msg_id: int, timeout: float = 40.0) -> dict:
        """Расшифровка голосового или кружка средствами Telegram: {"text", "trial_left"}.

        С Telegram Premium — без ограничений; без него Telegram даёт несколько бесплатных расшифровок
        в неделю, потом — VoiceUnavailable(premium=True). Иногда Telegram расшифровывает не сразу —
        тогда ждём событие UpdateTranscribedAudio (и один раз переспрашиваем)."""
        from telethon import errors, functions
        peer, m = await self._message(chat_id, msg_id)
        if m is None:
            raise VoiceUnavailable("сообщение не найдено")
        req = functions.messages.TranscribeAudioRequest(peer=peer, msg_id=int(msg_id))
        try:
            r = await self._guard(self.client(req))
        except errors.FloodWaitError as e:
            raise _flood(e)
        except errors.RPCError as e:
            if "PREMIUM" in str(e).upper() or e.__class__.__name__.startswith("Premium"):
                raise VoiceUnavailable("бесплатные расшифровки Telegram на этой неделе закончились — нужен "
                                       "Telegram Premium", premium=True)
            raise VoiceUnavailable(f"Telegram не расшифровал: {e}")
        text = r.text or ""
        if getattr(r, "pending", False):
            tid = r.transcription_id
            text = self._tr_done.pop(tid, None) or ""
            if not text:
                fut = self._tr_wait.setdefault(tid, asyncio.get_running_loop().create_future())
                try:
                    text = await asyncio.wait_for(asyncio.shield(fut), timeout=timeout)
                except asyncio.TimeoutError:
                    r2 = await self._guard(self.client(req))  # вдруг событие потерялось — спросим ещё раз
                    if getattr(r2, "pending", False):
                        raise VoiceUnavailable("Telegram слишком долго расшифровывает")
                    text = r2.text or ""
                finally:
                    self._tr_wait.pop(tid, None)
        if not text.strip():
            raise VoiceUnavailable("в голосовом не нашлось слов")
        return {"text": text.strip(), "trial_left": getattr(r, "trial_remains_num", None)}

    async def voice_file(self, chat_id: str, msg_id: int, folder) -> str | None:
        """Голосовое или кружок — во временный файл (для распознавания на этом компьютере)."""
        m = await self._attached(chat_id, msg_id)
        if m is None or not (getattr(m, "voice", None) or getattr(m, "video_note", None)):
            return None
        folder.mkdir(parents=True, exist_ok=True)
        ext = ".mp4" if getattr(m, "video_note", None) else ".ogg"
        dest = folder / f"v{int(time.time() * 1000)}-{int(msg_id)}{ext}"
        path = await self._guard(self.client.download_media(m, file=str(dest)))
        return str(path) if path else None

    async def video_file(self, chat_id: str, msg_id: int, folder, max_bytes: int) -> str | None:
        """Видео, гифка или кружок — во временный файл, если не больше max_bytes (иначе None)."""
        m = await self._attached(chat_id, msg_id)
        if m is None or not (getattr(m, "video", None) or getattr(m, "gif", None) or getattr(m, "video_note", None)):
            return None
        # размер — самого ролика (m.file у сообщения с превью ссылки смотрит на картинку, а не на видео)
        size = int(getattr(m.document, "size", 0) or 0)
        if not size or size > max_bytes:
            return None
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"vid{int(time.time() * 1000)}-{int(msg_id)}.mp4"
        path = await self._guard(self.client.download_media(m, file=str(dest)))
        return str(path) if path else None

    async def video_thumb(self, chat_id: str, msg_id: int) -> bytes | None:
        """Обложка видео от Telegram (один кадр, JPEG) — когда сам ролик слишком большой или разбирать нечем.
        Раньше брался «самый большой» вариант превью, а им бывает и короткое видео — Claude такой запрос отклонил бы."""
        m = await self._attached(chat_id, msg_id)
        if m is None or not getattr(m, "document", None):
            return None
        got = await self._thumb_image(m)
        return got[1] if got and got[0] == "image/jpeg" else None

    async def _event_msg(self, event) -> tuple[dict, dict] | None:
        """(сведения о чате, сообщение) из события Telegram — или None, если чат Yukogram не интересен."""
        if event.chat_id == SERVICE_CHAT:
            return None
        m = event.message
        if getattr(m, "action", None) is not None:
            return None
        chat_id = str(event.chat_id)
        info = self._chats.get(chat_id)
        if info is None:
            chat = await event.get_chat()
            if chat is None or getattr(chat, "is_self", False):
                return None
            info = {"name": _name(chat) or "Без имени", "kind": _event_kind(event),
                    "entity": await event.get_input_chat(), "bot": bool(getattr(chat, "bot", False))}
            self._chats[chat_id] = info
        who = ""
        if not event.out:
            sender = await event.get_sender()
            who = _name(sender) or info["name"]
        self._note_poll(chat_id, m)
        return {"chat_id": chat_id, "name": info["name"], "kind": info["kind"],
                "bot": bool(info.get("bot"))}, msg_dict(m, who)

    async def _on_edit(self, event) -> None:
        """Сообщение изменили (Telegram присылает это и когда меняются только реакции — тогда текст тот же)."""
        if self.on_edited is None:
            return
        try:
            got = await self._event_msg(event)
            if got:
                await self.on_edited(*got)
        except Exception as e:
            if auth_dead(e):
                await self._session_dead(e)
                return
            log.exception("Ошибка при обработке изменённого сообщения")

    async def _on_delete(self, event) -> None:
        if self.on_deleted is None:
            return
        try:
            chat = str(event.chat_id) if getattr(event, "chat_id", None) else None
            await self.on_deleted(chat, list(event.deleted_ids or []))
        except Exception:
            log.exception("Ошибка при обработке удалённых сообщений")

    async def _on_typing(self, update) -> None:
        """Собеседник печатает (или записывает голосовое, кружок, выбирает фото) — или перестал."""
        if self.on_typing is None:
            return
        try:
            chat_id = typing_chat(update)
            if chat_id is not None:
                self.on_typing(chat_id, typing_active(update.action))
        except Exception:
            log.exception("Ошибка при обработке «печатает…»")

    async def _on_transcribed(self, update) -> None:
        """Telegram дорасшифровал голосовое: отдаём текст тому, кто его ждёт."""
        if getattr(update, "pending", False):
            return
        tid, text = update.transcription_id, update.text or ""
        fut = self._tr_wait.get(tid)
        if fut is not None and not fut.done():
            fut.set_result(text)
        else:
            self._tr_done[tid] = text
            while len(self._tr_done) > 50:
                self._tr_done.pop(next(iter(self._tr_done)))

    def _learn_msg(self, m, info: dict) -> dict | None:
        if getattr(m, "action", None) is not None:
            return None
        kind, emoji = media_kind(m)
        text = getattr(m, "raw_text", "") or ""
        if not text and not kind:
            return None
        who = "Я" if m.out else (_name(getattr(m, "sender", None)) or info["name"])
        return {"id": m.id, "t": int(m.date.timestamp()), "from": who,
                "fid": "me" if m.out else str(m.sender_id or ""), "me": bool(m.out), "text": text, "media": kind,
                "emoji": emoji, "fwd": bool(m.fwd_from)}

    async def learning_source(self, chat_id: str, limit: int | None, progress=None,
                              existing: dict | None = None, checkpoint=None) -> dict | None:
        """Скачивает историю чата, чтобы выучить на ней твой стиль. limit=None — весь чат.

        existing — уже выученная переписка с этим чатом: тогда качаются только сообщения новее выученных
        (и более старые — только если раньше скачали не всю историю, а теперь просят больше), и всё
        складывается в одну переписку. progress(n) — сколько сообщений уже получено.

        checkpoint(src[, now=True]) — сохранить уже скачанное: каждые CHECKPOINT_EVERY сообщений и при
        прерывании (выключили Yukogram, пропала связь). Следующее обучение продолжит с того же места.
        """
        self._require()
        peer = await self._peer(chat_id)
        info = self._chats.get(str(chat_id), {"name": str(chat_id), "kind": "private"})
        try:
            return await self._learn(peer, chat_id, info, limit, progress, existing, checkpoint)
        except Exception as e:
            if auth_dead(e):
                await self._session_dead(e)
                raise UserError(AUTH_DEAD) from e
            raise

    async def _learn(self, peer, chat_id, info: dict, limit: int | None, progress, existing: dict | None,
                     checkpoint=None):
        old = list((existing or {}).get("messages") or [])
        counter = [0]
        msgs: list[dict] = []   # первый раз: скачанное, от новых к старым
        new: list[dict] = []    # новее выученного
        older: list[dict] = []  # старше выученного (догрузка истории)
        # Что из скачанного можно сохранить на полпути. Только то, что идёт сплошным куском от известной
        # границы: первое скачивание и догрузка старой истории. Обрыв посреди «новых» не сохраняем — иначе
        # между выученным и скачанным осталась бы дыра, которую следующее обучение не заметит.
        phase = ["first" if not old else "new"]

        def tick() -> None:
            counter[0] += 1
            if progress and counter[0] % 500 == 0:
                progress(counter[0])

        def make(items: list[dict], complete: bool, added: int, base: dict | None = None) -> dict:
            src = exports.make_source(info["name"], info["kind"], items, "telegram", key=f"tg|{chat_id}",
                                      peer=str(chat_id))
            src.update(complete=complete, added=added)
            return _with_ids(src, base)

        def partial() -> dict | None:
            if phase[0] == "first" and msgs:
                return make(list(reversed(msgs)), False, len(msgs))
            if phase[0] == "older" and older:
                merged, added = _merge_messages(old, new + older)
                return make(merged, False, added, existing)
            return None

        async def save_progress() -> None:
            if checkpoint is not None and counter[0] % CHECKPOINT_EVERY == 0:
                src = partial()
                if src is not None:
                    res = checkpoint(src)
                    if res is not None:
                        await res

        try:
            if not old:  # первый раз — как раньше: весь чат или последние limit сообщений
                seen = 0
                async for m in self.client.iter_messages(peer, limit=limit):
                    seen += 1
                    tick()
                    d = self._learn_msg(m, info)
                    if d:
                        msgs.append(d)
                    await save_progress()
                if not msgs:
                    return None
                return make(list(reversed(msgs)), limit is None or seen < limit, len(msgs))

            # 1) новые — от самых свежих назад, пока не дойдём до уже выученных
            last_id = int(existing.get("last_id") or 0)
            last_t = max(int(m.get("t") or 0) for m in old)
            async for m in self.client.iter_messages(peer, **({"min_id": last_id} if last_id else {})):
                tick()
                if not last_id and int(m.date.timestamp()) < last_t:
                    break  # дальше — то, что уже выучено
                d = self._learn_msg(m, info)
                if d:
                    new.append(d)
            # 2) более старые — только если раньше скачали не всю историю, а теперь просят больше
            complete = bool(existing.get("complete"))
            have = len(old) + len(new)
            if not complete and (limit is None or have < limit):
                phase[0] = "older"
                first_id = int(existing.get("first_id") or 0)
                first_t = min(int(m.get("t") or 0) for m in old)
                want = None if limit is None else limit - have
                kw = {"offset_id": first_id} if first_id else {
                    "offset_date": dt.datetime.fromtimestamp(first_t + 1, tz=dt.timezone.utc)}
                seen = 0
                async for m in self.client.iter_messages(peer, limit=want, **kw):
                    seen += 1
                    tick()
                    d = self._learn_msg(m, info)
                    if d:
                        older.append(d)
                    await save_progress()
                complete = want is None or seen < want
            merged, added = _merge_messages(old, new + older)
            return make(merged, complete, added, existing)
        except BaseException:
            # Выключили Yukogram или пропала связь посреди скачивания: сохраняем то, что уже есть
            if checkpoint is not None:
                src = partial()
                if src is not None:
                    try:
                        checkpoint(src, now=True)
                    except Exception:
                        log.exception("Не получилось сохранить уже скачанную часть переписки")
            raise

    # ---- события ----

    async def _on_new(self, event) -> None:
        try:
            if event.chat_id == SERVICE_CHAT:
                if self.on_service is not None:
                    kind = classify_service(getattr(event.message, "raw_text", ""))  # только в памяти
                    if kind:
                        await _call(self.on_service, kind)
                return
            m = event.message
            if getattr(m, "action", None) is not None:
                return
            chat_id = str(event.chat_id)
            info = self._chats.get(chat_id)
            if info is None:
                chat = await event.get_chat()
                if chat is None or getattr(chat, "is_self", False):
                    return
                info = {"name": _name(chat) or "Без имени", "kind": _event_kind(event),
                        "entity": await event.get_input_chat(), "bot": bool(getattr(chat, "bot", False))}
                self._chats[chat_id] = info
            who, mentioned, reply_to_me = "", False, False
            contact = tg_scam = False  # для антимошенника: в контактах ли отправитель, не пометил ли его Telegram
            from_bot = False  # прислал бот — в его чате или в группе
            if not event.out:
                sender = await event.get_sender()
                from_bot = bool(getattr(sender, "bot", False))
                who = _name(sender) or info["name"]
                contact = bool(getattr(sender, "contact", False))
                tg_scam = bool(getattr(sender, "scam", False) or getattr(sender, "fake", False))
                if info["kind"] == "group":
                    mentioned = bool(getattr(m, "mentioned", False))
                    if m.is_reply:
                        try:
                            r = await m.get_reply_message()
                            reply_to_me = bool(r and r.out)
                        except Exception:
                            pass
            self._dialogs_cache = (0.0, self._dialogs_cache[1])
            self._note_poll(chat_id, m)
            await self.on_message({"chat_id": chat_id, "name": info["name"], "kind": info["kind"],
                                   "mentioned": mentioned, "reply_to_me": reply_to_me, "contact": contact,
                                   "tg_scam": tg_scam, "bot": bool(info.get("bot")), "from_bot": from_bot},
                                  msg_dict(m, who))
        except Exception as e:
            if auth_dead(e):
                await self._session_dead(e)
                return
            log.exception("Ошибка при обработке нового сообщения")


    # ---- вложения, стикеры, гифки ----

    # Что в этом чате нельзя отправлять — по коду ошибки Telegram. Для части кодов в Telethon 1.42 нет своего
    # класса (музыка, файлы, кружки) — они приходят общей ForbiddenError с кодом в .message.
    _FORBIDDEN = {"CHAT_SEND_STICKERS_FORBIDDEN": "стикеры", "CHAT_SEND_GIFS_FORBIDDEN": "гифки",
                  "CHAT_SEND_PHOTOS_FORBIDDEN": "фото", "CHAT_SEND_VIDEOS_FORBIDDEN": "видео",
                  "CHAT_SEND_VOICES_FORBIDDEN": "голосовые", "CHAT_SEND_ROUNDVIDEOS_FORBIDDEN": "кружки",
                  "CHAT_SEND_AUDIOS_FORBIDDEN": "музыку", "CHAT_SEND_DOCS_FORBIDDEN": "файлы"}

    @staticmethod
    def _rpc_code(e) -> str:
        """Код ошибки Telegram (CHAT_SEND_PHOTOS_FORBIDDEN): у знакомых Telethon — по классу, у прочих — из .message."""
        from telethon import errors
        for code, cls in errors.rpc_errors_dict.items():
            if type(e) is cls:
                return code
        return str(getattr(e, "message", "") or "").upper()

    async def _send_failed(self, e, media: str = "файлы") -> None:
        """Ошибка отправки -> понятный UserError (или FloodWait). media — что отправляли, если в чате нельзя
        никаких вложений («файлы», «стикеры», «гифки»)."""
        from telethon import errors
        if isinstance(e, errors.FloodWaitError):
            raise _flood(e)
        if auth_dead(e):
            await self._session_dead(e)
            raise UserError(ACCOUNT_DEAD if _account_dead(e) else AUTH_DEAD) from e
        if not isinstance(e, errors.RPCError):
            raise e
        code = self._rpc_code(e)
        if code in self._FORBIDDEN:
            raise UserError(f"В этом чате нельзя отправлять {self._FORBIDDEN[code]}") from e
        if code == "CHAT_SEND_MEDIA_FORBIDDEN":
            raise UserError(f"В этом чате нельзя отправлять {media}") from e
        if code == "CHAT_SEND_PLAIN_FORBIDDEN":  # подпись — это текст
            raise UserError("В этом чате нельзя отправлять текст — отправь без подписи") from e
        if code == "VOICE_MESSAGES_FORBIDDEN":
            raise UserError("Этот человек не принимает голосовые") from e
        if code in ("CHAT_WRITE_FORBIDDEN", "CHAT_ADMIN_REQUIRED"):
            raise UserError("В этот чат нельзя писать") from e
        if code == "USER_BANNED_IN_CHANNEL":
            raise UserError("Тебе запретили писать в этот чат") from e
        if isinstance(e, errors.SlowModeWaitError):
            raise _slow_mode(e) from e
        if isinstance(e, errors.ForbiddenError):
            raise UserError("В этом чате нельзя отправлять такое") from e
        raise UserError(f"Telegram не отправил файл: {e}") from e

    @contextlib.asynccontextmanager
    async def _best_effort_action(self, peer, act):
        """«Отправляет файл…» в чате — лишь украшение: его ошибки (и вход, и выход) отправку не ломают."""
        cm = self.client.action(peer, act)
        try:
            await cm.__aenter__()
        except Exception as e:
            log.info("«Отправляет файл…» не показалось: %s", e)
            cm = None
        try:
            yield
        finally:
            if cm is not None:
                try:
                    await asyncio.wait_for(cm.__aexit__(None, None, None), 5)
                except Exception as e:  # в том числе TimeoutError; отмену (CancelledError) не глотаем
                    log.info("«Отправляет файл…» не закрылось: %s", e)

    async def send_media(self, chat_id: str, groups: list[list[dict]], caption: str = "", reply_to: int | None = None,
                         mark_read: bool = True, typing: bool = False, progress=None, on_sent=None) -> list[dict]:
        """Отправляет файлы: каждая группа — одно сообщение или альбом. Подпись и ответ — только у первой группы.
        progress(done, total, n, of): отправлено байт из общего размера, номер файла (с 1) из скольких.
        on_sent(msgs): группа ушла — её сообщения сразу (свои отправки Telethon обработчикам не отдаёт, а следующая
        группа может и не уйти)."""
        from telethon import errors
        self._require()
        peer = await self._peer(chat_id)
        if mark_read:
            try:
                await self.client.send_read_acknowledge(peer)
            except Exception:
                pass
        total = sum(int(i.get("size") or 0) for g in groups for i in g) or 1
        of = sum(len(g) for g in groups)
        done = n = 0
        sent: list[dict] = []
        photo_errors = (errors.PhotoInvalidDimensionsError, errors.PhotoSaveFileInvalidError,
                        errors.ImageProcessFailedError, errors.PhotoExtInvalidError)
        for gi, group in enumerate(groups):
            if not group:
                continue
            act = {"photo": "photo", "video": "video", "audio": "audio", "voice": "audio"}.get(
                group[0].get("kind"), "document")
            scope = self._best_effort_action(peer, act) if typing else contextlib.nullcontext()
            try:
                async with scope:
                    ups = []  # (элемент, загруженный файл, загруженная обложка)
                    for item in group:
                        n += 1

                        def cb(cur, tot, base=done, k=n, size=int(item.get("size") or 0)):
                            if progress:
                                progress(min(total, base + (size * cur // tot if tot else 0)), total, k, of)
                        f = await self._guard(self.client.upload_file(
                            item["path"], file_name=item.get("name") or None, part_size_kb=512,
                            progress_callback=cb))
                        th = None
                        if item.get("thumb") and item.get("kind") != "photo":
                            th = await self._guard(self.client.upload_file(item["thumb"], file_name="thumb.jpg",
                                                                          part_size_kb=512))
                        done += int(item.get("size") or 0)
                        if progress:
                            progress(min(total, done), total, n, of)
                        ups.append((item, f, th))
                    cap = caption if gi == 0 else ""
                    rep = reply_to if gi == 0 else None

                    async def push(files):
                        media = [input_media(it, f, th) for it, f, th in files]
                        if len(media) == 1:
                            return await self.client.send_file(peer, media[0], caption=cap, reply_to=rep,
                                                           parse_mode=None)
                        return await self.client.send_file(peer, media, caption=[cap] + [""] * (len(media) - 1),
                                                           reply_to=rep, parse_mode=None)
                    try:
                        r = await push(ups)
                    except photo_errors:  # Telegram не принял картинку как фото — отправим файлами
                        r = await push([({**it, "kind": "file"}, f, th) for it, f, th in ups])
            except UserError:
                raise
            except Exception as e:
                await self._send_failed(e)
            # None — Telegram не вернул сообщение (бывает с альбомами): показывать нечего, но группа ушла
            got = [msg_dict(m) for m in (r if isinstance(r, list) else [r]) if m is not None]
            sent += got
            if on_sent:
                on_sent(got)
        return sent

    def _own_docs(self) -> None:
        """Стикеры, наборы и гифки у каждого аккаунта свои: вошёл другой — прежние (и кеш панели) забываем."""
        who = str((self.me or {}).get("id") or "")
        if self._docs_owner != who:
            self._docs_owner = who
            self._docs, self._sets, self._panel_cache = {}, {}, None
            self._folders_cache, self._blocked = None, {}

    def _remember_doc(self, doc) -> str:
        key = str(doc.id)
        self._docs[key] = doc
        while len(self._docs) > 3000:
            self._docs.pop(next(iter(self._docs)))
        return key

    def _sticker_item(self, doc) -> dict:
        from telethon import types
        emoji = next((a.alt or "" for a in doc.attributes if isinstance(a, types.DocumentAttributeSticker)), "")
        return {"id": self._remember_doc(doc), "emoji": emoji,
                "anim": (getattr(doc, "mime_type", "") or "").lower() != "image/webp"}

    async def sticker_panel(self) -> dict:
        """Недавние, избранные и наборы стикеров; Telegram спрашиваем не чаще раза в 10 минут."""
        from telethon import errors, functions
        self._require()
        self._own_docs()
        if self._panel_cache and time.monotonic() - self._panel_cache[0] < 600:
            return self._panel_cache[1]
        try:
            recent = await self._guard(self.client(functions.messages.GetRecentStickersRequest(hash=0)))
            faved = await self._guard(self.client(functions.messages.GetFavedStickersRequest(hash=0)))
            allst = await self._guard(self.client(functions.messages.GetAllStickersRequest(hash=0)))
        except errors.FloodWaitError as e:
            raise _flood(e)
        except errors.RPCError as e:
            raise UserError(f"Telegram не показал стикеры: {e}")
        sets = []
        for st in getattr(allst, "sets", None) or []:
            self._sets[str(st.id)] = (st.id, st.access_hash)
            sets.append({"id": str(st.id), "title": st.title, "count": int(st.count or 0)})
        panel = {"recent": [self._sticker_item(d) for d in getattr(recent, "stickers", None) or []],
                 "faved": [self._sticker_item(d) for d in getattr(faved, "stickers", None) or []],
                 "sets": sets}
        self._panel_cache = (time.monotonic(), panel)
        return panel

    async def sticker_set(self, set_id: str) -> list[dict]:
        from telethon import errors, functions, types
        self._require()
        self._own_docs()
        ref = self._sets.get(str(set_id))
        if ref is None:
            self._panel_cache = None  # «ещё раз» — и наборы спросим у Telegram заново
            raise UserError("Не нашёл этот набор — открой панель ещё раз")
        try:
            r = await self._guard(self.client(functions.messages.GetStickerSetRequest(
                types.InputStickerSetID(id=ref[0], access_hash=ref[1]), hash=0)))
        except errors.FloodWaitError as e:
            raise _flood(e)
        except errors.RPCError as e:
            raise UserError(f"Telegram не показал набор: {e}")
        return [self._sticker_item(d) for d in getattr(r, "documents", None) or []]

    async def saved_gifs(self) -> list[dict]:
        from telethon import errors, functions, types
        self._require()
        self._own_docs()
        try:
            r = await self._guard(self.client(functions.messages.GetSavedGifsRequest(hash=0)))
        except errors.FloodWaitError as e:
            raise _flood(e)
        except errors.RPCError as e:
            raise UserError(f"Telegram не показал гифки: {e}")
        out = []
        for d in getattr(r, "gifs", None) or []:
            v = next((a for a in d.attributes if isinstance(a, types.DocumentAttributeVideo)), None)
            out.append({"id": self._remember_doc(d), "w": int(getattr(v, "w", 0) or 0),
                        "h": int(getattr(v, "h", 0) or 0)})
        return out

    async def doc_thumb(self, doc_id: str) -> tuple[str, bytes] | None:
        """Картинка стикера или гифки: превью от Telegram, у обычного (webp) стикера — сам файл, а если у гифки
        есть лишь размытый «стриппед»-снимок — он (настоящий JPEG). Нет картинки или Telegram отказал — None."""
        from telethon import types
        if not self.ready():
            return None
        self._own_docs()
        doc = self._docs.get(str(doc_id))
        if doc is None:
            return None
        thumbs = getattr(doc, "thumbs", None) or []
        still = sorted((t for t in thumbs if isinstance(t, (types.PhotoSize, types.PhotoCachedSize))),
                       key=lambda t: -((getattr(t, "w", 0) or 0) * (getattr(t, "h", 0) or 0)))
        blurry = sorted((t for t in thumbs if isinstance(t, types.PhotoStrippedSize)),
                        key=lambda t: -len(t.bytes or b""))
        try:
            data = b""
            if still:
                data = bytes(await self._guard(self.client.download_media(doc, bytes, thumb=still[0])) or b"")
            elif (getattr(doc, "mime_type", "") or "").lower() == "image/webp" and (doc.size or 0) <= STICKER_MAX_BYTES:
                data = bytes(await self._guard(self.client.download_media(doc, bytes)) or b"")
            if not image_mime(data) and blurry:
                data = bytes(await self._guard(self.client.download_media(doc, bytes, thumb=blurry[0])) or b"")
        except UserError:
            raise
        except Exception as e:
            log.info("Картинка документа %s не скачалась: %s", doc_id, e)
            return None
        mime = image_mime(data) if data else ""
        return (mime, data) if mime else None

    async def send_doc(self, chat_id: str, doc_id: str, reply_to: int | None = None, mark_read: bool = True) -> dict:
        """Отправляет стикер или гифку из панели (документ, который показал sticker_panel / saved_gifs).
        Если Telegram не вернул сообщение — {"media": ...} без id (ушло, но показать нечего)."""
        from telethon import errors, types
        self._require()
        self._own_docs()
        doc = self._docs.get(str(doc_id))
        if doc is None:
            self._panel_cache = None  # «открой панель ещё раз» — и она спросит Telegram заново
            raise UserError("Не нашёл этот стикер — открой панель ещё раз")
        sticker = any(isinstance(a, types.DocumentAttributeSticker) for a in getattr(doc, "attributes", None) or [])
        peer = await self._send_peer(chat_id, mark_read)
        try:
            m = await self.client.send_file(peer, doc, reply_to=reply_to)
        except errors.FileReferenceExpiredError:
            self._panel_cache = None
            self._docs.pop(str(doc_id), None)
            raise UserError("Не нашёл этот стикер — открой панель ещё раз")
        except Exception as e:
            await self._send_failed(e, media="стикеры" if sticker else "гифки")
        return msg_dict(m) if m is not None else {"media": "sticker" if sticker else "gif"}

    async def voice_bytes(self, chat_id: str, msg_id: int) -> bytes | None:
        """Звук голосового сообщения (Ogg) — чтобы проиграть в окне; больше 20 МБ не берём."""
        m = await self._attached(chat_id, msg_id)
        if m is None or not getattr(m, "voice", None) or (getattr(m.file, "size", 0) or 0) > 20 * 1024 * 1024:
            return None
        data = await self._guard(self.client.download_media(m, bytes))
        return bytes(data) if data else None

    # ---- действия с чатом, папки Telegram ----

    @staticmethod
    def _dialog_flags(d) -> dict:
        """Закреп, архив, «без звука» (до какого времени), метка «непрочитано» и «есть в контактах» у диалога Telethon."""
        return {"pinned": bool(d.pinned), "archived": bool(d.archived),
                "muted_until": _ts(getattr(getattr(d.dialog, "notify_settings", None), "mute_until", None)),
                "unread_mark": bool(getattr(d.dialog, "unread_mark", False)),
                "contact": bool(d.is_user and getattr(d.entity, "contact", False))}

    def chat_flags(self, chat_id: str) -> dict:
        c = self._chats.get(str(chat_id)) or {}
        return {"pinned": bool(c.get("pinned")), "archived": bool(c.get("archived")),
                "muted_until": int(c.get("muted_until") or 0), "unread_mark": bool(c.get("unread_mark"))}

    def muted(self, chat_id: str) -> bool:
        return self.chat_flags(chat_id)["muted_until"] > time.time()

    def _set_flags(self, chat_id: str, **flags) -> None:
        """Запоминает, что поменялось с телефона; следующий список чатов — свежий из Telegram."""
        c = self._chats.get(str(chat_id))
        if c is not None:
            c.update(flags)
        self._dialogs_cache = (0.0, self._dialogs_cache[1])

    async def is_blocked(self, chat_id: str) -> bool:
        """Заблокирован ли собеседник (только личка); ответ помним 5 минут. Не вышло спросить — «нет»: меню всё равно откроется."""
        from telethon import errors, functions
        self._require()
        cid = str(chat_id)
        known = self._chats.get(cid)
        kind = known["kind"] if known else ("private" if int(cid) > 0 else "group")
        if chat_type(cid, kind) != "private" or int(cid) == SERVICE_CHAT:
            return False
        self._own_docs()
        got = self._blocked.get(cid)
        if got and time.monotonic() - got[0] < 300:
            return got[1]
        try:
            full = await self._guard(self.client(functions.users.GetFullUserRequest(await self._peer(cid))))
        except (errors.FloodWaitError, errors.RPCError) as e:
            log.warning("Не получилось узнать, заблокирован ли чат: %s", type(e).__name__)
            if isinstance(e, errors.FloodWaitError):  # долгое ожидание — не спрашиваем заново, пока оно не кончится
                self._blocked[cid] = (time.monotonic() + e.seconds - 300, False)
            return False
        self._blocked[cid] = (time.monotonic(), bool(full.full_user.blocked))
        return self._blocked[cid][1]

    async def folders(self) -> list[dict]:
        """Папки Telegram как правила (folder_rule); Telegram спрашиваем не чаще раза в 5 минут, списку чатов не мешаем."""
        import copy
        from telethon import errors, functions
        self._require()
        self._own_docs()
        cache = self._folders_cache
        if cache and time.monotonic() - cache[0] < 300:
            return copy.deepcopy(cache[1])
        try:
            r = await self._guard(self.client(functions.messages.GetDialogFiltersRequest()))
        except (errors.FloodWaitError, errors.RPCError) as e:
            log.warning("Не получилось прочитать папки Telegram: %s", type(e).__name__)
            old = cache[1] if cache else []
            if isinstance(e, errors.FloodWaitError):  # долгое ожидание — не спрашиваем заново, пока оно не кончится
                self._folders_cache = (time.monotonic() + e.seconds - 300, old)
            return copy.deepcopy(old)
        rules = [x for x in (folder_rule(f) for f in getattr(r, "filters", r) or []) if x]
        self._folders_cache = (time.monotonic(), rules)
        return copy.deepcopy(rules)

    async def _on_chat_update(self, update) -> None:
        """Телефон поменял закреп, архив, звук, метку «непрочитано», блокировку или папки — подхватываем."""
        from telethon import types
        try:
            self._own_docs()
            u = update
            if isinstance(u, types.UpdateNotifySettings) and isinstance(u.peer, types.NotifyPeer):
                self._flag_changed(_peer_key(u.peer.peer), "muted_until",
                                   _ts(getattr(u.notify_settings, "mute_until", None)))
            elif isinstance(u, types.UpdateDialogPinned) and isinstance(u.peer, types.DialogPeer):
                self._flag_changed(_peer_key(u.peer.peer), "pinned", bool(u.pinned))
            elif isinstance(u, types.UpdateDialogUnreadMark) and isinstance(u.peer, types.DialogPeer) \
                    and u.saved_peer_id is None:  # метка темы монофорума — не всего чата
                self._flag_changed(_peer_key(u.peer.peer), "unread_mark", bool(u.unread))
            elif isinstance(u, types.UpdateFolderPeers):
                for fp in u.folder_peers:
                    self._flag_changed(_peer_key(fp.peer), "archived", fp.folder_id == 1)
            elif isinstance(u, types.UpdatePeerBlocked):
                key = _peer_key(u.peer_id)
                if key and not u.blocked_my_stories_from:  # иначе это «скрыть мои истории», а не чёрный список
                    self._blocked[key] = (time.monotonic(), bool(u.blocked))
            elif isinstance(u, (types.UpdatePinnedDialogs, types.UpdateDialogFilter, types.UpdateDialogFilters,
                                types.UpdateDialogFilterOrder)):  # что именно — не разбираем, читаем заново
                if not isinstance(u, types.UpdatePinnedDialogs):
                    self._folders_cache = None
                self._dialogs_cache = (0.0, self._dialogs_cache[1])
                if self.on_flags:
                    self.on_flags(None, {})
        except Exception:
            log.exception("Не получилось разобрать изменение чата с телефона")

    def _flag_changed(self, chat_id: str | None, field: str, value) -> None:
        if not chat_id:
            return
        self._set_flags(chat_id, **{field: value})
        if self.on_flags:
            self.on_flags(chat_id, {field: value})

    # ---- действия с чатом ----

    async def _chat_peer(self, chat_id: str):
        """Адресат действия: Telegram подключён и это не служебный чат «Telegram»."""
        self._check_chat(chat_id)
        return await self._peer(chat_id)

    def _check_chat(self, chat_id: str) -> None:
        self._require()
        if int(chat_id) == SERVICE_CHAT:
            raise UserError(SERVICE_CHAT_TEXT)

    async def _run(self, coro, what: str):
        """Выполняет запрос к Telegram; отказы Telegram — по-русски («Telegram не {what}»), медленный режим группы — со
        временем (_slow_mode: код SLOWMODE_WAIT_N Telethon узнаёт по шаблону, таблицы _ask его не найдут)."""
        from telethon import errors
        try:
            return await self._guard(coro)
        except errors.FloodWaitError as e:
            raise _flood(e) from e
        except errors.SlowModeWaitError as e:
            raise _slow_mode(e) from e
        except errors.UserCreatorError as e:
            raise UserError("Ты создатель — Telegram не даёт создателю просто выйти. Удали группу или канал "
                            "в Telegram на телефоне или передай права владельца") from e
        except errors.PinnedDialogsTooMuchError as e:
            raise UserError("Закреплено уже слишком много чатов — сначала открепи какой-нибудь") from e
        except errors.ChannelsTooMuchError as e:
            raise UserError("Ты уже в слишком многих группах и каналах — выйди из ненужных и попробуй снова") from e
        except errors.RPCError as e:
            raise UserError(f"Telegram не {what}: {e}") from e

    async def _act(self, req, what: str):
        return await self._run(self.client(req), what)

    async def _kind_of(self, chat_id: str) -> str:
        """Вид чата для действий, которые нельзя перепутать (очистить, удалить, выйти, блок). Чата нет в списке —
        обновляем список один раз; группу так и не нашли — отказ, а не догадка «личка»."""
        self._check_chat(chat_id)
        cid = str(chat_id)
        if cid not in self._chats and int(cid) < 0:
            await self.dialogs(force=True)
            if cid not in self._chats:
                raise UserError("Не нашёл этот чат в списке — обнови список чатов и попробуй снова")
        known = self._chats.get(cid)
        return chat_type(cid, known["kind"] if known else ("private" if int(cid) > 0 else "group"))

    async def set_mute(self, chat_id: str, until: int) -> int:
        """until: 0 — включить звук, MUTE_FOREVER — навсегда, иначе unix-время. Остальные настройки уведомлений не трогаем."""
        from telethon import functions, types
        peer = await self._chat_peer(chat_id)
        notify = types.InputNotifyPeer(peer)
        what = "включил звук" if not until else "выключил звук"
        cur = await self._act(functions.account.GetNotifySettingsRequest(notify), what)  # не прочитали — не трогаем

        def old(name):
            return getattr(cur, name, None)
        settings = types.InputPeerNotifySettings(
            mute_until=int(until), show_previews=old("show_previews"), silent=old("silent"), sound=old("other_sound"),
            stories_muted=old("stories_muted"), stories_hide_sender=old("stories_hide_sender"),
            stories_sound=old("stories_other_sound"))
        await self._act(functions.account.UpdateNotifySettingsRequest(notify, settings), what)
        self._set_flags(chat_id, muted_until=int(until))
        return int(until)

    async def set_pinned(self, chat_id: str, pinned: bool) -> None:
        from telethon import functions, types
        peer = await self._chat_peer(chat_id)
        await self._act(functions.messages.ToggleDialogPinRequest(types.InputDialogPeer(peer), pinned=pinned),
                        "закрепил чат" if pinned else "открепил чат")
        self._set_flags(chat_id, pinned=pinned)

    async def set_archived(self, chat_id: str, archived: bool) -> None:
        from telethon import functions, types
        peer = await self._chat_peer(chat_id)
        await self._act(functions.folders.EditPeerFoldersRequest([types.InputFolderPeer(peer, 1 if archived else 0)]),
                        "убрал чат в архив" if archived else "вернул чат из архива")
        self._set_flags(chat_id, archived=archived)

    async def set_unread_mark(self, chat_id: str, unread: bool) -> None:
        from telethon import functions, types
        peer = await self._chat_peer(chat_id)
        await self._act(functions.messages.MarkDialogUnreadRequest(types.InputDialogPeer(peer), unread=unread),
                        "пометил чат")
        self._set_flags(chat_id, unread_mark=unread)

    async def read_chat(self, chat_id: str) -> None:
        """Прочитать чат и снять метку «непрочитано»."""
        peer = await self._chat_peer(chat_id)
        await self._run(self.client.send_read_acknowledge(peer), "отметил чат прочитанным")
        self._dialogs_cache = (0.0, self._dialogs_cache[1])
        if self.chat_flags(chat_id)["unread_mark"]:
            await self.set_unread_mark(chat_id, False)

    async def _wipe_history(self, peer, just_clear: bool, revoke: bool, what: str, retry_hint: str) -> None:
        """Telegram чистит историю кусками: повторяем, пока он не скажет, что всё (offset == 0)."""
        from telethon import functions
        for _ in range(100):
            r = await self._act(functions.messages.DeleteHistoryRequest(
                peer, max_id=0, just_clear=just_clear, revoke=revoke), what)
            if not (getattr(r, "offset", 0) or 0) > 0:
                return
        raise UserError(f"Telegram очистил не всё — нажми «{retry_hint}» ещё раз")

    async def clear_history(self, chat_id: str, both: bool = False) -> None:
        """Личка, обычная группа, супергруппа; both — убрать и у собеседника (только личка)."""
        from telethon import functions
        kind = await self._kind_of(chat_id)
        peer = await self._chat_peer(chat_id)
        if kind == "channel":
            raise UserError("В канале историю очистить нельзя — можно только отписаться")
        if kind == "super":
            last = await self._run(self.client.get_messages(peer, limit=1), "очистил историю")
            await self._act(functions.channels.DeleteHistoryRequest(
                peer, max_id=last[0].id if last else 0, for_everyone=False), "очистил историю")
        else:
            await self._wipe_history(peer, True, both and kind == "private", "очистил историю", "Очистить историю")
        self._dialogs_cache = (0.0, self._dialogs_cache[1])

    async def delete_chat(self, chat_id: str, both: bool = False) -> None:
        """Личка и обычная группа (из группы сначала выходим)."""
        from telethon import errors, functions, types
        kind = await self._kind_of(chat_id)
        peer = await self._chat_peer(chat_id)
        if kind == "private":
            await self._wipe_history(peer, False, both, "удалил чат", "Удалить чат")
        elif kind == "basic":
            try:
                await self._act(functions.messages.DeleteChatUserRequest(abs(int(chat_id)), types.InputUserSelf()),
                                "вышел из группы")
            except UserError as e:
                if not isinstance(e.__cause__, errors.UserNotParticipantError):  # уже вышел раньше — просто чистим
                    raise
            await self._wipe_history(peer, False, False, "удалил чат", "Удалить чат")
        else:
            raise UserError("Из этого чата можно только выйти")
        self._set_flags(chat_id, joined=False)

    async def leave(self, chat_id: str) -> None:
        """Супергруппа и канал."""
        from telethon import functions
        if await self._kind_of(chat_id) not in ("super", "channel"):
            raise UserError("Из обычной группы выходят через «Удалить чат»")
        peer = await self._chat_peer(chat_id)
        await self._act(functions.channels.LeaveChannelRequest(peer), "вышел из чата")
        self._set_flags(chat_id, joined=False)

    async def set_blocked(self, chat_id: str, blocked: bool) -> None:
        from telethon import functions
        if await self._kind_of(chat_id) != "private":
            raise UserError("Заблокировать можно только человека")
        peer = await self._chat_peer(chat_id)
        req = functions.contacts.BlockRequest if blocked else functions.contacts.UnblockRequest
        await self._act(req(peer), "заблокировал" if blocked else "разблокировал")
        self._own_docs()
        self._blocked[str(chat_id)] = (time.monotonic(), blocked)

    async def create_chat(self, kind: str, title: str, about: str = "", members: list[str] | None = None) -> dict:
        """Новая группа (супергруппа) или канал; кого не удалось позвать — в missing, сама группа остаётся."""
        from telethon import functions, types, utils
        self._require()
        r = await self._act(functions.channels.CreateChannelRequest(
            title=title, about=about, megagroup=kind == "group", broadcast=kind == "channel"),
            "создал группу" if kind == "group" else "создал канал")
        ch = next((c for c in getattr(r, "chats", None) or [] if isinstance(c, types.Channel)), None)
        if ch is None:
            raise UserError("Telegram не создал чат — попробуй ещё раз")
        cid = str(utils.get_peer_id(ch))
        self._chats[cid] = {"name": title, "kind": kind, "entity": utils.get_input_peer(ch), "can_post": True,
                            "joined": True, "username": "", "pinned": False, "archived": False, "muted_until": 0,
                            "unread_mark": False, "rights": {"delete_any": True, "pin": True, "noforwards": False}}
        self._dialogs_cache = (0.0, self._dialogs_cache[1])
        missing: list[str] = []
        if kind == "group" and members:
            missing = [str(m) for m in members]
            try:
                users = [utils.get_input_user(await self._chat_peer(m)) for m in members]
                got = await self._guard(self.client(functions.channels.InviteToChannelRequest(
                    channel=utils.get_input_peer(ch), users=users)))
                missing = [str(x.user_id) for x in getattr(got, "missing_invitees", None) or []]
            except Exception as e:  # группа уже создана — не теряем её из-за приглашений
                log.warning("Не получилось позвать участников в новую группу: %s", type(e).__name__)
        return {"id": cid, "name": title, "kind": kind, "missing": missing}

    # ---- контакты и свой профиль ----

    def _mine(self) -> None:
        """Вошёл другой аккаунт — чужие ответы про контакты забываем."""
        me = str((self.me or {}).get("id") or "")
        if me != self._contacts_owner:
            self._contacts_owner = me
            self._contacts_known.clear()

    async def _ask(self, req, what: str, table: dict | None = None):
        """Как _act, но известные отказы Telegram — по-русски: по table (код ошибки → текст), без него — PROFILE_ERRORS
        (профиль и контакты)."""
        from telethon import errors
        table = PROFILE_ERRORS if table is None else table
        try:
            return await self._act(req, what)
        except UserError as e:
            cause = e.__cause__
            if isinstance(cause, errors.RPCError) and not isinstance(e, FloodWait):
                code = self._rpc_code(cause)
                if code in table:
                    raise UserError(table[code]) from cause
            raise

    async def _contact_peer(self, uid: str):
        self._require()
        self._mine()
        cid = person_id(uid, (self.me or {}).get("id"))
        return await self._peer(cid)

    def _know_contact(self, item: dict, u=None) -> None:
        """Человек теперь (или уже) в контактах: помним и пишем ему можно, даже если переписки не было."""
        from telethon import utils
        cid = item["id"]
        self._contacts_known[cid] = item
        c = self._chats.get(cid)
        if c is not None:
            c.update(name=item["name"], contact=True, joined=True, can_post=True)
        elif u is not None:
            self._chats[cid] = {"name": item["name"], "kind": "private", "entity": utils.get_input_peer(u),
                                "can_post": True, "joined": True, "username": item["username"], "contact": True}

    async def contacts(self) -> list[dict]:
        """Контакты аккаунта (без порядка); каждый попадает в _chats — ему сразу можно писать."""
        from telethon import functions
        self._require()
        self._mine()
        r = await self._ask(functions.contacts.GetContactsRequest(hash=0), "показал контакты")
        for k, v in self._contacts_known.items():  # полный список — окончательный ответ: кого в нём нет, тот не контакт
            if v is not None:
                self._contacts_known[k] = None
        users = {u.id: u for u in getattr(r, "users", None) or []}
        out = []
        for c in getattr(r, "contacts", None) or []:
            u = users.get(c.user_id)
            if u is None or getattr(u, "deleted", False) or getattr(u, "bot", False) \
                    or getattr(u, "is_self", False) or u.id == SERVICE_CHAT:
                continue
            item = contact_dict(u, c.mutual)
            self._know_contact(item, u)
            out.append(item)
        return out

    async def import_contact(self, phone: str, first: str, last: str) -> dict | None:
        """Добавить по номеру. None — такого номера в Telegram нет."""
        from telethon import functions, types
        self._require()
        self._mine()
        client_id = random.randrange(1, 2 ** 62)
        r = await self._ask(functions.contacts.ImportContactsRequest([types.InputPhoneContact(
            client_id=client_id, phone=str(phone).strip(), first_name=first, last_name=last)]), "добавил контакт")
        if client_id in (getattr(r, "retry_contacts", None) or []):
            raise UserError("Telegram сейчас не дал добавить этот номер — попробуй позже")
        got = next((i for i in getattr(r, "imported", None) or [] if i.client_id == client_id), None)
        u = next((x for x in getattr(r, "users", None) or [] if got is not None and x.id == got.user_id), None)
        if u is None:
            return None
        if getattr(u, "is_self", False) or str(u.id) == str((self.me or {}).get("id")):
            raise UserError("Это ты сам — себя в контакты не добавляют")
        if getattr(u, "deleted", False) or getattr(u, "bot", False) or u.id == SERVICE_CHAT:
            return None
        item = contact_dict(u)
        self._know_contact(item, u)
        self._set_flags(item["id"], contact=True)
        return item

    def _known_phone(self, cid: str) -> str:
        return ((self._contacts_known.get(cid) or {}).get("phone") or "").lstrip("+")

    async def save_contact(self, uid: str, first: str, last: str) -> dict:
        """Сохранить человека в контакты (или переименовать контакт); свой номер ему не открываем."""
        from telethon import functions, utils
        peer = await self._contact_peer(uid)
        cid = str(int(str(uid).strip()))
        phone = self._known_phone(cid)
        r = await self._ask(functions.contacts.AddContactRequest(
            id=utils.get_input_user(peer), first_name=first, last_name=last, phone=phone,
            add_phone_privacy_exception=False), "сохранил контакт")
        u = next((x for x in getattr(r, "users", None) or [] if str(x.id) == cid), None)
        item = contact_dict(u) if u is not None else contact_item(cid, first, last, phone=phone)
        self._know_contact(item, u)
        self._set_flags(cid, contact=True, name=item["name"])
        return item

    async def delete_contact(self, uid: str) -> dict:
        """Убрать из контактов; переписка остаётся. Отдаёт имя, которое теперь видно в чатах."""
        from telethon import functions, utils
        peer = await self._contact_peer(uid)
        cid = str(int(str(uid).strip()))
        r = await self._ask(functions.contacts.DeleteContactsRequest(id=[utils.get_input_user(peer)]),
                            "удалил контакт")
        u = next((x for x in getattr(r, "users", None) or [] if str(x.id) == cid), None)
        name = _name(u) or self.chat_info(cid)["name"]
        self._contacts_known[cid] = None
        self._set_flags(cid, contact=False, name=name)
        return {"id": cid, "name": name}

    async def is_contact(self, uid: str, known: bool | None = None) -> bool:
        """В контактах ли человек. Не вышло узнать — «нет»: меню всё равно откроется."""
        from telethon import errors, functions, utils
        self._require()
        try:
            cid = person_id(uid, (self.me or {}).get("id"))
        except UserError:
            return False
        self._mine()
        if known is not None:  # свежий ответ профиля важнее всего, что помним
            if not known:
                self._contacts_known[cid] = None
            elif self._contacts_known.get(cid) is None:
                self._contacts_known[cid] = contact_item(cid, self.chat_info(cid)["name"])
            return bool(known)
        if cid in self._contacts_known:
            return self._contacts_known[cid] is not None
        c = self._chats.get(cid)
        if c is not None and "contact" in c:
            return bool(c["contact"])
        try:
            peer = await self._peer(cid)
            r = await self._guard(self.client(functions.users.GetUsersRequest(id=[utils.get_input_user(peer)])))
            u = next((x for x in r or [] if str(getattr(x, "id", "")) == cid), None)
        except (errors.RPCError, UserError, ValueError, TypeError) as e:
            log.warning("Не получилось узнать, в контактах ли человек: %s", type(e).__name__)
            return False
        item = contact_dict(u) if u is not None and getattr(u, "contact", False) else None
        self._contacts_known[cid] = item
        return item is not None

    def _me_changed(self, u) -> None:
        """Свой профиль поменялся (имя, @, Premium): окно узнаёт сразу, а не при следующем входе."""
        now = {"name": _name(u), "username": getattr(u, "username", None) or "",
               "premium": bool(getattr(u, "premium", False))}
        if self.me is not None and any(self.me.get(k) != v for k, v in now.items()):
            self.me.update(now)
            self.on_status(self.status())

    async def _full_me(self):
        """Свой полный профиль: (User, UserFull)."""
        from telethon import functions, types
        r = await self._ask(functions.users.GetFullUserRequest(types.InputUserSelf()), "показал профиль")
        full = getattr(r, "full_user", None)
        u = next((x for x in getattr(r, "users", None) or [] if full is not None and x.id == full.id), None)
        if u is None:
            raise UserError("Telegram не показал профиль — попробуй ещё раз")
        return u, full

    async def my_profile(self) -> dict:
        from telethon import types
        self._require()
        u, full = await self._full_me()
        self._me_changed(u)
        digits = re.sub(r"\D", "", getattr(u, "phone", None) or "")
        return {"id": str(u.id), "first_name": getattr(u, "first_name", None) or "",
                "last_name": getattr(u, "last_name", None) or "", "about": getattr(full, "about", None) or "",
                "username": getattr(u, "username", None) or "", "phone": "+" + digits if digits else "",
                "premium": bool(getattr(u, "premium", False)),
                "photo": isinstance(getattr(full, "profile_photo", None), types.Photo)}

    async def update_profile(self, first: str, last: str, about: str) -> dict:
        from telethon import functions
        self._require()
        u = await self._ask(functions.account.UpdateProfileRequest(first_name=first, last_name=last, about=about),
                            "сохранил профиль")
        self._me_changed(u)
        return await self.my_profile()

    async def _username(self, name: str, save: bool):
        """Проверить (save=False) или занять (save=True) имя пользователя; пустое при сохранении — убрать @."""
        from telethon import functions
        self._require()
        name = (name or "").strip().lstrip("@")
        if save:
            return await self._ask(functions.account.UpdateUsernameRequest(username=name), "сменил имя пользователя")
        return bool(await self._ask(functions.account.CheckUsernameRequest(username=name),
                                    "проверил имя пользователя"))

    async def check_username(self, name: str) -> bool:
        return await self._username(name, False)

    async def set_username(self, name: str) -> dict:
        self._me_changed(await self._username(name, True))
        return await self.my_profile()

    async def set_photo(self, path: str) -> dict:
        from telethon import functions
        self._require()
        try:
            with open(path, "rb") as f:
                ext = "png" if image_mime(f.read(16)) == "image/png" else "jpg"
        except OSError as e:
            raise UserError("Не получилось открыть эту картинку — выбери другую") from e
        # Telegram берёт тип по имени файла, а у временного файла имя ".bin"; обрыв связи тут — не «плохая картинка»
        f = await self._run(self.client.upload_file(path, file_name="photo." + ext), "загрузил фото")
        await self._ask(functions.photos.UploadProfilePhotoRequest(file=f), "поставил фото")
        return await self.my_profile()

    async def delete_photo(self) -> dict:
        from telethon import functions, types, utils
        self._require()
        _, full = await self._full_me()
        photo = getattr(full, "profile_photo", None)
        if not isinstance(photo, types.Photo):
            raise UserError("Фото профиля и так нет")
        await self._ask(functions.photos.DeletePhotosRequest(id=[utils.get_input_photo(photo)]), "удалил фото")
        return await self.my_profile()

    async def my_photo(self) -> tuple[str, bytes] | None:
        """Своё фото профиля (тип, байты). Нет фото или нет связи — None."""
        if not self.ready():
            return None
        try:
            data = await self._guard(self.client.download_profile_photo("me", file=bytes, download_big=True))
        except Exception as e:
            log.warning("Не получилось скачать своё фото профиля: %s", type(e).__name__)
            return None
        mime = image_mime(data) if isinstance(data, (bytes, bytearray)) else ""
        return (mime, bytes(data)) if mime in IMAGE_MIMES else None

    async def privacy(self) -> dict[str, dict]:
        from telethon import functions, types
        self._require()
        out = {}
        for key, name in PRIVACY_KEYS:
            r = await self._ask(functions.account.GetPrivacyRequest(key=getattr(types, name)()),
                                "показал настройки конфиденциальности")
            out[key] = privacy_rule(r.rules)
        return out

    async def set_privacy(self, key: str, value: str) -> dict:
        """Кто видит: all | contacts | nobody. Исключения (люди и чаты) берём свежими из Telegram и сохраняем."""
        from telethon import functions, types
        self._require()
        name = dict(PRIVACY_KEYS).get(key)
        if name is None:
            raise UserError("Не понял, какую настройку поменять")
        if value not in PRIVACY_VALUES:
            raise UserError("Такого варианта здесь нет")
        key_obj = getattr(types, name)()
        cur = await self._ask(functions.account.GetPrivacyRequest(key=key_obj), "показал настройки конфиденциальности")
        rules = privacy_input(cur.rules, getattr(cur, "users", None) or [], value)
        r = await self._ask(functions.account.SetPrivacyRequest(key=key_obj, rules=rules),
                            "сохранил настройку конфиденциальности")
        return privacy_rule(r.rules)

    # ---- действия с сообщениями ----

    def rights(self, chat_id: str) -> dict:
        """Что тебе можно с сообщениями в чате (msg_rights). Прав чата не знаем — по его виду или по знаку номера."""
        c = self._chats.get(str(chat_id)) or {}
        if c.get("rights"):
            return dict(c["rights"])
        kind = c.get("kind")
        if not kind:
            try:
                kind = "private" if int(chat_id) > 0 else "group"
            except (TypeError, ValueError):
                kind = "group"  # не номер — как незнакомая группа
        return msg_rights(None, kind)

    def _msg_dicts(self, chat_id: str, msgs) -> list[dict]:
        """Сообщения Telethon -> msg_dict, кто — как в history; пустые (не из этого чата) и служебные — мимо."""
        name = (self._chats.get(str(chat_id)) or {}).get("name", "")
        out = []
        for m in msgs or []:
            if m is None or getattr(m, "action", None) is not None:
                continue
            who = "" if m.out else (_name(getattr(m, "sender", None)) or name)
            self._note_poll(chat_id, m)
            out.append(msg_dict(m, who))
        return out

    async def messages(self, chat_id: str, ids: list[int]) -> list[dict]:
        """Сообщения этого чата по номерам (не больше 100), по порядку ids. Номера из других чатов Telethon отдаёт
        пустыми — их здесь нет."""
        self._check_chat(chat_id)
        ids = [int(i) for i in ids][:100]
        if not ids:
            return []
        peer = await self._peer(chat_id)
        return self._msg_dicts(chat_id, await self._run(self.client.get_messages(peer, ids=ids), "показал сообщения"))

    async def edit_message(self, chat_id: str, mid: int, text: str) -> dict | None:
        """Новый текст сообщения — обычным текстом. Изменённое сообщение, None — Telegram его не вернул.
        Своё ли оно, не старое ли, не длинное ли — проверяет движок."""
        from telethon import functions, types
        peer = await self._chat_peer(chat_id)
        r = await self._ask(functions.messages.EditMessageRequest(peer=peer, id=int(mid), message=text),
                            "изменил сообщение", MSG_ERRORS)
        self._dialogs_cache = (0.0, self._dialogs_cache[1])  # изменили последнее — в списке чатов новый текст
        for u in getattr(r, "updates", None) or []:
            if isinstance(u, (types.UpdateEditMessage, types.UpdateEditChannelMessage)) \
                    and getattr(u.message, "id", None) == int(mid):
                return msg_dict(u.message)
        return None

    async def delete_messages(self, chat_id: str, ids: list[int], revoke: bool) -> None:
        """Удалить сообщения; revoke — и у собеседника (личка, обычная группа). В супергруппе и канале — всегда у всех.
        В личке и обычной группе Telegram удаляет по номеру, без чата: что номера этого чата, проверяет движок."""
        from telethon import functions, utils
        kind = await self._kind_of(chat_id)  # чат не нашёлся в списке — отказ, а не догадка
        peer = await self._chat_peer(chat_id)
        ids = [int(i) for i in ids]
        if kind in ("super", "channel"):
            req = functions.channels.DeleteMessagesRequest(channel=utils.get_input_channel(peer), id=ids)
        else:
            req = functions.messages.DeleteMessagesRequest(id=ids, revoke=bool(revoke))
        await self._ask(req, "удалил сообщения", MSG_ERRORS)
        self._dialogs_cache = (0.0, self._dialogs_cache[1])

    async def forward_messages(self, src: str, ids: list[int], to: str, drop_author: bool = False) -> list[dict]:
        """Переслать сообщения из чата src в чат to; drop_author — без «Переслано от». Ушедшее — по порядку."""
        from telethon import functions, types
        from_peer = await self._chat_peer(src)
        to_peer = await self._chat_peer(to)
        r = await self._ask(functions.messages.ForwardMessagesRequest(
            from_peer=from_peer, id=[int(i) for i in ids], to_peer=to_peer, drop_author=bool(drop_author)),
            "переслал сообщения", MSG_ERRORS)
        self._dialogs_cache = (0.0, self._dialogs_cache[1])
        return [msg_dict(u.message) for u in getattr(r, "updates", None) or []
                if isinstance(u, (types.UpdateNewMessage, types.UpdateNewChannelMessage))]

    async def pin(self, chat_id: str, mid: int, notify: bool = False, both: bool = True) -> None:
        """Закрепить сообщение. notify — с уведомлением; both=False — только у себя (бывает лишь в личке)."""
        from telethon import functions
        kind = await self._kind_of(chat_id)
        peer = await self._chat_peer(chat_id)
        await self._ask(functions.messages.UpdatePinnedMessageRequest(
            peer=peer, id=int(mid), silent=not notify, unpin=False, pm_oneside=kind == "private" and not both),
            "закрепил сообщение", MSG_ERRORS)

    async def unpin(self, chat_id: str, mid: int | None = None) -> None:
        """Открепить сообщение; без номера — все (Telegram открепляет кусками: повторяем, пока не скажет, что всё)."""
        from telethon import functions
        peer = await self._chat_peer(chat_id)
        if mid is not None:
            await self._ask(functions.messages.UpdatePinnedMessageRequest(peer=peer, id=int(mid), unpin=True),
                            "открепил сообщение", MSG_ERRORS)
            return
        for _ in range(10):
            r = await self._ask(functions.messages.UnpinAllMessagesRequest(peer=peer), "открепил сообщения", MSG_ERRORS)
            if not (getattr(r, "offset", 0) or 0) > 0:
                return

    async def pinned(self, chat_id: str, limit: int = 20) -> list[dict]:
        """Закреплённые сообщения чата, новые сверху."""
        from telethon import types
        self._check_chat(chat_id)
        peer = await self._peer(chat_id)
        req = self.client.get_messages(peer, limit=int(limit), filter=types.InputMessagesFilterPinned())
        return self._msg_dicts(chat_id, await self._run(req, "показал закреплённые"))

    async def set_reaction(self, chat_id: str, mid: int, emoji: str) -> tuple[list[dict], str] | None:
        """Поставить свою реакцию ("" — снять). Реакции сообщения после этого (reaction_list) — или None, если
        Telegram их не прислал или ничего не поменялось (такая реакция уже стоит)."""
        from telethon import errors, functions, types
        peer = await self._chat_peer(chat_id)
        try:
            r = await self._ask(functions.messages.SendReactionRequest(
                peer=peer, msg_id=int(mid), reaction=[types.ReactionEmoji(emoticon=emoji)] if emoji else []),
                "поставил реакцию", MSG_ERRORS)
        except UserError as e:
            if isinstance(e.__cause__, errors.MessageNotModifiedError):  # такая уже стоит — ничего не поменялось
                return None
            raise
        for u in getattr(r, "updates", None) or []:
            if isinstance(u, types.UpdateMessageReactions) and u.msg_id == int(mid):
                return reaction_list(u.reactions)
        return None

    async def _on_reactions(self, update) -> None:
        """Реакции на сообщение поменялись — с телефона или у собеседника. min — без отметки «твоя»."""
        try:
            cid = _peer_key(update.peer)
            if not cid or int(cid) == SERVICE_CHAT or self.on_reactions is None:
                return
            self.on_reactions(cid, int(update.msg_id), *reaction_list(update.reactions),
                              bool(getattr(update.reactions, "min", False)))
        except Exception:
            log.exception("Не получилось разобрать изменение реакций")

    async def _on_pins(self, update) -> None:
        """Сообщения закрепили или открепили — с телефона или собеседник."""
        from telethon import types
        try:
            if isinstance(update, types.UpdatePinnedChannelMessages):
                cid = _peer_key(types.PeerChannel(update.channel_id))
            else:
                cid = _peer_key(update.peer)
            if not cid or int(cid) == SERVICE_CHAT or self.on_pins is None:
                return
            self.on_pins(cid, [int(i) for i in update.messages], bool(update.pinned))
        except Exception:
            log.exception("Не получилось разобрать закреп сообщений")

    # ---- медиа: проигрывание, полный размер, скачивание ----

    async def _media_msg(self, chat_id: str, msg_id: int, fresh: bool = False):
        """Сообщение Telethon этого чата или None (такого здесь нет). Окно просит кусками много раз — сообщение помним
        MEDIA_MSG_TTL секунд и не больше MEDIA_MSG_KEEP штук; fresh — спросить Telegram заново."""
        self._check_chat(chat_id)
        key = (str(chat_id), int(msg_id))
        got = self._media_cache.get(key)
        if got is not None and not fresh and time.monotonic() - got[0] < MEDIA_MSG_TTL:
            return got[1]
        peer = await self._peer(chat_id)
        m = await self._run(self.client.get_messages(peer, ids=int(msg_id)), "показал сообщение")
        self._media_cache.pop(key, None)  # свежее — в конец: первыми забываются самые давние
        self._media_cache[key] = (time.monotonic(), m)
        while len(self._media_cache) > MEDIA_MSG_KEEP:
            self._media_cache.pop(next(iter(self._media_cache)))
        return m

    async def media_info(self, chat_id: str, msg_id: int, fresh: bool = False) -> dict | None:
        """Что во вложении — для проигрывания и скачивания: {"kind", "size", "mime", "name", "doc", "stream", "ttl"};
        None — такого сообщения в этом чате нет. Сообщение — из памяти, как у кусков (окно спрашивает на каждый Range
        и перемотку); fresh — свежее из Telegram (перед скачиванием: удалённое не должно казаться живым)."""
        m = await self._media_msg(chat_id, msg_id, fresh=fresh)
        if m is None:
            return None
        kind = media_kind(m)[0]
        f = media_fields(m, kind)
        doc = getattr(m, "document", None) if kind else None  # у превью ссылки документ — не вложение
        if doc is not None:
            size, mime = int(getattr(doc, "size", 0) or 0), str(getattr(doc, "mime_type", "") or "")
        else:
            size, mime = int(f.get("size") or 0), str(f.get("mime") or "")
        name = ""
        try:
            name = (m.file.name or "") if kind and m.file else ""
        except Exception:
            pass
        t = int(m.date.timestamp()) if getattr(m, "date", None) else int(time.time())
        return {"kind": kind, "size": size, "mime": mime,
                "name": save_name(kind, mime, t, name, f.get("title", ""), f.get("performer", "")),
                "doc": str(doc.id) if doc is not None else "",
                "stream": doc is not None and (kind in PLAY_KINDS or (kind == "sticker" and mime == "video/webm")),
                "ttl": bool(getattr(getattr(m, "media", None), "ttl_seconds", None))}

    async def stream(self, chat_id: str, msg_id: int, start: int, end: int):
        """Байты вложения с start по end включительно — кусками по STREAM_PART, файл в памяти не держим. Telegram
        отдаёт куски только с границ STREAM_PART (кусок не пересечёт границу 1 МБ) — лишнее в начале и в конце
        отрезаем. Ссылка на файл устарела — один раз перечитываем сообщение и продолжаем с того же байта."""
        from telethon import errors
        pos, again = int(start), False
        while pos <= end:
            m = await self._media_msg(chat_id, msg_id, fresh=again)
            doc = getattr(m, "document", None) if m is not None and not is_link_preview(m) else None
            if doc is None:  # превью ссылки — не вложение: по ссылкам Yukogram не ходит
                raise UserError("Этого сообщения уже нет в Telegram")
            off = pos - pos % STREAM_PART
            try:
                async with self.client.iter_download(doc, offset=off, limit=(end - off) // STREAM_PART + 1,
                                                     request_size=STREAM_PART, chunk_size=STREAM_PART,
                                                     file_size=int(doc.size or 0)) as it:
                    async for chunk in it:
                        piece = bytes(chunk[max(0, pos - off):end - off + 1])
                        off += len(chunk)
                        if piece:
                            pos += len(piece)
                            yield piece
                        if pos > end:
                            return
                return  # Telegram отдал меньше, чем обещал размер, — больше нечего
            except errors.FileReferenceExpiredError:
                if again:
                    raise UserError("Telegram не отдал файл — открой чат ещё раз")
                again = True
            except UserError:
                raise
            except Exception as e:
                if auth_dead(e):
                    await asyncio.shield(self._session_dead(e))
                    raise UserError(ACCOUNT_DEAD if _account_dead(e) else AUTH_DEAD) from e
                raise

    async def photo_full(self, chat_id: str, msg_id: int) -> tuple[str, bytes] | None:
        """Фото в полный размер — для окна просмотра: самый большой размер не тяжелее PHOTO_FULL_MAX (тяжелее —
        следующий); картинка, присланная файлом, — сам файл до PHOTO_FULL_MAX. (mime, байты) или None."""
        m = await self._media_msg(chat_id, msg_id)
        if m is None or is_link_preview(m):
            return None
        if getattr(m, "photo", None):
            s = _largest_size(m.photo, PHOTO_FULL_MAX)
            if s is None:
                return None
            # размер — буквой: объект PhotoSizeProgressive Telethon молча не скачает
            data = await self._guard(self.client.download_media(m, bytes, thumb=s.type))
            return ("image/jpeg", bytes(data)) if data else None
        mime = _image_mime(m)
        if mime and int(getattr(m.file, "size", 0) or 0) <= PHOTO_FULL_MAX:
            data = await self._guard(self.client.download_media(m, bytes))
            return (mime, bytes(data)) if data else None
        return None

    async def save_media(self, chat_id: str, msg_id: int, path: str, progress=None) -> None:
        """Вложение — в файл path (движок даёт временный «.part» в папке загрузок); progress(получено, всего) — ход.
        Фото — в самом большом размере. Документу Telethon сам обновит ссылку, если она устареет посреди скачивания.
        Сообщение — свежее из Telegram: удалённое не скачивается."""
        from telethon import errors
        m = await self._media_msg(chat_id, msg_id, fresh=True)
        if m is None:
            raise UserError("Этого сообщения уже нет в Telegram")
        if is_link_preview(m) or not (getattr(m, "photo", None) or getattr(m, "document", None)):
            raise UserError("В этом сообщении нечего скачивать")
        thumb = None
        if getattr(m, "photo", None):
            s = _largest_size(m.photo)
            if s is None:
                raise UserError("В этом сообщении нечего скачивать")
            thumb = s.type  # буквой: объект PhotoSizeProgressive Telethon молча не скачает
        try:
            got = await self._guard(self.client.download_media(m, file=path, thumb=thumb, progress_callback=progress))
        except errors.FloodWaitError as e:
            raise _flood(e) from e
        if not got:
            raise UserError("Telegram не отдал файл — попробуй ещё раз")

    async def mark_listened(self, chat_id: str, msg_id: int) -> bool:
        """Сказать Telegram, что чужое голосовое или кружок прослушано, — как при включении в Telegram. Только
        непрослушанное чужое голосовое или кружок этого чата и не исчезающее (отметка уничтожила бы его у обоих);
        иначе False без запроса. Режим призрака проверяет движок."""
        from telethon import functions, utils
        kind = await self._kind_of(chat_id)
        m = await self._media_msg(chat_id, msg_id, fresh=True)  # media_unread мог смениться с телефона
        if m is None or is_link_preview(m) or getattr(m, "out", False) or not getattr(m, "media_unread", False) \
                or not (getattr(m, "voice", None) or getattr(m, "video_note", None)) \
                or getattr(getattr(m, "media", None), "ttl_seconds", None):
            return False
        peer = await self._peer(chat_id)
        if kind in ("super", "channel"):
            req = functions.channels.ReadMessageContentsRequest(channel=utils.get_input_channel(peer),
                                                                id=[int(msg_id)])
        else:  # личка и обычная группа: номера там общие на весь аккаунт, чей он — проверило сообщение выше
            req = functions.messages.ReadMessageContentsRequest(id=[int(msg_id)])
        await self._act(req, "отметил голосовое прослушанным")
        return True

    # ---- опросы, кнопки ботов, чаты с ботами ----

    def _note_poll(self, chat_id, m) -> None:
        """Запомнить опрос из сообщения, которое видело окно: Telegram присылает новые итоги только по номеру опроса
        (UpdateMessagePoll), без чата и сообщения. Один опрос может лежать в нескольких сообщениях (переслали) — помним
        все. Свои отметки и объяснение викторины — из итогов (_note_results). Не больше POLL_KEEP опросов, первыми
        забываются самые давние."""
        try:
            mp = getattr(m, "poll", None)
            poll = getattr(mp, "poll", None)
            if poll is None or not getattr(m, "id", None):
                return
            rec = self._polls.pop(poll.id, None) or {"where": set(), "chosen": set(), "correct": set(), "solution": ""}
            rec["poll"] = poll
            rec["where"].add((str(chat_id), int(m.id)))
            self._note_results(rec, getattr(mp, "results", None))
            self._polls[poll.id] = rec  # свежее — в конец
            while len(self._polls) > POLL_KEEP:
                self._polls.pop(next(iter(self._polls)))
        except Exception:
            log.exception("Не получилось запомнить опрос")

    @staticmethod
    def _note_results(rec: dict, results) -> None:
        """Что из итогов опроса помнить к следующим: свои отметки — из полных итогов (к «min»-итогам они приходят без
        них); объяснение викторины — последнее непустое (в «min»-итогах его нет, а убрать его Telegram не может)."""
        marks = _poll_marks(results)
        if marks is not None:
            rec["chosen"], rec["correct"] = marks
        solution = _twe(getattr(results, "solution", None))
        if solution:
            rec["solution"] = solution

    def _poll_update(self, update) -> tuple[dict, list[tuple[str, int]]] | None:
        """Новые итоги опроса (UpdateMessagePoll) -> (опрос для окна, [(чат, номер сообщения)…], где он лежит). Опроса
        окно не видело — None. «min»-итоги — со своими отметками и объяснением викторины из запомненного; полные —
        запоминаются."""
        rec = self._polls.get(getattr(update, "poll_id", None))
        if rec is None:
            return None
        if getattr(update, "poll", None) is not None:
            rec["poll"] = update.poll  # опрос поменялся (например, его закрыли)
        results = getattr(update, "results", None)
        self._note_results(rec, results)
        p = poll_dict(rec["poll"], results, chosen=rec["chosen"], correct=rec["correct"])
        if p and rec.get("solution"):
            p["solution"] = rec["solution"]  # в итогах его не было — прежнее; было — оно же
        return (p, sorted(rec["where"])) if p else None

    async def _on_poll(self, update) -> None:
        """Итоги опроса поменялись: проголосовал кто-то ещё, ты — с телефона, опрос закрыли. Окну — каждое сообщение,
        где лежит этот опрос (своя копия опроса на каждое)."""
        import copy
        try:
            got = self._poll_update(update)
            if got is None or self.on_poll is None:
                return
            p, where = got
            for cid, mid in where:
                if int(cid) != SERVICE_CHAT:
                    self.on_poll(cid, mid, copy.deepcopy(p))
        except Exception:
            log.exception("Не получилось разобрать итоги опроса")

    async def vote(self, chat_id: str, mid: int, options: list[int]) -> dict:
        """Голос в опросе — за варианты по номерам (место варианта в списке); опрос после голоса (poll_dict)."""
        return await self._vote(chat_id, mid, list(options or ()))

    async def retract_vote(self, chat_id: str, mid: int) -> dict:
        """Отменить свой голос — тот же запрос с пустым списком вариантов; опрос после отмены."""
        return await self._vote(chat_id, mid, None)

    async def _vote(self, chat_id: str, mid: int, options: list[int] | None) -> dict:
        """Голос (options — номера вариантов) или его отмена (None). Сообщение — свежее из Telegram: байты вариантов
        берутся из него, а то, что Telegram не примет (опрос закрыт, ты уже голосовал, викторина, нет такого
        варианта), — отказ без запроса (vote_problem / retract_problem). Чат прочитанным не отмечается."""
        from telethon import functions
        m = await self._media_msg(chat_id, mid, fresh=True)
        p = _poll_of(m)
        why = retract_problem(p) if options is None else vote_problem(p, options)
        if why:
            raise UserError(why)
        self._note_poll(chat_id, m)
        picks = [] if options is None else [m.poll.poll.answers[i].option for i in options]  # байты — не из окна
        req = functions.messages.SendVoteRequest(peer=await self._peer(chat_id), msg_id=int(mid), options=picks)
        r = await self._ask(req, "отменил голос" if options is None else "принял голос", POLL_ERRORS)
        return await self._poll_after(chat_id, mid, m, r)

    async def _poll_after(self, chat_id: str, mid: int, m, r) -> dict:
        """Опрос после голоса или отмены: итоги — из ответа Telegram (UpdateMessagePoll этого опроса; _poll_update
        заодно запомнит новые отметки); их там нет — перечитать сообщение. Его уже нет — POLL_GONE."""
        from telethon import types
        pid = m.poll.poll.id
        for u in getattr(r, "updates", None) or []:
            if isinstance(u, types.UpdateMessagePoll) and u.poll_id == pid:
                got = self._poll_update(u)
                if got is not None:
                    return got[0]
        m = await self._media_msg(chat_id, mid, fresh=True)
        self._note_poll(chat_id, m)
        p = _poll_of(m)
        if p is None:
            raise UserError(POLL_GONE)
        return p

    async def _send_peer(self, chat_id: str, mark_read: bool):
        """Кому отправляем стикер, гифку (send_doc) или опрос (send_poll): чат проверен (_chat_peer — Telegram
        подключён, это не служебный чат); mark_read — сначала «прочитано», как при ответе в Telegram (сбой отметки
        отправку не ломает)."""
        peer = await self._chat_peer(chat_id)
        if mark_read:
            try:
                await self.client.send_read_acknowledge(peer)
            except Exception:
                pass
        return peer

    async def send_poll(self, chat_id: str, question: str, options: list[str], anonymous: bool = True,
                        multiple: bool = False, quiz: bool = False, correct: int | None = None, solution: str = "",
                        reply_to: int | None = None, mark_read: bool = True) -> dict:
        """Новый опрос или викторина (quiz: correct — номер правильного варианта, solution — объяснение) — как есть:
        пределы и «где можно» проверил движок. Ушедшее сообщение (msg_dict); Telegram его не вернул — {"media":
        "poll"} (ушло, но показать нечего)."""
        from telethon import functions, types
        peer = await self._send_peer(chat_id, mark_read)
        answers = [types.PollAnswer(text=types.TextWithEntities(text=str(t), entities=[]), option=str(i).encode())
                   for i, t in enumerate(options)]
        poll = types.Poll(id=0, question=types.TextWithEntities(text=str(question), entities=[]), answers=answers,
                          public_voters=not anonymous, multiple_choice=bool(multiple), quiz=bool(quiz))
        media = types.InputMediaPoll(poll, correct_answers=[answers[correct].option] if quiz else None,
                                     solution=solution or None, solution_entities=[] if solution else None)
        r = await self._ask(functions.messages.SendMediaRequest(
            peer=peer, media=media, message="",
            reply_to=types.InputReplyToMessage(reply_to_msg_id=int(reply_to)) if reply_to else None),
            "отправил опрос", POLL_ERRORS)
        self._dialogs_cache = (0.0, self._dialogs_cache[1])  # в списке чатов — новое последнее сообщение
        for u in getattr(r, "updates", None) or []:
            if isinstance(u, (types.UpdateNewMessage, types.UpdateNewChannelMessage)):
                self._note_poll(chat_id, u.message)  # итоги своего опроса — тоже живые
                return msg_dict(u.message)
        return {"media": "poll"}

    async def press(self, chat_id: str, mid: int, row: int, col: int, text: str) -> dict:
        """Нажать кнопку бота под сообщением — по месту (ряд, столбец — как в msg_dict) и надписи; данные кнопки — из
        свежего сообщения, окну они не нужны. Ответ бота — {"text", "alert", "url"} (адрес — только http(s), bot_url).
        На этом месте уже другая кнопка — ButtonsChanged с этим свежим сообщением (движок отдаст окну кнопки как
        сейчас, не спрашивая Telegram ещё раз); не обратный вызов (игра, оплата, с паролем, ссылка…) — BUTTON_PHONE;
        бот молчит дольше PRESS_TIMEOUT — NO_ANSWER. Чат прочитанным не отмечается."""
        from telethon import functions
        m = await self._media_msg(chat_id, mid, fresh=True)
        if m is None:
            raise UserError("Этого сообщения уже нет в Telegram")
        b = _button_at(m, int(row), int(col))
        if b is None or str(getattr(b, "text", "") or "") != str(text):
            raise ButtonsChanged(next(iter(self._msg_dicts(chat_id, [m])), None))
        if button_dict(b).get("kind") != "callback":
            raise UserError(BUTTON_PHONE)
        req = functions.messages.GetBotCallbackAnswerRequest(peer=await self._peer(chat_id), msg_id=int(mid),
                                                             data=b.data)
        try:
            r = await asyncio.wait_for(self._ask(req, "передал нажатие боту", BOT_ERRORS), PRESS_TIMEOUT)
        except asyncio.TimeoutError:
            raise UserError(NO_ANSWER) from None
        return {"text": str(getattr(r, "message", None) or ""), "alert": bool(getattr(r, "alert", False)),
                "url": bot_url(getattr(r, "url", None))}

    async def bot_info(self, chat_id: str) -> dict:
        """Команды и описание бота — для списка команд и «Запустить»: {"commands": [{"command", "description"}],
        "about"}. Только чат с ботом (NOT_BOT); Telegram спрашиваем не чаще раза в BOT_INFO_TTL на бота. Команды —
        только вида [A-Za-z0-9_]{1,32}, не больше BOT_COMMANDS_MAX; описание — до BOT_ABOUT_MAX знаков. Наружу —
        копия."""
        import copy
        from telethon import functions
        self._check_chat(chat_id)
        cid = str(chat_id)
        if not self.chat_info(cid).get("bot"):
            raise UserError(NOT_BOT)
        got = self._bot_cache.get(cid)
        if got is None or time.monotonic() - got[0] >= BOT_INFO_TTL:
            full = await self._ask(functions.users.GetFullUserRequest(await self._peer(cid)), "показал команды бота")
            bi = getattr(getattr(full, "full_user", None), "bot_info", None)
            cmds = [{"command": c.command, "description": str(getattr(c, "description", "") or "")}
                    for c in getattr(bi, "commands", None) or []
                    if isinstance(getattr(c, "command", None), str) and _BOT_COMMAND.fullmatch(c.command)]
            got = (time.monotonic(), {"commands": cmds[:BOT_COMMANDS_MAX],
                                      "about": str(getattr(bi, "description", "") or "")[:BOT_ABOUT_MAX]})
            self._bot_cache[cid] = got
        return copy.deepcopy(got[1])


SERVICE_CHAT_TEXT = "Со служебным чатом Telegram Yukogram ничего не делает"
MUTE_FOREVER = 2 ** 31 - 1  # «без звука навсегда» в Telegram: mute_until на границе 32-битного времени


def _ts(v) -> int:
    """Время из Telegram (datetime или число) — unix-секунды; нет — 0."""
    if isinstance(v, dt.datetime):
        return int(v.timestamp())
    return int(v) if isinstance(v, (int, float)) else 0


def _peer_key(p) -> str | None:
    """Номер чата в нашем виде (с минусом у групп и каналов) по Peer* или InputPeer*; у «себя» и пустого — None."""
    from telethon import utils
    try:
        return str(utils.get_peer_id(p))
    except (TypeError, ValueError):
        return None


def chat_type(chat_id: str, kind: str) -> str:
    """private | basic (обычная группа) | super (супергруппа) | channel."""
    if kind == "private":
        return "private"
    if kind == "channel":
        return "channel"
    return "basic" if -10 ** 12 < int(chat_id) < 0 else "super"


def folder_rule(f) -> dict | None:
    """Папка Telegram как правило: кого включать, исключать, какие виды чатов брать."""
    from telethon import types
    if isinstance(f, types.DialogFilterDefault) or getattr(f, "id", None) is None:
        return None

    def keys(attr):
        return [k for k in (_peer_key(p) for p in getattr(f, attr, None) or []) if k]

    def flag(attr):  # у общих папок этих полей нет
        return bool(getattr(f, attr, False))
    title = getattr(f.title, "text", f.title)
    return {"id": f.id, "title": (title or "").strip() or "Папка", "emoticon": getattr(f, "emoticon", None) or "",
            "pinned": keys("pinned_peers"), "include": keys("include_peers"), "exclude": keys("exclude_peers"),
            "contacts": flag("contacts"), "non_contacts": flag("non_contacts"), "groups": flag("groups"),
            "broadcasts": flag("broadcasts"), "bots": flag("bots"), "exclude_muted": flag("exclude_muted"),
            "exclude_read": flag("exclude_read"), "exclude_archived": flag("exclude_archived")}


def seen_from(kind: str, ts: int = 0) -> tuple[str, bool, int]:
    """Когда человек был в сети: (текст, в сети ли, время для порядка в списке)."""
    now = int(time.time())
    if kind == "online":
        return "в сети", True, now
    if kind == "offline" and ts:
        t = dt.datetime.fromtimestamp(ts)
        when = f"сегодня в {t:%H:%M}" if t.date() == dt.datetime.now().date() else f"{t:%d.%m} в {t:%H:%M}"
        return f"был(а) {when}", False, int(ts)
    if kind == "recently":
        return "был(а) недавно", False, now - 3 * 86400
    if kind == "week":
        return "был(а) на этой неделе", False, now - 7 * 86400
    if kind == "month":
        return "был(а) в этом месяце", False, now - 30 * 86400
    return "был(а) давно", False, 0


def seen_info(status) -> tuple[str, bool, int]:
    """Статус Telethon -> seen_from."""
    name = type(status).__name__ if status is not None else ""
    if name == "UserStatusOnline":
        return seen_from("online")
    if name == "UserStatusOffline":
        return seen_from("offline", _ts(getattr(status, "was_online", None)))
    return seen_from({"UserStatusRecently": "recently", "UserStatusLastWeek": "week",
                      "UserStatusLastMonth": "month"}.get(name, ""))


def contact_item(uid, first: str, last: str = "", username: str = "", phone: str = "",
                 seen: tuple = ("", False, 0), mutual: bool = False) -> dict:
    """Контакт в нашем виде (так его видят и интерфейс, и демо)."""
    first, last = (first or "").strip(), (last or "").strip()
    digits = re.sub(r"\D", "", phone or "")
    return {"id": str(uid), "name": " ".join(x for x in (first, last) if x) or "Без имени", "first_name": first,
            "last_name": last, "username": username or "", "phone": "+" + digits if digits else "",
            "status": seen[0], "online": bool(seen[1]), "seen": int(seen[2]), "mutual": bool(mutual)}


def contact_dict(u, mutual: bool | None = None) -> dict:
    """User Telethon -> contact_item; mutual — из списка контактов, нет — флаг самого User."""
    return contact_item(u.id, getattr(u, "first_name", None) or "", getattr(u, "last_name", None) or "",
                        getattr(u, "username", None) or "", getattr(u, "phone", None) or "",
                        seen_info(getattr(u, "status", None)),
                        bool(getattr(u, "mutual_contact", False)) if mutual is None else bool(mutual))


def person_id(uid, me_id=None) -> str:
    """Номер человека (не группы, не служебного чата, не тебя) или UserError."""
    s = str(uid or "").strip()
    if not re.fullmatch(r"[0-9]{1,19}", s) or int(s) == 0:
        raise UserError("В контакты можно добавить только человека")
    n = int(s)
    if n == SERVICE_CHAT:
        raise UserError(SERVICE_CHAT_TEXT)
    if me_id is not None and n == int(me_id):
        raise UserError("Это ты сам — себя в контакты не добавляют")
    return str(n)


# Ошибки Telegram при правке профиля, контактов и конфиденциальности — по-русски (код ошибки → текст)
PROFILE_ERRORS = {
    "USERNAME_OCCUPIED": "Это имя пользователя уже занято",
    "USERNAME_INVALID": "Telegram не принимает такое имя пользователя — попробуй другое",
    "USERNAME_PURCHASE_AVAILABLE": "Это имя продаётся на Fragment — его можно только купить",
    "USERNAME_NOT_MODIFIED": "Это и так твоё имя пользователя",
    "FIRSTNAME_INVALID": "Telegram не принял имя — напиши его буквами",
    "ABOUT_TOO_LONG": "Telegram говорит, что «О себе» слишком длинное — сократи",
    "PHOTO_CROP_SIZE_SMALL": "Фото слишком маленькое — выбери побольше",
    "PHOTO_EXT_INVALID": "Telegram не принял эту картинку — попробуй другую",
    "IMAGE_PROCESS_FAILED": "Telegram не принял эту картинку — попробуй другую",
    "PHOTO_INVALID_DIMENSIONS": "Telegram не принял эту картинку — попробуй другую",
    "PHOTO_FILE_MISSING": "Telegram не принял эту картинку — попробуй другую",
    "CONTACT_NAME_EMPTY": "Напиши имя",
    "CONTACT_ID_INVALID": "Telegram не нашёл этого человека",
    "USER_ID_INVALID": "Telegram не нашёл этого человека",
    "PHONE_NUMBER_INVALID": "Telegram не принял номер — проверь, что он с кодом страны",
    "PRIVACY_TOO_LONG": "Слишком много исключений — поменяй это в Telegram на телефоне",
    "PRIVACY_KEY_INVALID": "Telegram не принял эту настройку",
    "PRIVACY_VALUE_INVALID": "Telegram не принял эту настройку",
    "PREMIUM_ACCOUNT_REQUIRED": "Это можно только с Telegram Premium",
}


PRIVACY_KEYS = (("last_seen", "InputPrivacyKeyStatusTimestamp"), ("phone", "InputPrivacyKeyPhoneNumber"),
                ("photo", "InputPrivacyKeyProfilePhoto"), ("forwards", "InputPrivacyKeyForwards"),
                ("calls", "InputPrivacyKeyPhoneCall"), ("invites", "InputPrivacyKeyChatInvite"))
PRIVACY_VALUES = ("all", "contacts", "nobody")
_PRIVACY_BASE = ("PrivacyValueAllowAll", "PrivacyValueAllowContacts", "PrivacyValueDisallowAll")
_PRIVACY_NO_ARGS = ("PrivacyValueDisallowContacts", "PrivacyValueAllowCloseFriends", "PrivacyValueAllowPremium",
                    "PrivacyValueAllowBots", "PrivacyValueDisallowBots")
_PRIVACY_LOST = "Не получилось сохранить исключения — поменяй это в Telegram на телефоне"


def privacy_rule(rules) -> dict:
    """Правила Telegram -> {"value": all | contacts | nobody, "exceptions": есть ли особые люди или чаты}."""
    names = [type(r).__name__ for r in rules or []]
    value = "all" if "PrivacyValueAllowAll" in names else "contacts" if "PrivacyValueAllowContacts" in names \
        else "nobody"
    return {"value": value, "exceptions": any(n not in _PRIVACY_BASE for n in names)}


def privacy_input(rules, users, value: str) -> list:
    """Прочитанные правила -> правила для сохранения: исключения те же и в том же порядке, общее правило — value.
    Исключение, которое не получилось перенести (нет человека, незнакомое правило), — отказ, а не потеря."""
    from telethon import types, utils
    people = {u.id: u for u in users or []}
    out = []
    for r in rules or []:
        name = type(r).__name__
        if name in _PRIVACY_BASE:
            continue
        if name in ("PrivacyValueAllowUsers", "PrivacyValueDisallowUsers"):
            got = [people.get(i) for i in getattr(r, "users", [])]
            if any(not isinstance(u, types.User) or (u.access_hash is None and not u.is_self) for u in got):
                raise UserError(_PRIVACY_LOST)
            out.append(getattr(types, "Input" + name)(users=[utils.get_input_user(u) for u in got]))
        elif name in ("PrivacyValueAllowChatParticipants", "PrivacyValueDisallowChatParticipants"):
            out.append(getattr(types, "Input" + name)(chats=list(r.chats)))
        elif name in _PRIVACY_NO_ARGS:
            out.append(getattr(types, "Input" + name)())
        else:
            raise UserError(_PRIVACY_LOST)
    base = {"all": types.InputPrivacyValueAllowAll, "contacts": types.InputPrivacyValueAllowContacts,
            "nobody": types.InputPrivacyValueDisallowAll}[value]
    return out + [base()]


# Ошибки Telegram при действиях с сообщениями — по-русски (код ошибки → текст)
MSG_ERRORS = {
    "MESSAGE_NOT_MODIFIED": "Текст не изменился",
    "MESSAGE_EDIT_TIME_EXPIRED": "Это сообщение уже не изменить: Telegram даёт менять сообщения 48 часов",
    "MESSAGE_AUTHOR_REQUIRED": "Изменить можно только своё сообщение",
    "MESSAGE_ID_INVALID": "Telegram не нашёл это сообщение — может, его уже удалили",
    "MSG_ID_INVALID": "Telegram не нашёл это сообщение — может, его уже удалили",
    "MESSAGE_IDS_EMPTY": "Telegram не нашёл эти сообщения — может, их уже удалили",
    "MESSAGE_EMPTY": "Пустым сообщение быть не может — если оно не нужно, удали его",
    "MESSAGE_TOO_LONG": "Сообщение — не длиннее 4096 знаков",
    "MEDIA_CAPTION_TOO_LONG": "Подпись слишком длинная — сократи",
    "MESSAGE_DELETE_FORBIDDEN": "Telegram не дал удалить это сообщение — здесь на это нужны права админа",
    "CHAT_FORWARDS_RESTRICTED": "В этом чате запрещено пересылать сообщения — так решили его админы",
    "CHAT_ADMIN_REQUIRED": "Здесь это могут только админы",
    "CHAT_WRITE_FORBIDDEN": "В этот чат нельзя писать",
    "USER_BANNED_IN_CHANNEL": "Тебе запретили писать в этот чат",
    "CHAT_SEND_PLAIN_FORBIDDEN": "В этом чате нельзя отправлять текст",
    "PIN_RESTRICTED": "Закреплять сообщения здесь нельзя",
    "REACTION_INVALID": "В этом чате такую реакцию поставить нельзя",
    "REACTION_EMPTY": "В этом чате такую реакцию поставить нельзя",
    "REACTIONS_TOO_MANY": "Больше реакций на это сообщение поставить нельзя",
    "YOU_BLOCKED_USER": "Ты заблокировал этого человека — сначала разблокируй",
    "USER_IS_BLOCKED": "Этот человек тебя заблокировал",
    "MEDIA_EMPTY": "Это вложение переслать нельзя",
}

# Оформление, которое при правке обычным текстом пропадёт. Ссылки, @, # и почту Telegram найдёт в новом тексте сам —
# это не оформление.
_STYLE_ENTITIES = frozenset({"MessageEntityBold", "MessageEntityItalic", "MessageEntityUnderline",
                             "MessageEntityStrike", "MessageEntityCode", "MessageEntityPre", "MessageEntityTextUrl",
                             "MessageEntitySpoiler", "MessageEntityBlockquote", "MessageEntityCustomEmoji",
                             "MessageEntityMentionName"})


def reaction_list(reactions) -> tuple[list[dict], str]:
    """Реакции сообщения: ([{"e": эмодзи, "n": сколько, "my": твоя ли}], твоя или ""). Только обычные эмодзи — свои
    эмодзи (Premium) и платные звёзды не берём; что-то не разобралось — то, что успели собрать."""
    out: list[dict] = []
    mine = ""
    try:
        for rc in getattr(reactions, "results", None) or []:
            emoji = getattr(rc.reaction, "emoticon", None)
            if not emoji:
                continue
            my = getattr(rc, "chosen_order", None) is not None
            out.append({"e": emoji, "n": int(getattr(rc, "count", 0) or 0), "my": my})
            if my and not mine:
                mine = emoji
    except Exception:
        pass
    return out, mine


def msg_rights(ent, kind: str) -> dict:
    """Что тебе можно с сообщениями в чате: удалять чужие (у всех), закреплять; запрещена ли там пересылка.
    Личка — всё можно; группа или канал, о которых ничего не знаем, — ничего."""
    if kind == "private":
        return {"delete_any": True, "pin": True, "noforwards": False}
    if ent is None:
        return {"delete_any": False, "pin": False, "noforwards": False}
    creator = bool(getattr(ent, "creator", False))
    admin = getattr(ent, "admin_rights", None)
    banned = any(getattr(getattr(ent, attr, None), "pin_messages", False)
                 for attr in ("default_banned_rights", "banned_rights"))
    if kind == "channel":  # в канале закрепляет тот, кто правит посты
        pin = creator or bool(getattr(admin, "edit_messages", False))
    else:
        pin = creator or bool(getattr(admin, "pin_messages", False)) or not banned
    return {"delete_any": creator or bool(getattr(admin, "delete_messages", False)), "pin": pin,
            "noforwards": bool(getattr(ent, "noforwards", False))}


def _fwd_name(m) -> str:
    """Откуда переслано: канал или человек, иначе имя, которое скрывший себя человек оставил в пересылке; нет — ""."""
    try:
        f = getattr(m, "forward", None)
        name = (_name(f.sender) or _name(f.chat)) if f is not None else ""
        return name or getattr(m.fwd_from, "from_name", None) or ""
    except Exception:
        return ""


# ---- медиа ----

WAVE_BARS = 48                # столбиков в волне голосового
WAVE_RAW_MAX = 256            # байт волны читаем, не больше: у Telegram их 63 (100 отсчётов), а шлёт их отправитель
STREAM_PART = 256 * 1024      # кусок для проигрывания: делит 1 МБ — запрос к Telegram не пересечёт его границу
PHOTO_FULL_MAX = 10 * 2**20   # полное фото тяжелее — берём размер поменьше
MEDIA_MSG_TTL = 600           # сек: столько помним сообщение, которое окно проигрывает кусками
MEDIA_MSG_KEEP = 64           # и не больше стольких сообщений
PLAY_KINDS = ("voice", "audio", "video", "gif", "videonote")
SAVE_KINDS = ("photo", "video", "voice", "audio", "file", "gif", "videonote")

# Расширение по типу файла — своё: реестр Windows на image/jpeg отвечает «.jfif»
_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif", "video/mp4": ".mp4",
        "video/webm": ".webm", "video/quicktime": ".mov", "audio/ogg": ".ogg", "audio/mpeg": ".mp3",
        "audio/mp4": ".m4a", "audio/x-m4a": ".m4a", "audio/flac": ".flac", "audio/wav": ".wav", "audio/x-wav": ".wav",
        "application/pdf": ".pdf"}
_KIND_EXT = {"photo": ".jpg", "voice": ".ogg", "video": ".mp4", "videonote": ".mp4", "gif": ".mp4", "audio": ".mp3"}
_KIND_NAME = {"photo": "photo", "video": "video", "voice": "voice", "videonote": "round", "gif": "gif",
              "audio": "audio"}


def wave_bars(raw: bytes | None, n: int = WAVE_BARS) -> list[int]:
    """Волна голосового от Telegram (5 бит на отсчёт, младшие биты первыми) -> n столбиков 0–31: максимум в корзине,
    нормировка на общий максимум (voice.waveform — та же, что при отправке). Пусто или тишина -> []. Читаются первые
    WAVE_RAW_MAX байт и за один проход: msg_dict зовёт это на каждое сообщение, и огромная волна не повесит Yukogram."""
    if not raw:
        return []
    from .voice import waveform
    vals, acc, bits = [], 0, 0
    for b in bytes(raw[:WAVE_RAW_MAX]):
        acc |= b << bits
        bits += 8
        while bits >= 5:
            vals.append(acc & 31)
            acc >>= 5
            bits -= 5
    bars = waveform([float(v) for v in vals], n)
    return list(bars) if any(bars) else []


def _size_bytes(size) -> int:
    """Сколько весит размер фото: у PhotoSize — size, у PhotoSizeProgressive — самая полная из его ступеней."""
    return int(getattr(size, "size", 0) or max(getattr(size, "sizes", None) or [0]))


def _largest_size(photo, max_bytes: int | None = None):
    """Самый большой размер фото (по w × h) — только настоящие картинки (PhotoSize, PhotoSizeProgressive), не
    миниатюры и не видео; max_bytes — не тяжелее этого. Нет такого — None."""
    best = None
    for s in getattr(photo, "sizes", None) or []:
        if type(s).__name__ not in ("PhotoSize", "PhotoSizeProgressive") or not getattr(s, "w", None):
            continue
        if max_bytes is not None and _size_bytes(s) > max_bytes:
            continue
        if best is None or s.w * (s.h or 0) > best.w * (best.h or 0):
            best = s
    return best


def save_name(kind: str, mime: str, t: int, name: str = "", title: str = "", performer: str = "") -> str:
    """Имя для «Скачать»: имя файла из Telegram; у музыки без него — «исполнитель — название»; иначе — вид и время
    отправки (местное), как у Telegram Desktop: photo_2026-11-26_14-30-05.jpg, у кружка — round_…. Запретные знаки
    здесь не трогаем — их убирает движок (outbox.safe_name)."""
    ext = _EXT.get((mime or "").lower(), _KIND_EXT.get(kind, ""))
    if name:
        return name
    if kind == "audio" and (title or performer):
        return " — ".join(x for x in (performer, title) if x) + ext
    return f"{_KIND_NAME.get(kind, 'file')}_{dt.datetime.fromtimestamp(int(t)):%Y-%m-%d_%H-%M-%S}{ext}"


def media_fields(m, kind: str) -> dict:
    """Что ещё окну знать о вложении — только то, что известно: size и mime (у файла они — в file; у фото — его самого
    большого размера), w и h, волна голосового (wave), title, performer и name музыки, round у кружка, unheard у
    чужого непрослушанного голосового и кружка. Каждое — в своём try: странное вложение сообщение не ломает."""
    if not kind:
        return {}
    out: dict = {}
    doc = None
    try:
        doc = getattr(m, "document", None)
        if doc is not None and kind != "file":
            out["size"], out["mime"] = int(doc.size or 0), str(doc.mime_type or "")
        elif getattr(m, "photo", None):
            s = _largest_size(m.photo)
            if s is not None:
                out.update(size=_size_bytes(s), mime="image/jpeg", w=int(s.w), h=int(s.h or 0))
    except Exception:
        pass
    try:
        for a in getattr(doc, "attributes", None) or []:
            name = type(a).__name__
            if name in ("DocumentAttributeVideo", "DocumentAttributeImageSize") and getattr(a, "w", None):
                out["w"], out["h"] = int(a.w), int(a.h or 0)
            elif name == "DocumentAttributeAudio" and kind == "voice":
                bars = wave_bars(getattr(a, "waveform", None))
                if bars:
                    out["wave"] = bars
            elif name == "DocumentAttributeAudio" and kind == "audio":
                for k in ("title", "performer"):
                    if getattr(a, k, None):
                        out[k] = str(getattr(a, k))
    except Exception:
        pass
    if kind == "audio":
        try:
            if m.file and m.file.name:
                out["name"] = str(m.file.name)
        except Exception:
            pass
    if kind == "videonote":
        out["round"] = True  # то же, что media == "videonote", — окну так проще
    if kind in ("voice", "videonote"):
        try:
            if getattr(m, "media_unread", False) and not getattr(m, "out", False):
                out["unheard"] = True
        except Exception:
            pass
    return out


# ---- опросы и боты ----

POLL_KEEP = 500           # опросов помним для живых итогов, не больше: Telegram присылает итоги только по номеру опроса
COPY_MAX = 256            # знаков текста кнопки «копировать» отдаём окну, не больше
KB_PLACEHOLDER_MAX = 64   # знаков подсказки бота в поле ввода, не больше
# Пределы нового опроса — в единицах UTF-16, как считает Telegram, и самые строгие из известных: в слое их нет, их
# держит сервер Telegram, а проверяет движок
POLL_Q_MAX = 255          # знаков в вопросе
POLL_OPT_MAX = 100        # знаков в варианте ответа
POLL_OPTS_MIN = 2         # вариантов — от
POLL_OPTS_MAX = 10        # и до
POLL_SOLUTION_MAX = 200   # знаков в объяснении викторины

PRESS_TIMEOUT = 10.0      # сек ждём ответа бота на нажатие кнопки, дальше — «Бот не ответил»
BOT_INFO_TTL = 600        # сек помним команды и описание бота: Telegram спрашиваем не чаще
BOT_URL_MAX = 2048        # знаков в адресе из ответа бота, не больше
BOT_COMMANDS_MAX = 100    # команд бота берём, не больше
BOT_ABOUT_MAX = 1000      # знаков описания бота

POLL_GONE = "Этого опроса уже нет в Telegram"
BUTTONS_CHANGED = "Кнопки уже поменялись — посмотри на них ещё раз"
BUTTON_PHONE = "Такую кнопку пока жми в Telegram на телефоне"
NO_ANSWER = "Бот не ответил"
NOT_BOT = "Это не чат с ботом"

# Отказы Telegram при голосе, его отмене и новом опросе — по-русски (код ошибки → текст)
POLL_ERRORS = {
    **MSG_ERRORS,
    "MESSAGE_POLL_CLOSED": "Опрос уже закрыт",
    "REVOTE_NOT_ALLOWED": "Этот голос уже не поменять",
    "OPTION_INVALID": "Такого варианта в опросе нет",
    "OPTIONS_TOO_MUCH": "Столько вариантов сразу выбрать нельзя",
    "POLL_VOTE_REQUIRED": "Сначала проголосуй",
    "CHAT_SEND_POLL_FORBIDDEN": "В этом чате нельзя отправлять опросы",
    "POLL_ANSWERS_INVALID": "Telegram не принял варианты: нужно от 2 до 10",
    "POLL_OPTION_DUPLICATE": "Варианты не должны повторяться",
    "POLL_OPTION_INVALID": "Telegram не принял вариант ответа — сократи его",
    "POLL_ANSWER_INVALID": "Telegram не принял вариант ответа — сократи его",
    "POLL_QUESTION_INVALID": "Telegram не принял вопрос — сократи его",
    "POLL_UNSUPPORTED": "Здесь опросы не поддерживаются",
    "QUIZ_MULTIPLE_INVALID": "В викторине ответ только один — выключи «Несколько ответов»",
    "QUIZ_CORRECT_ANSWERS_EMPTY": "Выбери правильный ответ",
    "QUIZ_CORRECT_ANSWER_INVALID": "Выбери правильный ответ",
    "QUIZ_CORRECT_ANSWERS_TOO_MUCH": "Выбери правильный ответ",
    "MEDIA_INVALID": "Здесь опрос отправить нельзя",
}
# Отказы Telegram при нажатии кнопки бота
BOT_ERRORS = {
    **MSG_ERRORS,
    "BOT_RESPONSE_TIMEOUT": NO_ANSWER,
    "DATA_INVALID": "Кнопка устарела — бот её больше не принимает",
    "BUTTON_DATA_INVALID": "Кнопка устарела — бот её больше не принимает",
    "MESSAGE_ID_INVALID": "Этого сообщения уже нет в Telegram",
}
_BOT_URL = re.compile(r"(?i)https?://[^\s/?#]+")
_BOT_COMMAND = re.compile(r"[A-Za-z0-9_]{1,32}")  # только целиком (fullmatch): «$» пропустил бы перевод строки


def poll_percents(counts: list[int], total: int) -> list[int]:
    """Проценты вариантов, как у Telegram. С одним ответом (голосов столько же, сколько голосовавших) — в сумме 100, у
    равных голосов — равные проценты: остаток достаётся вариантам с большим остатком, только если его хватает на
    всех с тем же числом голосов. С несколькими ответами — каждый от числа голосовавших, с округлением."""
    counts = [max(0, int(c or 0)) for c in counts]
    s = sum(counts)
    total = min(max(0, int(total or 0)), s)
    if not total:
        return [0] * len(counts)
    if s != total:
        return [(c * 200 + total) // (2 * total) for c in counts]
    out = [c * 100 // total for c in counts]
    left = 100 - sum(out)
    same: dict[int, list[int]] = {}
    for i, c in enumerate(counts):
        same.setdefault(c, []).append(i)
    for c in sorted(same, key=lambda c: (-(c * 100 % total), -c)):
        if c * 100 % total and len(same[c]) <= left:
            for i in same[c]:
                out[i] += 1
            left -= len(same[c])
    return out


def _twe(x) -> str:
    """Текст из TextWithEntities (вопрос и варианты опроса в слое 222) — или сама строка (в старых слоях)."""
    if isinstance(x, str):
        return x
    return str(getattr(x, "text", "") or "")


def _poll_marks(results) -> tuple[set, set] | None:
    """Свои отметки в итогах опроса: (байты выбранных тобой вариантов, байты правильных). None — Telegram их не
    прислал: итогов нет, они «min» (без отметки «твой голос») или без вариантов."""
    if results is None or getattr(results, "min", False) or not getattr(results, "results", None):
        return None
    return ({r.option for r in results.results if getattr(r, "chosen", False)},
            {r.option for r in results.results if getattr(r, "correct", False)})


def poll_dict(poll, results, chosen: set | None = None, correct: set | None = None) -> dict | None:
    """Опрос для окна: {"q", "opts": [{"text", "n", "pct", "chosen", "correct"}], "total", "voted", "closed", "multi",
    "quiz", "anon"[, "solution"]}. Варианты — по порядку: номер варианта — его место в списке, байты вариантов в окно не
    уходят. chosen / correct — свои отметки (байты вариантов), когда итоги их не несут (запомненные к «min»-итогам);
    не даны — из итогов. Срок опроса вышел — он закрыт. Нет опроса — None."""
    if poll is None:
        return None
    voters = {v.option: v for v in getattr(results, "results", None) or []}
    answers = list(getattr(poll, "answers", None) or [])
    got = [voters.get(a.option) for a in answers]
    counts = [int(getattr(v, "voters", 0) or 0) for v in got]
    total = int(getattr(results, "total_voters", 0) or 0)
    opts = [{"text": _twe(a.text), "n": n, "pct": pct,
             "chosen": a.option in chosen if chosen is not None else bool(getattr(v, "chosen", False)),
             "correct": a.option in correct if correct is not None else bool(getattr(v, "correct", False))}
            for a, v, n, pct in zip(answers, got, counts, poll_percents(counts, total))]
    d = {"q": _twe(getattr(poll, "question", "")), "opts": opts, "total": total,
         "voted": any(o["chosen"] for o in opts),
         "closed": bool(getattr(poll, "closed", False)) or 0 < _ts(getattr(poll, "close_date", None)) <= time.time(),
         "multi": bool(getattr(poll, "multiple_choice", False)), "quiz": bool(getattr(poll, "quiz", False)),
         "anon": not getattr(poll, "public_voters", False)}
    solution = _twe(getattr(results, "solution", None))
    if solution:
        d["solution"] = solution  # объяснение викторины: Telegram присылает его, когда ты уже ответил
    return d


def button_dict(b) -> dict:
    """Кнопка под сообщением для окна. Ссылка (адрес, вход через Telegram, Mini App) — {"text", "url"}, как раньше;
    у прочих "url" пустой и ещё "kind": "callback" — обратный вызов без пароля (нажимается), "copy" — копирует свой
    текст ("copy", до COPY_MAX знаков), "other" — остальные (игра, оплата, «поделиться», с паролем…). Данные кнопки в
    окно не уходят."""
    name = type(b).__name__
    text = str(getattr(b, "text", "") or "")
    if name in ("KeyboardButtonUrl", "KeyboardButtonUrlAuth", "KeyboardButtonWebView", "KeyboardButtonSimpleWebView"):
        return {"text": text, "url": str(getattr(b, "url", "") or "")}
    if name == "KeyboardButtonCallback" and not getattr(b, "requires_password", False):
        return {"text": text, "url": "", "kind": "callback"}
    if name == "KeyboardButtonCopy":
        return {"text": text, "url": "", "kind": "copy", "copy": str(getattr(b, "copy_text", "") or "")[:COPY_MAX]}
    return {"text": text, "url": "", "kind": "other"}


def keyboard_dict(markup) -> dict | None:
    """Клавиатура бота под полем ввода: {"rows": [[{"text", "kind"}]], "resize", "once", "persistent", "placeholder"}
    ("text" — обычная кнопка, шлёт свою надпись; "other" — телефон, место, опрос, выбор чата, Mini App); {"hide": True}
    — бот её убрал; {"force": True, "placeholder"} — «ответь мне». Подсказка — до KB_PLACEHOLDER_MAX знаков. Без
    кнопок, кнопки под сообщением или ничего — None."""
    name = type(markup).__name__
    if name == "ReplyKeyboardHide":
        return {"hide": True}
    if name == "ReplyKeyboardForceReply":
        return {"force": True, "placeholder": str(getattr(markup, "placeholder", "") or "")[:KB_PLACEHOLDER_MAX]}
    if name != "ReplyKeyboardMarkup":
        return None
    rows = []
    for row in getattr(markup, "rows", None) or []:
        line = [{"text": str(getattr(b, "text", "") or ""),
                 "kind": "text" if type(b).__name__ == "KeyboardButton" else "other"}
                for b in getattr(row, "buttons", None) or []]
        if line:
            rows.append(line)
    if not rows:
        return None
    return {"rows": rows, "resize": bool(getattr(markup, "resize", False)),
            "once": bool(getattr(markup, "single_use", False)),
            "persistent": bool(getattr(markup, "persistent", False)),
            "placeholder": str(getattr(markup, "placeholder", "") or "")[:KB_PLACEHOLDER_MAX]}


def _poll_of(m) -> dict | None:
    """Опрос сообщения Telethon для окна (poll_dict) — по его собственным итогам; нет сообщения или опроса — None."""
    mp = getattr(m, "poll", None)
    return poll_dict(getattr(mp, "poll", None), getattr(mp, "results", None))


def vote_problem(p: dict | None, options: list) -> str:
    """Почему Telegram этот голос не примет: p — опрос (poll_dict свежего сообщения), options — номера вариантов.
    Текст отказа или "" — голосовать можно."""
    if not p:
        return POLL_GONE
    if p.get("closed"):
        return "Опрос уже закрыт"
    if not options:
        return "Выбери вариант"
    n = len(p.get("opts") or [])
    if any(isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < n for i in options) \
            or len(set(options)) != len(options):
        return "Такого варианта в опросе нет"
    if p.get("voted"):
        return "В викторине отвечают один раз" if p.get("quiz") else "Ты уже голосовал — сначала отмени голос"
    if len(options) > 1 and not p.get("multi"):
        return "Здесь можно выбрать только один вариант"
    return ""


def retract_problem(p: dict | None) -> str:
    """Почему Telegram отмену голоса не примет (p — опрос, как у vote_problem): текст отказа или "" — отменить можно."""
    if not p:
        return POLL_GONE
    if p.get("quiz"):
        return "В викторине голос не отменить — так устроен Telegram"
    if p.get("closed"):
        return "Опрос уже закрыт"
    if not p.get("voted"):
        return "Ты ещё не голосовал"
    return ""


def bot_url(url) -> str:
    """Адрес из ответа бота на нажатие, который окно может открыть (через проверку ссылок): только http(s) с адресом
    сайта и не длиннее BOT_URL_MAX; tg://, javascript: и прочее — ""."""
    s = str(url or "").strip()
    return s if len(s) <= BOT_URL_MAX and _BOT_URL.match(s) else ""


def _button_at(m, row: int, col: int):
    """Кнопка под сообщением (ReplyInlineMarkup) на месте (row, col) — ряды считаются, как в msg_dict (пустых рядов
    там нет); такой нет — None. Отрицательные номера — тоже None: индекс Python с конца здесь не годится."""
    markup = getattr(m, "reply_markup", None)
    if type(markup).__name__ != "ReplyInlineMarkup" or row < 0 or col < 0:
        return None
    rows = [r.buttons for r in getattr(markup, "rows", None) or [] if getattr(r, "buttons", None)]
    return rows[row][col] if row < len(rows) and col < len(rows[row]) else None


class ButtonsChanged(UserError):
    """Кнопки под сообщением уже другие (BUTTONS_CHANGED). msg — это сообщение как сейчас (msg_dict, данных кнопок в
    нём нет), прочитанное перед нажатием: движок отдаст окну свежие кнопки, не спрашивая Telegram ещё раз."""

    def __init__(self, msg: dict | None = None) -> None:
        super().__init__(BUTTONS_CHANGED)
        self.msg = msg
