"""Защита (Yukogram 2.3.0): проверка ссылок без сети.

Запуск из корня репозитория:  python -m unittest discover -s tests -p test_protect.py -v
"""
from __future__ import annotations

import time
import unittest

import test_safety as T  # noqa: F401 — пути к app/ и временная папка данных, до импорта yukogram

from yukogram import links  # noqa: E402


class FakeDB:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.asked = []

    def ioc_hits(self, urls=(), hosts=(), ipports=(), since=0):
        self.asked.append((list(urls), list(hosts), list(ipports)))
        return [r for r in self.rows if r["value"] in set(urls) | set(hosts) | set(ipports)]


class LinksTest(unittest.TestCase):
    def level(self, url, shown=""):
        return links.check(url, shown)["level"]

    def test_official_and_subdomains_are_clean(self):
        for u in ("https://t.me/x", "https://web.telegram.org", "https://www.ozon.ru/a", "https://госуслуги.рф/x",
                  "https://xn--c1aapkosapc.xn--p1ai/", "https://telegram.org/dl/setup.png"):
            self.assertEqual(self.level(u), "", u)

    def test_lookalikes(self):
        for u in ("https://telegrarn.org", "https://teleqram.com", "https://steamcommunlty.com",
                  "https://avito-dostavka.ru", "https://telegram.org.verify-login.site", "https://ok.ru.login.site",
                  "https://tinkoff-bonus.ru", "https://sberbank-login.xyz"):
            r = links.check(u)
            self.assertEqual(r["level"], "danger", u)
            self.assertTrue(r["why"] and r["rule"], u)

    def test_ordinary_sites_are_not_flagged(self):
        for u in ("https://example.com/a", "https://mail-server.ru", "https://okna.ru", "https://vkusno.ru",
                  "https://apply.com", "https://yandexcloud.net/x",
                  "https://amazonaws.com", "https://bucket.s3.amazonaws.com/f", "https://googleapis.com",
                  "https://fonts.googleapis.com/css", "https://lh3.googleusercontent.com/a", "https://fonts.gstatic.com",
                  "https://googletagmanager.com/gtm.js", "https://google-analytics.com", "https://user.github.io",
                  "https://microsoftonline.com", "https://login.microsoftonline.com", "https://cdninstagram.com",
                  "https://paypalobjects.com", "https://youtube-nocookie.com", "https://i.ytimg.com", "https://facebook.net",
                  "https://static.xx.fbcdn.net", "https://ozon.travel", "https://live-stream.ru", "https://кофе.рф", "ftp://x.ru", "https://ya.cc"):
            self.assertIn(self.level(u), ("", "info"), u)

    def test_user_hosting_is_not_official(self):
        for u in ("https://paypal-login.github.io", "https://avito-dostavka.github.io", "https://steam-gift.windows.net",
                  "https://telegram-gift.s3.amazonaws.com/x.exe", "https://paypal-login.pages.dev"):
            self.assertEqual(self.level(u), "danger", u)
        for u in ("https://x.blob.core.windows.net/a.apk", "http://amazonaws.com/a.exe", "https://github.com/a.exe",
                  "https://telegram.org/dl/setup.exe", "https://steamdb.github.io/x"):
            self.assertEqual(self.level(u), "warn", u)
        for u in ("https://my-blog.github.io", "https://github.io", "https://bucket.s3.amazonaws.com/f.png",
                  "https://sites.google.com/view/x", "https://github.com/a/b"):
            self.assertEqual(self.level(u), "", u)

    def test_cyrillic_domains(self):
        self.assertEqual(self.level("https://госуслуги.рф"), "")
        r = links.check("https://g\u043esuslugi.ru")  # кириллическая «о»
        self.assertEqual(r["level"], "danger")
        self.assertEqual(r["rule"], "mixed")
        self.assertEqual(self.level("https://\u043e\u0437\u043e\u043d.\u0440\u0444"), "")  # полностью кириллица — не повод

    def test_tricks(self):
        self.assertEqual(self.level("http://telegram.org@evil.site"), "danger")
        r = links.check("https://telegrarn.org", shown="telegram.org")
        self.assertEqual(r["level"], "danger")
        self.assertTrue(r["why"].startswith("подписано telegram.org"))
        self.assertEqual(self.level("http://1.2.3.4/a"), "warn")
        self.assertEqual(self.level("https://x.ru/setup.exe"), "warn")
        self.assertEqual(self.level("https://clck.ru/abc"), "info")

    def test_shown_that_matches_is_fine(self):
        self.assertEqual(self.level("https://www.ozon.ru/a", shown="ozon.ru/a"), "")
        self.assertEqual(self.level("https://example.com/a", shown="Нажми сюда"), "")
        self.assertEqual(self.level("https://example.com/a", shown="report.pdf"), "")
        self.assertEqual(self.level("https://t.me/x", shown="telegram.org"), "")

    def test_never_raises(self):
        for u in ("", "   ", "mailto:a@b.ru", "tg://resolve?domain=x", "garbage", "http://", "https://[::1", "https://a:b",
                  "http://exa mple.com", None, 5, "https://" + "a." * 300 + "ru"):
            r = links.check(u)
            self.assertIn(r["level"], ("", "info", "warn", "danger"))
        for u in ("", "mailto:a@b.ru", "tg://x", "garbage"):
            self.assertEqual(links.check(u)["level"], "")

    def test_site_of(self):
        self.assertEqual(links.site_of("a.b.example.com"), "example.com")
        self.assertEqual(links.site_of("shop.example.co.uk"), "example.co.uk")
        self.assertEqual(links.site_of("x.spb.ru"), "x.spb.ru")
        self.assertEqual(links.site_of("example.com"), "example.com")
        self.assertEqual(links.site_of("localhost"), "localhost")

    def test_base_hit(self):
        db = FakeDB([{"value": "https://evil.example/pay", "kind": "url", "family": "RedLine", "source": "urlhaus"}])
        r = links.check("https://Evil.example/pay/", db=db)
        self.assertEqual(r["level"], "danger")
        self.assertIn("RedLine", r["why"])
        self.assertEqual(r["rule"], "db")
        # общие сервисы по сайту не ищем, только целиком
        db = FakeDB()
        links.check("https://github.com/a/b", db=db)
        self.assertEqual(db.asked[0][1], [])
        self.assertEqual(db.asked[0][0], ["https://github.com/a/b"])
        # голый IP ищем и как IP:порт
        db = FakeDB([{"value": "1.2.3.4:8080", "kind": "ipport", "family": "", "source": "threatfox"}])
        self.assertEqual(links.check("http://1.2.3.4:8080/x", db=db)["level"], "danger")

    def test_broken_db_is_ignored(self):
        class Boom:
            def ioc_hits(self, **kw):
                raise RuntimeError("no db")
        self.assertEqual(links.check("https://example.com", db=Boom())["level"], "")

    def test_cap(self):
        many = [{"url": f"https://site{i}.example.com/x"} for i in range(300)]
        t = time.perf_counter()
        out = links.check_message(many)
        self.assertLess(time.perf_counter() - t, 0.5)
        self.assertEqual(len(out), 300)
        self.assertEqual([o["url"] for o in out], [m["url"] for m in many])
        self.assertTrue(all("level" in o["verdict"] for o in out))
        self.assertFalse(any(o["verdict"].get("unchecked") for o in out[:30]))
        for o in out[30:]:
            self.assertEqual(o["verdict"]["level"], "")
            self.assertIs(o["verdict"]["unchecked"], True)
        self.assertNotIn("verdict", many[0])  # входной список не портим

    def test_cap_does_not_lose_links_and_reuses_duplicates(self):
        db = FakeDB()
        rows = [{"url": "https://telegrarn.org"}] * 3 + [{"url": f"https://s{i}.example.com"} for i in range(4)]
        out = links.check_message(rows, db=db, cap=2)
        self.assertEqual(len(out), 7)
        self.assertEqual([o["verdict"]["level"] for o in out[:3]], ["danger"] * 3)
        self.assertFalse(any(o["verdict"].get("unchecked") for o in out[:4]))
        self.assertTrue(all(o["verdict"].get("unchecked") for o in out[4:]))
        self.assertEqual(len(db.asked), 2)  # дальше базу не спрашиваем

    def test_brand_word_alone_is_only_a_warning(self):
        for u in ("https://steamdb.info", "https://telegramchannels.net"):
            r = links.check(u)
            self.assertEqual(r["level"], "warn", u)
            self.assertEqual(r["rule"], "brand", u)
        self.assertIn("«steam»", links.check("https://steamdb.info")["why"])
        for u in ("https://avito-dostavka.ru", "https://telegram.org.verify-login.site", "https://steam-gift.com",
                  "https://sberbankonline-login.ru"):
            self.assertEqual(links.check(u)["level"], "danger", u)

    def test_check_message_dedupes_and_uses_shown(self):
        out = links.check_message([{"url": "https://telegrarn.org", "shown": "telegram.org"},
                                   {"url": "https://telegrarn.org", "shown": "telegram.org"},
                                   {"url": "https://t.me/x"}], cap=5)
        self.assertEqual(len(out), 3)
        self.assertEqual(out[0]["verdict"]["rule"], "shown")
        self.assertEqual(out[1]["verdict"], out[0]["verdict"])


if __name__ == "__main__":
    unittest.main()
