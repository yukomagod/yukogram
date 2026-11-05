"""Подключение к Telegram через Telethon — твой аккаунт, как ещё одно устройство.

Сессия хранится в data/telegram.session. Это доступ к аккаунту — никому не отдавай этот файл.
"""
from __future__ import annotations

import asyncio
import logging
import platform
import random
import re
import time

from . import exports
from .config import UserError, data_path
from .style import media_label

log = logging.getLogger("dvoinik.tg")

SERVICE_CHAT = 777000  # служебный чат «Telegram», откуда приходят коды входа — его не трогаем никогда


def media_kind(m) -> tuple[str, str]:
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


def msg_dict(m, who: str = "") -> dict:
    kind, emoji = media_kind(m)
    return {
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


def _flood(e) -> UserError:
    return UserError(f"Telegram просит подождать {getattr(e, 'seconds', '?')} сек перед следующей попыткой")


class TG:
    """Обёртка над Telethon. on_message(info, msg) вызывается на каждое новое сообщение."""

    CONNECT_TIMEOUT = 45  # сек на подключение, дальше — повтор позже

    def __init__(self, settings, on_message, on_status) -> None:
        self.settings = settings
        self.on_message = on_message
        self.on_status = on_status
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
            raise UserError("Сначала подключи Telegram в настройках")

    def chat_info(self, chat_id: str) -> dict:
        info = self._chats.get(str(chat_id))
        return {"name": info["name"], "kind": info["kind"]} if info else {"name": str(chat_id), "kind": "private"}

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
        from telethon import TelegramClient

        from . import __version__
        self._set("connecting")
        try:
            self.client = TelegramClient(
                str(data_path("telegram")), int(api_id), api_hash,
                device_model="Двойник (ПК)", system_version=f"{platform.system()} {platform.release()}".strip(),
                app_version=f"Dvoinik {__version__}", lang_code="ru", system_lang_code="ru", flood_sleep_threshold=30,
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
        except (asyncio.TimeoutError, TimeoutError, ConnectionError, OSError) as e:
            log.warning("Telegram connect failed: %s", str(e) or type(e).__name__)
            delay = self._schedule_retry()
            self._set("error", f"Нет связи с Telegram — проверь интернет. Двойник попробует снова сам через {delay} сек.")
            return
        except Exception as e:
            log.warning("Telegram connect failed: %s", e)
            self._set("error", f"Нет связи с Telegram: {e or type(e).__name__}")
            return
        if authorized:
            await self._ready()
        else:
            self._set("need_phone")

    async def stop(self) -> None:
        self._cancel_retry()
        if self.client is not None:
            try:
                await self.client.disconnect()
            except Exception:
                pass
        self.client = None
        self.me = None

    async def _ready(self) -> None:
        from telethon import events
        me = await self.client.get_me()
        self.me = {"id": me.id, "name": _name(me), "username": me.username or ""}
        self.client.add_event_handler(self._on_new, events.NewMessage())
        self._retry_n = 0
        try:
            await self.dialogs(force=True)
        except Exception:
            log.exception("Не удалось загрузить список чатов")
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
        out = []
        async for d in self.client.iter_dialogs(limit=200):
            ent = d.entity
            if d.is_channel and not d.is_group:
                continue
            if d.is_user and (getattr(ent, "bot", False) or getattr(ent, "is_self", False)
                              or getattr(ent, "deleted", False) or d.id == SERVICE_CHAT):
                continue
            kind = "private" if d.is_user else "group"
            m = d.message
            last = ""
            if m is not None:
                mk, emoji = media_kind(m)
                last = (getattr(m, "raw_text", "") or "")
                if mk:
                    last = f"{media_label(mk, emoji)} {last}".strip()
            item = {"id": str(d.id), "name": d.name or "Без имени", "kind": kind, "unread": d.unread_count,
                    "last": " ".join(last.split())[:120], "last_out": bool(getattr(m, "out", False)),
                    "t": int(d.date.timestamp()) if d.date else 0}
            out.append(item)
            self._chats[item["id"]] = {"name": item["name"], "kind": kind, "entity": d.input_entity}
        self._dialogs_cache = (time.time(), out)
        return out

    async def _peer(self, chat_id: str):
        info = self._chats.get(str(chat_id))
        if info:
            return info["entity"]
        try:
            return await self.client.get_input_entity(int(chat_id))
        except (ValueError, TypeError):
            await self.dialogs(force=True)
            info = self._chats.get(str(chat_id))
            if info:
                return info["entity"]
            raise UserError("Не нашёл этот чат в Telegram")

    async def history(self, chat_id: str, limit: int = 30) -> list[dict]:
        self._require()
        peer = await self._peer(chat_id)
        info = self._chats.get(str(chat_id), {})
        msgs = await self.client.get_messages(peer, limit=limit)
        out = []
        for m in reversed(list(msgs)):
            if getattr(m, "action", None) is not None:
                continue
            who = "" if m.out else (_name(getattr(m, "sender", None)) or info.get("name", ""))
            out.append(msg_dict(m, who))
        return out

    async def send(self, chat_id: str, messages: list[str], typing: bool = False, mark_read: bool = True,
                   reply_to: int | None = None, pace: dict | None = None) -> list[dict]:
        """pace — как печатать: {"speed": симв/сек, "max": сек на сообщение, "gap": сек между сообщениями}."""
        from telethon import errors
        self._require()
        peer = await self._peer(chat_id)
        if mark_read:
            try:
                await self.client.send_read_acknowledge(peer)
            except Exception:
                pass
        sent = []
        for i, text in enumerate(messages):
            if i:
                await asyncio.sleep(gap_seconds(pace))
            if typing:
                pause = typing_seconds(text, pace)
                try:
                    async with self.client.action(peer, "typing"):
                        await asyncio.sleep(pause)
                except errors.RPCError:
                    await asyncio.sleep(pause)
            try:
                # первое сообщение — ответом (reply) на выбранное, остальные — следом
                m = await self.client.send_message(peer, text, parse_mode=None, reply_to=reply_to if not i else None)
            except errors.FloodWaitError as e:
                raise _flood(e)
            except errors.RPCError as e:
                raise UserError(f"Telegram не отправил сообщение: {e}")
            sent.append(msg_dict(m))
        return sent

    async def learning_source(self, chat_id: str, limit: int | None, progress=None) -> dict | None:
        """Скачивает историю чата, чтобы выучить на ней твой стиль. limit=None — весь чат.

        progress(n) вызывается по ходу скачивания: сколько сообщений уже получено.
        """
        self._require()
        peer = await self._peer(chat_id)
        info = self._chats.get(str(chat_id), {"name": str(chat_id), "kind": "private"})
        msgs = []
        seen = 0
        async for m in self.client.iter_messages(peer, limit=limit):
            seen += 1
            if progress and seen % 500 == 0:
                progress(seen)
            if getattr(m, "action", None) is not None:
                continue
            kind, emoji = media_kind(m)
            text = getattr(m, "raw_text", "") or ""
            if not text and not kind:
                continue
            who = "Я" if m.out else (_name(getattr(m, "sender", None)) or info["name"])
            msgs.append({"t": int(m.date.timestamp()), "from": who, "fid": "me" if m.out else str(m.sender_id or ""),
                         "me": bool(m.out), "text": text, "media": kind, "emoji": emoji, "fwd": bool(m.fwd_from)})
        if not msgs:
            return None
        msgs.reverse()
        return exports.make_source(info["name"], info["kind"], msgs, "telegram", key=f"tg|{chat_id}",
                                   peer=str(chat_id))

    # ---- события ----

    async def _on_new(self, event) -> None:
        try:
            if event.is_channel and not event.is_group:
                return
            if event.chat_id == SERVICE_CHAT:
                return
            m = event.message
            if getattr(m, "action", None) is not None:
                return
            chat_id = str(event.chat_id)
            info = self._chats.get(chat_id)
            if info is None:
                chat = await event.get_chat()
                if chat is None or getattr(chat, "bot", False) or getattr(chat, "is_self", False):
                    return
                info = {"name": _name(chat) or "Без имени", "kind": "private" if event.is_private else "group",
                        "entity": await event.get_input_chat()}
                self._chats[chat_id] = info
            who, mentioned, reply_to_me = "", False, False
            if not event.out:
                sender = await event.get_sender()
                if getattr(sender, "bot", False):
                    return
                who = _name(sender) or info["name"]
                if info["kind"] == "group":
                    mentioned = bool(getattr(m, "mentioned", False))
                    if m.is_reply:
                        try:
                            r = await m.get_reply_message()
                            reply_to_me = bool(r and r.out)
                        except Exception:
                            pass
            self._dialogs_cache = (0.0, self._dialogs_cache[1])
            await self.on_message({"chat_id": chat_id, "name": info["name"], "kind": info["kind"],
                                   "mentioned": mentioned, "reply_to_me": reply_to_me}, msg_dict(m, who))
        except Exception:
            log.exception("Ошибка при обработке нового сообщения")
