"""Медиа в окне как в Telegram: поля вложений, проигрывание кусками (Range), полное фото, скачивание, «прослушано».

Запуск из корня репозитория:  python -m unittest discover -s tests -p test_media.py -v
"""
from __future__ import annotations

import datetime as dt
import io
import struct
import unittest
import wave

import test_safety as T  # noqa: F401 — пути к app/ и временная папка данных, до импорта yukogram
from test_chats import TgCase  # noqa: E402 — настоящий tg.TG с поддельным клиентом Telethon
from test_protect import FakeMsg  # noqa: E402 — только то, что читает tg.msg_dict

from yukogram import demo, tg  # noqa: E402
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
