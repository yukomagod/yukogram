"""Медиа в окне как в Telegram: поля вложений, проигрывание кусками (Range), полное фото, скачивание, «прослушано».

Запуск из корня репозитория:  python -m unittest discover -s tests -p test_media.py -v
"""
from __future__ import annotations

import asyncio
import datetime as dt
import io
import json
import os
import re
import struct
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import test_safety as T  # noqa: F401 — пути к app/ и временная папка данных, до импорта yukogram
from test_chats import TgCase  # noqa: E402 — настоящий tg.TG с поддельным клиентом Telethon
from test_protect import FakeMsg  # noqa: E402 — только то, что читает tg.msg_dict

from yukogram import demo, downloads, filecheck, server, tg  # noqa: E402
from yukogram.config import UserError  # noqa: E402

NOW = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
STAMP = dt.datetime.fromtimestamp(int(NOW.timestamp())).strftime("%Y-%m-%d_%H-%M-%S")


def doc(mime, size, *attrs, did=9):
    from telethon import types
    return types.Document(id=did, access_hash=1, file_reference=b"r", date=NOW, mime_type=mime, size=size, dc_id=2,
                          attributes=list(attrs))


def tmsg(mid, media=None, out=False, peer=None, **kw):
    from telethon import types
    return types.Message(id=mid, peer_id=peer or types.PeerUser(101), date=NOW, message="", out=out, media=media, **kw)


def voice(mid=5, waveform=None, ttl=None, **kw):
    from telethon import types, utils
    raw = utils.encode_waveform(bytes([31] + [0] * 98 + [31])) if waveform is None else waveform
    d = doc("audio/ogg", 4096, types.DocumentAttributeAudio(duration=7, voice=True, waveform=raw))
    return tmsg(mid, types.MessageMediaDocument(document=d, voice=True, ttl_seconds=ttl), **kw)


def photo(*sizes):
    from telethon import types
    sizes = sizes or (types.PhotoStrippedSize("i", b"\x01\x02\x03"), types.PhotoSize("m", 320, 240, 9000),
                      types.PhotoSizeProgressive("y", 1280, 960, [1000, 50000, 120000]),
                      types.PhotoSize("w", 2560, 1920, 900000))
    return types.MessageMediaPhoto(photo=types.Photo(id=3, access_hash=1, file_reference=b"r", date=NOW,
                                                     sizes=list(sizes), dc_id=2))


class MediaFields(unittest.TestCase):
    def test_voice_wave_size_and_unheard(self):
        d = tg.msg_dict(voice(media_unread=True))
        self.assertEqual((d["media"], d["dur"], d["size"], d["mime"], d["unheard"]), ("voice", 7, 4096, "audio/ogg", True))
        self.assertEqual(d["wave"], [31] + [0] * 46 + [31])              # последний отсчёт на месте
        self.assertNotIn("unheard", tg.msg_dict(voice(media_unread=True, out=True)))   # своё «непрослушанным» не бывает
        self.assertNotIn("unheard", tg.msg_dict(voice(media_unread=False)))
        self.assertNotIn("wave", tg.msg_dict(voice(waveform=b"")))              # волны нет — в окне ровные столбики

    def test_music_video_round_gif_photo_sticker(self):
        from telethon import types
        music = tmsg(6, types.MessageMediaDocument(document=doc("audio/mpeg", 5_000_000, types.DocumentAttributeAudio(
            duration=200, title="Летняя", performer="Демо-группа"), types.DocumentAttributeFilename("summer.mp3"))))
        d = tg.msg_dict(music)
        self.assertEqual((d["media"], d["title"], d["performer"], d["name"], d["size"], d["mime"]),
                         ("audio", "Летняя", "Демо-группа", "summer.mp3", 5_000_000, "audio/mpeg"))
        video = tmsg(7, types.MessageMediaDocument(document=doc("video/mp4", 9_000_000, types.DocumentAttributeVideo(
            duration=12.5, w=1280, h=720, supports_streaming=True))))
        d = tg.msg_dict(video)
        self.assertEqual((d["media"], d["dur"], d["w"], d["h"], d["mime"]), ("video", 12, 1280, 720, "video/mp4"))
        self.assertNotIn("round", d)
        rnd = tmsg(8, types.MessageMediaDocument(document=doc("video/mp4", 700_000, types.DocumentAttributeVideo(
            duration=9, w=384, h=384, round_message=True)), round=True), media_unread=True)
        d = tg.msg_dict(rnd)
        self.assertEqual((d["media"], d["round"], d["w"], d["h"], d["unheard"]), ("videonote", True, 384, 384, True))
        gif = tmsg(9, types.MessageMediaDocument(document=doc("video/mp4", 300_000, types.DocumentAttributeAnimated(),
                                                               types.DocumentAttributeVideo(duration=3, w=320, h=240))))
        self.assertEqual((tg.msg_dict(gif)["media"], tg.msg_dict(gif)["w"]), ("gif", 320))
        d = tg.msg_dict(tmsg(10, photo()))
        self.assertEqual((d["media"], d["w"], d["h"], d["size"], d["mime"]), ("photo", 2560, 1920, 900000, "image/jpeg"))
        stk = tmsg(11, types.MessageMediaDocument(document=doc("video/webm", 200_000, types.DocumentAttributeSticker(
            alt="😺", stickerset=types.InputStickerSetEmpty()), types.DocumentAttributeVideo(duration=3, w=512, h=512))))
        self.assertEqual((tg.msg_dict(stk)["media"], tg.msg_dict(stk)["mime"]), ("sticker", "video/webm"))

    def test_broken_parts_do_not_break_the_message(self):
        class Odd(FakeMsg):
            @property
            def document(self):
                raise RuntimeError("odd")
        o = Odd("x")
        o.voice = True
        d = tg.msg_dict(o)
        self.assertEqual((d["media"], d["text"]), ("voice", "x"))
        for k in ("size", "mime", "wave", "w", "unheard"):
            self.assertNotIn(k, d)
        self.assertFalse({"size", "mime", "w", "h", "wave", "title", "round", "unheard"} & set(tg.msg_dict(FakeMsg("привет"))))

    def test_wave_bars(self):
        from telethon import utils
        self.assertEqual(tg.wave_bars(utils.encode_waveform(bytes([8, 16, 24, 31]))),
                         [8] * 12 + [16] * 12 + [24] * 12 + [31] * 12)      # мало отсчётов — растягиваются на 48
        self.assertEqual(len(tg.wave_bars(utils.encode_waveform(bytes(range(32)) * 3))), tg.WAVE_BARS)
        self.assertEqual(tg.wave_bars(utils.encode_waveform(bytes(100))), [])   # тишина — как без волны
        self.assertEqual((tg.wave_bars(b""), tg.wave_bars(None)), ([], []))
        raw = bytes((i * 37 + 11) % 256 for i in range(63))                    # 100 отсчётов, как шлёт Telegram
        big = int.from_bytes(raw, "little")
        from yukogram.voice import waveform
        self.assertEqual(tg.wave_bars(raw), list(waveform([float((big >> (5 * i)) & 31) for i in range(100)], 48)))

    def test_huge_wave_is_read_fast(self):
        # волну присылает отправитель: огромная не вешает Yukogram — читаются первые 256 байт, за один проход
        huge = bytes(range(256)) * 256                                         # 64 КБ
        start = time.perf_counter()
        bars = tg.wave_bars(huge)
        self.assertLess(time.perf_counter() - start, 0.05)
        self.assertEqual((len(bars), bars), (tg.WAVE_BARS, tg.wave_bars(huge[:256])))

    def test_save_name(self):
        ts = int(NOW.timestamp())
        self.assertEqual(tg.save_name("photo", "image/jpeg", ts), f"photo_{STAMP}.jpg")
        self.assertEqual(tg.save_name("voice", "audio/ogg", ts), f"voice_{STAMP}.ogg")
        self.assertEqual(tg.save_name("videonote", "video/mp4", ts), f"round_{STAMP}.mp4")
        self.assertEqual(tg.save_name("video", "", ts), f"video_{STAMP}.mp4")
        self.assertEqual(tg.save_name("photo", "image/png", ts), f"photo_{STAMP}.png")
        self.assertEqual(tg.save_name("audio", "audio/mpeg", ts, title="Летняя", performer="Демо-группа"),
                         "Демо-группа — Летняя.mp3")
        self.assertEqual(tg.save_name("file", "application/pdf", ts, name="Отчёт.pdf"), "Отчёт.pdf")
        self.assertEqual(tg.save_name("file", "application/x-unknown", ts), f"file_{STAMP}")


class TgPlayback(TgCase):
    def store(self, t, msgs):
        """Поддельный get_messages: по одному номеру (так зовёт _media_msg) и по списку; чужих нет — None."""
        calls = []

        async def get_messages(peer, ids=None, **kw):
            calls.append(ids)
            if isinstance(ids, list):
                return [next((m for m in msgs if m.id == i), None) for i in ids]
            return next((m for m in msgs if m.id == ids), None)
        t.client.get_messages = get_messages
        return calls

    def files(self, t, data, fail_after=None):
        """Поддельный iter_download: limit кусков по request_size с offset (кратного STREAM_PART); fail_after — после
        стольких кусков один раз «ссылка на файл устарела»."""
        calls, state, test = [], {"failed": False}, self

        def iter_download(file, *, offset=0, limit=None, request_size=None, chunk_size=None, file_size=None, **kw):
            calls.append({"offset": offset, "limit": limit, "request_size": request_size, "chunk_size": chunk_size,
                          "file_size": file_size})

            class It:
                async def __aenter__(self):
                    return self

                async def __aexit__(self, *exc):
                    return False

                async def __aiter__(self):
                    from telethon import errors
                    test.assertEqual(offset % tg.STREAM_PART, 0, "начало — с границы куска")
                    for k in range(limit):
                        if fail_after is not None and k == fail_after and not state["failed"]:
                            state["failed"] = True
                            raise errors.FileReferenceExpiredError(request=None)
                        chunk = data[offset + k * request_size:offset + (k + 1) * request_size]
                        if not chunk:
                            return
                        yield chunk
            return It()
        t.client.iter_download = iter_download
        return calls

    async def test_media_info(self):
        t, _ = await self._tg()
        self.store(t, [voice(5), tmsg(6, photo()), tmsg(7)])                  # 7 — просто текст
        self.assertEqual(await t.media_info("101", 5), {"kind": "voice", "size": 4096, "mime": "audio/ogg",
                                                        "name": f"voice_{STAMP}.ogg", "doc": "9", "stream": True,
                                                        "ttl": False})
        self.assertEqual(await t.media_info("101", 6), {"kind": "photo", "size": 900000, "mime": "image/jpeg",
                                                        "name": f"photo_{STAMP}.jpg", "doc": "", "stream": False,
                                                        "ttl": False})
        self.assertEqual(((await t.media_info("101", 7))["kind"], (await t.media_info("101", 7))["stream"]), ("", False))
        self.assertIsNone(await t.media_info("101", 8))                        # такого сообщения в этом чате нет
        with self.assertRaises(UserError):
            await t.media_info("777000", 1)

    async def test_stream_cuts_exact_bytes_from_aligned_parts(self):
        from telethon import types
        t, asked = await self._tg()
        data = bytes(range(256)) * 4096                                         # 1 МБ
        gets = self.store(t, [tmsg(5, types.MessageMediaDocument(document=doc("video/mp4", len(data),
                              types.DocumentAttributeVideo(duration=10, w=640, h=360))))])
        calls = self.files(t, data)
        self.assertEqual(b"".join([c async for c in t.stream("101", 5, 300000, 700000)]), data[300000:700001])
        self.assertEqual(calls[-1], {"offset": 262144, "limit": 2, "request_size": 262144, "chunk_size": 262144,
                                     "file_size": len(data)})
        self.assertEqual(b"".join([c async for c in t.stream("101", 5, 0, 9)]), data[:10])
        self.assertEqual(len(gets), 1)                     # окно спрашивает кусками много раз — сообщение из памяти
        with self.assertRaises(UserError):
            [c async for c in t.stream("777000", 1, 0, 9)]
        self.assertEqual(asked, [])

    async def test_stream_reads_the_message_again_when_its_file_reference_expires(self):
        from telethon import types
        t, _ = await self._tg()
        data = bytes(range(256)) * 4096
        gets = self.store(t, [tmsg(5, types.MessageMediaDocument(document=doc("video/mp4", len(data))))])
        calls = self.files(t, data, fail_after=1)
        self.assertEqual(b"".join([c async for c in t.stream("101", 5, 0, 600000)]), data[:600001])
        self.assertEqual(([c["offset"] for c in calls], len(gets)), ([0, 262144], 2))   # дальше — с того же байта

    async def test_message_memory_lives_ten_minutes_and_keeps_64(self):
        t, _ = await self._tg()
        gets = self.store(t, [voice(i) for i in range(1, 70)])
        for i in range(1, tg.MEDIA_MSG_KEEP + 2):                               # 65 разных сообщений
            await t._media_msg("101", i)
        self.assertEqual((len(t._media_cache), next(iter(t._media_cache))), (tg.MEDIA_MSG_KEEP, ("101", 2)))
        await t._media_msg("101", 65)
        self.assertEqual(len(gets), 65)                                         # моложе 10 минут — из памяти
        when, m = t._media_cache[("101", 65)]
        t._media_cache[("101", 65)] = (when - tg.MEDIA_MSG_TTL - 1, m)          # «прошло 10 минут»
        await t._media_msg("101", 65)
        self.assertEqual(len(gets), 66)                                         # старше — у Telegram заново
        await t.stop()
        self.assertEqual(t._media_cache, {})                                    # вышел — память пуста

    async def test_info_is_from_memory_unless_fresh_save_and_listened_ask_afresh(self):
        # окно играет: сведения на каждый Range и перемотку и сами куски — один запрос к Telegram на 10 минут; потом
        # голосовое удалили или прослушали с телефона: fresh=True (перед скачиванием), скачивание и «прослушано»
        # спрашивают Telegram заново — удалённое не кажется живым
        t, asked = await self._tg()
        msgs = [voice(5), voice(6, media_unread=True)]
        gets = self.store(t, msgs)
        self.files(t, bytes(4096))
        for mid in (5, 6):
            self.assertEqual((await t.media_info("101", mid))["size"], 4096)
            self.assertEqual(len(b"".join([c async for c in t.stream("101", mid, 0, 9)])), 10)
            self.assertTrue((await t.media_info("101", mid))["stream"])
        self.assertEqual(gets, [5, 6])
        msgs[:] = [voice(6, media_unread=False)]                                # 5 удалили, 6 прослушали с телефона
        self.assertEqual((await t.media_info("101", 5))["kind"], "voice")      # проигрыванию хватает памяти
        self.assertIsNone(await t.media_info("101", 5, fresh=True))             # перед скачиванием — у Telegram
        self.assertIsNone(await t.media_info("101", 5))                         # и память теперь это знает
        with self.assertRaises(UserError) as cm:
            await t.save_media("101", 5, "C:/x/a.part")
        self.assertEqual(str(cm.exception), "Этого сообщения уже нет в Telegram")
        self.assertFalse(await t.mark_listened("101", 6))
        self.assertEqual((gets, asked), ([5, 6, 5, 5, 6], []))

    async def test_full_photo_is_the_largest_size_under_10_mb(self):
        from telethon import types
        t, _ = await self._tg()
        heavy = photo(types.PhotoSize("m", 320, 240, 9000), types.PhotoSizeProgressive("y", 1280, 960, [1000, 120000]),
                      types.PhotoSize("w", 2560, 1920, 11 * 2**20))
        self.store(t, [tmsg(6, photo()), tmsg(9, heavy), voice(5)])
        thumbs = []

        async def download_media(m, file=None, *, thumb=None, progress_callback=None):
            thumbs.append(thumb)
            return b"\xff\xd8big"
        t.client.download_media = download_media
        self.assertEqual(await t.photo_full("101", 6), ("image/jpeg", b"\xff\xd8big"))
        self.assertEqual(await t.photo_full("101", 9), ("image/jpeg", b"\xff\xd8big"))
        self.assertIsNone(await t.photo_full("101", 5))                        # не фото
        self.assertEqual(thumbs, ["w", "y"])              # самый крупный; тяжелее 10 МБ — следующий, буквой

    async def test_save_media_writes_the_given_path_with_progress(self):
        t, _ = await self._tg()
        self.store(t, [voice(5), tmsg(6, photo())])
        seen, prog = [], []

        async def download_media(m, file=None, *, thumb=None, progress_callback=None):
            seen.append((m.id, file, thumb))
            if progress_callback:
                progress_callback(5, 10)
            return file
        t.client.download_media = download_media
        await t.save_media("101", 5, "C:/x/a.part", lambda got, total: prog.append((got, total)))
        await t.save_media("101", 6, "C:/x/b.part")
        self.assertEqual((seen, prog), ([(5, "C:/x/a.part", None), (6, "C:/x/b.part", "w")], [(5, 10)]))
        with self.assertRaises(UserError) as cm:
            await t.save_media("101", 8, "C:/x/c.part")
        self.assertEqual(str(cm.exception), "Этого сообщения уже нет в Telegram")

    async def test_listened_only_unheard_incoming_voice_of_this_chat(self):
        from telethon import functions, types
        t, asked = await self._tg({functions.messages.ReadMessageContentsRequest:
                                   types.messages.AffectedMessages(pts=1, pts_count=1),
                                   functions.channels.ReadMessageContentsRequest: True})
        self.store(t, [voice(5, media_unread=True), voice(6, media_unread=False), voice(7, out=True, media_unread=True),
                       tmsg(8, media_unread=True), voice(10, ttl=10, media_unread=True),
                       voice(9, peer=types.PeerChannel(1000000002), media_unread=True)])
        self.assertTrue(await t.mark_listened("101", 5))
        self.assertEqual((type(asked[-1]), asked[-1].id), (functions.messages.ReadMessageContentsRequest, [5]))
        for mid in (6, 7, 8, 10, 40):     # прослушано, своё, не голосовое, исчезающее, из другого чата (Telegram — None)
            self.assertFalse(await t.mark_listened("101", mid), mid)
        self.assertEqual(len(asked), 1)
        self.assertTrue(await t.mark_listened("-1001000000002", 9))
        self.assertEqual((type(asked[-1]), asked[-1].channel, asked[-1].id),
                         (functions.channels.ReadMessageContentsRequest, types.InputChannel(1000000002, 2), [9]))
        with self.assertRaises(UserError):
            await t.mark_listened("777000", 1)
        self.assertEqual(len(asked), 2)


class DemoMedia(T.EngineCase):
    def mid(self, cid, media):
        return next(m["id"] for m in self.engine.tg._chats[cid]["msgs"] if m["media"] == media)

    def test_demo_wav_wave_and_big_png(self):
        data = demo.demo_wav(7, 5)
        w = wave.open(io.BytesIO(data))
        self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()), (1, 2, 8000, 56000))
        self.assertEqual(data, demo.demo_wav(7, 5))                 # одно и то же голосовое — одни и те же байты
        self.assertNotEqual(data, demo.demo_wav(7, 6))
        self.assertEqual(wave.open(io.BytesIO(demo.demo_wav(20, 5, music=True))).getnframes(), 160000)
        bars = demo.demo_wave(7, 5)
        self.assertEqual((len(bars), max(bars)), (tg.WAVE_BARS, 31))
        self.assertEqual(struct.unpack(">II", demo.demo_png_full()[16:24]), (1280, 800))

    async def test_demo_messages_have_media_fields(self):
        t = self.engine.tg
        v = next(m for m in await t.history("102", 50) if m["media"] == "voice")
        self.assertEqual((v["mime"], len(v["wave"]), v["unheard"]), ("audio/wav", tg.WAVE_BARS, True))
        p = next(m for m in await t.history("101", 50) if m["media"] == "photo")
        self.assertEqual((p["w"], p["h"], p["mime"]), (1280, 800, "image/png"))
        friends = await t.history("-1005", 50)
        music = next(m for m in friends if m["media"] == "audio")
        self.assertEqual((music["title"], music["performer"], music["dur"]), ("Летняя", "Демо-группа", 20))
        kinds = [m["media"] for m in friends if m["media"]]
        self.assertEqual(kinds[:4], ["voice", "voice", "videonote", "audio"])    # два голосовых подряд, кружок ниже
        self.assertTrue(next(m for m in friends if m["media"] == "videonote")["round"])
        self.assertIn("gif", kinds)
        self.assertTrue(any(m["media"] == "video" and m["text"] == "вот трейлер, глянь" for m in await t.history("101", 50)))

    async def test_demo_stream_photo_save_and_listened(self):
        t = self.engine.tg
        vid = self.mid("102", "voice")
        info = await t.media_info("102", vid)
        self.assertEqual((info["kind"], info["mime"], info["stream"], info["ttl"]), ("voice", "audio/wav", True, False))
        whole = b"".join([c async for c in t.stream("102", vid, 0, info["size"] - 1)])
        self.assertEqual(whole, demo.demo_wav(7, vid))
        self.assertEqual(b"".join([c async for c in t.stream("102", vid, 44, 143)]), whole[44:144])
        self.assertEqual(t.stream_calls[-1], ("102", vid, 44, 143))
        rnd = self.mid("-1005", "videonote")
        self.assertEqual(((await t.media_info("-1005", rnd))["stream"], (await t.media_info("-1005", rnd))["mime"]),
                         (True, "audio/wav"))                               # кружок в демо — звуком на обложке
        self.assertFalse((await t.media_info("101", self.mid("101", "video")))["stream"])   # роликов в демо нет
        mime, data = await t.photo_full("101", self.mid("101", "photo"))
        self.assertEqual((mime, struct.unpack(">II", data[16:24])), ("image/png", (1280, 800)))
        self.assertTrue(await t.mark_listened("102", vid))
        self.assertFalse(await t.mark_listened("102", vid))                # второй раз — уже прослушано
        self.assertEqual(t.listen_calls, [("102", vid)])
        self.assertNotIn("unheard", (await t.messages("102", [vid]))[0])
        folder = T.DATA / "save-test"
        folder.mkdir(exist_ok=True)
        got = []
        await t.save_media("102", vid, str(folder / "v.part"), lambda a, b: got.append((a, b)))
        self.assertEqual(((folder / "v.part").read_bytes(), got[-1]), (whole, (len(whole), len(whole))))
        scr = self.mid("102", "file")                                       # «фото_с_дачи.scr»
        await t.save_media("102", scr, str(folder / "s.part"))
        self.assertIn("Учебный файл демо-режима", (folder / "s.part").read_text(encoding="utf-8"))
        video = self.mid("101", "video")
        with self.assertRaises(UserError) as cm:
            await t.save_media("101", video, str(folder / "x.part"))
        self.assertEqual(str(cm.exception), "В демо-режиме видео не скачивается: роликов в демо нет")
        self.assertEqual(t.save_calls, [("102", vid), ("102", scr), ("101", video)])
        self.assertIsNone(await t.media_info("102", 999999))
        for call in (t.media_info("777000", 1), t.mark_listened("777000", 1)):
            with self.assertRaises(UserError):
                await call


class DownloadHelpers(unittest.TestCase):
    def test_unique_name_and_finish(self):
        d = Path(tempfile.mkdtemp(prefix="yukogram-dl-"))
        self.assertEqual(downloads.unique_name(d, "отчёт.pdf"), "отчёт.pdf")
        (d / "отчёт.pdf").write_bytes(b"old")
        self.assertEqual(downloads.unique_name(d, "отчёт.pdf"), "отчёт (2).pdf")
        self.assertEqual(downloads.unique_name(d, "ОТЧЁТ.pdf", ["отчёт (2).pdf"]), "ОТЧЁТ (3).pdf")  # без регистра, как Windows
        self.assertEqual(downloads.unique_name(d, "фото"), "фото")
        tmp = d / "x.part"
        tmp.write_bytes(b"new")
        got = downloads.finish(tmp, d, "отчёт.pdf")                 # имя заняли, пока качали, — следующее
        self.assertEqual((got.name, got.read_bytes(), (d / "отчёт.pdf").read_bytes()), ("отчёт (2).pdf", b"new", b"old"))
        self.assertFalse(tmp.exists())

    def test_folder_and_zone(self):
        self.assertEqual(downloads.folder(False), filecheck.downloads_dir() / "Yukogram")
        self.assertEqual(downloads.folder(True), T.DATA / "downloads")
        if os.name == "nt":
            p = Path(tempfile.mkdtemp(prefix="yukogram-zone-")) / "a.txt"
            p.write_text("x")
            downloads.mark_of_web(p)
            self.assertEqual(filecheck.zone(str(p))["zone"], "3")

    def test_safe_name_keeps_slashes_inside_the_name(self):
        # знаки пути — « - », а не обрезка по ним: «24/7» не становится «7.mp3»; выйти из папки по-прежнему нельзя
        sn = downloads.safe_name
        self.assertEqual(sn("Группа — 24/7.mp3"), "Группа — 24 - 7.mp3")
        self.assertEqual(sn("a\\b/c.txt"), "a - b - c.txt")
        self.assertEqual(sn("..\\..\\a<b>:c?.txt"), "abc.txt")
        self.assertEqual(sn("../../../Windows/win.ini"), "Windows - win.ini")
        self.assertEqual(sn("/<>/x.pdf "), "x.pdf")
        self.assertEqual(sn("CON.txt"), "CON_.txt")
        self.assertEqual(sn("photo\u202egpj.exe"), "photogpj.exe")       # «разворот» текста не прячет .exe за .jpg
        self.assertEqual((sn(""), sn(".."), sn("\\/")), ("файл", "файл", "файл"))
        self.assertLessEqual(len(sn("я" * 500 + ".txt")), 200)

    def test_disk_name_gives_media_a_media_extension(self):
        # имя фото, видео, голосовому, гифке и кружку даёт отправитель: программа не спрячется за картинкой
        dn = downloads.disk_name
        self.assertEqual(dn("photo", "image/jpeg", "Фото.jpg.scr"), "Фото.jpg.jpg")
        self.assertEqual(dn("video", "video/mp4", "clip.mp4.exe"), "clip.mp4.mp4")
        self.assertEqual(dn("photo", "image/svg+xml", "x.svg"), "x.jpg")            # svg — страница, а не картинка
        self.assertEqual(dn("video", "application/pdf", "ролик"), "ролик.mp4")      # тип не медиа — по виду
        self.assertEqual(dn("gif", "video/mp4", "anim.html"), "anim.mp4")
        self.assertEqual(dn("voice", "audio/ogg", "Голос.ogg.lnk"), "Голос.ogg.ogg")
        self.assertEqual(dn("videonote", "", "круг"), "круг.mp4")
        self.assertEqual(dn("video", "video/x-matroska", "фильм.mkv"), "фильм.mkv")  # медиа — как прислали
        self.assertEqual(dn("photo", "image/png", "photo_2026-11-26_14-30-05.png"), "photo_2026-11-26_14-30-05.png")
        self.assertEqual(dn("file", "application/x-msdownload", "setup.exe"), "setup.exe")   # файл и музыку —
        self.assertEqual(dn("audio", "audio/mpeg", "Группа — 24/7.mp3"), "Группа — 24 - 7.mp3")  # решает антивирус


class EngineMedia(T.EngineCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.seen: list[dict] = []

    def mid(self, cid, media):
        return next(m["id"] for m in self.engine.tg._chats[cid]["msgs"] if m["media"] == media)

    async def finished(self, cid, mid, timeout=5.0) -> dict:
        """Итог скачивания — событие download с done; остальные события копятся в self.seen."""
        end = time.monotonic() + timeout
        while True:
            for ev in self.seen:
                if ev["type"] == "download" and ev["chat_id"] == cid and ev["id"] == mid and ev["done"]:
                    return ev
            self.seen.append(await asyncio.wait_for(self.q.get(), max(0.01, end - time.monotonic())))

    async def test_stream_open_and_body(self):
        e = self.engine
        vid = self.mid("102", "voice")
        info = await e.stream_open("102", vid)
        self.assertEqual(info, {"size": len(demo.demo_wav(7, vid)), "mime": "audio/wav"})
        whole = b"".join([c async for c in e.stream_body("102", vid, 0, info["size"] - 1)])
        self.assertEqual(whole, demo.demo_wav(7, vid))
        self.assertEqual(b"".join([c async for c in e.stream_body("102", vid, 100, 199)]), whole[100:200])
        for cid, mid in (("101", self.mid("101", "photo")), ("101", self.mid("101", "video")), ("102", 999999)):
            self.assertIsNone(await e.stream_open(cid, mid))     # фото кусками не отдаём, роликов в демо нет, нет такого
        with self.assertRaises(UserError):
            await e.stream_open("777000", 1)

    async def test_stream_type_is_only_audio_or_video(self):
        # тип вложения прислал отправитель: text/html или svg на адресе Yukogram стали бы страницей, которая читает
        # токен из своего адреса
        e = self.engine
        vid = self.mid("102", "voice")
        bin_ = "application/octet-stream"
        # списки кусков (HLS, DASH, плейлисты) — окно пошло бы за кусками к серверу отправителя: только «файл»
        playlists = ("audio/x-mpegurl", "audio/mpegurl", "application/vnd.apple.mpegurl", "video/vnd.apple.mpegurl",
                     "application/x-mpegurl", "application/dash+xml", "audio/x-scpls", "video/x-ms-asf",
                     "video/x-unknown", "audio/x-unknown")
        playable = ("audio/ogg", "audio/opus", "audio/mpeg", "audio/mp4", "audio/x-m4a", "audio/aac", "audio/wav",
                    "audio/x-wav", "audio/webm", "audio/flac", "video/mp4", "video/webm", "video/quicktime")
        for sent, served in (("text/html", "application/octet-stream"), ("image/svg+xml", "application/octet-stream"),
                             ("application/xhtml+xml", "application/octet-stream"), ("", "application/octet-stream"),
                             ("video/mp4\r\nSet-Cookie: x=1", "application/octet-stream"),
                             ("VIDEO/MP4", "video/mp4"), ("audio/ogg; codecs=opus", "audio/ogg"),
                             *((t, bin_) for t in playlists), *((t, t) for t in playable)):
            async def info(cid, mid, fresh=False, mime=sent):
                return {"kind": "video", "size": 10, "mime": mime, "name": "x.mp4", "doc": "1", "stream": True,
                        "ttl": False}
            with mock.patch.object(e.tg, "media_info", info):
                self.assertEqual(await e.stream_open("102", vid), {"size": 10, "mime": served}, repr(sent))

    async def test_two_streams_at_once_and_client_leaving(self):
        e = self.engine
        mus = self.mid("-1005", "audio")
        size = (await e.stream_open("-1005", mus))["size"]
        whole = demo.demo_wav(20, mus, music=True)
        first = e.stream_body("-1005", mus, 0, size - 1)
        head = await first.__anext__()                                # первый ответ ещё идёт
        second = b"".join([c async for c in e.stream_body("-1005", mus, 1000, 1999)])
        self.assertEqual((head, second), (whole[:len(head)], whole[1000:2000]))
        self.assertEqual(e._stream_slots._value, e.STREAM_SLOTS - 1)
        await first.aclose()                                           # окно ушло посреди ответа
        self.assertEqual(e._stream_slots._value, e.STREAM_SLOTS)

    async def test_autoplay_streams_have_their_own_pool(self):
        e = self.engine
        kinds = {1: "gif", 2: "gif", 3: "gif", 4: "voice"}

        async def info(cid, mid, fresh=False):
            return {"kind": kinds[mid], "size": 10, "mime": "video/mp4", "stream": True}

        async def stream(cid, mid, start, end):
            yield b"x"
            await asyncio.sleep(30)                                    # ответ идёт, слот занят
        with mock.patch.object(e.tg, "media_info", info), mock.patch.object(e.tg, "stream", stream):
            held = []
            for mid in (1, 2):
                body = e.stream_body("102", mid, 0, 9)
                self.assertEqual(await body.__anext__(), b"x")
                held.append(body)
            self.assertEqual(e._autoplay_slots._value, 0)
            self.assertEqual(e._stream_slots._value, e.STREAM_SLOTS)   # гифки основной пул не трогают
            voice = e.stream_body("102", 4, 0, 9)
            self.assertEqual(await asyncio.wait_for(voice.__anext__(), 2), b"x")   # ▶ не ждёт гифки
            third = e.stream_body("102", 3, 0, 9)
            with self.assertRaises(asyncio.TimeoutError):               # третья гифка ждёт своего слота
                await asyncio.wait_for(third.__anext__(), 0.3)
            await held[0].aclose()
            await voice.aclose()
            await held[1].aclose()
        self.assertEqual((e._autoplay_slots._value, e._stream_slots._value), (e.AUTOPLAY_SLOTS, e.STREAM_SLOTS))

    async def test_stream_lets_telegram_go_at_once_and_survives_a_cut(self):
        e = self.engine
        vid = self.mid("102", "voice")
        closed = []

        async def stream(cid, mid, start, end):
            try:
                yield b"a"
                yield b"b"
                raise RuntimeError("Telegram оборвал")
            finally:
                closed.append(mid)
        with mock.patch.object(e.tg, "stream", stream):
            body = e.stream_body("102", vid, 0, 9)
            self.assertEqual(await body.__anext__(), b"a")
            await body.aclose()                                         # окно ушло
            self.assertEqual(closed, [vid])                             # Telegram отпущен сразу, не сборщиком мусора
            with self.assertLogs("yukogram", "INFO") as logs:
                self.assertEqual(b"".join([c async for c in e.stream_body("102", vid, 0, 9)]), b"ab")   # ответ кончился
        self.assertIn("Проигрывание оборвалось: RuntimeError", "\n".join(logs.output))
        self.assertEqual(e._stream_slots._value, e.STREAM_SLOTS)

    async def test_full_photo_and_preview(self):
        e = self.engine
        pid = self.mid("101", "photo")
        mime, full = await e.media_photo("101", pid, full=True)
        self.assertEqual((mime, struct.unpack(">II", full[16:24])), ("image/png", (1280, 800)))
        _, small = await e.media_photo("101", pid)
        self.assertEqual(struct.unpack(">II", small[16:24]), (320, 200))   # окно чата — прежнее превью

    async def test_download_saves_into_the_folder_with_progress(self):
        e = self.engine
        pid = self.mid("101", "photo")
        name = tg.save_name("photo", "image/png", next(m["t"] for m in e.tg._chats["101"]["msgs"] if m["id"] == pid))
        r = await e.msg_download("101", pid)
        self.assertEqual(r, {"job": f"101:{pid}", "name": name, "total": len(demo.demo_png_full())})
        self.assertTrue((await e.msg_download("101", pid))["running"])          # второй щелчок — то же задание
        done = await self.finished("101", pid)
        path = Path(done["path"])
        self.assertEqual((path.parent, path.name, done["name"], done["got"]), (e.downloads_dir(), name, name, done["total"]))
        self.assertTrue(path.read_bytes().startswith(b"\x89PNG"))
        self.assertTrue(any(x["type"] == "download" and not x["done"] and x["id"] == pid for x in self.seen))  # был ход
        self.assertEqual((list(e.downloads_dir().glob("*.part")), e.tg.save_calls), ([], [("101", pid)]))
        self.assertEqual(e.downloads_dir(), T.DATA / "downloads")               # демо — не настоящие «Загрузки»

    async def test_download_names_never_clash_or_escape(self):
        e = self.engine
        folder = e.downloads_dir()
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "отчёт.pdf").write_bytes(b"old")

        def file(name, doc):
            return e.tg._own_msg("101", "file", "", file={"name": name, "size": 10, "mime": "application/pdf", "doc": doc})["id"]
        a, b, c = file("отчёт.pdf", "d1"), file("отчёт.pdf", "d2"), file("..\\..\\a<b>:c?.txt", "d3")
        ra, rb, rc = await e.msg_download("101", a), await e.msg_download("101", b), await e.msg_download("101", c)
        self.assertEqual((ra["name"], rb["name"], rc["name"]), ("отчёт (2).pdf", "отчёт (3).pdf", "abc.txt"))
        for mid in (a, b, c):
            self.assertIn("path", await self.finished("101", mid))
        self.assertEqual((folder / "отчёт.pdf").read_bytes(), b"old")           # чужой файл цел
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["abc.txt", "отчёт (2).pdf", "отчёт (3).pdf", "отчёт.pdf"])

    async def test_slash_in_a_track_name_stays_in_the_name(self):
        e = self.engine
        mid = e.tg._own_msg("101", "audio", "", dur=3, title="24/7", performer="Группа")["id"]
        r = await e.msg_download("101", mid)
        self.assertEqual(r["name"], "Группа — 24 - 7.wav")                     # не «7.wav» и не папка «Группа — 24»
        self.assertEqual(Path((await self.finished("101", mid))["path"]), e.downloads_dir() / "Группа — 24 - 7.wav")

    async def test_two_clicks_at_once_make_one_job(self):
        # второй щелчок пришёл, пока первый ещё спрашивает Telegram, — задание всё равно одно
        e = self.engine
        vid = self.mid("102", "voice")
        real, gate = e.tg.media_info, asyncio.Event()

        async def slow(cid, mid, fresh=False):
            await gate.wait()
            return await real(cid, mid, fresh=fresh)
        with mock.patch.object(e.tg, "media_info", slow):
            both = asyncio.gather(e.msg_download("102", vid), e.msg_download("102", vid))
            await asyncio.sleep(0.05)                                    # оба ждут Telegram
            gate.set()
            a, b = await both
        self.assertEqual((a["job"], a["name"], a.get("running"), b["job"], b["name"], b.get("running")),
                         (f"102:{vid}", a["name"], None, f"102:{vid}", a["name"], True))
        self.assertIn("path", await self.finished("102", vid))
        self.assertEqual((e.tg.save_calls, [p.name for p in e.downloads_dir().iterdir()]),
                         ([("102", vid)], [a["name"]]))

    async def test_download_asks_telegram_afresh_playing_does_not(self):
        # перед скачиванием — свежее сообщение (удалённое минуту назад не кажется живым); проигрыванию хватает памяти
        e = self.engine
        vid = self.mid("102", "voice")
        real, asked = e.tg.media_info, []

        async def spy(cid, mid, fresh=False):
            asked.append(fresh)
            return await real(cid, mid, fresh=fresh)
        with mock.patch.object(e.tg, "media_info", spy):
            await e.stream_open("102", vid)
            await e.msg_download("102", vid)
        self.assertEqual(asked, [False, True])
        await self.finished("102", vid)

    async def test_cancel_leaves_nothing(self):
        e = self.engine
        vid = self.mid("102", "voice")
        await e.msg_download("102", vid)
        self.assertEqual(e.msg_download_cancel("102", vid), {"ok": True})
        done = await self.finished("102", vid)
        self.assertEqual((done.get("cancelled"), done["error"]), (True, "Скачивание отменено"))
        self.assertEqual(list(e.downloads_dir().iterdir()), [])
        self.assertEqual(e.msg_download_cancel("102", vid), {"ok": False})

    async def test_cancel_or_failure_midway_leaves_no_part_file(self):
        e = self.engine
        vid = self.mid("102", "voice")
        await e.msg_download("102", vid)
        self.assertTrue(await T.until(lambda: any(e.downloads_dir().glob("*.part"))))   # демо уже пишет по четверти
        self.assertEqual(e.msg_download_cancel("102", vid), {"ok": True})
        self.assertTrue((await self.finished("102", vid))["cancelled"])
        self.assertEqual(list(e.downloads_dir().iterdir()), [])                 # недокачанное стёрто

        async def broken(cid, mid, path, progress=None):                      # Telegram оборвал посреди
            Path(path).write_bytes(b"half")
            progress(4, 8)
            raise RuntimeError(f"оборвалось: {path}")

        async def offline(cid, mid, path, progress=None):                     # связь пропала: это OSError, но не диск
            Path(path).write_bytes(b"half")
            raise ConnectionError("Cannot send requests while disconnected")

        async def full(cid, mid, path, progress=None):                        # ошибка C: её текст — по-английски
            Path(path).write_bytes(b"half")
            raise OSError(28, "No space left on device")
        locked = PermissionError(13, "Отказано в доступе", "voice_x.wav", 5)    # WinError 5: перенести на место не дали
        for patch, why, got in ((mock.patch.object(e.tg, "save_media", broken), "Не получилось скачать файл", 4),
                                (mock.patch.object(e.tg, "save_media", offline),
                                 "Не получилось скачать файл — нет связи с Telegram", None),
                                (mock.patch.object(e.tg, "save_media", full),
                                 "Не получилось сохранить файл: на диске не хватает места", None),
                                (mock.patch.object(downloads, "finish", side_effect=locked),
                                 "Не получилось сохранить файл: Отказано в доступе", None),
                                (mock.patch.object(downloads, "finish", side_effect=OSError("не нашлось свободного имени")),
                                 "Не получилось сохранить файл: не нашлось свободного имени", None)):
            self.seen.clear()
            with patch, self.assertLogs("yukogram", "INFO") as logs:
                await e.msg_download("102", vid)
                done = await self.finished("102", vid)
            self.assertEqual((done["error"], "path" in done), (why, False))
            if got is not None:
                self.assertEqual(done["got"], got)                              # ход — последний известный
            self.assertEqual(list(e.downloads_dir().iterdir()), [])
            text = "\n".join(logs.output)
            self.assertIn("ok=False", text)                                     # в log.txt — вид ошибки и шаг, без
            self.assertNotIn("voice_", text)                                    # имени файла, пути и трассировки
            self.assertNotIn("Traceback", text)

    async def test_cancel_comes_too_late_while_the_file_is_put_in_place(self):
        e = self.engine
        vid = self.mid("102", "voice")
        reached, hold, mark = threading.Event(), threading.Event(), downloads.mark_of_web

        def slow_mark(p):
            reached.set()
            hold.wait(5)
            mark(p)
        with mock.patch.object(downloads, "mark_of_web", slow_mark):
            await e.msg_download("102", vid)
            self.assertTrue(await T.until(reached.is_set))
            self.assertEqual(e.msg_download_cancel("102", vid), {"ok": False})  # файл уже переносится — поздно
            hold.set()
            done = await self.finished("102", vid)
        self.assertEqual(Path(done["path"]).read_bytes(), demo.demo_wav(7, vid))
        if os.name == "nt":
            self.assertEqual(filecheck.zone(done["path"])["zone"], "3")         # с пометкой «из интернета»

    async def test_dangerous_file_asks_first(self):
        e = self.engine
        scr = self.mid("102", "file")                                  # «фото_с_дачи.scr», ещё не проверен
        r = await e.msg_download("102", scr)
        self.assertEqual((set(r), r["danger"]["name"], bool(r["danger"]["title"])), ({"danger"}, "фото_с_дачи.scr", True))
        self.assertEqual(e.fchecks.get(e._fc_key("102", scr))["status"], "danger")   # сначала — та же проверка
        self.assertEqual(e.tg.save_calls, [])
        await e.msg_download("102", scr, sure=True)
        done = await self.finished("102", scr)
        self.assertIn("Учебный файл демо-режима", Path(done["path"]).read_text(encoding="utf-8"))
        self.assertEqual(self.journal("info")[-1]["text"], "Сохранён файл, который антивирус счёл опасным — по твоему решению")

    async def test_failed_check_asks_before_a_risky_file_is_saved(self):
        # проверить антивирусом не вышло — рискованное не сохраняется молча: сначала вопрос, причина — по-русски
        from telethon import errors
        e = self.engine
        scr = self.mid("102", "file")                                  # «фото_с_дачи.scr», ещё не проверен

        async def wait_please(cid, mid):
            raise tg.FloodWait(30)

        async def cut(cid, mid):
            raise ConnectionError("Cannot send requests while disconnected")

        async def refused(cid, mid):
            raise errors.RPCError(None, "FILE_ID_INVALID", 400)

        def broken(*a):                                                 # разбор файла сломался на хитром архиве
            raise ValueError("bad zip header")
        with mock.patch.object(e.tg, "file_meta", wait_please):
            r = await e.msg_download("102", scr)
        self.assertEqual(r, {"unchecked": {"name": "фото_с_дачи.scr", "why": "Telegram просит подождать 30 сек"}})
        for patch, why in ((mock.patch.object(e.tg, "file_meta", cut), "нет связи с Telegram"),
                           (mock.patch.object(e.tg, "file_meta", refused), "Telegram не отдал файл"),
                           (mock.patch.object(filecheck, "inspect", broken), "антивирус не смог разобрать файл")):
            with patch, self.assertLogs("yukogram", "ERROR"):
                r = await e.msg_download("102", scr)
            self.assertEqual(r, {"unchecked": {"name": "фото_с_дачи.scr", "why": why}}, why)
        self.assertEqual((e.tg.save_calls, e._downloads), ([], {}))     # задания нет
        with mock.patch.object(e.tg, "file_meta", wait_please):        # «Всё равно скачать»
            r = await e.msg_download("102", scr, unchecked=True)
        self.assertEqual(r["name"], "фото_с_дачи.scr")
        self.assertIn("path", await self.finished("102", scr))
        # не проверенное — не «опасное»: строки «сохранён опасный файл» в журнале нет
        self.assertEqual([j for j in self.journal("info") if j["text"].startswith("Сохранён файл")], [])

    def test_why_the_check_failed_is_said_in_russian(self):
        why = self.engine._dl_why
        self.assertEqual(why(UserError("Telegram не показал сообщение: The channel specified is private (caused by "
                                       "GetMessagesRequest)")), "Telegram не показал сообщение")   # ответ Telegram — мимо
        self.assertEqual(why(UserError("Telegram не подключён.")), "Telegram не подключён")
        self.assertEqual(why(UserError("ИИ сейчас занят: подожди минуту")), "ИИ сейчас занят: подожди минуту")
        self.assertEqual(why(tg.FloodWait(7)), "Telegram просит подождать 7 сек")

    async def test_unchecked_yes_does_not_cover_a_file_found_dangerous_later(self):
        # согласился скачать непроверенное, а проверка на этот раз вышла и нашла опасное — вопрос уже про вирус
        e = self.engine
        scr = self.mid("102", "file")

        async def wait_please(cid, mid):
            raise tg.FloodWait(30)
        with mock.patch.object(e.tg, "file_meta", wait_please):
            self.assertIn("unchecked", await e.msg_download("102", scr))
        r = await e.msg_download("102", scr, unchecked=True)            # Telegram больше не просит ждать
        self.assertEqual((set(r), r["danger"]["name"]), ({"danger"}, "фото_с_дачи.scr"))
        self.assertEqual(e.tg.save_calls, [])
        await e.msg_download("102", scr, sure=True)                     # «опасное — всё равно» покрывает и проверку
        self.assertIn("path", await self.finished("102", scr))

    async def test_questions_show_the_name_as_on_disk(self):
        # U+202E перед «gpj.scr»: окно показало бы имя как «фото_с_дачиrcs.jpg» — в вопросе имя без знаков
        # направления текста, как на диске
        e = self.engine
        raw = "фото_с_дачи\u202egpj.scr"

        def file(doc):
            return e.tg._own_msg("101", "file", "", file={"name": raw, "size": 10, "mime": "application/x-msdownload",
                                                          "doc": doc})["id"]
        bad, odd = file("d-rlo"), file("d-rlo2")
        e.fchecks.put(e._fc_key("101", bad), {"key": e._fc_key("101", bad), "t": int(time.time()), "status": "danger",
                                               "title": "Похоже на вирус"}, "d-rlo")
        self.assertEqual(await e.msg_download("101", bad),
                         {"danger": {"title": "Похоже на вирус", "name": "фото_с_дачиgpj.scr"}})

        async def wait_please(cid, mid):
            raise tg.FloodWait(5)
        with mock.patch.object(e.tg, "file_meta", wait_please):
            self.assertEqual((await e.msg_download("101", odd))["unchecked"]["name"], "фото_с_дачиgpj.scr")

    async def test_disguised_media_is_checked_first_and_saved_as_media(self):
        # «Фото.jpg.scr», присланное картинкой: рискованное имя — сначала проверка; на диск — только как картинка
        e = self.engine
        pid = e.tg._own_msg("101", "photo", "", file={"name": "Фото.jpg.scr", "size": 10, "mime": "image/png",
                                                       "doc": "d-scr"})["id"]
        # байтов картинки для проверки у демо нет — проверить не вышло: сначала вопрос, а не молча
        self.assertEqual(await e.msg_download("101", pid),
                         {"unchecked": {"name": "Фото.jpg.scr", "why": "в этом сообщении нет файла"}})
        r = await e.msg_download("101", pid, unchecked=True)                     # «Всё равно скачать»
        self.assertEqual(r["name"], "Фото.jpg.png")                              # программа не спрячется за .jpg
        done = await self.finished("101", pid)
        self.assertEqual(Path(done["path"]), e.downloads_dir() / "Фото.jpg.png")
        self.assertTrue(any(x["type"] == "filecheck" and x["msg_id"] == pid for x in self.seen))   # сначала проверка
        # тот же документ антивирус уже счёл опасным (например, когда его прислали файлом) — сначала вопрос
        vid = e.tg._own_msg("101", "video", "", dur=3, file={"name": "clip.mp4.exe", "size": 10, "mime": "video/mp4",
                                                              "doc": "d-exe"})["id"]
        e.fchecks.put("tg:101:1", {"key": "tg:101:1", "t": int(time.time()), "status": "danger",
                                   "title": "Похоже на вирус"}, "d-exe")
        calls = list(e.tg.save_calls)
        self.assertEqual(await e.msg_download("101", vid),
                         {"danger": {"title": "Похоже на вирус", "name": "clip.mp4.exe"}})
        self.assertEqual(e.tg.save_calls, calls)                                 # задания нет

    async def test_journal_line_only_for_a_dangerous_file_you_kept(self):
        e = self.engine
        vid = self.mid("102", "voice")
        await e.msg_download("102", vid, sure=True)                    # не опасное — «уверен» в журнал не пишет
        self.assertIn("path", await self.finished("102", vid))
        scr = self.mid("102", "file")
        self.assertIn("danger", await e.msg_download("102", scr))
        await e.msg_download("102", scr, sure=True)
        self.assertTrue(e.msg_download_cancel("102", scr)["ok"])       # передумал — не сохранён, и строки нет
        self.assertTrue((await self.finished("102", scr))["cancelled"])
        self.assertEqual([j for j in self.journal("info") if j["text"].startswith("Сохранён файл")], [])

    async def test_download_refusals(self):
        e = self.engine
        work = self.mid("-1004", "file")
        ttl = e.tg._own_msg("101", "photo", "", ttl=10)["id"]
        for (cid, mid), why in ((("-1004", work), "В этом чате нельзя сохранять — так решили его админы"),
                                (("101", self.mid("101", "sticker")), "В этом сообщении нечего скачивать"),
                                (("101", ttl), "Исчезающие фото и видео сохранить нельзя"),
                                (("101", 999999), "Этого сообщения уже нет в Telegram"),
                                (("777000", 1), "Служебный чат Telegram Yukogram не открывает: туда приходят коды входа"),
                                (("101", "abc"), "Не понял, какое сообщение")):
            with self.assertRaises(UserError, msg=why) as cm:
                await e.msg_download(cid, mid)
            self.assertEqual(str(cm.exception), why)
        vid = self.mid("102", "voice")
        need = -(-(len(demo.demo_wav(7, vid)) + e.DL_SPARE - 10) // 2**20)
        with mock.patch("shutil.disk_usage", return_value=SimpleNamespace(free=10)):
            with self.assertRaises(UserError) as cm:
                await e.msg_download("102", vid)
        self.assertEqual(str(cm.exception), f"На диске не хватает места: нужно ещё {need} МБ")
        self.assertEqual(e.tg.save_calls, [])

    async def test_deleted_message_media(self):
        e = self.engine
        pid = self.mid("101", "photo")
        e.archive.add("101", [dict(next(m for m in e.tg._chats["101"]["msgs"] if m["id"] == pid))])
        await asyncio.to_thread(e.archive.set_photo, "101", pid, "image/png", demo.demo_png())
        await e.tg.simulate_delete("101", [pid])                       # Telegram его больше не отдаёт
        mime, data = await e.media_photo("101", pid, full=True)
        self.assertEqual(struct.unpack(">II", data[16:24]), (320, 200))  # копия из своей копии
        await e.msg_download("101", pid)
        self.assertTrue(Path((await self.finished("101", pid))["path"]).read_bytes().startswith(b"\x89PNG"))
        self.assertEqual(e.tg.save_calls, [])                           # из своей копии — без Telegram
        vid = self.mid("102", "voice")
        await e.tg.simulate_delete("102", [vid])
        self.assertIsNone(await e.stream_open("102", vid))
        with self.assertRaises(UserError) as cm:
            await e.msg_download("102", vid)
        self.assertEqual(str(cm.exception), "Этого сообщения уже нет в Telegram")
        self.assertEqual((await e.media_listened("102", vid), e.tg.listen_calls), ({"marked": False}, []))

    async def test_deleted_disappearing_photo_is_not_saved_from_the_copy_either(self):
        # своя копия хранит и исчезающие фото (их видно в окне), но на диск их не сохранить — как в Telegram
        e = self.engine
        m = e.tg._own_msg("101", "photo", "", ttl=10)
        e.archive.add("101", [dict(m)])
        await asyncio.to_thread(e.archive.set_photo, "101", m["id"], "image/png", demo.demo_png())
        await e.tg.simulate_delete("101", [m["id"]])
        with self.assertRaises(UserError) as cm:
            await e.msg_download("101", m["id"])
        self.assertEqual(str(cm.exception), "Исчезающие фото и видео сохранить нельзя")

    async def test_listened_respects_ghost_mode_and_own(self):
        e = self.engine
        vid = self.mid("102", "voice")
        e.settings.update({"ghost": True, "ghost_read": True})
        self.assertEqual(await e.media_listened("102", vid), {"marked": False})
        self.assertEqual(e.tg.listen_calls, [])                         # призрак: Telegram ничего не узнал
        e.settings.update({"ghost": False})
        self.assertEqual(await e.media_listened("102", vid), {"marked": True})
        self.assertEqual(await e.media_listened("102", vid), {"marked": False})
        own = e.tg._own_msg("102", "voice", "", dur=3)["id"]
        self.assertEqual(await e.media_listened("102", own), {"marked": False})
        self.assertEqual(e.tg.listen_calls, [("102", vid)])
        with self.assertRaises(UserError):
            await e.media_listened("777000", 1)

    async def test_telegram_refusals_do_not_break_listened_and_full_photo(self):
        e = self.engine
        vid, pid = self.mid("102", "voice"), self.mid("101", "photo")

        async def wait_please(*a):
            raise tg.FloodWait(30)
        with mock.patch.object(e.tg, "mark_listened", wait_please), mock.patch.object(e.tg, "photo_full", wait_please):
            self.assertEqual(await e.media_listened("102", vid), {"marked": False})     # «подожди» — без ошибки
            _, data = await e.media_photo("101", pid, full=True)
        self.assertEqual(struct.unpack(">II", data[16:24]), (320, 200))                 # полного нет — превью

    async def test_open_folder_only_inside_downloads(self):
        e = self.engine
        calls = []
        with mock.patch.object(downloads, "reveal", lambda p, select=True: calls.append((Path(p), select))):
            self.assertEqual(e.open_folder(), {"path": str(e.downloads_dir())})
            f = e.downloads_dir() / "a.txt"
            f.write_text("x")
            self.assertEqual(e.open_folder(str(f)), {"path": str(f)})
            for bad in (str(T.DATA / "settings.json"), str(e.downloads_dir() / ".." / "x.txt"), str(e.downloads_dir() / "нет.txt")):
                with self.assertRaises(UserError) as cm:
                    e.open_folder(bad)
                self.assertEqual(str(cm.exception), "Показать можно только файлы из папки загрузок Yukogram")
        self.assertEqual(calls, [(e.downloads_dir(), False), (f, True)])

    def test_state_has_downloads_dir(self):
        self.assertEqual(self.engine.state()["downloads_dir"], str(T.DATA / "downloads"))


class RangeHeader(unittest.TestCase):
    def test_byte_range(self):
        br = server.byte_range
        self.assertEqual((br(None, 1000), br("", 1000)), (None, None))
        self.assertEqual(br("bytes=0-", 1000), (0, 999))
        self.assertEqual(br("bytes=100-199", 1000), (100, 199))
        self.assertEqual(br("bytes=-500", 1000), (500, 999))
        self.assertEqual(br("bytes=-5000", 1000), (0, 999))
        self.assertEqual(br("bytes=900-5000", 1000), (900, 999))
        self.assertEqual(br("Bytes=1-2", 1000), (1, 2))
        for bad in ("bytes=0-1,5-6", "items=0-5", "bytes=9-5", "bytes=-", "bytes=a-b", "bytes=²-5", "bytes 0-5"):
            self.assertIsNone(br(bad, 1000), bad)                 # такое — отдать весь файл
        for over in ("bytes=1000-", "bytes=5000-6000", "bytes=-0"):
            with self.assertRaises(server.RangeNotSatisfiable, msg=over):
                br(over, 1000)
        with self.assertRaises(server.RangeNotSatisfiable):
            br("bytes=0-", 0)


class MediaRoutes(T.EngineCase):
    PORT = 8794

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.app = server.create_app(self.engine, self.PORT)
        self.token = ""
        _, _, html = await self.call("GET", "/")
        self.token = re.search(r'DV_TOKEN = "([^"]+)"', html.decode("utf-8")).group(1)

    async def call(self, method, path, headers=None, body=b"", query=b"", token=True, leave_after=None):
        """Запрос прямо в ASGI. Окно «на связи», пока не получило leave_after байт тела, — тогда уходит.
        Ответ — (код, заголовки строчными буквами, тело)."""
        heads = {"host": f"127.0.0.1:{self.PORT}", **({"x-token": self.token} if token else {}), **(headers or {})}
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
                 "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": query, "root_path": "",
                 "headers": [(k.encode(), str(v).encode()) for k, v in heads.items()],
                 "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", self.PORT)}
        inbox = [{"type": "http.request", "body": body, "more_body": False}]
        gone, out = asyncio.Event(), []

        async def receive():
            if inbox:
                return inbox.pop(0)
            await gone.wait()
            return {"type": "http.disconnect"}

        async def send(m):
            out.append(m)
            if leave_after is not None and sum(len(x.get("body", b"")) for x in out
                                               if x["type"] == "http.response.body") >= leave_after:
                gone.set()

        await self.app(scope, receive, send)
        start = next(m for m in out if m["type"] == "http.response.start")
        heads = {k.decode().lower(): v.decode() for k, v in start["headers"]}
        return start["status"], heads, b"".join(m.get("body", b"") for m in out if m["type"] == "http.response.body")

    def mid(self, cid, media):
        return next(m["id"] for m in self.engine.tg._chats[cid]["msgs"] if m["media"] == media)

    def safe(self, h, msg=None):
        self.assertEqual((h["x-content-type-options"], h["content-security-policy"]), ("nosniff", "sandbox"), msg)

    async def test_stream_ranges(self):
        e = self.engine
        vid = self.mid("102", "voice")
        url = f"/api/stream/102/{vid}"
        st, h, whole = await self.call("GET", url)
        size = len(whole)
        self.assertEqual((st, h["accept-ranges"], h["content-length"], h["content-type"], h["cache-control"]),
                         (200, "bytes", str(size), "audio/wav", "private, max-age=3600"))
        self.safe(h)
        self.assertEqual(whole, demo.demo_wav(7, vid))
        for rng, part, cr in (("bytes=0-", whole, f"bytes 0-{size - 1}/{size}"),
                              ("bytes=100-199", whole[100:200], f"bytes 100-199/{size}"),
                              ("bytes=-500", whole[-500:], f"bytes {size - 500}-{size - 1}/{size}"),
                              ("bytes=100-99999999", whole[100:], f"bytes 100-{size - 1}/{size}")):
            st, h, body = await self.call("GET", url, {"range": rng})
            self.assertEqual((st, h["content-range"], h["content-length"], body), (206, cr, str(len(part)), part), rng)
            self.safe(h, rng)
        for rng in (f"bytes={size}-", "bytes=-0"):
            st, h, body = await self.call("GET", url, {"range": rng})
            self.assertEqual((st, h["content-range"], body), (416, f"bytes */{size}", b""), rng)
            self.safe(h, rng)
        for rng in ("bytes=0-1,5-6", "items=0-5", "bytes=9-5"):
            st, _, body = await self.call("GET", url, {"range": rng})
            self.assertEqual((st, body), (200, whole), rng)
        n = len(e.tg.stream_calls)
        st, h, body = await self.call("HEAD", url, {"range": "bytes=0-9"})
        self.assertEqual((st, h["content-length"], h["content-range"], body), (206, "10", f"bytes 0-9/{size}", b""))
        self.safe(h)
        # HEAD не просит у Telegram байты файла (сведения о сообщении — может)
        self.assertEqual(len(e.tg.stream_calls), n)

    async def test_second_concurrent_range(self):
        vid = self.mid("102", "voice")
        url = f"/api/stream/102/{vid}"
        _, _, whole = await self.call("GET", url)
        a, b = await asyncio.gather(self.call("GET", url, {"range": "bytes=0-99"}),
                                    self.call("GET", url, {"range": "bytes=200-299"}))
        self.assertEqual((a[0], a[2], b[0], b[2]), (206, whole[:100], 206, whole[200:300]))
        self.assertTrue(await T.until(lambda: self.engine._stream_slots._value == self.engine.STREAM_SLOTS))

    async def test_stream_token_closed_chats_and_missing(self):
        e = self.engine
        vid = self.mid("102", "voice")
        st, _, _ = await self.call("GET", f"/api/stream/102/{vid}", token=False, query=f"token={self.token}".encode())
        self.assertEqual(st, 200)                                            # <audio> шлёт токен только в адресе
        for kw in ({"token": False}, {"token": False, "query": b"token=wrong"}, {"headers": {"host": "evil.example:8794"}}):
            st, _, _ = await self.call("GET", f"/api/stream/102/{vid}", **kw)
            self.assertEqual(st, 403, kw)
        text = next(m["id"] for m in e.tg._chats["102"]["msgs"] if not m["media"])
        for path in ("/api/stream/777000/1", f"/api/stream/102/{text}", "/api/stream/102/999999",
                     f"/api/stream/101/{self.mid('101', 'video')}"):
            st, _, _ = await self.call("GET", path)
            self.assertEqual(st, 404, path)

    async def test_window_leaving_mid_stream_frees_the_slot(self):
        e = self.engine
        st, h, body = await self.call("GET", f"/api/stream/-1005/{self.mid('-1005', 'audio')}", leave_after=1)
        self.assertEqual(st, 200)
        self.assertLess(len(body), int(h["content-length"]))
        self.assertTrue(await T.until(lambda: e._stream_slots._value == e.STREAM_SLOTS))

    async def test_full_photo_route(self):
        pid = self.mid("101", "photo")
        st, h, body = await self.call("GET", f"/api/media/101/{pid}", query=b"full=1")
        self.assertEqual((st, h["content-type"], struct.unpack(">II", body[16:24])), (200, "image/png", (1280, 800)))
        self.safe(h)
        st, _, body = await self.call("GET", f"/api/media/101/{pid}")
        self.assertEqual((st, struct.unpack(">II", body[16:24])), (200, (320, 200)))
        st, _, _ = await self.call("GET", "/api/media/777000/1", query=b"full=1")
        self.assertEqual(st, 404)

    async def test_download_listened_and_folder_routes(self):
        e = self.engine
        js = {"content-type": "application/json"}

        async def post(path, b):
            st, _, body = await self.call("POST", path, js, json.dumps(b).encode())
            return st, json.loads(body)
        vid = self.mid("102", "voice")
        st, r = await post("/api/chats/102/msgs/download", {"mid": vid})
        self.assertEqual((st, r["job"]), (200, f"102:{vid}"))
        self.assertTrue(await T.until(lambda: not e._downloads))
        path = e.downloads_dir() / r["name"]
        self.assertEqual(path.read_bytes(), demo.demo_wav(7, vid))
        calls = []
        with mock.patch.object(downloads, "reveal", lambda p, select=True: calls.append((Path(p), select))):
            self.assertEqual(await post("/api/open-folder", {"path": str(path)}), (200, {"path": str(path)}))
            st, bad = await post("/api/open-folder", {"path": str(T.DATA / "settings.json")})
            self.assertEqual((st, bad["error"]), (400, "Показать можно только файлы из папки загрузок Yukogram"))
            self.assertEqual(await post("/api/open-folder", {}), (200, {"path": str(e.downloads_dir())}))
        self.assertEqual(calls, [(path, True), (e.downloads_dir(), False)])
        self.assertEqual(await post("/api/chats/102/msgs/download_cancel", {"mid": vid}), (200, {"ok": False}))
        self.assertEqual(await post("/api/chats/102/msgs/listened", {"mid": vid}), (200, {"marked": True}))
        st, r = await post("/api/chats/777000/msgs/download", {"mid": 1})
        self.assertEqual((st, r["error"]), (400, "Служебный чат Telegram Yukogram не открывает: туда приходят коды входа"))
        st, r = await post("/api/chats/102/msgs/download", {"mid": "все"})
        self.assertEqual((st, r["error"]), (400, "Не понял, какое сообщение"))

    async def test_download_route_asks_when_the_check_fails(self):
        e = self.engine
        js = {"content-type": "application/json"}
        scr = self.mid("102", "file")                                       # «фото_с_дачи.scr»

        async def post(b):
            st, _, body = await self.call("POST", "/api/chats/102/msgs/download", js, json.dumps(b).encode())
            return st, json.loads(body)

        async def wait_please(cid, mid):
            raise tg.FloodWait(30)
        with mock.patch.object(e.tg, "file_meta", wait_please):
            self.assertEqual(await post({"mid": scr}), (200, {"unchecked": {
                "name": "фото_с_дачи.scr", "why": "Telegram просит подождать 30 сек"}}))
            self.assertIn("unchecked", (await post({"mid": scr, "unchecked": "да"}))[1])   # только true
            st, r = await post({"mid": scr, "unchecked": True})            # «Всё равно скачать»
        self.assertEqual((st, r["job"]), (200, f"102:{scr}"))
        self.assertTrue(await T.until(lambda: not e._downloads))
        self.assertTrue((e.downloads_dir() / r["name"]).exists())
