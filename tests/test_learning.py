"""Анализатор учится (Yukogram 2.2.0): отпечатки TLSH и imphash, базы угроз, обучение, отметки, ±реп.

Запуск из корня репозитория:  python -m unittest discover -s tests -v
Сеть, Telegram и настоящие данные не нужны: всё подменяется, данные — во временной папке (см. test_safety).
"""
from __future__ import annotations

import hashlib
import os
import random
import struct
import time
import unittest

import test_safety as T  # noqa: F401 — пути к app/ и временная папка данных, до импорта yukogram

from yukogram import filecheck as fc  # noqa: E402
from yukogram import fuzzy  # noqa: E402

DEFENDER_TROJAN = [{"engine": "defender", "title": "Защитник Windows", "status": "detected", "name": "Trojan:Win32/Wacatac.B!ml"}]


def _stealer() -> bytes:
    return T._fake_pe("Google\\Chrome\\User Data\\Default\\Login" + " Data", "Local State", "Crypt" + "UnprotectData",
                      "Telegram Desktop\\" + "tdata", "https://api.tele" + "gram.org/bot1:x/send" + "Document?chat_id=1")


def _check(name: str, data: bytes, text: str = "", engines=None, origin=None, **kw) -> dict:
    rep = fc.inspect(name, data, text=text)
    found = fc.context_findings(text, rep["facts"]) + list(origin or [])
    return {**fc.verdict(rep, engines, found, **kw), "facts": rep["facts"]}


def _pe_with_imports(imports: dict) -> bytes:
    """Маленькая программа Windows (PE32) только с таблицей импорта: {dll: [имя функции или номер]}."""
    sect_rva, sect_off = 0x1000, 0x200
    dlls = list(imports.items())
    desc_size = 20 * (len(dlls) + 1)
    blob = bytearray(desc_size)
    descs = []
    for dll, funcs in dlls:
        thunks = []
        for f in funcs:
            if isinstance(f, int):
                thunks.append(0x80000000 | f)
            else:
                if len(blob) % 2:
                    blob += b"\0"
                thunks.append(sect_rva + len(blob))
                blob += struct.pack("<H", 0) + f.encode() + b"\0"
        blob += b"\0" * (-len(blob) % 4)
        oft = sect_rva + len(blob)
        blob += b"".join(struct.pack("<I", t) for t in thunks) + b"\0" * 4
        ft = sect_rva + len(blob)
        blob += b"".join(struct.pack("<I", t) for t in thunks) + b"\0" * 4
        name = sect_rva + len(blob)
        blob += dll.encode() + b"\0"
        descs.append((oft, name, ft))
    for i, (oft, name, ft) in enumerate(descs):
        struct.pack_into("<IIIII", blob, 20 * i, oft, 0, 0, name, ft)
    raw = bytes(blob) + b"\0" * (-len(blob) % 0x200)
    hdr = bytearray(0x200)
    hdr[0:2] = b"MZ"
    struct.pack_into("<I", hdr, 0x3C, 0x80)
    hdr[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", hdr, 0x84, 0x14C, 1, 0, 0, 0, 0xE0, 0x0102)
    opt = 0x98
    struct.pack_into("<H", hdr, opt, 0x10B)
    struct.pack_into("<I", hdr, opt + 16, sect_rva)
    struct.pack_into("<I", hdr, opt + 28, 0x400000)
    struct.pack_into("<II", hdr, opt + 32, 0x1000, 0x200)
    struct.pack_into("<H", hdr, opt + 68, 2)
    struct.pack_into("<I", hdr, opt + 92, 16)
    if dlls:
        struct.pack_into("<II", hdr, opt + 96 + 8, sect_rva, desc_size)
    sec = opt + 0xE0
    hdr[sec:sec + 8] = b".idata\0\0"
    struct.pack_into("<IIII", hdr, sec + 8, len(blob), sect_rva, len(raw), sect_off)
    struct.pack_into("<I", hdr, sec + 36, 0xC0000040)
    return bytes(hdr) + raw


def _rand(seed: int, n: int) -> bytes:
    return random.Random(seed).randbytes(n)


class Fingerprints(unittest.TestCase):
    """TLSH — «отпечаток похожести» (как у MalwareBazaar), imphash — как у pefile."""

    def test_tlsh_needs_enough_varied_data(self) -> None:
        self.assertEqual(fuzzy.tlsh(b"a" * 49), "", "меньше 50 байт — отпечатка нет")
        self.assertEqual(fuzzy.tlsh(bytes(1000)), "", "одинаковые байты — отпечатка нет")
        h = fuzzy.tlsh(os.urandom(2000))
        self.assertTrue(h.startswith("T1"), h)
        self.assertEqual(len(h), 72)
        self.assertEqual(h, h.upper())

    def test_tlsh_distance(self) -> None:
        a = _rand(1, 20000)
        b = bytearray(a)
        b[5000:5200] = _rand(2, 200)  # переделали 1 % файла одним куском
        ha, hb, hc = fuzzy.tlsh(a), fuzzy.tlsh(bytes(b)), fuzzy.tlsh(_rand(3, 20000))
        self.assertEqual(fuzzy.tlsh_diff(ha, ha), 0)
        self.assertEqual(fuzzy.tlsh_diff(ha, hb), fuzzy.tlsh_diff(hb, ha))
        self.assertLess(fuzzy.tlsh_diff(ha, hb), 30, "переделка похожа")
        self.assertGreater(fuzzy.tlsh_diff(ha, hc), 100, "разные файлы не похожи")
        self.assertEqual(fuzzy.tlsh_diff(ha, "мусор"), 9999)
        self.assertEqual(fuzzy.similarity(0), 100)
        self.assertEqual(fuzzy.similarity(120), 0)
        self.assertEqual(fuzzy.similarity(500), 0)

    def test_tlsh_parts_roundtrip(self) -> None:
        h = fuzzy.tlsh(_rand(4, 3000))
        parts = fuzzy.tlsh_parts(h)
        self.assertIsNotNone(parts)
        checksum, lvalue, q1, q2, body = parts
        self.assertTrue(0 <= q1 < 16 and 0 <= q2 < 16)
        self.assertEqual(len(body), 32)
        self.assertEqual(fuzzy._encode(checksum, lvalue, q1, q2, body), h)
        self.assertIsNone(fuzzy.tlsh_parts("T1XYZ"))

    def test_tlsh_skips_huge(self) -> None:
        big = bytes(fuzzy.TLSH_MAX + 1)
        t = time.monotonic()
        self.assertEqual(fuzzy.tlsh(big), "")
        self.assertLess(time.monotonic() - t, 0.5)

    def test_tlsh_regression_vectors(self) -> None:
        # значения получены этой же реализацией после сверки со всеми 80 эталонами trendmicro/tlsh
        expected = {
            (11, 300): "T1D4E0E763A1C1939F6041CF5665A3D43950228CC44D7A51F04DF91B31F6F7C01217570D",
            (12, 5000): "T15AA1AF9D113C5D20E964CDAE93CEE309A0E530F8CAF20144FCB02EFDB74695C5925284",
            (13, 70000): "T1C8630204A6F2E570CAD4D2A3285EE9EA43C858CD0754DD7FD882D739277384067DCAAB",
        }
        for (seed, n), h in expected.items():
            self.assertEqual(fuzzy.tlsh(_rand(seed, n)), h, (seed, n))

    def test_imphash(self) -> None:
        pe = _pe_with_imports({"KERNEL32.dll": ["CreateFileA"], "USER32.dll": ["MessageBoxA"], "WS2_32.dll": [23]})
        want = hashlib.md5(b"kernel32.createfilea,user32.messageboxa,ws2_32.socket").hexdigest()
        self.assertEqual(fuzzy.imphash(pe), want)
        odd = _pe_with_imports({"KERNEL32.dll": [5]})
        self.assertEqual(fuzzy.imphash(odd), hashlib.md5(b"kernel32.ord5").hexdigest())
        self.assertEqual(fuzzy.imphash(b"hello"), "")
        self.assertEqual(fuzzy.imphash(_pe_with_imports({})), "")


class VerdictLearns(unittest.TestCase):
    """Разбор: постоянные имена примет, адреса внутри файла, средства взлома, отметки, ±реп, поправка весов."""

    def test_rule_ids_are_stable(self) -> None:
        a = fc.rule_of("программа упакована (UPX) — так прячут код от антивирусов")
        self.assertEqual(a, fc.rule_of("программа упакована (MPRESS) — так прячут код от антивирусов"))
        self.assertNotEqual(a, fc.rule_of("архив под паролем — антивирусы не видят, что внутри"))
        rep = fc.inspect("setup.exe", T._fake_pe("hello"))
        self.assertTrue(all(f.get("rule") for f in rep["findings"]))
        self.assertIn("type:program", {f["rule"] for f in rep["findings"]})

    def test_iocs_extraction(self) -> None:
        text = ("https://api.telegram.org/bot123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw/sendDocument?chat_id=-1001 "
                "https://discord.com/api/webhooks/123456789012345678/abcdefghijklmnopqrstuvwxyzABCDEFGH-_1234 "
                "http://1.2.3.4:8080/gate.php evil-c2.top System.IO")
        io = fc.iocs(text)
        self.assertEqual(io["bots"], ["123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw"])
        self.assertEqual(io["webhooks"], ["123456789012345678/abcdefghijklmnopqrstuvwxyzABCDEFGH-_1234"])
        self.assertIn("http://1.2.3.4:8080/gate.php", io["urls"])
        self.assertIn("1.2.3.4:8080", io["ipports"])
        self.assertIn("1.2.3.4", io["hosts"])
        self.assertIn("evil-c2.top", io["domains"])
        self.assertNotIn("evil-c2.top", io["hosts"], "голые домены — только для сверки с базой")

    def test_pua_is_caution(self) -> None:
        r = _check("KMSAuto.exe", T._fake_pe("hello"), engines=[
            {"engine": "defender", "title": "Защитник Windows", "status": "detected", "name": "HackTool:Win32/AutoKMS"}])
        self.assertEqual((r["status"], r["kind"]), ("warn", "hacktool"))
        self.assertFalse(r["hard"])
        self.assertIn("средство взлома", r["title"])

    def test_malware_is_hard(self) -> None:
        r = _check("doc.pdf", b"%PDF-1.7\n%%EOF", engines=DEFENDER_TROJAN)
        self.assertEqual(r["status"], "danger")
        self.assertTrue(r["hard"])
        self.assertEqual(r["hard_by"], "Защитник Windows")

    def test_safe_mark_vs_hard(self) -> None:
        r = _check("setup.exe", T._fake_pe("hello world"), mark="safe")
        self.assertEqual(r["status"], "ok")
        self.assertIn("ты отметил", r["title"])
        r = _check("setup.exe", T._fake_pe("hello world"), engines=DEFENDER_TROJAN, mark="safe")
        self.assertEqual(r["status"], "danger", "твёрдая улика сильнее отметки")
        self.assertTrue(any("Ложная тревога" in x["text"] for x in r["reasons"]))
        self.assertEqual(_check("отчёт.pdf", b"%PDF-1.7\n%%EOF", mark="bad")["status"], "danger")

    def test_plus_rep(self) -> None:
        stranger = [fc.finding("warn", "прислал человек не из твоих контактов", 8, rule="origin:stranger")]
        r = _check("setup.exe", T._fake_pe("hello world"), origin=stranger, trust=1)
        self.assertEqual(r["status"], "ok")
        self.assertIn("от своего", r["title"])
        self.assertFalse(any("не из твоих контактов" in x["text"] for x in r["reasons"]))
        r = _check("фото.scr", _stealer(), trust=1)
        self.assertEqual(r["status"], "danger", "+реп не прячет настоящую опасность")
        self.assertTrue(any("аккаунт взломан" in x["text"] for x in r["reasons"]))

    def test_minus_rep(self) -> None:
        z = T._zip({"readme.txt": "hi"})
        self.assertEqual(_check("фото.zip", z)["status"], "ok")
        r = _check("фото.zip", z, trust=-1)
        self.assertEqual(r["status"], "warn")
        self.assertTrue(any("−реп" in x["text"] for x in r["reasons"]))

    def test_tune_halves_but_spares_engines(self) -> None:
        rep = fc.inspect("setup.exe", T._fake_pe("hello"))
        base = fc.verdict(rep)
        self.assertEqual(fc.verdict(rep, tune={"type:program": 0.5})["score"], base["score"] - 10)
        self.assertEqual(fc.verdict(rep, DEFENDER_TROJAN, tune={"engine:detected": 0.1})["score"],
                         fc.verdict(rep, DEFENDER_TROJAN)["score"])

    def test_inspect_adds_fingerprints(self) -> None:
        pe = T._fake_pe(*[f"строка номер {i} http://ex{i}.example/x" for i in range(300)])
        facts = fc.inspect("a.exe", pe)["facts"]
        self.assertTrue(facts["tlsh"].startswith("T1"))
        self.assertIn("http://ex1.example/x", facts["iocs"]["urls"])
        z = T._zip({"Setup.exe": pe})
        inner = fc.inspect("архив.zip", z)["facts"]["inner_hashes"]
        self.assertEqual(inner[0]["sha256"], hashlib.sha256(pe).hexdigest())
        self.assertTrue(inner[0]["tlsh"].startswith("T1"))


if __name__ == "__main__":
    unittest.main()
