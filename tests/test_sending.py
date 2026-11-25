"""Отправка из окна Yukogram: голосовые (WebM -> Ogg/Opus без перекодирования) и волна.

Запуск из корня репозитория:  python -m unittest discover -s tests -p test_sending.py -v
"""
from __future__ import annotations

import asyncio
import os
import shutil
import struct
import tempfile
import time
import unittest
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

    def _fake_tg(self, action_error=None):
        """Настоящий TG.send_media с поддельным клиентом Telethon."""
        from telethon import types
        calls = []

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
                mk = lambda i: type("M", (), {"id": i, "date": None, "out": True, "raw_text": "", "media": None})()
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
        self.assertEqual(self.journal("you_sent")[-1]["text"], "[фото] смотри" + chr(10) + "[фото]" + chr(10) + "[файл] Отчёт.pdf")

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
