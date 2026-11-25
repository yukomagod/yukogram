"""Ложные тревоги анализатора файлов (Yukogram 2.2.2): свой Yukogram.exe — не «троян».

Запуск из корня репозитория:  python -m unittest discover -s tests -v
"""
from __future__ import annotations

import struct
import unittest

import test_safety as T  # noqa: F401 — пути к app/ и временная папка данных, до импорта yukogram

from yukogram import filecheck as fc  # noqa: E402


def _pe_sections(sections: list[tuple[bytes, bytes]]) -> bytes:
    """Программа Windows (PE32+) из секций (имя, содержимое)."""
    hdr = bytearray(0x400)
    hdr[0:2] = b"MZ"
    struct.pack_into("<I", hdr, 0x3C, 0x80)
    hdr[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", hdr, 0x84, 0x8664, len(sections), 0, 0, 0, 0xF0, 0x22)
    opt = 0x98
    struct.pack_into("<H", hdr, opt, 0x20B)
    struct.pack_into("<H", hdr, opt + 68, 2)
    struct.pack_into("<I", hdr, opt + 108, 16)
    raw, ptr, va = b"", 0x400, 0x1000
    for i, (name, body) in enumerate(sections):
        body = body + b"\0" * (-len(body) % 0x200)
        sec = opt + 0xF0 + 40 * i
        hdr[sec:sec + 8] = name.ljust(8, b"\0")
        struct.pack_into("<IIII", hdr, sec + 8, len(body), va, len(body), ptr)
        raw += body
        ptr += len(body)
        va += (len(body) + 0xFFF) & ~0xFFF
    return bytes(hdr) + raw


def _version(company: str, original: str) -> bytes:
    def pair(k, v):
        return k.encode("utf-16-le") + b"\0\0" + v.encode("utf-16-le") + b"\0\0"
    return "VS_VERSION_INFO".encode("utf-16-le") + b"\0\0" + pair("CompanyName", company) + \
        pair("OriginalFilename", original) + pair("FileDescription", company + " app")


def _yukogram_like_exe() -> bytes:
    """Как наш Yukogram.exe: Go, внутри — библиотека Microsoft со своими сведениями о версии, DPAPI в таблице
    функций Windows, адрес 127.0.0.1; настоящие сведения о версии — в ресурсах программы."""
    text = (b"Go build ID: \"abc\"\0runtime.main\0" b"HandleCreateWellKnownSidMakeSelfRelativeSDCertGetNameStringW"
            b"CryptUnprotectDataPFXImportCertStore\0" b"http://127.0.0.1:8765/api/state\0")
    data = b"\0" * 64 + _version("Microsoft Corporation", "WebView2Loader.dll")
    rsrc = _version("Yukogram", "Yukogram.exe")
    return _pe_sections([(b".text", text), (b".data", data), (b".rsrc", rsrc)])


CLEAN = [{"engine": "defender", "title": "Защитник Windows", "status": "clean"},
         {"engine": "signature", "title": "Подпись", "status": "none"}]


class OwnProgramIsNotATrojan(unittest.TestCase):
    def test_version_info_comes_from_own_resources(self) -> None:
        facts = fc.inspect("Yukogram.exe", _yukogram_like_exe())["facts"]
        self.assertEqual(facts.get("company"), "Yukogram", "сведения о версии — из ресурсов самой программы")
        self.assertEqual(facts.get("original"), "Yukogram.exe")

    def test_dpapi_alone_is_not_a_stealer(self) -> None:
        rep = fc.inspect("tool.exe", T._fake_pe("CertGetNameStringW" + "Crypt" + "UnprotectData" + "PFXImportCertStore"))
        self.assertFalse(any(f["kind"] == "stealer" for f in rep["findings"]),
                         "DPAPI само по себе — так программы берегут и свои пароли")
        rep = fc.inspect("x.exe", T._fake_pe("Crypt" + "UnprotectData", "Google\\Chrome\\User Data\\Default\\Login" + " Data",
                                            "Local State"))
        self.assertTrue(any("DPAPI" in f["text"] and f["kind"] == "stealer" for f in rep["findings"]),
                        "вместе с паролями браузеров — стиллер")

    def test_local_addresses_are_not_shady(self) -> None:
        found, _ = fc.scan_strings("http://127.0.0.1:8765/api http://192.168.1.2/x http://10.0.0.5:8080/")
        self.assertFalse(any("голые IP" in f["text"] for f in found), "адреса внутри компьютера и домашней сети")
        found, _ = fc.scan_strings("http://45.12.33.1/gate.php")
        self.assertTrue(any("голые IP" in f["text"] for f in found))

    def test_yukogram_like_exe_is_caution_not_trojan(self) -> None:
        v = fc.verdict(fc.inspect("Yukogram.exe", _yukogram_like_exe()), CLEAN)
        self.assertEqual(v["status"], "warn", v["reasons"])
        self.assertEqual(v["title"], "Осторожно: программа")
        self.assertFalse(any("выдаёт себя" in r["text"] for r in v["reasons"]))


if __name__ == "__main__":
    unittest.main()
