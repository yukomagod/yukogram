"""Выбор чатов для удалённых сообщений (Yukogram 2.2.1): где сохранять удалённые и правки, фото, уведомлять ли.

Запуск из корня репозитория:  python -m unittest discover -s tests -v
"""
from __future__ import annotations

import asyncio
import shutil
import tempfile
import unittest
from pathlib import Path

import test_safety as T  # noqa: F401 — пути к app/ и временная папка данных, до импорта yukogram

from yukogram import config  # noqa: E402
from yukogram.archive import Archive  # noqa: E402


class ChatFields(unittest.TestCase):
    """Поля чата и стирание сохранённого одного чата."""

    def test_chat_fields_saved_and_validated(self) -> None:
        T.clean_data()
        chats = config.Chats()
        self.assertEqual(chats.get("102")["keep_deleted"], "", "по умолчанию — как везде")
        chats.set("102", keep_deleted="off", keep_photos="on", notify_deleted="on")
        cfg = config.Chats().get("102")
        self.assertEqual((cfg["keep_deleted"], cfg["keep_photos"], cfg["notify_deleted"]), ("off", "on", "on"))
        chats.set("102", keep_deleted="")
        self.assertEqual(config.Chats().get("102")["keep_deleted"], "")
        with self.assertRaises(config.UserError):
            chats.set("102", keep_photos="maybe")
        self.assertEqual(config.Chats().get("102")["mode"], "off", "остальные настройки чата не тронуты")

    def test_clear_chat_only_that_chat(self) -> None:
        d = Path(tempfile.mkdtemp(prefix="yukogram-arch-"))
        self.addCleanup(shutil.rmtree, d, True)
        a = Archive(d / "archive.db", d / "media")
        self.addCleanup(a.close)
        a.add("555", [{"id": 1, "t": 1, "text": "раз"}, {"id": 2, "t": 1, "text": "два"}])
        a.add("777", [{"id": 1, "t": 1, "text": "другой чат"}])
        self.assertTrue(a.set_photo("555", 2, "image/png", b"\x89PNG" + b"0" * 64))
        self.assertEqual(a.clear_chat("555"), 2)
        self.assertIsNone(a.get("555", 1))
        self.assertIsNotNone(a.get("777", 1), "другие чаты не тронуты")
        self.assertEqual(list((d / "media").glob("555_*")), [], "и фото стёрты")


class ChatChoicesInEngine(T.EngineCase):
    """Решение по чатам в настоящей работе (демо-чаты)."""

    async def msg(self, cid: str, text: str, **kw) -> int:
        await self.engine.tg.simulate(cid, text, **kw)
        return self.engine.tg._next

    async def test_chat_off_not_saved(self) -> None:
        self.engine.chat_config("102", {"keep_deleted": "off"})
        m2 = await self.msg("102", "в этом чате не сохраняем")
        self.assertIsNone(self.engine.archive.get("102", m2))
        m1 = await self.msg("101", "а тут сохраняем")
        self.assertIsNotNone(self.engine.archive.get("101", m1))

    async def test_only_selected(self) -> None:
        self.engine.settings.update({"archive_mode": "only"})
        self.engine.chat_config("101", {"keep_deleted": "on"})
        m1 = await self.msg("101", "сохраняем")
        m2 = await self.msg("102", "не сохраняем")
        self.assertIsNotNone(self.engine.archive.get("101", m1))
        self.assertIsNone(self.engine.archive.get("102", m2))

    async def test_edits_and_deletes_follow_choice(self) -> None:
        self.engine.chat_config("102", {"keep_deleted": "off"})
        mid = await self.msg("102", "привет")
        self.drain()
        await self.engine.tg.simulate_edit("102", mid, "привет!")
        await self.engine.tg.simulate_delete("102", [mid])
        self.assertEqual([e for e in self.drain() if e["type"] in ("edited", "deleted")], [])

    async def test_notify_per_chat(self) -> None:
        self.engine.settings.update({"notify_deleted": False})
        self.engine.chat_config("102", {"notify_deleted": "on"})
        mid = await self.msg("102", "удалю")
        self.drain()
        await self.engine.tg.simulate_delete("102", [mid])  # как в личке: чат Telegram не называет
        self.assertTrue(any(e["type"] == "notify" and "удалено" in e.get("title", "") for e in self.drain()))
        self.engine.settings.update({"notify_deleted": True})
        self.engine.chat_config("101", {"notify_deleted": "off"})
        mid = await self.msg("101", "и это удалю")
        self.drain()
        await self.engine.tg.simulate_delete("101", [mid])
        events = self.drain()
        self.assertTrue(any(e["type"] == "deleted" for e in events), "удалённое видно")
        self.assertFalse(any(e["type"] == "notify" for e in events), "но без уведомления")

    async def test_photos_per_chat(self) -> None:
        self.engine.chat_config("-1004", {"keep_photos": "on"})
        gid = await self.msg("-1004", "фото в группе", media="photo")
        self.assertTrue(await T.until(lambda: (self.engine.archive.get("-1004", gid) or {}).get("photo")),
                        "в группе — тоже, раз включили")
        self.engine.chat_config("102", {"keep_photos": "off"})
        pid = await self.msg("102", "фото в личке", media="photo")
        await asyncio.sleep(0.3)
        self.assertFalse((self.engine.archive.get("102", pid) or {}).get("photo"))
        self.engine.settings.update({"archive_mode": "only"})
        self.engine.chat_config("101", {"keep_photos": "on"})
        aid = await self.msg("101", "фото", media="photo")
        await asyncio.sleep(0.3)
        self.assertIsNone(self.engine.archive.get("101", aid), "без сохранения сообщений чата фото не сохраняются")

    async def test_state_lists_chat_choices(self) -> None:
        self.engine.chat_config("102", {"keep_deleted": "off"})
        rows = self.engine.state()["archive_chats"]
        self.assertEqual([(r["id"], r["keep_deleted"]) for r in rows], [("102", "off")])
        self.assertEqual(rows[0]["name"], "Макс")

    async def test_notify_needs_saving(self) -> None:
        self.engine.settings.update({"notify_deleted": True, "archive_mode": "only"})
        self.assertFalse(self.engine._keeps("102", "notify"), "без сохранения удаление не заметить — и не уведомить")
        self.engine.chat_config("102", {"keep_deleted": "on"})
        self.assertTrue(self.engine._keeps("102", "notify"))
        self.engine.settings.update({"archive_on": False})
        self.assertFalse(self.engine._keeps("102", "notify"))

    async def test_turning_off_keeps_what_was_saved(self) -> None:
        mid = await self.msg("102", "было")
        await self.engine.tg.simulate_edit("102", mid, "стало")
        self.engine.settings.update({"notify_deleted": True})
        self.engine.chat_config("102", {"keep_deleted": "off"})
        got = self.engine._archive("102", [{"id": mid, "t": 1, "text": "стало"}])
        self.assertEqual(got[mid]["edits"][0]["text"], "было", "правки сохранённого видны и после выключения")
        self.drain()
        await self.engine.tg.simulate_delete("102", [mid])
        events = self.drain()
        self.assertTrue(any(e["type"] == "deleted" for e in events), "удаление сохранённого раньше видно сразу")
        self.assertFalse(any(e["type"] == "notify" for e in events), "но без уведомления — в чате сохранение выключено")

    async def test_clear_chat_api(self) -> None:
        mid = await self.msg("102", "сохранится")
        self.assertIsNotNone(self.engine.archive.get("102", mid))
        self.assertGreaterEqual(self.engine.archive_clear_chat("102")["removed"], 1)
        self.assertIsNone(self.engine.archive.get("102", mid))


if __name__ == "__main__":
    unittest.main()
