"""Чаты сразу при запуске, как в Telegram: снимок списка чатов и недавних переписок, пока Telegram подключается;
окно и /api/state не ждут ни Telegram, ни чтения стиля.

Запуск из корня репозитория:  python -m unittest discover -s tests -p test_fast_start.py -v
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time
import unittest
from unittest import mock

import test_safety as T  # noqa: F401 — пути к app/ и временная папка данных, до импорта yukogram

from yukogram import demo, llm, secure, server, snapshot, tg  # noqa: E402
from yukogram.config import UserError  # noqa: E402

SNAP = T.DATA / snapshot.FILE


def chat(i, **kw) -> dict:
    return {"id": str(i), "name": f"Чат {i}", "kind": "private", "unread": 0, "last": f"строка {i}",
            "last_out": False, "t": 1_700_000_000 + int(i), "can_post": True, "username": "", "pinned": False,
            "archived": False, "muted_until": 0, "unread_mark": False, "contact": False, **kw}


def msg(i, text=None, out=False, **kw) -> dict:
    return {"id": i, "out": out, "t": 1_700_000_000 + i, "who": "" if out else "Аня",
            "text": f"сообщение {i}" if text is None else text,
            "media": "", "emoji": "", "fwd": False, "sid": "" if out else "101", **kw}


class SnapshotFile(unittest.TestCase):
    def setUp(self) -> None:
        T.clean_data()

    def snap(self) -> snapshot.Snapshot:
        """Снимок, чей таймер записи не переживёт тест (иначе он записал бы файл посреди следующего)."""
        s = snapshot.Snapshot(SNAP)
        self.addCleanup(s.clear)
        return s

    def test_round_trip_cap_and_no_service_chat(self) -> None:
        s = self.snap()
        items = [chat(i, mode="auto", tone="me", star=True, flag="busy") for i in range(1, 351)]
        items.insert(3, chat(777000, name="Telegram"))
        s.set_chats(items, me="42")
        s.set_folders([{"id": 5, "title": "Работа", "include": ["1"]}])
        s.flush()
        back = self.snap()
        got = back.chats()
        self.assertEqual(len(got), snapshot.MAX_CHATS)
        self.assertEqual(snapshot.MAX_CHATS, 300)
        self.assertNotIn("777000", [c["id"] for c in got], "служебный чат Telegram в снимок не попадает")
        self.assertEqual([c["id"] for c in got[:3]], ["1", "2", "3"])
        self.assertFalse({"mode", "tone", "star", "flag"} & set(got[0]), "своё Yukogram берёт свежим, не из снимка")
        self.assertEqual((got[0]["name"], got[0]["last"], back.me), ("Чат 1", "строка 1", "42"))
        self.assertEqual(back.folders(), [{"id": 5, "title": "Работа", "include": ["1"]}])
        got[0]["name"] = "испорчено"  # копия: правка снаружи снимок не меняет
        self.assertEqual(back.chat("1")["name"], "Чат 1")

    def test_recent_chats_cap(self) -> None:
        s = self.snap()
        for c in range(1, 26):
            s.remember(str(c), [msg(i) for i in range(1, 61)])
        s.remember("777000", [msg(1, "код 12345")])
        s.flush()
        back = self.snap()
        self.assertIsNone(back.history("777000"))
        self.assertIsNone(back.history("5"), "дальше 20 недавно открытых чатов переписки не хранятся")
        h = back.history("25")
        self.assertEqual(len(h), snapshot.RECENT_MSGS)
        self.assertEqual((snapshot.RECENT_CHATS, snapshot.RECENT_MSGS), (20, 50))
        self.assertEqual([h[0]["id"], h[-1]["id"]], [11, 60], "последние 50 сообщений")
        self.assertIsNotNone(back.history("6"))
        s.remember("6", [msg(1)])  # открыл снова — снова свежий
        s.remember("26", [msg(1)])
        self.assertIsNotNone(s.history("6"))
        self.assertIsNone(s.history("7"))
        self.assertIsNone(s.history("102"))

    def test_corrupt_or_old_snapshot_is_ignored(self) -> None:
        for raw in (b"", b"garbage", b"YKS1Pnot json", b"YKS1D" + b"\x00" * 40,
                    b"YKS1P" + json.dumps({"format": 99, "chats": [chat(1)]}).encode(),
                    b"YKS1P" + json.dumps({"format": 1, "chats": "нет"}).encode(),
                    b"YKS1P" + json.dumps(["не словарь"]).encode()):
            SNAP.write_bytes(raw)
            with self.assertNoLogs("yukogram", "WARNING"):
                s = self.snap()
            self.assertEqual((s.chats(), s.folders(), s.history("1")), ([], [], None), raw[:20])
        junk = {"format": 1, "chats": [chat(1), "мусор", {"id": 5}, chat(777000)], "folders": "мусор",
                "recent": [["1", [msg(1), "мусор"]], "x"]}
        SNAP.write_bytes(b"YKS1P" + json.dumps(junk).encode())
        s = self.snap()
        self.assertEqual([c["id"] for c in s.chats()], ["1"])
        self.assertEqual(s.folders(), [])
        self.assertEqual([m["id"] for m in s.history("1")], [1])

    def test_plain_when_dpapi_is_off(self) -> None:
        with mock.patch.dict(os.environ, {"YUKOGRAM_NO_DPAPI": "1"}):
            s = self.snap()
            s.set_chats([chat(1, name="Аня")])
            s.flush()
            raw = SNAP.read_bytes()
            self.assertTrue(raw.startswith(b"YKS1P"))
            self.assertIn("Аня".encode("utf-8"), raw)
            self.assertEqual(self.snap().chat("1")["name"], "Аня")

    @unittest.skipUnless(os.name == "nt", "DPAPI есть только в Windows")
    def test_dpapi_round_trip(self) -> None:
        with mock.patch.dict(os.environ, {"YUKOGRAM_NO_DPAPI": ""}):
            blob = secure.protect_bytes("тайное".encode("utf-8"), b"test entropy")
            self.assertNotIn("тайное".encode("utf-8"), blob)
            self.assertEqual(secure.unprotect_bytes(blob, b"test entropy").decode("utf-8"), "тайное")
            with self.assertRaises(secure.SecureError):
                secure.unprotect_bytes(blob, b"other entropy")
            with self.assertRaises(secure.SecureError):
                secure.unprotect_bytes(b"\x01\x02\x03", b"test entropy")
            self.assertEqual(secure.unprotect(secure.protect("ключ")), "ключ", "ключи в настройках — как раньше")
            s = self.snap()
            s.set_chats([chat(1, name="Аня", last="встречаемся в 7")])
            s.remember("1", [msg(1, "секретная переписка")])
            s.flush()
            raw = SNAP.read_bytes()
            self.assertTrue(raw.startswith(b"YKS1D"))
            for plain in ("Аня", "встречаемся", "секретная"):
                self.assertNotIn(plain.encode("utf-8"), raw)
            back = self.snap()
            self.assertEqual((back.chat("1")["last"], back.history("1")[0]["text"]),
                             ("встречаемся в 7", "секретная переписка"))

    def test_clear_removes_file(self) -> None:
        s = self.snap()
        s.set_chats([chat(1)], me="1")
        s.remember("1", [msg(1)])
        s.flush()
        self.assertTrue(SNAP.is_file())
        s.set_chats([chat(2)])  # запись ещё ждёт таймера — после clear() она не воскресит снимок
        s.clear()
        time.sleep(0.05)
        s.flush()
        self.assertFalse(SNAP.exists())
        self.assertEqual((s.chats(), s.history("1"), s.me), ([], None, ""))

    def test_save_is_debounced(self) -> None:
        s = self.snap()
        s.set_chats([chat(1)])
        self.assertFalse(SNAP.exists(), "после загрузки списка снимок пишется не сразу, а с задержкой")
        self.assertIsNotNone(s._timer)
        self.assertLessEqual(s.SAVE_DELAY, 10)
        s.flush()
        self.assertTrue(SNAP.is_file())
        self.assertIsNone(s._timer)

    def test_new_message_updates_list_and_history(self) -> None:
        s = self.snap()
        s.set_chats([chat(1, pinned=True), chat(2), chat(3, unread=2)])
        s.remember("3", [msg(1), msg(2)])
        s.note("3", msg(3, "привет", filtered=True, scam={"show": "warn"}, reply={"id": 1}, fc={"status": "ok"}))
        self.assertEqual([c["id"] for c in s.chats()], ["3", "1", "2"])
        c3 = s.chat("3")
        self.assertEqual((c3["last"], c3["last_out"], c3["unread"], c3["t"]), ("привет", False, 3, 1_700_000_003))
        last = s.history("3")[-1]
        self.assertEqual((last["id"], last["text"]), (3, "привет"))
        self.assertFalse({"filtered", "scam", "reply", "fc"} & set(last), "пометки окна снимок не хранит")
        s.note("3", msg(3, "привет"))  # то же сообщение второй раз — не дублируется
        self.assertEqual(len(s.history("3")), 3)
        s.note("1", msg(4, "", out=True, media="photo"))  # закреплённый остаётся на месте
        self.assertEqual([c["id"] for c in s.chats()], ["3", "1", "2"])
        self.assertEqual((s.chat("1")["last"], s.chat("1")["last_out"], s.chat("1")["unread"]), ("[фото]", True, 0))
        s.note("9", msg(5, "новый чат"), name="Новый", kind="group")
        self.assertEqual((s.chats()[0]["id"], s.chats()[0]["name"], s.chats()[0]["kind"]), ("9", "Новый", "group"))
        s.note("777000", msg(6, "код 12345"), name="Telegram", kind="private")
        self.assertIsNone(s.chat("777000"))

    def test_deleted_and_edited_messages(self) -> None:
        s = self.snap()
        s.remember("101", [msg(1), msg(2), msg(3)])
        s.remember("-1001000000002", [msg(2), msg(4)])
        s.drop(None, [2])  # лички и обычные группы: Telegram не говорит, из какого чата
        self.assertEqual([m["id"] for m in s.history("101")], [1, 3])
        self.assertEqual([m["id"] for m in s.history("-1001000000002")], [2, 4])
        s.drop("-1001000000002", [4])
        self.assertEqual([m["id"] for m in s.history("-1001000000002")], [2])
        s.patch("101", msg(3, "исправил", edit_t=1_700_000_100))
        self.assertEqual((s.history("101")[-1]["text"], s.history("101")[-1]["edit_t"]), ("исправил", 1_700_000_100))


class StaleChats(T.EngineCase):
    def no_tg(self, *names: str) -> None:
        async def refuse(*a, **kw):
            raise AssertionError("пока Telegram подключается, Yukogram его не спрашивает")
        for name in names:
            setattr(self.engine.tg, name, refuse)

    async def test_snapshot_after_dialogs_load_and_at_start(self) -> None:
        items = await self.engine.chats_list()
        self.assertFalse(SNAP.exists(), "пишется с задержкой, пачкой")
        self.engine.snap.flush()
        self.assertTrue(SNAP.is_file())
        second = T.Engine(demo=True)
        llm.FAKE = self.fake
        try:
            self.assertEqual([c["id"] for c in second.snap.chats()], [c["id"] for c in items])
            self.assertEqual(second.snap.chat("102")["name"], "Макс")
        finally:
            await second.stop()

    async def test_written_on_clean_shutdown(self) -> None:
        e = T.Engine(demo=True)
        llm.FAKE = self.fake
        await e.tg.start()
        await e.chats_list()
        await e.chat_view("101")
        self.assertFalse(SNAP.exists())
        await e.stop()
        back = snapshot.Snapshot(SNAP)
        self.assertTrue(back.chats())
        self.assertTrue(back.history("101"))

    async def test_chats_from_snapshot_while_connecting(self) -> None:
        e = self.engine
        fresh = await e.chats_page()
        self.assertFalse(fresh["stale"])
        self.set_chat("102", mode="auto", star=True)  # поменял после снимка — в окне всё равно нынешнее
        e.tg.state = "connecting"
        self.no_tg("dialogs", "folders", "history")
        page = await e.chats_page()
        self.assertTrue(page["stale"])
        self.assertEqual([c["id"] for c in page["chats"]], [c["id"] for c in fresh["chats"]])
        mx = next(c for c in page["chats"] if c["id"] == "102")
        self.assertEqual((mx["name"], mx["mode"], mx["star"], mx["flag"]), ("Макс", "auto", True, ""))
        self.assertEqual([f["title"] for f in page["folders"]], ["Близкие", "Непрочитанные"])
        e.tg.state = "error"  # нет сети — тоже показываем, что помним
        self.assertTrue((await e.chats_page())["stale"])

    async def test_fresh_list_replaces_snapshot(self) -> None:
        e = self.engine
        await e.chats_page()
        e.tg.state = "connecting"
        self.assertTrue((await e.chats_page())["stale"])
        e.tg.state = "ready"
        e.tg._chats["101"]["name"] = "Аня Новая"
        page = await e.chats_page()
        self.assertFalse(page["stale"])
        self.assertEqual(next(c for c in page["chats"] if c["id"] == "101")["name"], "Аня Новая")
        self.assertEqual(e.snap.chat("101")["name"], "Аня Новая")

    async def test_nothing_remembered_yet(self) -> None:
        e = self.engine
        e.tg.state = "connecting"
        self.no_tg("dialogs", "folders")
        page = await e.chats_page()
        self.assertEqual((page["chats"], page["stale"]), ([], True))
        e.tg.state = "need_phone"  # вход не действует — снимок не показывается
        e.snap.set_chats([chat(5)])
        with self.assertRaises(AssertionError):
            await e.chats_page()  # идёт к Telegram, как раньше (тот откажет)

    async def test_recent_chat_messages_while_connecting(self) -> None:
        e = self.engine
        fresh = await e.chat_view("102")
        await e.chats_page()
        n_rows = e.archive.stats()["messages"]
        e.tg.state = "connecting"
        self.no_tg("history", "messages", "dialogs", "folders")
        e.snap._recent["102"][-1]["text"] = "старый текст из снимка"  # снимок старше своей копии
        v = await e.chat_view("102")
        self.assertTrue(v["stale"])
        self.assertNotIn("waiting", v)
        self.assertIs(v["more"], False, "листать назад — уже когда Telegram подключится")
        self.assertEqual([m["id"] for m in v["messages"]], [m["id"] for m in fresh["messages"]])
        self.assertEqual((v["chat"]["name"], v["chat"]["kind"], v["chat"]["id"]), ("Макс", "private", "102"))
        self.assertIn("mode", v["chat"])
        self.assertEqual(e.archive.stats()["messages"], n_rows, "из снимка своя копия не пишется")
        last = fresh["messages"][-1]
        self.assertNotEqual(e.archive.get("102", last["id"])["text"], "старый текст из снимка")
        self.assertEqual(e.archive.get("102", last["id"])["edits"], [], "и ложных «изменено» нет")

    async def test_archive_copy_or_spinner_for_other_chats(self) -> None:
        e = self.engine
        e.archive.add("103", [msg(1, "мам, привет", out=True), msg(2, "привет, сынок")], "Мама")
        e.tg.state = "connecting"
        self.no_tg("history", "messages")
        v = await e.chat_view("103")
        self.assertTrue(v["stale"])
        self.assertEqual([m["text"] for m in v["messages"]], ["мам, привет", "привет, сынок"])
        self.assertEqual(v["chat"]["name"], "Мама")
        v = await e.chat_view("104")  # ни снимка, ни своей копии — окно ждёт Telegram
        self.assertEqual((v["stale"], v["waiting"], v["messages"]), (True, True, []))
        e.settings.update({"archive_on": False})  # своя копия выключена — её и не показываем
        v = await e.chat_view("103")
        self.assertEqual((v["waiting"], v["messages"]), (True, []))
        with self.assertRaises(UserError):
            await e.chat_view("777000")

    async def test_service_chat_never_kept(self) -> None:
        e = self.engine
        await e.chats_page()
        probe = "Код для входа: ПРОБАКОДА"  # уникальная проба: цифры совпали бы с отметками времени демо
        await e._on_message({"chat_id": "777000", "name": "Telegram", "kind": "private"}, msg(5, probe))
        e.snap.remember("777000", [msg(5, probe)])
        e.snap.note("777000", msg(6, probe), name="Telegram", kind="private")
        with mock.patch.dict(os.environ, {"YUKOGRAM_NO_DPAPI": "1"}):  # файл как есть — чтобы заглянуть в него
            e.snap.flush()
        self.assertIsNone(e.snap.chat("777000"))
        self.assertIsNone(e.snap.history("777000"))
        raw = SNAP.read_bytes()
        self.assertTrue(raw.startswith(b"YKS1P"))
        self.assertIn("Макс".encode("utf-8"), raw)
        self.assertNotIn("ПРОБАКОДА".encode("utf-8"), raw)

    async def test_new_and_deleted_messages_reach_snapshot(self) -> None:
        e = self.engine
        await e.chats_page()
        await e.chat_view("102")
        await self.incoming("новое сообщение")
        self.assertEqual(e.snap.history("102")[-1]["text"], "новое сообщение")
        self.assertEqual(e.snap.chat("102")["last"], "новое сообщение")
        mid = e.snap.history("102")[-1]["id"]
        await e._on_deleted(None, [mid])
        self.assertNotIn(mid, [m["id"] for m in e.snap.history("102")])

    async def test_logout_and_other_account_drop_snapshot(self) -> None:
        e = self.engine
        await e.chats_page()
        await e.chat_view("102")
        e.snap.flush()
        self.assertEqual(e.snap.me, "1")
        e._on_tg_status({"state": "ready", "error": "", "me": {"id": 1, "name": "Ты"}, "phone": ""})
        self.assertTrue(e.snap.chats(), "тот же аккаунт — снимок на месте")
        e._on_tg_status({"state": "ready", "error": "", "me": {"id": 2, "name": "Другой"}, "phone": ""})
        self.assertEqual((e.snap.chats(), e.snap.history("102")), ([], None), "вошёл другой аккаунт")
        await e.chats_page()
        e.snap.flush()
        self.assertTrue(SNAP.is_file())
        e._on_tg_status({"state": "need_phone", "error": tg.AUTH_DEAD, "me": None, "phone": ""})
        self.assertFalse(SNAP.exists(), "вход больше не действует — снимка нет и на диске")
        self.assertEqual(e.snap.chats(), [])

    async def test_routes_while_connecting(self) -> None:
        e = self.engine
        await e.chats_page()
        await e.chat_view("102")
        e.tg.state = "connecting"
        self.no_tg("history", "dialogs", "folders")
        a = server.create_app(e, 8796)
        token = re.search(r'DV_TOKEN = "([^"]+)"', (await call(a, "GET", "/"))[2].decode("utf-8")).group(1)
        st, _, body = await call(a, "GET", "/api/chats", token)
        data = json.loads(body)
        self.assertEqual((st, data["stale"]), (200, True))
        self.assertIn("102", [c["id"] for c in data["chats"]])
        st, _, body = await call(a, "GET", "/api/chats/102", token)
        self.assertEqual((st, json.loads(body)["stale"]), (200, True))
        st, heads, _ = await call(a, "GET", "/api/avatar/102", token)
        self.assertEqual((st, heads.get("cache-control")), (404, "no-store"),
                         "фото, которого пока нет, окно не запоминает на час — Telegram ещё подключается")
        e.tg.state = "ready"
        st, heads, _ = await call(a, "GET", "/api/avatar/102", token)
        self.assertEqual((st, heads.get("cache-control")), (404, "private, max-age=3600"))


async def call(app, method: str, path: str, token: str = ""):
    path, _, query = path.partition("?")
    heads = {"host": "127.0.0.1:8796", "x-token": token}
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
             "path": path, "raw_path": path.encode(), "query_string": query.encode(), "root_path": "",
             "headers": [(k.encode(), v.encode()) for k, v in heads.items()],
             "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8796)}
    inbox = [{"type": "http.request", "body": b"", "more_body": False}]

    async def receive():
        return inbox.pop(0) if inbox else {"type": "http.disconnect"}
    out = []

    async def send(m):
        out.append(m)
    await app(scope, receive, send)
    start = next(m for m in out if m["type"] == "http.response.start")
    heads = {k.decode().lower(): v.decode() for k, v in start.get("headers", [])}
    return start["status"], heads, b"".join(m.get("body", b"") for m in out if m["type"] == "http.response.body")


class ConnectingTelegram(T.EngineCase):
    async def test_actions_say_telegram_is_connecting(self) -> None:
        t = tg.TG({"tg_phone": ""}, None, lambda s: None)
        t.state = "connecting"
        with self.assertRaises(UserError) as cm:
            t._require()
        self.assertEqual(str(cm.exception), tg.CONNECTING_TEXT)
        with self.assertRaises(UserError) as cm:
            await t.history("101")
        self.assertEqual(str(cm.exception), tg.CONNECTING_TEXT)
        self.assertIn("подключается", tg.CONNECTING_TEXT)
        t.state, t.error = "error", "Нет связи с Telegram — проверь интернет. Yukogram попробует снова сам."
        with self.assertRaises(UserError) as cm:
            t._require()
        self.assertEqual(str(cm.exception), t.error)
        t.state, t.error = "need_phone", ""
        with self.assertRaises(UserError) as cm:
            t._require()
        self.assertEqual(str(cm.exception), "Сначала подключи Telegram в настройках")
        e = self.engine
        e.tg.state = "connecting"
        with self.assertRaises(UserError) as cm:
            await e.send(self.CHAT, ["привет"])
        self.assertEqual(str(cm.exception), tg.CONNECTING_TEXT)
        t.state = "connecting"
        with self.assertRaises(UserError) as cm:
            await t.is_blocked("101")  # меню чата, контакты, профиль — то же
        self.assertEqual(str(cm.exception), tg.CONNECTING_TEXT)

    async def test_demo_slow_connect(self) -> None:
        got: list[str] = []
        with mock.patch.dict(os.environ, {"YUKOGRAM_DEMO_SLOW": "0.3"}):
            self.assertEqual(demo.demo_slow(), 0.3)
            t = demo.DemoTG(self.engine.settings, None, lambda s: got.append(s["state"]))
            task = asyncio.create_task(t.start())
            await asyncio.sleep(0.1)
            self.assertEqual((t.state, t.ready(), t.me), ("connecting", False, None))
            await task
            self.assertTrue(t.ready())
        self.assertEqual(got, ["connecting", "ready"])
        for bad in ("abc", "-5", ""):
            with mock.patch.dict(os.environ, {"YUKOGRAM_DEMO_SLOW": bad}):
                self.assertEqual(demo.demo_slow(), 0.0)

    async def test_timing_lines_without_names(self) -> None:
        with self.assertLogs("yukogram", "INFO") as cm:
            e = T.Engine(demo=True, started=time.monotonic() - 2)
            llm.FAKE = self.fake
            try:
                e.tg.state = "connecting"
                await e.chats_page()  # снимка ещё нет — строки «из снимка» нет
                await e.tg.start()
                await e.chats_page()
                await e.chats_page()
            finally:
                await e.stop()
        lines = [r.getMessage() for r in cm.records]
        tg_lines = [x for x in lines if x.startswith("Telegram подключился за ")]
        list_lines = [x for x in lines if x.startswith("Список чатов за ")]
        self.assertEqual(len(tg_lines), 1, lines)
        self.assertEqual(len(list_lines), 1, lines)
        self.assertRegex(tg_lines[0], r"^Telegram подключился за \d+[.,]\d с$")
        self.assertGreaterEqual(float(re.search(r"за (\d+[.,]\d)", tg_lines[0]).group(1).replace(",", ".")), 2.0)
        for line in lines:
            for name in ("Макс", "Аня", "Мама", "Работа"):
                self.assertNotIn(name, line)


class StyleLater(T.EngineCase):
    async def test_style_loads_after_the_window(self) -> None:
        e = T.Engine(demo=True, defer_style=True)
        llm.FAKE = self.fake
        try:
            self.assertFalse(e.style.loaded)
            st = e.state()["style"]
            self.assertEqual((st["loading"], st["messages"]), (True, 0), "состояние окна не ждёт стиль")
            waiter = asyncio.create_task(e.style_ready())
            await asyncio.sleep(0.05)
            self.assertFalse(waiter.done())
            await e._load_style()
            await asyncio.wait_for(waiter, 2)
            self.assertTrue(e.style.loaded)
            st = e.state()["style"]
            self.assertFalse(st["loading"])
            self.assertGreater(st["messages"], 0, "демо: выученный по выдуманным чатам стиль на месте")
        finally:
            await e.stop()

    async def test_replies_wait_for_style(self) -> None:
        e = T.Engine(demo=True, defer_style=True)
        llm.FAKE = self.fake
        try:
            await e.tg.start()
            job = asyncio.create_task(e.suggest(self.CHAT))
            await asyncio.sleep(0.2)
            self.assertFalse(job.done())
            self.assertEqual(self.fake.calls, 0, "ИИ не спрашивают без стиля")
            await e._load_style()
            await asyncio.wait_for(job, 5)
            self.assertEqual(self.fake.calls, 1)
        finally:
            await e.stop()

    async def test_loaded_engine_does_not_wait(self) -> None:
        self.assertTrue(self.engine.style.loaded)
        await asyncio.wait_for(self.engine.style_ready(), 0.5)
        self.assertFalse(self.engine.state()["style"]["loading"])


class ArchiveLatest(unittest.TestCase):
    def setUp(self) -> None:
        T.clean_data()

    def test_latest_messages_of_chat(self) -> None:
        from yukogram.archive import Archive
        a = Archive(T.DATA / "a.db", T.DATA / "a")
        try:
            a.add("101", [msg(i) for i in range(1, 80)], "Аня")
            a.add("102", [msg(500)], "Макс")
            got = a.latest("101", 50)
            self.assertEqual(len(got), 50)
            self.assertEqual([got[0]["id"], got[-1]["id"]], [30, 79])
            self.assertEqual(a.latest("103", 50), [])
        finally:
            a.close()


if __name__ == "__main__":
    unittest.main()
