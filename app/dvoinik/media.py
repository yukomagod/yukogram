"""Фото и голосовые: что Двойник «видит» и «слышит», прежде чем ответить.

Claude смотрит фото сам — они уходят в запрос картинками. Звук Claude не принимает, поэтому
голосовые и кружки сначала расшифровывает Telegram (встроенная расшифровка; без Premium — пара
бесплатных в неделю), а когда он не может — распознаватель речи на этом компьютере (stt.py, Whisper).
В запрос идёт текст. Берутся только свежие сообщения собеседника, на которые
ещё не ответили (и сообщение, которое ты выбрал в группе), — и не больше нескольких штук за раз.

Расшифровки хранятся в data/voice.json (30 дней), чтобы не расшифровывать одно и то же снова.
Фото на диск не сохраняются — только в памяти, пока Двойник работает.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import logging
import os
import threading
import time
from collections import OrderedDict
from pathlib import Path

from .brain import neutral
from .config import UserError, data_path, load_json, save_json

log = logging.getLogger("dvoinik")

MAX_PHOTOS = 4            # фото в одном запросе к ИИ
MAX_STICKERS = 2          # стикеров в одном запросе к ИИ
PREVIEW_CACHE = 80        # картинок для окна чата в памяти
PREVIEW_VIDEO_MAX = 12 * 2**20  # у ролика нет обложки — кадр для окна берём сами, если он не больше этого
MAX_VOICES = 3            # голосовых, которые расшифровываются для одного ответа
MAX_VOICE_SEC = 300       # голосовые длиннее не расшифровываем
FRESH = 48 * 3600         # вложения старше — не смотрим
VOICE_KEEP_DAYS = 30
PHOTO_CACHE = 24          # фото в памяти
VOICE_KINDS = ("voice", "videonote")
VIDEO_KINDS = ("video", "gif", "videonote")
MAX_VIDEOS = 2            # видео, которые Двойник смотрит для одного ответа
VIDEO_MAX_BYTES = 40 * 2**20  # больше — не скачиваем, смотрим только обложку
FRAMES = {"video": 4, "gif": 2, "videonote": 2}  # сколько кадров брать
MAX_IMAGES = 10           # всего картинок в одном запросе к ИИ (фото + кадры)
PREMIUM_PAUSE = 6 * 3600  # Telegram сказал «нужен Premium» — столько не пробуем снова


def unanswered(history: list[dict], target: dict | None = None) -> list[dict]:
    """Сообщения собеседника после твоего последнего ответа (и выбранное в группе) — старые сверху."""
    tail = []
    for m in reversed(history):
        if m.get("out"):
            break
        tail.append(m)
    tail.reverse()
    if target is not None and all(m is not target and m.get("id") != target.get("id") for m in tail):
        tail.insert(0, target)
    return tail


class Media:
    def __init__(self, tg, settings, local=None, on_need_local=None) -> None:
        """local — распознаватель на этом компьютере (stt.Local) или None; on_need_local() — попросить его
        поставить (голосовое пришло, Telegram не расшифровал, а распознавателя ещё нет)."""
        self.tg = tg
        self.settings = settings
        self.local = local
        self.on_need_local = on_need_local
        self._photos: OrderedDict[tuple, tuple[str, str]] = OrderedDict()  # (чат, id) → (mime, base64)
        self._videos: OrderedDict[tuple, tuple] = OrderedDict()  # (чат, id) → (кадры, пояснение, речь)
        self._stickers: OrderedDict[tuple, tuple[str, str]] = OrderedDict()  # (чат, id) → (mime, base64)
        self._previews: OrderedDict[tuple, tuple[str, bytes] | None] = OrderedDict()  # для окна чата
        self._frame_slot = asyncio.Semaphore(1)  # кадры для окна — по одному ролику за раз
        self.file = data_path("voice.json")
        data = load_json(self.file, {})
        self._voice: dict[str, dict] = data if isinstance(data, dict) else {}
        self._prune()
        self.voice_block: dict | None = None  # {"until", "reason"} — Telegram не расшифровывает (нет Premium)
        self.trial_left: int | None = None

    # ---- голосовые ----

    @staticmethod
    def _key(cid, mid) -> str:
        return f"{cid}:{mid}"

    def _prune(self) -> None:
        border = time.time() - VOICE_KEEP_DAYS * 86400
        old = [k for k, v in self._voice.items() if not isinstance(v, dict) or float(v.get("at") or 0) < border]
        for k in old:
            self._voice.pop(k, None)
        if len(self._voice) > 1500:
            for k in sorted(self._voice, key=lambda k: self._voice[k].get("at", 0))[:len(self._voice) - 1200]:
                self._voice.pop(k, None)

    def heard(self, cid, mid) -> str:
        v = self._voice.get(self._key(cid, mid))
        return v.get("text", "") if isinstance(v, dict) else ""

    def attach_known(self, cid: str, msgs: list[dict]) -> None:
        """Уже расшифрованные голосовые — прямо в сообщения (для окна чата)."""
        for m in msgs:
            if m.get("media") in VOICE_KINDS and m.get("id"):
                text = self.heard(cid, m["id"])
                if text:
                    m["heard"] = text

    def _blocked(self) -> str:
        b = self.voice_block
        if b and b["until"] > time.time():
            return b["reason"]
        self.voice_block = None
        return ""

    def _store(self, cid: str, m: dict, text: str, by: str) -> None:
        m["heard"] = text
        self._voice[self._key(cid, m["id"])] = {"text": text, "at": time.time(), "by": by}
        self._prune()
        try:
            save_json(self.file, self._voice)
        except OSError:
            pass

    async def _hear(self, cid: str, m: dict) -> None:
        text = self.heard(cid, m["id"])
        if text:
            m["heard"] = text
            return
        # 1) Telegram (быстро и точно; без Premium — пара бесплатных в неделю)
        tg_error = self._blocked()
        if not tg_error:
            try:
                res = await self.tg.transcribe(cid, m["id"])
            except asyncio.CancelledError:
                raise
            except UserError as e:
                tg_error = str(e)
                if getattr(e, "premium", False):
                    self.voice_block = {"until": time.time() + PREMIUM_PAUSE, "reason": str(e)}
            except Exception as e:  # расшифровка — не повод не ответить
                log.warning("Не получилось расшифровать голосовое в Telegram: %s", e)
                tg_error = "Telegram не расшифровал"
            else:
                if res.get("trial_left") is not None:
                    self.trial_left = res["trial_left"]
                self._store(cid, m, res["text"], "telegram")
                return
        # 2) Telegram не смог — распознаём на этом компьютере
        local = self.local
        if local is not None and local.ready():
            try:
                res = await self._local_hear(cid, m)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning("Не получилось распознать голосовое на этом компьютере: %s", e)
                m["heard_error"] = f"не получилось распознать на этом компьютере: {e}"
                return
            if (res.get("text") or "").strip():
                self._store(cid, m, res["text"].strip(), "local")
            else:
                m["heard_error"] = "в голосовом не нашлось слов"
            return
        if local is not None and self.on_need_local is not None:
            self.on_need_local()  # пусть Двойник поставит распознаватель — со следующего голосового заработает
        if local is None:  # распознавателя на компьютере нет вовсе (демо) — говорим только про Telegram
            m["heard_error"] = tg_error
        elif local.state.get("installing"):
            m["heard_error"] = f"{tg_error}; распознавание речи на этом компьютере ещё устанавливается"
        else:
            m["heard_error"] = f"{tg_error}; распознавание речи на этом компьютере не установлено"

    async def _local_hear(self, cid: str, m: dict) -> dict:
        folder = Path(self.local.root) / "tmp"
        now = time.time()
        if folder.is_dir():  # старые временные файлы (если процесс когда-то упал) — убираем
            for p in folder.iterdir():
                with contextlib.suppress(OSError):
                    if now - p.stat().st_mtime > 3600:
                        p.unlink()
        path = await self.tg.voice_file(cid, m["id"], folder)
        if not path:
            raise UserError("голосовое не скачалось")
        cancel = threading.Event()
        try:
            return await asyncio.to_thread(self.local.transcribe, Path(path), int(m.get("dur") or 0), cancel)
        except asyncio.CancelledError:
            cancel.set()  # ответ уже не нужен — распознавание останавливаем
            raise
        finally:
            with contextlib.suppress(OSError):
                os.unlink(path)

    # ---- фото ----

    async def _photo(self, cid: str, mid) -> tuple[str, str] | None:
        key = (str(cid), int(mid))
        if key in self._photos:
            self._photos.move_to_end(key)
            return self._photos[key]
        got = await self.tg.photo_bytes(cid, mid)
        if not got:
            return None
        mime, data = got
        item = (mime, base64.b64encode(data).decode("ascii"))
        self._photos[key] = item
        while len(self._photos) > PHOTO_CACHE:
            self._photos.popitem(last=False)
        return item

    async def photo_raw(self, cid: str, mid) -> tuple[str, bytes] | None:
        """Фото для окна чата (в нём Двойник показывает и сами фото)."""
        item = await self._photo(cid, mid)
        return (item[0], base64.b64decode(item[1])) if item else None

    async def preview_raw(self, cid: str, mid, kind: str = "") -> tuple[str, bytes] | None:
        """Картинка для окна чата: фото, стикер, обложка видео/гифки/кружка (None — показать нечего).
        У ролика нет обложки от Telegram — первый кадр берём сами (если есть разбор видео на этом компьютере)."""
        key = (str(cid), int(mid))
        if key in self._photos:
            item = self._photos[key]
            return item[0], base64.b64decode(item[1])
        if key in self._previews:
            self._previews.move_to_end(key)
            return self._previews[key]
        if key in self._videos and self._videos[key][0]:  # Двойник уже смотрел этот ролик — кадр есть
            got = ("image/jpeg", base64.b64decode(self._videos[key][0][0]["jpeg"]))
        else:
            video = kind in VIDEO_KINDS
            # у ролика размытая миниатюра — на крайний случай: сначала настоящий кадр
            got = await self.tg.preview_bytes(cid, mid, blurry=not video)
            if not got and video:
                got = await self._first_frame(cid, mid) or await self.tg.preview_bytes(cid, mid, blurry=True)
        self._previews[key] = got
        while len(self._previews) > PREVIEW_CACHE:
            self._previews.popitem(last=False)
        return got

    async def _first_frame(self, cid: str, mid) -> tuple[str, bytes] | None:
        local = self.local
        if local is None or not local.ready():
            return None
        async with self._frame_slot:
            folder = Path(local.root) / "tmp"
            try:
                path = await self.tg.video_file(cid, mid, folder, PREVIEW_VIDEO_MAX)
            except Exception as e:
                log.info("Ролик для обложки не скачался: %s", e)
                return None
            if not path:
                return None
            try:
                res = await asyncio.to_thread(local.video, Path(path), 1, False, 0, threading.Event())
            except Exception as e:
                log.info("Кадр для обложки не получился: %s", e)
                return None
            finally:
                with contextlib.suppress(OSError):
                    os.unlink(path)
        frames = res.get("frames") or []
        return ("image/jpeg", base64.b64decode(frames[0]["jpeg"])) if frames else None

    async def _sticker(self, cid: str, mid) -> tuple[str, str] | None:
        key = (str(cid), int(mid))
        if key in self._stickers:
            self._stickers.move_to_end(key)
            return self._stickers[key]
        got = await self.tg.sticker_bytes(cid, mid)
        if not got:
            return None
        item = (got[0], base64.b64encode(got[1]).decode("ascii"))
        self._stickers[key] = item
        while len(self._stickers) > PHOTO_CACHE:
            self._stickers.popitem(last=False)
        return item

    # ---- для ответа ----

    async def prepare(self, cid: str, history: list[dict], target: dict | None = None) -> dict:
        """Готовит то, что увидит и «услышит» ИИ. Расшифровки и номера фото записывает прямо в сообщения
        истории (m["heard"], m["heard_error"], m["photo_no"]) и возвращает
        {"images": [{"mime", "data", "label"}], "voices": сколько расшифровано, "voice_errors": [...]}."""
        out: dict = {"images": [], "photos": 0, "voices": 0, "voice_errors": [], "videos": 0, "video_errors": []}
        now = time.time()
        fresh = [m for m in unanswered(history, target) if m.get("id") and (m.get("t") or 0) >= now - FRESH]
        if self.settings["hear_voice"]:
            all_voices = [m for m in fresh if m.get("media") in VOICE_KINDS]
            short = [m for m in all_voices if int(m.get("dur") or 0) <= MAX_VOICE_SEC]
            take = short[-MAX_VOICES:]
            for m in all_voices:  # то, что не расшифровываем, — честно помечаем: «Авто» тогда позовёт тебя
                if m in take or self.heard(cid, m["id"]):
                    continue
                m["heard_error"] = (f"длиннее {MAX_VOICE_SEC // 60} минут — такие Двойник не расшифровывает"
                                    if m not in short else "слишком много голосовых подряд")
                out["voice_errors"].append(m["heard_error"])
            for m in all_voices:
                if m in take or self.heard(cid, m["id"]):
                    await self._hear(cid, m)
                    if m.get("heard"):
                        out["voices"] += 1
                    elif m.get("heard_error"):
                        out["voice_errors"].append(m["heard_error"])
        if self.settings["see_photos"]:
            photos = [m for m in fresh if m.get("media") == "photo"][-MAX_PHOTOS:]
            for m in photos:
                try:
                    item = await self._photo(cid, m["id"])
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # фото не скачалось — отвечаем по тексту
                    log.warning("Не получилось скачать фото для ИИ: %s", e)
                    continue
                if not item:
                    continue
                n = len(out["images"]) + 1
                m["photo_no"] = n
                who = m.get("who") or "собеседник"
                stamp = time.strftime("%H:%M", time.localtime(m.get("t") or now))
                caption = (m.get("text") or "").strip()
                label = f"Фото №{n} — прислал(а) {who} в {stamp}" + (f", подпись: «{caption[:200]}»" if caption else "")
                out["images"].append({"mime": item[0], "data": item[1], "label": neutral(label)})
                out["photos"] += 1
        if self.settings["see_stickers"]:
            stickers = [m for m in fresh if m.get("media") == "sticker"][-MAX_STICKERS:]
            for m in stickers:
                try:
                    item = await self._sticker(cid, m["id"])
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # стикер не скачался — остаётся эмодзи
                    log.warning("Не получилось скачать стикер для ИИ: %s", e)
                    continue
                if not item:
                    continue
                n = sum(1 for x in history if x.get("sticker_no")) + 1
                m["sticker_no"] = n
                who = m.get("who") or "собеседник"
                stamp = time.strftime("%H:%M", time.localtime(m.get("t") or now))
                emo = f" (к нему привязан эмодзи {m['emoji']})" if m.get("emoji") else ""
                label = f"Стикер №{n} — прислал(а) {who} в {stamp}{emo}"
                out["images"].append({"mime": item[0], "data": item[1], "label": neutral(label)})
                out["stickers"] = out.get("stickers", 0) + 1
        if self.settings["see_videos"]:
            vids = [m for m in fresh if m.get("media") in VIDEO_KINDS][-MAX_VIDEOS:]
            for k, m in enumerate(vids, 1):
                try:
                    frames, note = await self._watch(cid, m)
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # видео не разобралось — отвечаем по тому, что есть
                    log.warning("Не получилось посмотреть видео: %s", e)
                    frames, note = [], "не получилось посмотреть"
                if not frames:
                    m["video_error"] = note or "не получилось посмотреть"
                    out["video_errors"].append(m["video_error"])
                    continue
                out["videos"] += 1
                m["video_no"] = k
                if note:
                    m["video_note"] = note
                who = m.get("who") or "собеседник"
                stamp = time.strftime("%H:%M", time.localtime(m.get("t") or now))
                caption = (m.get("text") or "").strip()
                name = {"gif": "Гифка", "videonote": "Кружок"}.get(m.get("media"), "Видео")
                for i, fr in enumerate(frames, 1):
                    if len(out["images"]) >= MAX_IMAGES:
                        break
                    at = f" (на {int(fr['t']) // 60}:{int(fr['t']) % 60:02d})" if fr.get("t") else ""
                    label = (f"{name} №{k} — прислал(а) {who} в {stamp}, кадр {i} из {len(frames)}{at}"
                             + (f", подпись: «{caption[:200]}»" if caption and i == 1 else ""))
                    out["images"].append({"mime": "image/jpeg", "data": fr["jpeg"], "label": neutral(label)})
        return out

    async def _watch(self, cid: str, m: dict) -> tuple[list[dict], str]:
        """Кадры из видео ([{"t", "jpeg"}]) и пояснение. Речь из обычного видео — в m["heard"]."""
        key = (str(cid), int(m["id"]))
        if key in self._videos:
            frames, note, text = self._videos[key]
            if text:
                m["heard"] = text
            return frames, note
        kind = m.get("media")
        local = self.local
        frames, note, text = [], "", ""
        if local is not None and local.ready():
            folder = Path(local.root) / "tmp"
            path = await self.tg.video_file(cid, m["id"], folder, VIDEO_MAX_BYTES)
            if path:
                cancel = threading.Event()
                speech = bool(self.settings["hear_voice"]) and kind == "video"
                try:
                    res = await asyncio.to_thread(local.video, Path(path), FRAMES.get(kind, 4), speech,
                                                  int(m.get("dur") or 0), cancel)
                except asyncio.CancelledError:
                    cancel.set()
                    raise
                finally:
                    with contextlib.suppress(OSError):
                        os.unlink(path)
                frames = res.get("frames") or []
                text = (res.get("text") or "").strip() if speech else ""
                if speech and res.get("audio") and not text:
                    note = "в нём не слышно слов"
            else:
                note = f"видео больше {VIDEO_MAX_BYTES // 2**20} МБ — посмотрел только обложку"
        else:
            if local is not None and self.on_need_local is not None:
                self.on_need_local()  # тот же распознаватель разбирает и видео
            note = "посмотрел только обложку: разбор видео на этом компьютере ещё не установлен"
        if not frames:  # обложка от Telegram — хоть что-то
            thumb = await self.tg.video_thumb(cid, m["id"])
            if thumb:
                frames = [{"t": 0, "jpeg": base64.b64encode(thumb).decode("ascii")}]
                if not note:
                    note = "посмотрел только обложку"
            else:  # ни кадров, ни обложки
                note = ("не получилось посмотреть: разбор видео на этом компьютере ещё не установлен"
                        if "не установлен" in note else "не получилось посмотреть")
        if text:
            m["heard"] = text
        if frames:
            self._videos[key] = (frames, note, text)
            while len(self._videos) > 8:
                self._videos.popitem(last=False)
        return frames, note
