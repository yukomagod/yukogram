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

from yukogram import __version__, config, demo, engine, llm, secure, server, snapshot, tg  # noqa: E402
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

    def test_late_unlink_keeps_newer_snapshot(self) -> None:
        s = self.snap()
        s.set_chats([chat(1)], me="1")
        s.flush()
        s.clear()
        s.flush()  # дожидается стирания
        self.assertFalse(SNAP.exists())
        s.set_chats([chat(2)], me="2")
        s.flush()
        s._drop_file(s._gen)  # запоздалое стирание после того же clear() новый снимок (другой аккаунт) не трогает
        self.assertEqual(snapshot.Snapshot(SNAP).me, "2")

    def test_forget_and_keep_recent(self) -> None:
        s = self.snap()
        for cid in ("101", "102", "-1001"):
            s.remember(cid, [msg(1)])
        s.forget("101")
        self.assertIsNone(s.history("101"))
        s.keep_recent(lambda cid: cid != "102")
        self.assertEqual((s.history("102"), bool(s.history("-1001"))), (None, True))
        s.set_chats([chat(-1001)])
        s.note("-1001", msg(2, "без сохранения"), keep=False)  # строка в списке — да, переписка — нет
        self.assertIsNone(s.history("-1001"))
        self.assertEqual(s.chat("-1001")["last"], "без сохранения")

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
        self.assertEqual(e.snap.chats(), [], "в памяти — сразу")
        await asyncio.to_thread(e.snap.flush)  # файл стирается в фоне; запись (и выход) дожидаются стирания
        self.assertFalse(SNAP.exists(), "вход больше не действует — снимка нет и на диске")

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


async def call(app, method: str, path: str, token: str = "", data: dict | None = None):
    path, _, query = path.partition("?")
    heads = {"host": "127.0.0.1:8796", "x-token": token}
    if data is not None:
        heads["content-type"] = "application/json"
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
             "path": path, "raw_path": path.encode(), "query_string": query.encode(), "root_path": "",
             "headers": [(k.encode(), v.encode()) for k, v in heads.items()],
             "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8796)}
    inbox = [{"type": "http.request", "body": json.dumps(data or {}).encode() if data is not None else b"",
              "more_body": False}]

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
        import threading
        e = T.Engine(demo=True, defer_style=True)
        llm.FAKE = self.fake
        gate = threading.Event()
        real = e._read_style

        def slow() -> None:  # стиль читается долго
            gate.wait(30)
            real()
        e._read_style = slow
        loader = None
        try:
            await e.tg.start()
            with self.assertRaises(UserError) as cm:  # кнопка в окне: отказ сразу, запрос окна не висит
                await e.suggest(self.CHAT)
            self.assertEqual(str(cm.exception), engine.STYLE_LOADING)
            loader = asyncio.create_task(e._load_style())
            job = asyncio.create_task(e._generate(self.CHAT, for_auto=True))  # авто-ответ в фоне — ждёт стиль
            self.assertFalse(await T.until(lambda: self.fake.calls > 0 or job.done(), timeout=2),
                             "пока стиль читается, ИИ не спрашивают")
            gate.set()
            await asyncio.wait_for(loader, 15)
            self.assertTrue(await asyncio.wait_for(job, 10))
            self.assertEqual(self.fake.calls, 1)
        finally:
            gate.set()
            if loader is not None:
                await asyncio.wait_for(loader, 15)
            await e.stop()

    async def test_loaded_engine_does_not_wait(self) -> None:
        self.assertTrue(self.engine.style.loaded)
        await asyncio.wait_for(self.engine.style_ready(), 0.5)
        self.assertFalse(self.engine.state()["style"]["loading"])


class StyleFails(T.EngineCase):
    """Стиль не прочитался в фоне: громко, и всё, что без него натворило бы бед, отказывает."""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.e = T.Engine(demo=True, defer_style=True)
        llm.FAKE = self.fake
        await self.e.tg.start()

        def boom() -> None:
            raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")  # испорченный profile.md
        self.e._read_style = boom

    async def asyncTearDown(self) -> None:
        await self.e.stop()
        await super().asyncTearDown()

    @staticmethod
    def style_files() -> list:
        root = T.DATA / "style"
        return sorted((str(f.relative_to(root)), f.stat().st_mtime_ns, f.stat().st_size)
                      for f in root.rglob("*") if f.is_file())

    async def test_failed_read_is_loud_and_stops_style_work(self) -> None:
        e = self.e
        before = self.style_files()
        self.assertTrue(before, "в демо выученный стиль на диске есть")
        q = e.bus.subscribe()
        with self.assertLogs("yukogram", "ERROR"):
            await e._load_style()
        st = e.state()["style"]
        self.assertEqual((st["loading"], st["error"], st["messages"]), (False, engine.STYLE_FAILED, 0))
        self.assertFalse(e.style.loaded, "пустой стиль за прочитанный не выдаём")
        self.assertTrue(any(x["kind"] == "error" and "Стиль не прочитался" in x["text"] for x in e.journal.recent))
        events = []
        while not q.empty():
            events.append(q.get_nowait())
        self.assertIn("Yukogram: стиль не прочитался", [x.get("title") for x in events if x["type"] == "notify"])
        self.assertIn({"error": engine.STYLE_FAILED}, [x.get("summary") for x in events if x["type"] == "style"])
        with self.assertRaises(UserError) as cm:  # кнопка «Предложить ответ»
            await e.suggest(self.CHAT)
        self.assertEqual(str(cm.exception), engine.STYLE_FAILED)
        with self.assertRaises(UserError):  # авто-ответ в фоне
            await e._generate(self.CHAT, for_auto=True)
        self.assertEqual(self.fake.calls, 0, "ИИ без стиля не спрашивают")
        with self.assertRaises(UserError):
            e.learn_start([self.CHAT], 0)
        e.learning = {"running": True, "done": 0, "total": 1, "current": "", "added": 0, "error": "", "fetched": 0}
        await e._learn([self.CHAT], None)  # фоновая часть обучения проверяет сама
        self.assertEqual((e.learning["running"], e.learning["error"]), (False, engine.STYLE_FAILED))
        for job in (e.style_profile_save("пишет коротко"), e._style_op(e.style.set_profile, "x"), e.export_chats(),
                    e.person_summary(self.CHAT), e.sandbox({"lines": "привет"}), e.style_owner("x")):
            with self.assertRaises(UserError):
                await job
        self.assertEqual(e.style_summary(), {"error": engine.STYLE_FAILED})
        a = server.create_app(e, 8796)
        token = re.search(r'DV_TOKEN = "([^"]+)"', (await call(a, "GET", "/"))[2].decode("utf-8")).group(1)
        st, _, body = await call(a, "GET", "/api/backup?full=0", token)
        self.assertEqual((st, json.loads(body)["error"]), (409, engine.STYLE_FAILED), "копия стиля — нет")
        st, _, body = await call(a, "GET", "/api/style", token)
        self.assertEqual((st, json.loads(body)), (200, {"error": engine.STYLE_FAILED}))
        self.assertEqual(self.style_files(), before, "в style/ ничего не записано и не переписано")

    async def test_daily_backups_skip_a_failed_style(self) -> None:
        with self.assertLogs("yukogram", "ERROR"):
            await self.e._load_style()
        made, learned = [], []

        class Stop(Exception):
            pass
        real_sleep = asyncio.sleep

        async def quick(sec, *a, **kw):
            if sec == engine.DAILY_BACKUP_EVERY:
                raise Stop
            await real_sleep(0)

        async def auto_learn() -> None:
            learned.append(1)
        for eng, want in ((self.e, 0), (self.engine, 1)):  # прочитанный стиль — копия делается (тест не пустой)
            eng._auto_learn = auto_learn
            with mock.patch.object(engine.asyncio, "sleep", quick), \
                    mock.patch.object(engine.backup, "daily_backup", lambda *a, **k: made.append(a) or []):
                with self.assertRaises(Stop):
                    await eng._daily_backups()
            self.assertEqual((len(made), len(learned)), (want, want))

    async def test_restore_from_file_fixes_a_failed_style(self) -> None:
        from yukogram import backup
        blob, _ = backup.make_backup(T.DATA, False, settings=self.engine.settings.data)
        with self.assertLogs("yukogram", "ERROR"):
            await self.e._load_style()
        res = await self.e.restore(blob)  # загрузить стиль из файла — это и есть починка, её не запрещаем
        self.assertEqual((self.e._style_error, self.e.style.loaded), ("", True))
        self.assertGreater(res["messages"], 0)
        self.assertEqual(self.e.state()["style"]["error"], "")


class WindowDoesNotWait(T.EngineCase):
    async def test_eight_chats_open_while_style_is_read(self) -> None:
        import threading
        e = T.Engine(demo=True, defer_style=True)
        llm.FAKE = self.fake
        gate = threading.Event()
        real = e._read_style

        def slow() -> None:  # большой стиль: читается долго
            gate.wait(30)
            real()
        e._read_style = slow
        loader = None
        try:
            await e.tg.start()
            ids = [c["id"] for c in await e.chats_list()][:8]
            self.assertEqual(len(ids), 8)
            loader = asyncio.create_task(e._load_style())
            await asyncio.sleep(0.05)
            a = server.create_app(e, 8796)
            token = re.search(r'DV_TOKEN = "([^"]+)"', (await call(a, "GET", "/"))[2].decode("utf-8")).group(1)
            reqs = [call(a, "GET", f"/api/chats/{c}", token) for c in ids]
            reqs += [call(a, "GET", f"/api/people/{c}?fetch=1", token) for c in ids]
            reqs += [call(a, "GET", p, token) for p in ("/api/style", "/api/people", "/api/stats", "/api/state",
                                                         "/api/chats")]
            got = await asyncio.wait_for(asyncio.gather(*reqs), 15)  # повисни хоть один — ждали бы стиль (30 с)
            self.assertEqual([st for st, _, _ in got], [200] * len(got))
            self.assertEqual([json.loads(b) for _, _, b in got[8:16]], [{"key": c, "loading": True} for c in ids])
            self.assertEqual(json.loads(got[16][2]), {"loading": True})
            self.assertEqual(json.loads(got[17][2]), {"people": [], "loading": True})
            self.assertEqual(json.loads(got[18][2]), {"chats": [], "loading": True})
            self.assertTrue(json.loads(got[19][2])["style"]["loading"])
            self.assertFalse(loader.done(), "а стиль всё это время читался")
            st, _, body = await call(a, "POST", f"/api/chats/{self.CHAT}/suggest", token, {})
            self.assertEqual((st, json.loads(body)["error"]), (400, engine.STYLE_LOADING))
            self.assertEqual(self.fake.calls, 0)
            gate.set()
            await asyncio.wait_for(loader, 15)
            st, _, body = await call(a, "GET", f"/api/people/{self.CHAT}?fetch=0", token)
            self.assertEqual(st, 200)
            self.assertNotIn("loading", json.loads(body))
        finally:
            gate.set()
            if loader is not None:
                await asyncio.wait_for(loader, 15)
            await e.stop()


class SnapshotRules(T.EngineCase):
    """«Сохранять сообщения» выключено (везде или в чате) — в снимке только список чатов, без переписки."""

    async def test_no_messages_in_snapshot_without_saving(self) -> None:
        e = self.engine
        await e.chats_page()
        await e.chat_view("102")
        self.assertTrue(e.snap.history("102"))
        await e.update_settings({"archive_on": False})
        self.assertIsNone(e.snap.history("102"), "выключили — переписки ушли и из снимка")
        self.assertTrue(e.snap.chats(), "список чатов остаётся")
        await e.chat_view("101")
        self.assertIsNone(e.snap.history("101"))
        await self.incoming("новое сообщение")
        self.assertEqual(e.snap.chat(self.CHAT)["last"], "новое сообщение")
        self.assertIsNone(e.snap.history(self.CHAT))
        with mock.patch.dict(os.environ, {"YUKOGRAM_NO_DPAPI": "1"}):
            await asyncio.to_thread(e.snap.flush)
        self.assertNotIn("привет! как выходные?".encode("utf-8"), SNAP.read_bytes(), "старых сообщений Ани нет")
        await e.update_settings({"archive_on": True})
        await e.chat_view("101")
        self.assertTrue(e.snap.history("101"))
        e.chat_config("101", {"keep_deleted": "off"})
        self.assertIsNone(e.snap.history("101"), "выключили в одном чате — его переписка ушла")
        await e.chat_view("101")
        self.assertIsNone(e.snap.history("101"))
        e.tg.state = "connecting"
        v = await e.chat_view("101")
        self.assertEqual((v["waiting"], v["messages"]), (True, []), "и своей копии этого чата окно не покажет")
        e.tg.state = "ready"

    async def test_rules_applied_to_old_snapshot_at_start(self) -> None:
        e = self.engine
        await e.chats_page()
        await e.chat_view("102")
        await asyncio.to_thread(e.snap.flush)
        e.settings.update({"archive_on": False})
        second = T.Engine(demo=True)
        llm.FAKE = self.fake
        try:
            self.assertIsNone(second.snap.history("102"))
            self.assertTrue(second.snap.chats())
        finally:
            await second.stop()


class VersionBackup(T.EngineCase):
    async def test_version_backup_after_window_before_style(self) -> None:
        config.save_json(config.data_path("version.json"), {"version": "0.0.1"})
        backups = T.DATA / "backups"
        e = T.Engine(demo=False)  # настоящий запуск: стиль и копия перед обновлением — после окна
        llm.FAKE = self.fake
        try:
            self.assertFalse(e.style.loaded)
            self.assertEqual(list(backups.glob("before-update-*.zip")), [], "окно копию не ждёт")
            seen = []
            real = e._read_style

            def spy() -> None:
                seen.append(len(list(backups.glob("before-update-*.zip"))))
                real()
            e._read_style = spy
            await e._load_style()
            self.assertEqual(seen, [1], "копия — до чтения стиля, а значит, и до любой записи в него")
            self.assertTrue(e.style.loaded)
            self.assertEqual(config.load_json(config.data_path("version.json"), {})["version"], __version__)
            self.assertTrue(any("Новая версия Yukogram" in x["text"] for x in e.journal.recent))
        finally:
            await e.stop()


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
