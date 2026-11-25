"""Сертификаты для HTTPS (Yukogram 2.2.3): программа знает корневые сертификаты сама, а не только те, что есть в Windows.

Windows кладёт корневой сертификат в своё хранилище, только когда он ей понадобился, а Python видит лишь уже
положенные. Из-за этого не скачивалась база URLhaus: у urlhaus-api.abuse.ch сертификат SwissSign.

Запуск из корня репозитория:  python -m unittest discover -s tests -v
"""
from __future__ import annotations

import unittest
from pathlib import Path

import test_safety as T  # пути к app/ и app/lib, временная папка данных — до импорта yukogram

import certifi  # noqa: E402
from yukogram import llm  # noqa: E402

SWISSSIGN = "SwissSign RSA TLS Root CA 2022 - 1"  # корень сертификата urlhaus-api.abuse.ch


class BundledRoots(unittest.TestCase):
    def test_certifi_ships_with_the_program(self) -> None:
        self.assertEqual(Path(certifi.__file__).resolve().parent.parent, (T.ROOT / "app" / "lib").resolve(),
                         "certifi — из app/lib, а не из Python на компьютере")
        self.assertIn(SWISSSIGN, Path(certifi.where()).read_text(encoding="utf-8"))

    def test_https_context_trusts_bundled_roots(self) -> None:
        names = {dict(rdn[0] for rdn in c["subject"]).get("commonName") for c in llm._CTX.get_ca_certs()}
        self.assertIn(SWISSSIGN, names, "без него не открывается urlhaus-api.abuse.ch")


if __name__ == "__main__":
    unittest.main()
