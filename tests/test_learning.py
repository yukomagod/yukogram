"""Анализатор учится (Yukogram 2.2.0): отпечатки TLSH и imphash, базы угроз, обучение, отметки, ±реп.

Запуск из корня репозитория:  python -m unittest discover -s tests -v
Сеть, Telegram и настоящие данные не нужны: всё подменяется, данные — во временной папке (см. test_safety).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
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


class ThreatStore(unittest.TestCase):
    """Хранилище: свежие базы, выученное, отметки, ±реп, счёт по приметам."""

    def setUp(self) -> None:
        import shutil
        import tempfile
        from pathlib import Path
        from yukogram import threatdb
        self.dir = Path(tempfile.mkdtemp(prefix="yukogram-db-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.db = threatdb.ThreatDB(self.dir / "threats.db")
        self.addCleanup(self.db.close)

    def test_db_samples_and_similar(self) -> None:
        a = _rand(21, 20000)
        b = bytearray(a)
        b[100:300] = _rand(22, 200)
        sha = hashlib.sha256(a).hexdigest()
        n = self.db.add_samples([{"sha256": sha, "family": "Lumma Stealer", "ftype": "exe", "fname": "a.exe",
                                  "first_seen": int(time.time()), "imphash": "", "tlsh": fuzzy.tlsh(a)},
                                 {"sha256": "00" * 32, "family": "AgentTesla", "ftype": "exe", "fname": "b.exe",
                                  "first_seen": int(time.time()), "imphash": "", "tlsh": fuzzy.tlsh(_rand(23, 20000))}],
                                "malwarebazaar")
        self.assertEqual(n, 2)
        self.assertEqual(self.db.sample(sha)["family"], "Lumma Stealer")
        self.assertIsNone(self.db.sample("ff" * 32))
        hits = self.db.similar(fuzzy.tlsh(bytes(b)))
        self.assertTrue(hits)
        dist, row = hits[0]
        self.assertLessEqual(dist, 30)
        self.assertEqual(row["sha256"], sha)
        self.assertEqual(self.db.counts()["samples"], 2)

    def test_db_iocs(self) -> None:
        now = int(time.time())
        self.db.add_iocs([{"value": "evil-c2.top", "kind": "host", "family": "Lumma Stealer", "first_seen": now,
                           "last_seen": now},
                          {"value": "http://x.example/a.exe", "kind": "url", "family": "", "first_seen": now,
                           "last_seen": now}], "threatfox")
        hits = self.db.ioc_hits(urls=["http://x.example/a.exe"], hosts=["evil-c2.top", "good.example"], ipports=[])
        self.assertEqual({h["value"] for h in hits}, {"evil-c2.top", "http://x.example/a.exe"})
        self.assertEqual(self.db.counts()["servers"], 2)

    def test_db_learn_forget(self) -> None:
        ids = self.db.learn("tg:1:5", [("bot", "123:abc"), ("sha", "aa" * 32)], "full",
                            {"name": "фото.scr", "kind": "stealer"})
        self.assertEqual(len(ids), 2)
        self.assertTrue(all(i.startswith("L") for i in ids))
        got = self.db.learned_matches("bot", ["123:abc", "999:zzz"])
        self.assertEqual([g["value"] for g in got], ["123:abc"])
        self.assertEqual(got[0]["info"]["name"], "фото.scr")
        self.assertEqual(self.db.learned_matches("bot", ["123:abc"], exclude_key="tg:1:5"), [])
        s = self.db.flag_sender("u:42", "Макс", True, "tg:1:5", int(time.time()))
        self.assertTrue(s.startswith("S"))
        self.assertEqual(len(self.db.sender_flags("u:42")), 1)
        self.assertEqual(self.db.learned_list()[0]["key"], "tg:1:5")
        gone = self.db.forget("tg:1:5")
        self.assertEqual(set(gone), set(ids) | {s})
        self.assertEqual(self.db.learned_matches("bot", ["123:abc"]), [])
        self.assertEqual(self.db.sender_flags("u:42"), [])

    def test_db_marks_rep_rules(self) -> None:
        self.db.set_mark("ab" * 32, "safe", "tg:1:5")
        self.assertEqual(self.db.mark_of("ab" * 32)["mark"], "safe")
        self.db.set_mark("ab" * 32, "", "")
        self.assertIsNone(self.db.mark_of("ab" * 32))
        self.db.set_rep("u:42", "user", "Макс", 1)
        self.assertEqual(self.db.rep_of("u:42"), 1)
        self.assertEqual(self.db.rep_list()[0]["name"], "Макс")
        self.db.set_rep("u:42", "user", "Макс", 0)
        self.assertEqual(self.db.rep_of("u:42"), 0)
        self.db.rule_count(["r1"], bad=2)
        self.db.rule_count(["r2"], bad=1)
        self.db.rule_count(["r3"], good=1, bad=2)
        self.db.rule_count(["r4"], good=3, bad=2)
        tune = self.db.tune()
        self.assertEqual(tune["r1"], 0.5)
        self.assertNotIn("r2", tune)
        self.assertEqual(tune["r3"], 0.5)
        self.assertAlmostEqual(tune["r4"], 0.667, places=3)
        self.db.rule_count(["r1"], bad=-2)
        self.assertNotIn("r1", self.db.tune())

    def test_db_prune(self) -> None:
        now = int(time.time())
        day = 86400
        self.db.add_samples([{"sha256": "01" * 32, "family": "x", "first_seen": now - 200 * day},
                             {"sha256": "02" * 32, "family": "y", "first_seen": now - 10 * day}], "malwarebazaar")
        self.db.add_iocs([{"value": "old.example", "kind": "host", "first_seen": now - 300 * day,
                           "last_seen": now - 190 * day},
                          {"value": "fresh.example", "kind": "host", "first_seen": now - 300 * day, "last_seen": now}],
                         "threatfox")
        self.db.add_iocs([{"value": "http://old.example/a", "kind": "url", "first_seen": now - 40 * day,
                           "last_seen": now - 40 * day},
                          {"value": "http://new.example/a", "kind": "url", "first_seen": now - day, "last_seen": now}],
                         "urlhaus")
        self.db.prune(now)
        self.assertIsNone(self.db.sample("01" * 32))
        self.assertIsNotNone(self.db.sample("02" * 32))
        left = {h["value"] for h in self.db.ioc_hits(urls=["http://old.example/a", "http://new.example/a"],
                                                     hosts=["old.example", "fresh.example"], ipports=[])}
        self.assertEqual(left, {"fresh.example", "http://new.example/a"})

    def test_db_threads(self) -> None:
        import threading
        errors = []

        def work(n: int) -> None:
            try:
                for i in range(50):
                    self.db.learn(f"k{n}-{i}", [("bot", f"{n}:{i}")], "full", {"name": "x"})
                    self.db.learned_matches("bot", [f"{n}:{i}"])
            except Exception as e:  # pragma: no cover — сообщение в тест
                errors.append(e)

        threads = [threading.Thread(target=work, args=(n,)) for n in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(self.db.counts()["learned"], 200)


MB_CSV = (
    "################################################################\n"
    "# MalwareBazaar recent malware samples (CSV)                   #\n"
    "################################################################\n"
    '# "first_seen_utc","sha256_hash","md5_hash","sha1_hash","reporter","file_name","file_type_guess","mime_type",'
    '"signature","clamav","vtpercent","imphash","ssdeep","tlsh"\n'
    '"2026-11-24 10:00:00","' + "A" * 64 + '","m","s","r","photo.scr","exe","application/x-dosexec","Lumma Stealer",'
    '"n/a","12.5","F34D5F2D4577ED6D9CEEC516C1F5A744","3:x","t1abc"\n'
    '"2026-11-24 11:00:00","' + "b" * 64 + '","m","s","r","invoice.js","js","text/plain","n/a","n/a","n/a","n/a","n/a","n/a"\n'
    "# END\n")
UH_CSV = (
    "# URLhaus recent\n"
    "# id,dateadded,url,url_status,last_online,threat,tags,urlhaus_link,reporter\n"
    '"3456","2026-11-24 10:00:00","HTTP://X.Example/a.exe/","online","2026-11-24 10:00:00","malware_download",'
    '"exe,RedLineStealer","https://urlhaus.abuse.ch/url/3456/","r"\n'
    '"3457","2026-11-24 10:05:00","http://y.example/b.sh","online","","malware_download","elf,sh","https://urlhaus.abuse.ch/url/3457/","r"\n')


class Feeds(unittest.TestCase):
    """Свежие базы abuse.ch: разбор ответов и ошибок (сеть подменяется)."""

    def setUp(self) -> None:
        from yukogram import feeds
        self.feeds = feeds
        self.calls = []

    def fetcher(self, body: bytes):
        def fetch(url, data=None, headers=None):
            self.calls.append((url, data, headers))
            return body
        return fetch

    def test_parse_abusech_csv(self) -> None:
        rows = self.feeds.parse_csv(MB_CSV)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["sha256_hash"], "A" * 64)
        self.assertEqual(rows[0]["signature"], "Lumma Stealer")
        self.assertEqual(self.feeds.parse_csv(UH_CSV)[0]["url"], "HTTP://X.Example/a.exe/")
        self.assertEqual(self.feeds.parse_csv("# только комментарий\n"), [])

    def test_mb_rows(self) -> None:
        import io
        import zipfile
        rows = self.feeds.malwarebazaar("KEY123", fetch=self.fetcher(MB_CSV.encode()))
        self.assertIn("/v2/files/exports/KEY123/recent.csv", self.calls[0][0])
        r = rows[0]
        self.assertEqual((r["sha256"], r["family"], r["ftype"], r["fname"]), ("a" * 64, "Lumma Stealer", "exe", "photo.scr"))
        self.assertEqual(r["imphash"], "f34d5f2d4577ed6d9ceec516c1f5a744")
        self.assertEqual(r["tlsh"], "T1ABC")
        self.assertEqual(r["first_seen"], 1795514400)
        self.assertEqual((rows[1]["family"], rows[1]["imphash"], rows[1]["tlsh"]), ("", "", ""), "n/a — пусто")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("recent.csv", MB_CSV)
        self.assertEqual(len(self.feeds.malwarebazaar("KEY123", fetch=self.fetcher(buf.getvalue()))), 2, "zip тоже")

    def test_threatfox_rows(self) -> None:
        body = {"query_status": "ok", "data": [
            {"ioc": "Evil-C2.top", "ioc_type": "domain", "malware_printable": "Lumma Stealer",
             "first_seen": "2026-11-24 10:00:00 UTC", "last_seen": None},
            {"ioc": "1.2.3.4:8080", "ioc_type": "ip:port", "malware_printable": "AsyncRAT",
             "first_seen": "2026-11-24 10:00:00 UTC", "last_seen": "2026-11-25 10:00:00 UTC"},
            {"ioc": "http://x.example/gate.php", "ioc_type": "url", "malware_printable": "Vidar",
             "first_seen": "2026-11-24 10:00:00 UTC"},
            {"ioc": "C" * 64, "ioc_type": "sha256_hash", "malware_printable": "AgentTesla",
             "first_seen": "2026-11-24 10:00:00 UTC"}]}
        import json
        iocs, samples = self.feeds.threatfox("KEY123", 7, fetch=self.fetcher(json.dumps(body).encode()))
        url, data, headers = self.calls[0]
        self.assertEqual(json.loads(data), {"query": "get_iocs", "days": 7})
        self.assertEqual(headers["Auth-Key"], "KEY123")
        kinds = {(i["kind"], i["value"], i["family"]) for i in iocs}
        self.assertEqual(kinds, {("host", "evil-c2.top", "Lumma Stealer"), ("ipport", "1.2.3.4:8080", "AsyncRAT"),
                                 ("url", "http://x.example/gate.php", "Vidar")})
        self.assertEqual(samples, [{"sha256": "c" * 64, "family": "AgentTesla", "first_seen": 1795514400}])
        empty = self.feeds.threatfox("KEY123", 2, fetch=self.fetcher(b'{"query_status": "no_result"}'))
        self.assertEqual(empty, ([], []))

    def test_urlhaus_rows(self) -> None:
        rows = self.feeds.urlhaus("KEY123", fetch=self.fetcher(UH_CSV.encode()))
        self.assertIn("/v2/files/exports/KEY123/recent.csv", self.calls[0][0])
        self.assertEqual(rows[0]["value"], "http://x.example/a.exe")
        self.assertEqual(rows[0]["kind"], "url")
        self.assertEqual(rows[0]["family"], "RedLineStealer")
        self.assertEqual(rows[1]["family"], "", "elf и sh — не семейства")

    def test_feed_errors(self) -> None:
        import urllib.error

        def failing(code):
            def fetch(url, data=None, headers=None):
                raise urllib.error.HTTPError(url, code, "nope", {}, None)
            return fetch

        def offline(url, data=None, headers=None):
            raise urllib.error.URLError(f"no route to {url}")

        for fetch, kind in ((failing(401), "auth"), (failing(403), "auth"), (failing(429), "limit"), (offline, "net"),
                            (self.fetcher(b"<!DOCTYPE html><html><body>Login</body></html>"), "format"),
                            (self.fetcher(b"# a,b\n1,2\n"), "format")):
            with self.assertRaises(self.feeds.FeedError) as cm:
                self.feeds.malwarebazaar("KEY123", fetch=fetch)
            self.assertEqual(cm.exception.kind, kind)
            self.assertNotIn("KEY123", str(cm.exception), "ключ не попадает в текст ошибки")
        with self.assertRaises(self.feeds.FeedError) as cm:
            self.feeds.threatfox("KEY123", 2, fetch=self.fetcher(b'{"query_status": "unknown_auth_key"}'))
        self.assertEqual(cm.exception.kind, "auth")


def _tlsh_at(h: str, d: int) -> str:
    """Тот же TLSH, но на расстоянии d (меняем пары бит тела на единицу)."""
    c, lv, q1, q2, body = fuzzy.tlsh_parts(h)
    body, left = bytearray(body), d
    for i in range(32):
        for shift in (0, 2, 4, 6):
            if left:
                v = (body[i] >> shift) & 3
                body[i] = (body[i] & ~(3 << shift) & 0xFF) | ((v + 1 if v < 3 else v - 1) << shift)
                left -= 1
    return fuzzy._encode(c, lv, q1, q2, bytes(body))


MAX = {"id": "42", "kind": "user", "name": "Макс", "contact": True}


class Learns(unittest.TestCase):
    """Сверка с базами и выученным, решение «учиться ли», обучение, отправители, волна, ±реп."""

    def setUp(self) -> None:
        import shutil
        import tempfile
        from pathlib import Path
        from yukogram import learning, threatdb
        self.learning = learning
        self.dir = Path(tempfile.mkdtemp(prefix="yukogram-learn-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.db = threatdb.ThreatDB(self.dir / "threats.db")
        self.addCleanup(self.db.close)
        self.L = learning.Learner(self.db)
        self.now = int(time.time())

    def report(self, key: str = "tg:102:1", name: str = "фото.scr", kind: str = "stealer") -> dict:
        return {"key": key, "name": name, "kind": kind, "t": self.now, "chat": "Макс"}

    def test_exact_base_hit(self) -> None:
        pe = T._fake_pe("hello")
        content = fc.inspect("a.exe", pe)
        self.db.add_samples([{"sha256": content["facts"]["sha256"], "family": "Lumma Stealer",
                              "first_seen": self.now - 2 * 86400}], "malwarebazaar")
        found = self.L.match(content["facts"], {}, {}, {}, "k1", [])
        f = next(x for x in found if x["src"] == "base-exact")
        self.assertEqual((f["level"], f["w"], f["kind"]), ("danger", 90, "stealer"))
        self.assertTrue(f["hard"])
        self.assertIn("Lumma Stealer", f["text"])
        v = fc.verdict(content, None, found)
        self.assertEqual(v["status"], "danger")
        self.assertEqual(v["hard_by"], "база abuse.ch")

    def test_similar_base_sample(self) -> None:
        facts = {"tlsh": fuzzy.tlsh(_rand(31, 30000)), "category": "program"}
        for dist, want in ((20, ("danger", 50)), (45, ("warn", 20)), (75, None)):
            db = self.db.__class__(self.dir / f"t{dist}.db")
            self.addCleanup(db.close)
            db.add_samples([{"sha256": f"{dist:02d}" * 32, "family": "Vidar", "tlsh": _tlsh_at(facts["tlsh"], dist)}],
                           "malwarebazaar")
            hits = [x for x in self.learning.Learner(db).match(facts, {}, {}, {}, "k", []) if x["src"] == "base-fuzzy"]
            self.assertEqual((hits[0]["level"], hits[0]["w"]) if hits else None, want, dist)

    def test_generic_imphash_ignored(self) -> None:
        imp = "f34d5f2d4577ed6d9ceec516c1f5a744"
        self.db.add_samples([{"sha256": "01" * 32, "family": "AgentTesla", "imphash": imp}], "malwarebazaar")

        def imp_hits(facts):
            return [x for x in self.L.match(facts, {}, {}, {}, "k", []) if "imphash" in x["text"]]

        self.assertEqual([(x["level"], x["w"]) for x in imp_hits({"imphash": imp, "category": "program"})],
                         [("warn", 18)])
        self.assertEqual(imp_hits({"imphash": imp, "category": "program", "dotnet": True}), [], ".NET — общий imphash")
        self.assertEqual(imp_hits({"imphash": imp, "category": "program", "built": "установщик NSIS"}), [])
        self.db.add_samples([{"sha256": "02" * 32, "family": "Formbook", "imphash": imp},
                             {"sha256": "03" * 32, "family": "Remcos", "imphash": imp}], "malwarebazaar")
        self.assertEqual(imp_hits({"imphash": imp, "category": "program"}), [], "у трёх семейств — значит, общий")

    def test_same_bot_full_and_weak(self) -> None:
        facts_a = {"iocs": {"bots": ["123456789:AAH"]}, "name": "фото.scr", "size": 100}
        for level, want in (("full", ("danger", 60)), ("weak", ("warn", 36))):
            self.L.teach(self.report(), facts_a, level, MAX, {})
            hits = [x for x in self.L.match({"iocs": {"bots": ["123456789:AAH"]}}, {}, {}, {}, "tg:5:5", [])
                    if "Telegram-бот" in x["text"]]
            self.assertEqual((hits[0]["level"], hits[0]["w"]), want, level)
            self.assertEqual(hits[0]["ev"], "R:tg:102:1")
            self.assertEqual(hits[0]["src"], "learned")

    def test_no_transitive_learning(self) -> None:
        token = "123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw"
        self.L.teach(self.report(), {"iocs": {"bots": [token]}}, "full", MAX, {})
        b = fc.inspect("tool.exe", T._fake_pe("hello", "https://api.tele" + "gram.org/bot" + token + "/getMe"))
        self.assertNotEqual(fc.verdict(b)["status"], "danger", "сам по себе файл Б не опасен")
        found = self.L.match(b["facts"], {}, {}, {}, "tg:7:7", [])
        self.assertEqual(fc.verdict(b, None, found)["status"], "danger", "опасен только из-за выученного")
        self.assertEqual(self.L.teach_level(b, [], found, None, ""), "", "и потому ничему не учит")
        stealer = fc.inspect("фото.scr", _stealer())
        self.assertEqual(self.L.teach_level(stealer, [], [], None, ""), "weak", "опасный по своему разбору учит слабо")
        self.assertEqual(self.L.teach_level(b, DEFENDER_TROJAN, found, None, ""), "full", "подтверждённый — в полную силу")

    def test_ioc_inside_confirms_caption_does_not(self) -> None:
        self.db.add_iocs([{"value": "evil-c2.top", "kind": "host", "family": "Lumma Stealer"}], "threatfox")
        content = fc.inspect("a.exe", T._fake_pe("hello", "evil-c2.top"))
        inside = self.L.match(content["facts"], {}, {}, {}, "k", [])
        f = next(x for x in inside if x["src"] == "base-ioc")
        self.assertTrue(f["inside"])
        self.assertEqual((f["level"], f["w"]), ("danger", 60))
        self.assertEqual(self.L.teach_level(content, [], inside, None, ""), "full")
        photo = fc.inspect("фото.jpg", b"\xff\xd8\xff\xe0" + _rand(5, 4000))
        caption = self.L.match(photo["facts"], fc.iocs("скачай тут evil-c2.top"), {}, {}, "k2", [])
        f = next(x for x in caption if x["src"] == "base-ioc")
        self.assertFalse(f["inside"])
        self.assertEqual(fc.verdict(photo, None, caption)["status"], "danger", "сообщение опасно")
        self.assertEqual(self.L.teach_level(photo, [], caption, None, ""), "", "но файл ничему не учит")

    def test_pua_never_teaches(self) -> None:
        content = fc.inspect("KMSAuto.exe", _stealer())
        pua = [{"engine": "defender", "title": "Защитник Windows", "status": "detected", "name": "HackTool:Win32/AutoKMS"}]
        self.assertEqual(self.L.teach_level(content, pua, [], None, ""), "")
        self.assertEqual(self.L.teach_level(content, pua, [], None, "bad"), "full", "кроме твоей отметки")

    def test_false_alarm_never_teaches(self) -> None:
        stealer = fc.inspect("фото.scr", _stealer())
        self.assertEqual(self.L.teach_level(stealer, [], [], None, "safe"), "", "ты сказал — ложная тревога")

    def test_sender_flag_and_hacked_hint(self) -> None:
        self.L.teach(self.report("tg:102:1"), {"name": "фото.scr", "size": 10}, "full", MAX, {})
        f = next(x for x in self.L.match({}, {}, MAX, {}, "tg:102:2", []) if "уже присылал" in x["text"])
        self.assertEqual((f["level"], f["w"]), ("warn", 20))
        self.assertIn("аккаунт взломан", f["text"])
        self.assertEqual(f["ev"], "R:tg:102:1")
        self.assertFalse(any("уже присылал" in x["text"] for x in self.L.match({}, {}, MAX, {}, "tg:102:1", [])),
                         "сам файл, из которого выучено, себя не видит")
        chan = {"id": "77", "kind": "channel", "name": "Читы и моды FREE"}
        self.L.teach(self.report("tg:5:1"), {}, "full", {}, chan)
        self.assertTrue(any("из канала «Читы и моды FREE»" in x["text"]
                            for x in self.L.match({}, {}, {}, chan, "tg:6:1", [])))

    def test_wave_three_senders(self) -> None:
        sha = "ab" * 32
        recent = [{"key": f"tg:{i}:1", "t": self.now - 3600, "sha256": sha, "tlsh": "", "sender": {"id": str(i)}}
                  for i in (1, 2)]
        found = self.L.match({"sha256": sha}, {}, {"id": "3", "kind": "user", "name": "C"}, {}, "tg:3:1", recent)
        f = next(x for x in found if "за сутки" in x["text"])
        self.assertEqual((f["level"], f["w"]), ("warn", 22))
        self.assertIn("3 разных", f["text"])
        found = self.L.match({"sha256": sha}, {}, {"id": "1", "kind": "user", "name": "A"}, {}, "tg:9:1", recent)
        self.assertFalse(any("за сутки" in x["text"] for x in found), "двое разных — ещё не волна")

    def test_partial_name_size(self) -> None:
        self.L.teach(self.report(name="Setup.exe"), {"name": "Setup.exe", "size": 734003200}, "full", {}, {})
        found = self.L.match({"name": "setup.EXE", "size": 734003200, "partial": True}, {}, {}, {}, "k2", [])
        f = next(x for x in found if "имя и размер" in x["text"])
        self.assertEqual((f["level"], f["w"]), ("danger", 60))

    def test_trust_resolution_and_hidden_forward(self) -> None:
        self.assertEqual(self.learning.entity_of({"id": "42", "kind": "user"}), "u:42")
        self.assertEqual(self.learning.entity_of({"id": "77", "kind": "channel"}), "c:77")
        self.assertEqual(self.learning.entity_of({"name": "скрытый отправитель"}), "")
        self.db.set_rep("u:42", "user", "Макс", 1)
        self.db.set_rep("c:77", "channel", "Читы", -1)
        self.assertEqual(self.L.trust(MAX, {}), 1)
        self.assertEqual(self.L.trust(MAX, {"id": "77", "kind": "channel"}), -1, "−реп сильнее")
        self.assertEqual(self.L.trust(MAX, {"name": "скрытый отправитель"}), 1)
        self.assertEqual(self.L.trust({}, {"name": "скрытый отправитель"}), 0)


BOT = "https://api.tele" + "gram.org/bot123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw"


class FakeFeeds:
    """abuse.ch без сети: что вернуть и сколько раз спрашивали."""

    def __init__(self, samples=None) -> None:
        from yukogram import feeds
        self.FeedError = feeds.FeedError
        self.samples = samples or []
        self.calls = 0

    def malwarebazaar(self, key, fetch=None):
        self.calls += 1
        return list(self.samples)

    def threatfox(self, key, days, fetch=None):
        return [], []

    def urlhaus(self, key, fetch=None):
        return []


class ChatFilesCase(T.EngineCase):
    """Демо-чаты, в которые можно подкинуть свой файл (тестов здесь нет — помощники для классов ниже)."""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        from unittest import mock
        from yukogram import demo as demo_mod
        self.demo = demo_mod
        self.files: dict[str, bytes] = {}
        real = demo_mod.demo_file
        patcher = mock.patch.object(demo_mod, "demo_file", side_effect=lambda name: self.files.get(name) or real(name))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.engine.settings.update({"filecheck_notify": True})
        self.mid = 990000

    def add_file(self, cid: str, name: str, data: bytes | None = None, who: str = "", **extra) -> dict:
        if data is not None:
            self.files[name] = data
        c = self.engine.tg._chats[cid]
        self.mid += 1
        who = who or c["name"]
        msg = {"id": self.mid, "out": False, "t": int(time.time()), "who": who, "text": extra.pop("text", ""),
               "media": "file", "emoji": "", "fwd": False, "sid": self.demo._UIDS.get(who, ""),
               **self.demo._file_msg(name, extra)}
        c["msgs"].append(msg)
        return msg

    async def check(self, cid: str, name: str, data: bytes | None = None, **kw) -> dict:
        m = self.add_file(cid, name, data, **kw)
        return await self.engine.file_check(cid, m["id"])


class LearningInChats(ChatFilesCase):
    """Анализатор учится в настоящей проверке файлов (демо-чаты; сеть подменена)."""

    async def test_second_copy_is_recognised(self) -> None:
        ra = await self.check("102", "фото_с_дачи.scr")
        self.assertEqual((ra["status"], ra["learned"]), ("danger", "full"), "Защитник нашёл — учимся в полную силу")
        rb = await self.check("101", "фото_с_дачи.scr")
        self.assertTrue(any("уже попадался" in x["text"] for x in rb["reasons"]), rb["reasons"])
        self.assertIn("R:" + ra["key"], rb["evidence"])
        seen = next(row for row in rb["origin"] if row["label"] == "Уже присылали")
        self.assertIn("Макс", seen["value"])
        self.assertNotIn("content", rb)
        self.assertNotIn("ofound", rb)

    async def test_false_alarm_rolls_back_dependents(self) -> None:
        a = T._fake_pe("Google\\Chrome\\User Data\\Default\\Login" + " Data", "Local State", "Crypt" + "UnprotectData",
                       "Telegram Desktop\\" + "tdata", BOT + "/sendDocument")
        ra = await self.check("101", "a_tool.exe", a)
        self.assertEqual((ra["status"], ra["learned"]), ("danger", "weak"))
        rb = await self.check("103", "b_tool.exe", T._fake_pe("hello", BOT + "/getMe"))
        self.assertEqual(rb["status"], "danger", "опасен из-за того же бота")
        await self.engine.file_check_mark(ra["key"], "safe")
        self.assertEqual(self.engine.file_check_get(ra["key"])["status"], "ok")
        self.assertEqual(self.engine.file_check_get(rb["key"])["status"], "warn", "выросшее из ложной тревоги снято")
        await self.engine.file_check_mark(ra["key"], "")
        self.assertEqual(self.engine.file_check_get(ra["key"])["status"], "danger", "отметку можно отменить")

    async def test_virus_mark_teaches_and_raises_others(self) -> None:
        rb = await self.check("103", "b_tool.exe", T._fake_pe("hello", BOT + "/getMe"))
        self.assertEqual(rb["status"], "warn")
        ra = await self.check("101", "c_tool.exe", T._fake_pe("tool", BOT + "/sendMessage"))
        await self.engine.file_check_mark(ra["key"], "bad")
        self.assertEqual(self.engine.file_check_get(ra["key"])["status"], "danger")
        self.assertEqual(self.engine.file_check_get(rb["key"])["status"], "danger", "тот же бот — теперь известен")

    async def test_hard_blocks_false_alarm(self) -> None:
        data = T._fake_pe("hello hard")
        self.engine.threats.add_samples([{"sha256": hashlib.sha256(data).hexdigest(), "family": "Lumma Stealer"}],
                                        "malwarebazaar")
        r = await self.check("102", "setup2.exe", data)
        self.assertEqual((r["status"], r["hard"]), ("danger", True))
        self.assertEqual(r["kind"], "stealer")
        with self.assertRaises(T.config.UserError):
            await self.engine.file_check_mark(r["key"], "safe")

    async def test_sync_then_retro_alert_once(self) -> None:
        data = T._fake_pe("hello retro")
        r = await self.check("102", "update.exe", data)
        self.assertNotEqual(r["status"], "danger")
        self.engine.feeds = FakeFeeds([{"sha256": hashlib.sha256(data).hexdigest(), "family": "Lumma Stealer",
                                        "first_seen": int(time.time())}])
        self.engine.settings.update({"abuse_key": "KEY123"})
        self.drain()
        await self.engine.learn_sync()
        self.assertEqual(self.engine.file_check_get(r["key"])["status"], "danger", "задним числом")
        events = self.drain()
        notes = [e for e in events if e["type"] == "notify" and "оказался вирусом" in e.get("title", "") + e.get("body", "")]
        self.assertEqual(len(notes), 1)
        self.assertTrue(any(e["type"] == "filecheck" and (e.get("badge") or {}).get("status") == "danger" for e in events))
        await self.engine._fc_recheck(None, lower=False)
        self.assertFalse([e for e in self.drain() if e["type"] == "notify"], "второй раз не уведомляет")

    async def test_sync_needs_key_and_waits_an_hour(self) -> None:
        fake = self.engine.feeds = FakeFeeds()
        self.engine.settings.update({"abuse_key": ""})
        with self.assertRaises(T.config.UserError):
            await self.engine.learn_sync()
        self.assertFalse(self.engine.learn_summary()["has_key"])
        self.engine.settings.update({"abuse_key": "KEY123"})
        await self.engine.learn_sync()
        res = await self.engine.learn_sync()
        self.assertTrue(res.get("skipped"))
        self.assertEqual(fake.calls, 1, "чаще раза в час не скачиваем")
        s = self.engine.learn_summary()
        self.assertTrue(s["has_key"])
        self.assertTrue(s["sources"]["malwarebazaar"]["ok"])
        self.assertNotIn("KEY123", json.dumps(s, ensure_ascii=False), "ключ наружу не отдаётся")

    async def test_minus_rep_checks_everywhere_and_notifies_warn(self) -> None:
        self.engine.settings.update({"filecheck_where": "private"})
        self.engine.threats.set_rep("u:201", "user", "Ирина Петровна", -1)
        m = self.add_file("-1004", "setup.exe", T._fake_pe("hello minus"), who="Ирина Петровна")
        self.drain()
        await self.engine._on_message({"chat_id": "-1004", "name": "Работа", "kind": "group"}, dict(m))
        events = []
        for _ in range(250):
            await asyncio.sleep(0.02)
            events += self.drain()
            if any(e["type"] == "notify" for e in events):
                break
        r = self.engine.fchecks.get(f"tg:-1004:{m['id']}")
        self.assertIsNotNone(r, "проверен, хотя группы проверять не просили")
        self.assertEqual(r["status"], "warn")
        self.assertTrue(any(e["type"] == "notify" and "−реп" in e.get("title", "") for e in events))

    async def test_plus_rep_softens_and_rep_set_rechecks(self) -> None:
        self.engine.threats.set_rep("u:102", "user", "Макс", 1)
        r = await self.check("102", "setup.exe", T._fake_pe("hello plus"))
        self.assertEqual(r["status"], "ok")
        self.assertIn("от своего", r["title"])
        row = next(x for x in r["origin"] if x["label"] == "Прислал")
        self.assertEqual((row["entity"], row["rep"]), ("u:102", 1))
        await self.engine.rep_set("u:102", "user", "Макс", -1)
        again = self.engine.file_check_get(r["key"])
        self.assertEqual(again["status"], "warn")
        self.assertEqual(next(x for x in again["origin"] if x["label"] == "Прислал")["rep"], -1)
        with self.assertRaises(T.config.UserError):
            await self.engine.rep_set("кто угодно", "user", "x", 1)

    async def test_hidden_forward_has_no_rep(self) -> None:
        r = await self.check("102", "notes.txt", "просто текст".encode(), fwd=True,
                             fwd_from={"name": "скрытый отправитель"})
        row = next(x for x in r["origin"] if x["label"] == "Переслано из")
        self.assertFalse(row.get("entity"))

    async def test_summary_forget_and_reset(self) -> None:
        base = self.engine.learn_summary()["counts"]["learned"]  # в демо уже есть выученное «из прошлого»
        r = await self.check("102", "фото_с_дачи.scr")
        r2 = await self.check("101", "a_tool.exe", _stealer())
        s = self.engine.learn_summary()
        self.assertEqual(s["counts"]["learned"], base + 2)
        self.assertLessEqual({r["key"], r2["key"]}, {x["key"] for x in s["learned"]})
        await self.engine.learn_forget(r2["key"])
        self.assertEqual(self.engine.learn_summary()["counts"]["learned"], base + 1)
        await self.engine._fc_recheck(None, lower=True)
        self.assertEqual(self.engine.learn_summary()["counts"]["learned"], base + 1, "забытое само не возвращается")
        await self.engine.learn_reset()
        await self.engine._fc_recheck(None, lower=True)
        self.assertEqual(self.engine.learn_summary()["counts"]["learned"], 0, "сброшенное само не возвращается")
        self.assertEqual(self.engine.file_check_get(r["key"])["status"], "danger", "сам файл по-прежнему опасен")


class DemoLearning(T.EngineCase):
    """Демо-режим: «Чему научился» не пустой, базы обновляются без сети."""

    async def test_demo_seeds_learning(self) -> None:
        s = self.engine.learn_summary()
        self.assertGreater(s["counts"]["samples"], 1000)
        self.assertTrue(s["has_key"], "в демо ключ не нужен")
        self.assertTrue(s["learned"])
        self.assertEqual([x["value"] for x in s["rep"]], [-1])
        self.assertTrue(s["sources"]["malwarebazaar"].get("ok"))
        self.assertIn("rep", self.engine.state()["learn"])
        before = s["counts"]["samples"]
        r = await self.engine.learn_sync()
        self.assertFalse(r.get("skipped"))
        self.assertGreater(r["counts"]["samples"], before)

    async def test_demo_cheat_channel_has_rep_buttons(self) -> None:
        msgs = self.engine.tg._chats["-1005"]["msgs"]
        m = next(x for x in msgs if x.get("media") == "file")
        r = await self.engine.file_check("-1005", m["id"])
        row = next(x for x in r["origin"] if x["label"] == "Переслано из")
        self.assertEqual((row["entity"], row["rep"]), ("c:777", -1))
        self.assertTrue(any("−реп" in x["text"] for x in r["reasons"]))


class ReviewFixes(unittest.TestCase):
    """Найдено проверкой всей ветки: ложная тревога не размножается, испорченная база не мешает запуску, разбор строже."""

    def setUp(self) -> None:
        import shutil
        import tempfile
        from pathlib import Path
        from yukogram import learning, threatdb
        self.threatdb = threatdb
        self.dir = Path(tempfile.mkdtemp(prefix="yukogram-fix-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.db = threatdb.ThreatDB(self.dir / "threats.db")
        self.addCleanup(self.db.close)
        self.L = learning.Learner(self.db)

    def report(self, key: str = "tg:102:1", name: str = "фото.scr") -> dict:
        return {"key": key, "name": name, "kind": "stealer", "t": int(time.time()), "chat": "Макс"}

    def test_toolchain_addresses_are_not_learned(self) -> None:
        common = {"urls": ["http://nsis.sf.net/NSIS_Error", "https://aka.ms/dotnet-core-applaunch?missing_runtime=true",
                           "https://www.youtube.com/watch?v=x", "http://tempuri.org/IService"],
                  "hosts": ["nsis.sf.net", "aka.ms", "www.youtube.com", "tempuri.org", "127.0.0.1", "10.0.0.7"],
                  "ipports": ["127.0.0.1:8080", "192.168.1.5:443", "8.8.8.8:53", "224.0.0.251:5353"]}
        self.L.teach(self.report(), {"iocs": {**common, "ipports": common["ipports"] + ["45.12.33.1:7777"]}}, "full",
                     {}, {})
        learned = [x for x in self.L.match({"iocs": common}, {}, {}, {}, "k2", []) if x["src"] == "learned"]
        self.assertEqual(learned, [], "адреса, которые есть в обычных программах, анализатор не учит")
        hit = [x for x in self.L.match({"iocs": {"ipports": ["45.12.33.1:7777"]}}, {}, {}, {}, "k3", [])
               if x["src"] == "learned"]
        self.assertEqual((hit[0]["level"], hit[0]["w"]), ("danger", 60), "публичный адрес сервера — учит")

    def test_weak_sources_do_not_stack(self) -> None:
        facts = {"sha256": "ab" * 32, "name": "фото.jpg", "size": 12345, "iocs": {"bots": ["123456789:AAH"]}}
        self.L.teach(self.report(name="фото.jpg"), facts, "weak", {}, {})
        self.L.teach(self.report("tg:103:1", "фото.jpg"), facts, "weak", {}, {})
        found = [x for x in self.L.match(facts, {}, {}, {}, "k2", []) if x["src"] == "learned"]
        self.assertLessEqual(sum(f["w"] for f in found), 54, "слабое выученное само не доводит до «опасно»")
        self.assertEqual(len({f["ev"] for f in found}), len(found), "от одного источника — одна примета")
        photo = fc.inspect("фото.jpg", b"\xff\xd8\xff\xe0" + _rand(9, 12340))
        self.assertEqual(fc.verdict(photo, None, found)["status"], "warn")

    def test_corrupt_database_still_starts(self) -> None:
        p = self.dir / "bad.db"
        p.write_bytes(b"not a database " * 64)
        db = self.threatdb.ThreatDB(p)
        self.addCleanup(db.close)
        self.assertEqual(db.counts()["samples"], 0)
        db.learn("k", [("bot", "1:x")], "full", {})
        self.assertEqual(db.counts()["learned"], 1)
        self.assertTrue((self.dir / "bad.db.bad").exists(), "испорченный файл отложен в сторону")

    def test_defender_prefers_real_threat_over_hacktool(self) -> None:
        self.assertEqual(fc.pick_threat(["HackTool:Win32/Keygen", "Trojan:Win32/Wacatac.B!ml"]), "Trojan:Win32/Wacatac.B!ml")
        self.assertEqual(fc.pick_threat(["HackTool:Win32/Keygen"]), "HackTool:Win32/Keygen")
        self.assertEqual(fc.pick_threat([]), "угроза")

    def test_plus_rep_softens_archive_with_program(self) -> None:
        z = T._zip({"Setup.exe": T._fake_pe("hello")})
        self.assertEqual(_check("игра.zip", z)["status"], "warn")
        r = _check("игра.zip", z, trust=1)
        self.assertEqual(r["status"], "ok")
        self.assertIn("от своего", r["title"])

    def test_feeds_comma_space_csv_and_junk(self) -> None:
        import gzip
        import http.client
        from yukogram import feeds
        spaced = MB_CSV.replace('","', '", "')
        self.assertEqual(len(feeds.malwarebazaar("K", fetch=lambda url, data=None, headers=None: spaced.encode())), 2)
        for body in (b"", b"Unauthorized", b'{"error": "nope"}'):
            with self.assertRaises(feeds.FeedError) as cm:
                feeds.malwarebazaar("K", fetch=lambda url, data=None, headers=None, b=body: b)
            self.assertEqual(cm.exception.kind, "format", body)
        broken = gzip.compress(MB_CSV.encode())[:40]
        with self.assertRaises(feeds.FeedError):
            feeds.malwarebazaar("K", fetch=lambda url, data=None, headers=None: broken)

        def cut(url, data=None, headers=None):
            raise http.client.IncompleteRead(b"x")

        with self.assertRaises(feeds.FeedError) as cm:
            feeds.urlhaus("K", fetch=cut)
        self.assertEqual(cm.exception.kind, "net")


class ReviewFixesInChats(ChatFilesCase):
    """То же в настоящей проверке файлов: копии, «Проверить заново», своя отметка, файлы с компьютера, сбой источника."""

    def stealer_with_bot(self) -> bytes:
        return T._fake_pe("Google\\Chrome\\User Data\\Default\\Login" + " Data", "Local State", "Crypt" + "UnprotectData",
                          "Telegram Desktop\\" + "tdata", BOT + "/sendDocument")

    async def test_false_alarm_on_second_copy_lowers_dependents(self) -> None:
        a = self.stealer_with_bot()
        r1 = await self.check("101", "a_tool.exe", a)
        r2 = await self.check("103", "a_tool.exe", a)
        rb = await self.check("102", "b_tool.exe", T._fake_pe("hello", BOT + "/getMe"))
        self.assertEqual(rb["status"], "danger")
        await self.engine.file_check_mark(r2["key"], "safe")
        self.assertEqual(self.engine.file_check_get(r1["key"])["status"], "ok", "отметка — на все копии")
        self.assertEqual(self.engine.file_check_get(rb["key"])["status"], "warn", "выросшее из копий снято")

    async def test_forced_recheck_then_false_alarm_lowers_dependents(self) -> None:
        ra = await self.check("101", "a_tool.exe", self.stealer_with_bot())
        rb = await self.check("103", "b_tool.exe", T._fake_pe("hello", BOT + "/getMe"))
        self.assertEqual(rb["status"], "danger")
        await self.engine.file_check("101", ra["mid"], force=True)
        await self.engine.file_check_mark(ra["key"], "safe")
        self.assertEqual(self.engine.file_check_get(rb["key"])["status"], "warn")

    async def test_virus_mark_does_not_notify_about_itself(self) -> None:
        r = await self.check("102", "c_tool.exe", T._fake_pe("tool", BOT + "/sendMessage"))
        self.drain()
        await self.engine.file_check_mark(r["key"], "bad")
        self.assertEqual([e for e in self.drain() if e["type"] == "notify"], [], "о своей же отметке не уведомляем")

    async def test_local_check_judges_off_the_event_loop(self) -> None:
        import threading
        seen = []
        orig = self.engine._fc_judge

        def spy(r, *a, **kw):
            seen.append(threading.current_thread() is threading.main_thread())
            return orig(r, *a, **kw)

        self.engine._fc_judge = spy
        await self.engine.file_check_bytes("a.exe", T._fake_pe("hello local"))
        self.assertEqual(seen, [False], "разбор файла с компьютера — не в потоке интерфейса")

    async def test_sync_survives_unexpected_error_in_one_source(self) -> None:
        class Boom(FakeFeeds):
            def threatfox(self, key, days, fetch=None):
                raise RuntimeError("boom")

        self.engine.feeds = Boom([{"sha256": "cd" * 32, "family": "Vidar"}])
        self.engine.settings.update({"abuse_key": "KEY123"})
        with self.assertLogs("yukogram", level="ERROR"):
            s = await self.engine.learn_sync()
        self.assertTrue(s["sources"]["malwarebazaar"]["ok"])
        self.assertFalse(s["sources"]["threatfox"]["ok"])
        self.assertTrue(s["sources"]["urlhaus"]["ok"])


if __name__ == "__main__":
    unittest.main()
