"""Отправка из окна Yukogram: голосовые (WebM -> Ogg/Opus без перекодирования) и волна.

Запуск из корня репозитория:  python -m unittest discover -s tests -p test_sending.py -v
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import struct
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock
from pathlib import Path

import test_safety as T  # noqa: F401 — пути к app/ и временная папка данных, до импорта yukogram

from yukogram import demo, outbox, tg, voice  # noqa: E402
from yukogram.config import UserError  # noqa: E402


def _ebml(id_: int, payload: bytes, unknown: bool = False) -> bytes:
    """Один элемент EBML: id, размер (или «без размера»), содержимое."""
    idb = id_.to_bytes((id_.bit_length() + 7) // 8, "big")
    if unknown:
        size = b"\x01\xff\xff\xff\xff\xff\xff\xff"
    elif len(payload) < 0x7F:
        size = bytes([0x80 | len(payload)])
    elif len(payload) < 0x3FFF:
        size = (0x4000 | len(payload)).to_bytes(2, "big")
    else:
        size = (0x10000000 | len(payload)).to_bytes(4, "big")
    return idb + size + payload


def _webm(packets, head=voice.opus_head(1, pre_skip=312), channels=1, unknown=True, extra=True):
    """Запись как отдаёт MediaRecorder: Segment без размера, два Cluster (второй с размером)."""
    audio = _ebml(0xE1, _ebml(0x9F, bytes([channels])))
    entry = _ebml(0xD7, b"\x01") + _ebml(0x86, b"A_OPUS")
    if head is not None:
        entry += _ebml(0x63A2, head)
    if extra:
        entry += _ebml(0x56AA, (6500000).to_bytes(4, "big")) + _ebml(0x56BB, (80000000).to_bytes(4, "big"))
    entry += audio
    tracks = _ebml(0x1654AE6B, _ebml(0xAE, entry))
    half = len(packets) // 2
    clusters = b""
    for k, part in enumerate((packets[:half], packets[half:])):
        body = _ebml(0xE7, (1000).to_bytes(2, "big"))
        for i, pk in enumerate(part):
            body += _ebml(0xA3, b"\x81" + struct.pack(">h", i * 20) + b"\x80" + pk)
        clusters += _ebml(0x1F43B675, body, unknown=unknown and k == 0)
    seg = _ebml(0x18538067, tracks + clusters, unknown=unknown)
    return _ebml(0x1A45DFA3, _ebml(0x4282, b"webm")) + seg


def _pages(ogg: bytes) -> list[dict]:
    """Страницы Ogg: флаги, granule, serial, seq, пакеты (по lacing); CRC сверяется."""
    out, pos, cur = [], 0, b""
    while pos < len(ogg):
        assert ogg[pos:pos + 4] == b"OggS"
        flags, granule, serial, seq, crc, nseg = struct.unpack_from("<xBqIIIB", ogg, pos + 4)
        lacing = ogg[pos + 27:pos + 27 + nseg]
        end = pos + 27 + nseg + sum(lacing)
        page = bytearray(ogg[pos:end])
        page[22:26] = b"\0\0\0\0"
        assert voice.ogg_crc(bytes(page)) == crc, "CRC страницы"
        body, packets, off = ogg[pos + 27 + nseg:end], [], 0
        for lv in lacing:
            cur += body[off:off + lv]
            off += lv
            if lv < 255:
                packets.append(cur)
                cur = b""
        out.append({"flags": flags, "granule": granule, "serial": serial, "seq": seq, "packets": packets})
        pos = end
    return out


class VoiceRemux(unittest.TestCase):
    def test_opus_samples(self):
        for toc, extra, n in ((0xF8, b"", 960), (0x78, b"", 960), (0x08, b"", 960), (0x18, b"", 2880),
                              (0x81, b"", 240), (0xFB, b"\x03", 2880)):
            self.assertEqual(voice.opus_samples(bytes([toc]) + extra + b"\0" * 8), n, hex(toc))
        with self.assertRaises(voice.VoiceError):
            voice.opus_samples(b"")

    def test_webm_to_ogg_pages(self):
        pk = [bytes([0xF8]) + bytes([i]) * 40 for i in range(120)]
        ogg, secs = voice.remux_voice(_webm(pk, head=voice.opus_head(1, pre_skip=312)))
        pages = _pages(ogg)                                    # CRC каждой страницы сверен внутри
        self.assertEqual(pages[0]["packets"][0][:8], b"OpusHead")
        self.assertEqual(pages[0]["flags"] & 2, 2)             # BOS
        self.assertEqual(pages[1]["packets"][0][:8], b"OpusTags")
        self.assertEqual(pages[-1]["flags"] & 4, 4)            # EOS
        self.assertEqual([p for pg in pages[2:] for p in pg["packets"]], pk)
        self.assertEqual(pages[-1]["granule"], 312 + 120 * 960)
        self.assertEqual([pg["seq"] for pg in pages], list(range(len(pages))))
        self.assertAlmostEqual(secs, 120 * 0.02, places=3)
        self.assertAlmostEqual(voice.ogg_duration(ogg), secs, places=3)

    def test_unknown_sizes_and_no_codec_private(self):
        pk = [bytes([0xF8, 1, 2, 3])] * 60
        ogg, _ = voice.remux_voice(_webm(pk, head=None, channels=2, unknown=True, extra=True))
        head = _pages(ogg)[0]["packets"][0]
        self.assertEqual(head[:8], b"OpusHead")
        self.assertEqual(head[9], 2)                            # каналы — из Audio/Channels

    def test_ogg_passthrough_and_garbage(self):
        ogg, _ = voice.remux_voice(_webm([bytes([0xF8, 0])] * 50, head=voice.opus_head()))
        again, secs = voice.remux_voice(ogg)
        self.assertEqual(again, ogg)
        self.assertAlmostEqual(secs, 1.0, places=3)
        for bad in (b"", b"not a recording", _webm([], head=voice.opus_head())):
            with self.assertRaises(voice.VoiceError):
                voice.remux_voice(bad)

    def test_waveform(self):
        w = voice.waveform([0, 0.5, 1.0] * 50)
        self.assertEqual(len(w), 100)
        self.assertEqual(max(w), 31)
        self.assertTrue(all(0 <= b <= 31 for b in w))
        self.assertEqual(voice.waveform([]), bytes(100))
        self.assertEqual(voice.waveform([0.2] * 3, n=100).count(31), 100)  # тихая запись — нормируется на свой максимум


class Outbox(unittest.IsolatedAsyncioTestCase):
    def test_safe_name(self):
        self.assertEqual(outbox.safe_name("..\\..\\evil.exe"), "evil.exe")
        self.assertEqual(outbox.safe_name("a/b/c.txt"), "c.txt")
        self.assertEqual(outbox.safe_name(""), "файл")
        self.assertEqual(outbox.safe_name("CON"), "CON_")
        self.assertEqual(outbox.safe_name("x\x00y\n.pdf"), "xy.pdf")
        long = outbox.safe_name("я" * 300 + ".pdf")
        self.assertTrue(long.endswith(".pdf") and len(long) <= 200)

    def test_kind_of(self):
        k = outbox.kind_of
        self.assertEqual(k("image/jpeg", "a.jpg", 1000, True), "photo")
        self.assertEqual(k("image/jpeg", "a.jpg", 1000, False), "file")
        self.assertEqual(k("image/png", "a.png", outbox.PHOTO_MAX + 1, True), "file")
        self.assertEqual(k("image/gif", "a.gif", 1000, True), "file")
        self.assertEqual(k("image/heic", "a.heic", 1000, True), "file")
        self.assertEqual(k("video/mp4", "a.mp4", 10**8, True), "video")
        self.assertEqual(k("video/mp4", "a.mp4", 10**8, False), "file")
        self.assertEqual(k("audio/mpeg", "a.mp3", 10**6, False), "audio")
        self.assertEqual(k("", "x.mp4", 10, True), "video")          # тип по расширению, если окно не сказало
        self.assertEqual(k("application/pdf", "a.pdf", 10, True), "file")

    def test_plan_groups(self):
        K = {"p": "photo", "v": "video", "a": "audio", "f": "file"}
        items = [{"kind": K[x], "n": i} for i, x in enumerate("ppfvpaff")]
        groups = outbox.plan_groups(items, True)
        self.assertEqual([[x["n"] for x in g] for g in groups], [[0, 1, 3, 4], [2, 6, 7], [5]])
        eleven = [{"kind": "photo", "n": i} for i in range(11)]
        self.assertEqual([len(g) for g in outbox.plan_groups(eleven, True)], [10, 1])
        self.assertEqual([len(g) for g in outbox.plan_groups(eleven[:10], True)], [10])
        voice_plan = outbox.plan_groups([{"kind": "photo"}, {"kind": "voice"}], True)
        self.assertEqual([[x["kind"] for x in g] for g in voice_plan], [["photo"], ["voice"]])
        self.assertEqual(outbox.caption_limit(False), 1024)
        self.assertEqual(outbox.caption_limit(True), 4096)

    async def test_uploads_store(self):
        d = tempfile.mkdtemp(prefix="yk-up-")
        self.addCleanup(shutil.rmtree, d, True)
        up = outbox.Uploads(Path(d))

        async def chunks(*parts):
            for p in parts:
                yield p
        r = await up.save(chunks(b"ab", b"cd"), "..\\x.txt", "text/plain", 100)
        self.assertEqual((r["name"], r["size"]), ("x.txt", 4))
        got = up.get(r["id"])
        self.assertEqual(Path(got["path"]).read_bytes(), b"abcd")
        self.assertEqual(Path(got["path"]).parent, up.folder)
        with self.assertRaises(UserError):
            await up.save(chunks(b"x" * 60, b"x" * 60), "big.bin", "", 100)
        with self.assertRaises(UserError):
            await up.save(chunks(), "empty.bin", "", 100)

        async def broken():
            yield b"half"
            raise ConnectionError("окно закрыли")
        with self.assertRaises(ConnectionError):
            await up.save(broken(), "cut.bin", "", 100)
        self.assertEqual(sorted(p.name for p in up.folder.iterdir() if p.suffix == ".bin"), [r["id"] + ".bin"])
        up.drop(r["id"])
        self.assertIsNone(up.get(r["id"]))
        v = up.add_bytes(b"OggS...", "voice.ogg", "audio/ogg")
        os.utime(up.get(v["id"])["path"], (1, 1))
        self.assertEqual(up.sweep(), 1)
        self.assertIsNone(up.get("../../etc"))


class TgMedia(T.EngineCase):
    def test_input_media_attributes(self):
        from telethon import types
        f = types.InputFile(id=1, parts=1, name="x", md5_checksum="")
        th = types.InputFile(id=2, parts=1, name="t.jpg", md5_checksum="")
        v = tg.input_media({"kind": "video", "name": "clip.mp4", "mime": "video/mp4", "w": 1280, "h": 720,
                            "dur": 12.4}, f, th)
        self.assertIsInstance(v, types.InputMediaUploadedDocument)
        va = next(a for a in v.attributes if isinstance(a, types.DocumentAttributeVideo))
        self.assertEqual((va.w, va.h, va.duration, va.supports_streaming), (1280, 720, 12.4, True))
        self.assertIs(v.thumb, th)
        self.assertIsInstance(tg.input_media({"kind": "photo", "name": "a.jpg", "mime": "image/jpeg"}, f),
                              types.InputMediaUploadedPhoto)
        vo = tg.input_media({"kind": "voice", "name": "voice.ogg", "mime": "audio/ogg", "dur": 3.2,
                             "wave": bytes(range(32)) * 3 + b"" * 4}, f)
        au = next(a for a in vo.attributes if isinstance(a, types.DocumentAttributeAudio))
        self.assertTrue(au.voice)
        self.assertEqual(au.duration, 3)
        self.assertTrue(au.waveform)
        doc = tg.input_media({"kind": "file", "name": "Отчёт.pdf", "mime": "application/pdf"}, f)
        self.assertTrue(doc.force_file)
        self.assertEqual(next(a.file_name for a in doc.attributes
                              if isinstance(a, types.DocumentAttributeFilename)), "Отчёт.pdf")

    async def test_demo_send_media_and_stickers(self):
        t = self.engine.tg
        p = Path(tempfile.mkdtemp(prefix="yk-m-")) / "a.png"
        self.addCleanup(shutil.rmtree, p.parent, True)
        p.write_bytes(demo.demo_png())
        sent = await t.send_media("101", [[{"path": str(p), "name": "a.png", "mime": "image/png", "kind": "photo",
                                             "size": p.stat().st_size}]], caption="закат")
        self.assertEqual((sent[0]["media"], sent[0]["text"], sent[0]["out"]), ("photo", "закат", True))
        self.assertEqual((await t.photo_bytes("101", sent[0]["id"]))[1], p.read_bytes())  # видно настоящую картинку
        panel = await t.sticker_panel()
        self.assertTrue(panel["recent"] and panel["sets"])
        s = (await t.sticker_set(panel["sets"][0]["id"]))[0]
        self.assertEqual((await t.doc_thumb(s["id"]))[0], "image/png")
        m = await t.send_doc("101", s["id"])
        self.assertEqual(m["media"], "sticker")
        self.assertTrue(await t.saved_gifs())
        self.assertEqual([x["chat"] for x in t.sent_media], ["101", "101"])

    def _fake_tg(self, action_error=None, replies=None):
        """Настоящий TG.send_media с поддельным клиентом Telethon. replies — ответы send_file по очереди:
        список id (None — Telegram не вернул сообщение) или ошибка, которую send_file бросит."""
        from telethon import types
        calls = []
        replies = list(replies or [])

        class Action:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                if action_error:
                    raise action_error

        class Client:
            async def send_read_acknowledge(self, peer):
                pass

            async def upload_file(self, path, **k):
                return types.InputFile(id=1, parts=1, name=path, md5_checksum="")

            def action(self, peer, act):
                return Action()

            async def send_file(self, peer, media, **k):
                calls.append((media, k))
                mk = lambda i: None if i is None else type(
                    "M", (), {"id": i, "date": None, "out": True, "raw_text": "", "media": None})()
                if replies:
                    r = replies.pop(0)
                    if isinstance(r, BaseException):
                        raise r
                    return [mk(i) for i in r] if isinstance(media, list) else mk(r[0])
                return [mk(1), mk(2)] if isinstance(media, list) else mk(1)

        t = tg.TG.__new__(tg.TG)
        t.client, t.state = Client(), "ready"
        t.ready = lambda: True

        async def peer(c):
            return "p"
        t._peer = peer
        return t, calls

    async def test_caption_goes_as_typed(self):
        t, calls = self._fake_tg()
        cap = "отчёт __init__.py и **важно**"
        one = {"path": "a.jpg", "name": "a.jpg", "kind": "photo", "size": 1}
        await t.send_media("1", [[one]], caption=cap)
        await t.send_media("1", [[one, dict(one)]], caption=cap)
        for media, k in calls:
            self.assertIsNone(k["parse_mode"])
        self.assertEqual(calls[0][1]["caption"], cap)
        self.assertEqual(calls[1][1]["caption"], [cap, ""])

    async def test_action_error_does_not_break_send(self):
        from telethon import errors
        t, calls = self._fake_tg(action_error=errors.FloodWaitError(request=None, capture=3))
        sent = await t.send_media("1", [[{"path": "a.jpg", "name": "a.jpg", "kind": "photo", "size": 1}]],
                                  typing=True)
        self.assertEqual([m["id"] for m in sent], [1])
        self.assertEqual(len(calls), 1)

    async def test_each_group_reported_as_it_goes(self):
        from telethon import errors
        t, calls = self._fake_tg(replies=[[1, None], errors.ChatSendVideosForbiddenError(request=None)])
        got = []
        ph = {"path": "a.jpg", "name": "a.jpg", "kind": "photo", "size": 1}
        vd = {"path": "b.mp4", "name": "b.mp4", "kind": "video", "size": 1}
        with self.assertRaises(UserError) as cm:
            await t.send_media("1", [[ph, dict(ph)], [vd]], on_sent=got.append)
        self.assertEqual(str(cm.exception), "В этом чате нельзя отправлять видео")
        self.assertEqual([[m["id"] for m in g] for g in got], [[1]])  # первый альбом ушёл; None — пропущено
        self.assertEqual(len(calls), 2)

    async def test_forbidden_errors_in_plain_russian(self):
        from telethon import errors
        t, _ = self._fake_tg()
        cases = [
            (errors.ChatSendStickersForbiddenError(request=None), "В этом чате нельзя отправлять стикеры"),
            (errors.ChatSendGifsForbiddenError(request=None), "В этом чате нельзя отправлять гифки"),
            (errors.ChatSendPhotosForbiddenError(request=None), "В этом чате нельзя отправлять фото"),
            (errors.ChatSendVideosForbiddenError(request=None), "В этом чате нельзя отправлять видео"),
            (errors.ChatSendVoicesForbiddenError(request=None), "В этом чате нельзя отправлять голосовые"),
            (errors.ForbiddenError(None, "CHAT_SEND_AUDIOS_FORBIDDEN", 403), "В этом чате нельзя отправлять музыку"),
            (errors.ForbiddenError(None, "CHAT_SEND_DOCS_FORBIDDEN", 403), "В этом чате нельзя отправлять файлы"),
            (errors.ChatSendPlainForbiddenError(request=None),
             "В этом чате нельзя отправлять текст — отправь без подписи"),
            (errors.ChatSendMediaForbiddenError(request=None), "В этом чате нельзя отправлять файлы"),
            (errors.ChatWriteForbiddenError(request=None), "В этот чат нельзя писать"),
            (errors.VoiceMessagesForbiddenError(request=None), "Этот человек не принимает голосовые"),
            (errors.ForbiddenError(None, "SOMETHING_NEW_FORBIDDEN", 403), "В этом чате нельзя отправлять такое"),
        ]
        for e, text in cases:
            with self.assertRaises(UserError) as cm:
                await t._send_failed(e)
            self.assertEqual(str(cm.exception), text, type(e).__name__)
        with self.assertRaises(UserError) as cm:  # стикер, а в чате нельзя никаких вложений
            await t._send_failed(errors.ChatSendMediaForbiddenError(request=None), media="стикеры")
        self.assertEqual(str(cm.exception), "В этом чате нельзя отправлять стикеры")

    def _fake_panel_tg(self):
        """Настоящие sticker_panel / send_doc с поддельным клиентом: у каждого аккаунта — свои стикеры."""
        from telethon import types
        asked = []

        class Client:
            async def __call__(self, req):
                name = type(req).__name__
                asked.append(name)
                if name == "GetAllStickersRequest":
                    return SimpleNamespace(sets=[SimpleNamespace(id=7, access_hash=8, count=1,
                                                                 title=f"Набор {t.me['id']}")])
                doc = SimpleNamespace(id=500 + len(asked), mime_type="image/webp", attributes=[
                    types.DocumentAttributeSticker(alt="😺", stickerset=types.InputStickerSetEmpty())])
                return SimpleNamespace(stickers=[doc] if name == "GetRecentStickersRequest" else [])

        t = tg.TG.__new__(tg.TG)
        t.client, t.state, t.me = Client(), "ready", {"id": 1}
        t.ready = lambda: True
        t._docs, t._sets, t._panel_cache, t._docs_owner = {}, {}, None, ""
        return t, asked

    async def test_sticker_panel_is_per_account(self):
        t, asked = self._fake_panel_tg()
        first = await t.sticker_panel()
        await t.sticker_panel()
        self.assertEqual(len(asked), 3)                          # второй раз — из кеша
        t.me = {"id": 2}                                         # вошёл другой аккаунт
        second = await t.sticker_panel()
        self.assertEqual(len(asked), 6)                          # его стикеры — заново из Telegram
        self.assertEqual(second["sets"][0]["title"], "Набор 2")
        self.assertNotEqual(first["recent"][0]["id"], second["recent"][0]["id"])
        with self.assertRaises(UserError):                       # стикер прежнего аккаунта не уходит
            await t.send_doc("1", first["recent"][0]["id"])
        self.assertIsNone(t._panel_cache)                        # «открой панель ещё раз» — и она обновится
        await t.sticker_panel()
        self.assertEqual(len(asked), 9)


class EngineSending(T.EngineCase):
    async def up(self, name, data, mime):
        async def chunks():
            yield data
        return await self.engine.upload_save("101", chunks(), name, mime)

    async def done(self, cid):
        task = self.engine._send_jobs[cid]["task"]
        try:
            await task
        except asyncio.CancelledError:
            pass
        await asyncio.sleep(0)
        return [e for e in self.drain() if e.get("type") == "upload_done"][-1]

    async def test_album_caption_and_cleanup(self):
        a = await self.up("a.png", demo.demo_png(), "image/png")
        b = await self.up("b.jpg", demo.demo_png(), "image/jpeg")
        c = await self.up("Отчёт.pdf", b"%PDF-1.4 demo", "application/pdf")
        r = self.engine.send_files("101", [{"id": a["id"]}, {"id": b["id"]}, {"id": c["id"]}], caption="смотри")
        self.assertEqual(r["of"], 3)
        ev = await self.done("101")
        self.assertTrue(ev["ok"])
        call = self.engine.tg.sent_media[-1]
        self.assertEqual([[i["kind"] for i in g] for g in call["groups"]], [["photo", "photo"], ["file"]])
        self.assertEqual(call["caption"], "смотри")
        self.assertTrue(all(self.engine.uploads.get(x["id"]) is None for x in (a, b, c)))
        # в журнал — каждое сообщение (альбом) отдельно, как только ушло
        self.assertEqual([e["text"] for e in self.journal("you_sent")[-2:]],
                         ["[фото] смотри" + chr(10) + "[фото]", "[файл] Отчёт.pdf"])

    async def test_without_compress_all_files(self):
        a = await self.up("a.png", demo.demo_png(), "image/png")
        self.engine.send_files("101", [{"id": a["id"]}], compress=False)
        await self.done("101")
        self.assertEqual(self.engine.tg.sent_media[-1]["groups"][0][0]["kind"], "file")

    async def test_caption_limit(self):
        for n, separate in ((1024, False), (1025, True)):
            a = await self.up("a.png", demo.demo_png(), "image/png")
            self.engine.send_files("101", [{"id": a["id"]}], caption="я" * n)
            await self.done("101")
            call = self.engine.tg.sent_media[-1]
            self.assertEqual(call["caption"], "" if separate else "я" * n)
            self.assertEqual(self.outs("101")[-1]["text"], "я" * n)  # подпись у фото или отдельное сообщение после

    async def test_one_job_per_chat_and_cancel(self):
        ids = [(await self.up(f"{i}.pdf", b"x" * 10, "application/pdf"))["id"] for i in range(5)]
        self.engine.send_files("101", [{"id": i} for i in ids])
        with self.assertRaises(UserError):
            self.engine.send_files("101", [{"id": ids[0]}])
        self.assertTrue(self.engine.send_cancel("101"))
        ev = await self.done("101")
        self.assertTrue(ev["cancelled"])
        self.assertTrue(all(self.engine.uploads.get(i) is None for i in ids))
        self.assertNotIn("101", self.engine._send_jobs)
        self.assertFalse(self.engine.send_cancel("101"))

    async def test_flood_wait_error_and_recovery(self):
        demo.CHAOS["flood_wait"] = 30
        a = await self.up("a.pdf", b"x", "application/pdf")
        self.engine.send_files("101", [{"id": a["id"]}])
        ev = await self.done("101")
        self.assertFalse(ev["ok"])
        self.assertIn("подожд", ev["error"].lower())
        self.assertIsNone(self.engine.uploads.get(a["id"]))
        b = await self.up("b.pdf", b"x", "application/pdf")
        self.engine.send_files("101", [{"id": b["id"]}])                  # чат снова принимает файлы
        self.assertTrue((await self.done("101"))["ok"])

    async def test_unknown_upload_and_eleven(self):
        with self.assertRaises(UserError):
            self.engine.send_files("101", [{"id": "0123456789abcdef"}])
        ids = [(await self.up(f"{i}.png", demo.demo_png(), "image/png"))["id"] for i in range(11)]
        self.engine.send_files("101", [{"id": i} for i in ids])
        await self.done("101")
        self.assertEqual([len(g) for g in self.engine.tg.sent_media[-1]["groups"]], [10, 1])

    async def test_voice_remux_and_ghost(self):
        self.engine.settings.update({"ghost": True, "ghost_read": True})
        rec = await self.up("voice.webm", _webm([bytes([0xF8, 0])] * 100, head=voice.opus_head()), "audio/webm")
        self.engine.tg.sent_media.clear()
        await self.engine.send_voice("102", rec["id"], [0.1, 0.9] * 40, dur=2.0)
        await self.done("102")
        call = self.engine.tg.sent_media[-1]
        item = call["groups"][0][0]
        self.assertEqual((item["kind"], item["mime"]), ("voice", "audio/ogg"))
        self.assertEqual(len(item["wave"]), 100)
        self.assertAlmostEqual(item["dur"], 2.0, places=2)
        self.assertFalse(call["mark_read"])
        mid = self.outs("102")[-1]["id"]
        self.assertEqual((await self.engine.media_voice("102", mid))[:4], b"OggS")
        short = await self.up("voice.webm", _webm([bytes([0xF8, 0])] * 10, head=voice.opus_head()), "audio/webm")
        with self.assertRaises(UserError):
            await self.engine.send_voice("102", short["id"], [0.5], dur=0.2)

    async def test_sticker_panel_send_and_thumb_cache(self):
        panel = await self.engine.stickers()
        sid = panel["recent"][0]["id"]
        m = await self.engine.send_doc("101", sid)
        self.assertEqual(m["media"], "sticker")
        first = await self.engine.thumb(sid)
        self.assertTrue(list((T.DATA / "cache" / "thumbs").glob(f"{sid}.*")))
        self.assertEqual(await self.engine.thumb(sid), first)
        self.assertIsNone(await self.engine.thumb("../../x"))
        self.assertTrue((await self.engine.gifs())["items"])

    async def test_sticker_goes_while_files_are_sending(self):
        a = await self.up("a.pdf", b"x", "application/pdf")
        self.engine.send_files("101", [{"id": a["id"]}])
        panel = await self.engine.stickers()
        m = await self.engine.send_doc("101", panel["recent"][0]["id"])
        self.assertEqual(m["media"], "sticker")
        self.assertTrue((await self.done("101"))["ok"])

    async def test_emoji_caption_counts_utf16(self):
        a = await self.up("a.png", demo.demo_png(), "image/png")
        self.engine.send_files("101", [{"id": a["id"]}], caption="😀" * 1024)
        await self.done("101")
        self.assertEqual(self.engine.tg.sent_media[-1]["caption"], "")
        self.assertEqual(self.outs("101")[-1]["text"], "😀" * 1024)

    async def test_long_caption_in_parts(self):
        caption = " ".join(["слово"] * 1500)  # 8999 знаков
        a = await self.up("a.pdf", b"x", "application/pdf")
        self.engine.send_files("101", [{"id": a["id"]}], caption=caption)
        self.assertTrue((await self.done("101"))["ok"])
        texts = [m["text"] for m in self.outs("101")[-3:]]
        self.assertTrue(all(0 < len(t) <= 4096 for t in texts))
        self.assertEqual(" ".join(texts), caption)
        self.assertEqual(self.outs("101")[-4]["media"], "file")

    async def test_caption_failure_after_files_is_not_a_failure(self):
        orig = self.engine.tg.send_media

        async def media_then_flood(*a, **k):
            res = await orig(*a, **k)
            demo.CHAOS["flood_wait"] = 30  # текст подписи упрётся в ожидание
            return res

        self.engine.tg.send_media = media_then_flood
        a = await self.up("a.pdf", b"x", "application/pdf")
        self.engine.send_files("101", [{"id": a["id"]}], caption="я" * 2000)
        task = self.engine._send_jobs["101"]["task"]
        await task
        await asyncio.sleep(0)
        events = self.drain()
        ev = [e for e in events if e.get("type") == "upload_done"][-1]
        self.assertTrue(ev["ok"])
        self.assertEqual(ev["sent"], 1)
        self.assertTrue(ev["error"].startswith("Файлы ушли, а подпись — нет"))
        self.assertTrue([e for e in events if e.get("type") == "message"])
        self.assertTrue(self.journal("you_sent"))

    async def test_own_entries_survive_long_upload(self):
        off = [0.0]
        real = time.time
        orig = self.engine.tg.send_media

        async def slow(*a, progress=None, **k):
            off[0] += 50
            progress(1, 2, 1, 1)  # идёт загрузка: записи «это наше» продлеваются
            off[0] += 50
            return await orig(*a, progress=progress, **k)

        self.engine.tg.send_media = slow
        a = await self.up("a.pdf", b"x", "application/pdf")
        with mock.patch("yukogram.engine.time.time", lambda: real() + off[0]):
            self.engine.send_files("101", [{"id": a["id"]}], caption="смотри")
            await self.done("101")
            self.assertTrue(self.engine._is_ours("101", "смотри"))

    async def test_own_entries_survive_echo_between_groups(self):
        off = [0.0]
        real = time.time
        orig = self.engine.tg.send_media

        async def slow(cid, groups, *a, progress=None, **k):
            first = await orig(cid, groups[:1], *a, progress=progress, **k)
            self.assertTrue(self.engine._is_ours("101", ""))  # эхо первой группы
            off[0] += 50
            progress(1, 2, 1, 1)
            off[0] += 50
            return first + await orig(cid, groups[1:], *a, progress=progress, **k)

        self.engine.tg.send_media = slow
        ids = [(await self.up(f"{i}.png", demo.demo_png(), "image/png"))["id"] for i in range(11)]
        with mock.patch("yukogram.engine.time.time", lambda: real() + off[0]):
            self.engine.send_files("101", [{"id": i} for i in ids], caption="я" * 2000)
            await self.done("101")
            self.assertTrue(self.engine._is_ours("101", ""))  # вторая группа (одно фото)
            self.assertTrue(self.engine._is_ours("101", "я" * 2000))  # и подпись отдельным текстом

    async def finished(self, cid):
        """Дождаться конца отправки и вернуть все события, что были до неё (и upload_done)."""
        task = self.engine._send_jobs[cid]["task"]
        try:
            await task
        except asyncio.CancelledError:
            pass
        await asyncio.sleep(0)
        return self.drain()

    async def eleven_photos(self):
        ids = [(await self.up(f"{i}.png", demo.demo_png(), "image/png"))["id"] for i in range(11)]
        self.drain()
        return ids

    def assert_first_album_shown(self, events, early):
        self.assertEqual(len(early), 10)  # сообщения первого альбома пришли в окно сразу, не в конце
        self.assertEqual(len([e for e in events if e.get("type") == "message"]), 0)  # и только один раз
        self.assertEqual(self.journal("you_sent")[-1]["text"], chr(10).join(["[фото]"] * 10))
        for _ in range(10):
            self.assertTrue(self.engine._is_ours("101", ""))  # эхо ушедших — «наше»
        self.assertFalse(self.engine._is_ours("101", ""))     # а то, что не ушло, — нет

    async def test_partial_send_shows_what_went(self):
        orig = self.engine.tg.send_media
        early = []

        async def second_fails(cid, groups, *a, **k):
            await orig(cid, groups[:1], *a, **k)  # первый альбом (10 фото) ушёл
            early.extend(e for e in self.drain() if e.get("type") == "message")
            raise tg.FloodWait(30)                # на втором Telegram попросил подождать

        self.engine.tg.send_media = second_fails
        ids = await self.eleven_photos()
        self.engine.send_files("101", [{"id": i} for i in ids])
        events = await self.finished("101")
        ev = [e for e in events if e.get("type") == "upload_done"][-1]
        self.assertFalse(ev["ok"])
        self.assertFalse(ev["cancelled"])
        self.assertEqual(ev["sent"], 10)
        self.assertEqual(ev["error"], "Ушли 10 из 11: Telegram просит подождать 30 сек — попробуй позже")
        self.assert_first_album_shown(events, early)
        self.assertTrue(all(self.engine.uploads.get(i) is None for i in ids))

    async def test_cancel_after_first_group(self):
        orig = self.engine.tg.send_media
        early = []

        async def slow_second(cid, groups, *a, **k):
            await orig(cid, groups[:1], *a, **k)
            early.extend(e for e in self.drain() if e.get("type") == "message")
            self.assertTrue(self.engine.send_cancel(cid))  # нажали «Отменить», пока грузится второй альбом
            await asyncio.sleep(5)

        self.engine.tg.send_media = slow_second
        ids = await self.eleven_photos()
        self.engine.send_files("101", [{"id": i} for i in ids])
        events = await self.finished("101")
        ev = [e for e in events if e.get("type") == "upload_done"][-1]
        self.assertTrue(ev["cancelled"])
        self.assertFalse(ev["ok"])
        self.assertEqual(ev["sent"], 10)
        self.assertEqual(ev["error"], "Отправка отменена: ушли 10 из 11")
        self.assert_first_album_shown(events, early)

    async def test_cancel_before_anything_went(self):
        a = await self.up("a.pdf", b"x", "application/pdf")
        self.engine.send_files("101", [{"id": a["id"]}])
        self.engine.send_cancel("101")
        ev = await self.done("101")
        self.assertEqual((ev["cancelled"], ev["sent"], ev["error"]), (True, 0, ""))
        self.assertFalse(self.engine._is_ours("101", ""))

    async def test_voice_refused_while_busy_deletes_upload(self):
        a = await self.up("a.pdf", b"x" * 10, "application/pdf")
        self.engine.send_files("102", [{"id": a["id"]}])
        rec = await self.up("voice.webm", _webm([bytes([0xF8, 0])] * 100, head=voice.opus_head()), "audio/webm")
        with self.assertRaises(UserError) as cm:
            await self.engine.send_voice("102", rec["id"], [0.5] * 10, dur=2.0)
        self.assertIn("Подожди", str(cm.exception))
        self.assertIsNone(self.engine.uploads.get(rec["id"]))  # окно хранит запись у себя, сервер свою копию стёр
        self.assertTrue((await self.done("102"))["ok"])

    async def test_upload_drop(self):
        a = await self.up("a.pdf", b"x", "application/pdf")
        b = await self.up("b.pdf", b"y", "application/pdf")
        c = await self.up("c.pdf", b"z", "application/pdf")
        self.engine.send_files("101", [{"id": c["id"]}])  # c уже отправляется — его не трогаем
        r = self.engine.upload_drop("101", [a["id"], b["id"], c["id"], "../../x", 5])
        self.assertEqual(r["dropped"], 2)
        self.assertIsNone(self.engine.uploads.get(a["id"]))
        self.assertIsNone(self.engine.uploads.get(b["id"]))
        self.assertIsNotNone(self.engine.uploads.get(c["id"]))
        self.assertTrue((await self.done("101"))["ok"])
        self.assertEqual(self.engine.upload_drop("101", "не список")["dropped"], 0)

    async def test_hourly_sweep_keeps_running_job(self):
        a = await self.up("a.pdf", b"x", "application/pdf")
        b = await self.up("b.pdf", b"y", "application/pdf")
        fresh = await self.up("c.pdf", b"z", "application/pdf")
        for x in (a, b):
            os.utime(self.engine.uploads.get(x["id"])["path"], (1, 1))  # загружены давно и так и не ушли
        self.engine.send_files("101", [{"id": b["id"]}])
        self.assertEqual(await self.engine._sweep_uploads(), 1)
        self.assertIsNone(self.engine.uploads.get(a["id"]))
        self.assertIsNotNone(self.engine.uploads.get(b["id"]))   # уходит прямо сейчас
        self.assertIsNotNone(self.engine.uploads.get(fresh["id"]))
        self.assertTrue((await self.done("101"))["ok"])

    async def test_too_big_refused_before_copy(self):
        async def never():
            raise AssertionError("файл больше предела читать не нужно")
            yield b""
        with self.assertRaises(UserError) as cm:
            await self.engine.upload_save("101", never(), "big.bin", "", length=outbox.MAX_FILE + 1)
        self.assertIn("2000 МБ", str(cm.exception))
        self.assertEqual(list(self.engine.uploads.folder.glob("*.bin")), [])

    async def test_files_and_stickers_spare_manual_delayed_text(self):
        self.engine.settings.update({"send_delay_min": 600, "send_delay_max": 600})
        await self.engine.send("101", ["сейчас скину"])
        job = self.engine._live("101")["job"]
        self.assertTrue(job and job.get("manual") and job["status"] == "waiting")
        panel = await self.engine.stickers()
        await self.engine.send_doc("101", panel["recent"][0]["id"])
        a = await self.up("a.pdf", b"x", "application/pdf")
        self.engine.send_files("101", [{"id": a["id"]}])
        self.assertTrue((await self.done("101"))["ok"])
        self.assertEqual(job["status"], "waiting")  # то, что ты написал сам с паузой, всё равно уйдёт
        self.assertIs(self.engine._live("101")["job"], job)
        self.engine._cancel_job(job, "конец проверки")


class ServerRoutes(T.EngineCase):
    """Маршруты отправки через настоящее приложение Starlette (запросы — напрямую в ASGI, без сети)."""

    PORT = 8799

    async def asyncSetUp(self):
        await super().asyncSetUp()
        from yukogram import server
        self.app = server.create_app(self.engine, self.PORT)
        self.token = ""
        _, html = await self.call("GET", "/")
        self.token = re.search(r'DV_TOKEN = "([^"]+)"', html.decode("utf-8")).group(1)

    async def call(self, method, path, headers=None, body=b"", cut=False):
        heads = {"host": f"127.0.0.1:{self.PORT}", "x-token": self.token, **(headers or {})}
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
                 "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
                 "headers": [(k.encode(), str(v).encode()) for k, v in heads.items()],
                 "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", self.PORT)}
        inbox = [] if cut else [{"type": "http.request", "body": body, "more_body": False}]

        async def receive():
            return inbox.pop(0) if inbox else {"type": "http.disconnect"}

        out = []

        async def send(m):
            out.append(m)

        await self.app(scope, receive, send)
        status = next(m["status"] for m in out if m["type"] == "http.response.start")
        return status, b"".join(m.get("body", b"") for m in out if m["type"] == "http.response.body")

    def raw(self, name, mime=None):
        h = {"content-type": "application/octet-stream", "x-filename": name}
        if mime:
            h["x-mime"] = mime
        return h

    async def test_upload_type_only_from_window(self):
        st, body = await self.call("POST", "/api/chats/101/upload", self.raw("clip.mp4"), b"\0" * 10)
        self.assertEqual(st, 200, body)
        up = json.loads(body)
        self.assertEqual(up["mime"], "")  # Content-Type окна (всегда octet-stream) — не тип файла
        self.assertEqual(outbox.kind_of(up["mime"], up["name"], up["size"], True), "video")  # тип — по имени
        st, body = await self.call("POST", "/api/chats/101/upload", self.raw("a.png", "image/png"), demo.demo_png())
        self.assertEqual(json.loads(body)["mime"], "image/png")

    async def test_upload_drop_route(self):
        _, body = await self.call("POST", "/api/chats/101/upload", self.raw("a.pdf"), b"%PDF")
        uid = json.loads(body)["id"]
        st, body = await self.call("POST", "/api/chats/101/upload_drop", {"content-type": "application/json"},
                                   json.dumps({"ids": [uid, "../../x"]}).encode())
        self.assertEqual((st, json.loads(body)["dropped"]), (200, 1))
        self.assertIsNone(self.engine.uploads.get(uid))

    async def test_cut_upload_and_too_big_leave_nothing(self):
        st, body = await self.call("POST", "/api/chats/101/upload", self.raw("a.pdf"), cut=True)
        self.assertEqual(st, 400, body)  # окно оборвало загрузку — без «внутренней ошибки» в журнале
        st, body = await self.call("POST", "/api/chats/101/upload",
                                   {**self.raw("big.bin"), "content-length": str(outbox.MAX_FILE + 1)}, b"x")
        self.assertEqual(st, 400)
        self.assertIn("2000 МБ", json.loads(body)["error"])
        self.assertEqual(list(self.engine.uploads.folder.glob("*.bin")), [])

class DocThumb(unittest.IsolatedAsyncioTestCase):
    """Превью документа из панели: обычное, «стриппед» (у гифок) и отказ Telegram."""

    def _tg(self, doc, download):
        t = tg.TG.__new__(tg.TG)
        t.state, t.client = "ready", SimpleNamespace(download_media=download)
        t._docs, t._sets, t._panel_cache, t._docs_owner = {"7": doc}, {}, None, ""
        t._own_docs = lambda: None
        return t

    @staticmethod
    def _doc(thumbs, mime="video/mp4"):
        from telethon import types
        return types.Document(id=7, access_hash=1, file_reference=b"", date=None, mime_type=mime, size=1000,
                              dc_id=2, attributes=[], thumbs=thumbs)

    async def test_stripped_thumb_gives_jpeg(self):
        from telethon import types, utils
        stripped = types.PhotoStrippedSize("i", bytes([1, 40, 40, 1, 2, 3]))
        seen = []

        async def download(doc, file, thumb=None):
            seen.append(thumb)
            return utils.stripped_photo_to_jpg(thumb.bytes)

        t = self._tg(self._doc([stripped]), download)
        r = await t.doc_thumb("7")
        self.assertEqual(seen, [stripped])
        self.assertEqual(r[0], "image/jpeg")
        self.assertTrue(r[1].startswith(bytes([0xFF, 0xD8])))

    async def test_no_thumbs_and_errors_give_none(self):
        from telethon import errors, types

        async def boom(*a, **k):
            raise errors.FileReferenceExpiredError(None)

        self.assertIsNone(await self._tg(self._doc([]), boom).doc_thumb("7"))
        stripped = types.PhotoStrippedSize("i", bytes([1, 40, 40, 1, 2, 3]))
        self.assertIsNone(await self._tg(self._doc([stripped]), boom).doc_thumb("7"))  # ошибка Telegram — не исключение
        t = self._tg(self._doc([stripped]), boom)
        t.client = None
        self.assertIsNone(await t.doc_thumb("7"))  # после выхода клиента нет

