"""Отправка из окна Yukogram: голосовые (WebM -> Ogg/Opus без перекодирования) и волна.

Запуск из корня репозитория:  python -m unittest discover -s tests -p test_sending.py -v
"""
from __future__ import annotations

import os
import shutil
import struct
import tempfile
import unittest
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
