"""Контакты и свой профиль как в Telegram: контакты, «Мой профиль», конфиденциальность.

Запуск из корня репозитория:  python -m unittest discover -s tests -p test_contacts.py -v
"""
from __future__ import annotations

import datetime as dt
import json
import time
import unittest
from types import SimpleNamespace

import test_safety as T  # noqa: F401 — пути к app/ и временная папка данных, до импорта yukogram
from test_chats import TgCase  # noqa: E402 — настоящий tg.TG с поддельным клиентом Telethon

from yukogram import demo, tg  # noqa: E402
from yukogram.config import UserError  # noqa: E402


class ContactHelpers(unittest.TestCase):
    def test_contact_dict_and_seen(self):
        from telethon import types
        was = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=30)
        lena = types.User(id=301, first_name="Лена", last_name="Смирнова", username="lena_s", phone="972500000301",
                          status=types.UserStatusOffline(was_online=was), mutual_contact=True, access_hash=5)
        c = tg.contact_dict(lena)
        self.assertEqual({k: v for k, v in c.items() if k != "status"},
                         {"id": "301", "name": "Лена Смирнова", "first_name": "Лена", "last_name": "Смирнова",
                          "username": "lena_s", "phone": "+972500000301", "online": False,
                          "seen": int(was.timestamp()), "mutual": True})
        self.assertTrue(c["status"].startswith("был(а) "))
        self.assertFalse(tg.contact_dict(lena, mutual=False)["mutual"])        # из списка контактов — его флаг
        anya = tg.contact_dict(types.User(id=101, first_name="Аня", access_hash=1, status=types.UserStatusOnline(
            expires=dt.datetime.now(dt.timezone.utc))))
        self.assertEqual((anya["status"], anya["online"], anya["phone"], anya["last_name"], anya["mutual"]),
                         ("в сети", True, "", "", False))
        self.assertAlmostEqual(anya["seen"], time.time(), delta=5)
        self.assertEqual(tg.contact_dict(types.User(id=302, first_name="Катя", access_hash=1))["status"], "был(а) давно")
        self.assertEqual(tg.contact_item("9", "", "")["name"], "Без имени")
        self.assertEqual(tg.seen_info(types.UserStatusLastWeek())[:2], ("был(а) на этой неделе", False))
        self.assertLess(tg.seen_from("month")[2], tg.seen_from("week")[2])      # давнее — ниже в списке
        self.assertLess(tg.seen_from("week")[2], tg.seen_from("recently")[2])
        self.assertLess(tg.seen_from("recently")[2], tg.seen_from("online")[2])

    def test_person_id(self):
        self.assertEqual(tg.person_id(" 0101 ", 1), "101")
        service = "Со служебным чатом Telegram Yukogram ничего не делает"
        for bad, text in (("777000", service), ("0777000", service), ("1", "Это ты сам — себя в контакты не добавляют"),
                          ("-1004", "В контакты можно добавить только человека"),
                          ("abc", "В контакты можно добавить только человека"),
                          ("", "В контакты можно добавить только человека"),
                          ("0", "В контакты можно добавить только человека")):
            with self.assertRaises(UserError, msg=bad) as cm:
                tg.person_id(bad, 1)
            self.assertEqual(str(cm.exception), text)


class TgContacts(TgCase):
    def list_reply(self):
        from telethon import types
        users = [types.User(id=101, first_name="Аня", phone="972500000101", contact=True, mutual_contact=True,
                            access_hash=1, status=types.UserStatusRecently()),
                 types.User(id=102, first_name="Макс", phone="972500000102", contact=True, access_hash=1),
                 types.User(id=301, first_name="Лена", last_name="Смирнова", contact=True, access_hash=5,
                            status=types.UserStatusLastWeek()),
                 types.User(id=666, first_name="Удалённый", deleted=True, access_hash=6)]
        return types.contacts.Contacts(contacts=[types.Contact(101, True), types.Contact(102, True),
                                                 types.Contact(301, False), types.Contact(666, False)],
                                       saved_count=0, users=users)

    async def test_contacts_list_registers_chats(self):
        from telethon import functions
        t, asked = await self._tg({functions.contacts.GetContactsRequest: self.list_reply()})
        items = {c["id"]: c for c in await t.contacts()}
        self.assertEqual(set(items), {"101", "102", "301"})                    # удалённых аккаунтов нет
        self.assertEqual(asked[-1].hash, 0)
        self.assertEqual((items["301"]["name"], items["301"]["mutual"], items["101"]["phone"]),
                         ("Лена Смирнова", False, "+972500000101"))
        self.assertEqual(t.chat_info("301"), {"name": "Лена Смирнова", "kind": "private", "can_post": True,
                                              "joined": True, "username": ""})  # написать можно и без переписки
        n = len(asked)
        self.assertTrue(await t.is_contact("301") and await t.is_contact("102"))
        self.assertEqual(len(asked), n)                                         # уже знаем — без запросов

    async def test_is_contact_sources(self):
        from telethon import errors, functions, types
        t, asked = await self._tg()
        self.assertTrue(await t.is_contact("101"))                             # из списка чатов — без запроса
        self.assertFalse(await t.is_contact("102"))
        self.assertTrue(await t.is_contact("102", known=True))                 # свежий ответ профиля важнее списка
        self.assertEqual(asked, [])
        t._remember(types.User(id=888, first_name="Кира", access_hash=8))      # нашли поиском
        t.client.replies[functions.users.GetUsersRequest] = [types.User(id=888, contact=True, access_hash=8)]
        self.assertTrue(await t.is_contact("888"))
        self.assertTrue(await t.is_contact("888"))
        self.assertEqual(len(asked), 1)                                         # ответ помним
        for not_person in ("-4", "777000", "1", "0777000", "abc"):            # группа, служебный чат, ты сам
            self.assertFalse(await t.is_contact(not_person))
        self.assertEqual(len(asked), 1)
        t._remember(types.User(id=889, first_name="Тихий", access_hash=9))
        t.client.replies[functions.users.GetUsersRequest] = errors.FloodWaitError(request=None, capture=9)
        with self.assertLogs("yukogram.tg", "WARNING") as logs:
            self.assertFalse(await t.is_contact("889"))                        # Telegram отказал — меню всё равно откроется
        self.assertIn("FloodWaitError", logs.output[0])
        t.me = {"id": 2}                                                        # другой аккаунт — чужих ответов не помним
        t.client.replies[functions.users.GetUsersRequest] = [types.User(id=888, contact=False, access_hash=8)]
        self.assertFalse(await t.is_contact("888"))

    async def test_import_contact(self):
        from telethon import functions, types

        def found(req):
            c = req.contacts[0]
            return types.contacts.ImportedContacts(
                imported=[types.ImportedContact(user_id=401, client_id=c.client_id)], popular_invites=[],
                retry_contacts=[], users=[types.User(id=401, first_name=c.first_name, last_name=c.last_name,
                                                     phone="972500000401", contact=True, access_hash=4)])
        t, asked = await self._tg({functions.contacts.ImportContactsRequest: found})
        got = await t.import_contact("+972500000401", "Серёжа", "Волков")
        sent = asked[-1].contacts[0]
        self.assertEqual((sent.phone, sent.first_name, sent.last_name), ("+972500000401", "Серёжа", "Волков"))
        self.assertEqual((got["id"], got["name"], got["phone"]), ("401", "Серёжа Волков", "+972500000401"))
        self.assertTrue(t.chat_info("401")["joined"] and await t.is_contact("401"))
        self.assertEqual(t._dialogs_cache[0], 0.0)                               # список чатов — свежий
        t.client.replies[functions.contacts.ImportContactsRequest] = types.contacts.ImportedContacts(
            imported=[], popular_invites=[], retry_contacts=[], users=[])
        self.assertIsNone(await t.import_contact("+972500009999", "Никто", ""))   # такого номера в Telegram нет
        t.client.replies[functions.contacts.ImportContactsRequest] = lambda r: types.contacts.ImportedContacts(
            imported=[], popular_invites=[], retry_contacts=[r.contacts[0].client_id], users=[])
        with self.assertRaises(UserError) as cm:
            await t.import_contact("+972500000402", "Вика", "")
        self.assertEqual(str(cm.exception), "Telegram сейчас не дал добавить этот номер — попробуй позже")

    async def test_import_contact_filters_answer(self):
        from telethon import functions, types

        def answer(user):
            return lambda r: types.contacts.ImportedContacts(
                imported=[types.ImportedContact(user_id=user.id, client_id=r.contacts[0].client_id)],
                popular_invites=[], retry_contacts=[], users=[user])
        me = types.User(id=1, first_name="Я", is_self=True, access_hash=1)
        t, _ = await self._tg({functions.contacts.ImportContactsRequest: answer(me)})
        before = dict(t._chats)
        with self.assertRaises(UserError) as cm:
            await t.import_contact("+972500000001", "Я", "")
        self.assertEqual(str(cm.exception), "Это ты сам — себя в контакты не добавляют")
        self.assertEqual(t._chats, before)
        t.client.replies[functions.contacts.ImportContactsRequest] = answer(
            types.User(id=555, first_name="Бот", bot=True, access_hash=5))
        self.assertIsNone(await t.import_contact("+972500000555", "Бот", ""))
        self.assertNotIn("555", t._chats)

    async def test_contacts_map_expires_and_fresh_wins(self):
        from telethon import functions, types
        t, asked = await self._tg({functions.contacts.GetContactsRequest: self.list_reply()})
        await t.contacts()
        self.assertTrue(await t.is_contact("301"))
        t.client.replies[functions.contacts.GetContactsRequest] = types.contacts.Contacts(
            contacts=[types.Contact(101, True)], saved_count=0,
            users=[types.User(id=101, first_name="Аня", contact=True, access_hash=1)])
        await t.contacts()                                                      # 301 пропал из полного списка
        t._chats["301"].pop("contact")
        n = len(asked)
        self.assertFalse(await t.is_contact("301"))
        self.assertEqual(len(asked), n)
        self.assertTrue(await t.is_contact("101"))
        self.assertFalse(await t.is_contact("101", known=False))                # свежий ответ побеждает устаревший
        self.assertFalse(await t.is_contact("101"))
        self.assertTrue(await t.is_contact("101", known=True))
        self.assertTrue(await t.is_contact("101"))

    async def test_save_and_delete_contact(self):
        from telethon import functions, types

        def upd(*users):
            return types.Updates(updates=[], users=list(users), chats=[], date=None, seq=0)
        t, asked = await self._tg({
            functions.contacts.GetContactsRequest: self.list_reply(),
            functions.contacts.AddContactRequest: lambda r: upd(types.User(
                id=r.id.user_id, first_name=r.first_name, last_name=r.last_name, contact=True, access_hash=1)),
            functions.contacts.DeleteContactsRequest: upd(types.User(id=102, first_name="Макс", access_hash=1))})
        await t.contacts()
        got = await t.save_contact("102", "Максим", "Котов")
        req = asked[-1]
        self.assertEqual((req.id, req.first_name, req.last_name, req.phone, bool(req.add_phone_privacy_exception)),
                         (types.InputUser(102, 1), "Максим", "Котов", "972500000102", False))  # свой номер не открываем
        self.assertEqual((got["name"], t.chat_info("102")["name"]), ("Максим Котов", "Максим Котов"))
        t._remember(types.User(id=888, first_name="Кира", access_hash=8))
        await t.save_contact("888", "Кира", "")                                 # из профиля: номера не знаем
        self.assertEqual(asked[-1].phone, "")
        self.assertTrue(t.chat_info("888")["joined"] and await t.is_contact("888"))  # теперь ей можно писать
        self.assertEqual(await t.delete_contact("102"), {"id": "102", "name": "Макс"})
        self.assertEqual(asked[-1].id, [types.InputUser(102, 1)])
        self.assertFalse(await t.is_contact("102"))
        self.assertEqual((t.chat_info("102")["name"], t._dialogs_cache[0]), ("Макс", 0.0))

    async def test_contact_guards(self):
        t, asked = await self._tg()
        for call in (t.save_contact("777000", "Т", ""), t.delete_contact("777000"), t.save_contact("-4", "Работа", ""),
                     t.delete_contact("1")):
            with self.assertRaises(UserError):
                await call
        self.assertEqual(asked, [])
        t.state = "connecting"
        for call in (t.contacts(), t.import_contact("+972500000401", "Серёжа", ""), t.is_contact("101")):
            with self.assertRaises(UserError) as cm:
                await call
            self.assertEqual(str(cm.exception), "Сначала подключи Telegram в настройках")
        self.assertEqual(asked, [])


class DemoContacts(T.EngineCase):
    async def test_demo_contacts(self):
        t = self.engine.tg
        items = {c["id"]: c for c in await t.contacts()}
        self.assertEqual(set(items), {"101", "102", "103", "301", "302"})
        self.assertEqual((items["301"]["name"], items["101"]["status"], items["101"]["online"]),
                         ("Лена Смирнова", "в сети", True))
        self.assertTrue(t.chat_info("301")["joined"])                          # написать можно, хоть переписки нет
        self.assertEqual(await t.history("301"), [])
        self.assertNotIn("301", {c["id"] for c in await t.dialogs()})          # пустой чат — не в списке, как в Telegram
        self.assertTrue(await t.is_contact("102"))
        self.assertFalse(await t.is_contact("888"))
        self.assertIsNone(await t.import_contact("+972500009999", "Никто", ""))
        new = await t.import_contact("+972500000401", "Серёжа", "")
        self.assertEqual((new["id"], new["name"]), ("401", "Серёжа"))
        self.assertTrue(t.chat_info("401")["joined"])
        await t.save_contact("888", "Кира", "Публичная")
        self.assertTrue(await t.is_contact("888") and t.chat_info("888")["joined"])
        await t.save_contact("102", "Максим", "")
        self.assertEqual(t.chat_info("102")["name"], "Максим")
        self.assertEqual(await t.delete_contact("102"), {"id": "102", "name": "Макс"})
        self.assertFalse(await t.is_contact("102"))
        self.assertIn("102", {c["id"] for c in await t.dialogs()})             # переписка остаётся
        self.assertEqual([c[0] for c in t.contact_calls], ["import", "import", "save", "save", "delete"])
        with self.assertRaises(UserError):
            await t.delete_contact("777000")
        demo.CHAOS["flood_wait"] = 30
        with self.assertRaises(tg.FloodWait):
            await t.save_contact("101", "Аня", "")


class PrivacyRules(unittest.TestCase):
    def test_privacy_rule(self):
        from telethon import types
        rule = tg.privacy_rule
        self.assertEqual(rule([types.PrivacyValueAllowAll()]), {"value": "all", "exceptions": False})
        self.assertEqual(rule([types.PrivacyValueAllowContacts()]), {"value": "contacts", "exceptions": False})
        self.assertEqual(rule([types.PrivacyValueAllowContacts(), types.PrivacyValueDisallowAll()]),
                         {"value": "contacts", "exceptions": False})
        self.assertEqual(rule([]), {"value": "nobody", "exceptions": False})
        self.assertEqual(rule([types.PrivacyValueDisallowUsers(users=[101]), types.PrivacyValueAllowAll()]),
                         {"value": "all", "exceptions": True})
        self.assertEqual(rule([types.PrivacyValueAllowChatParticipants(chats=[4]), types.PrivacyValueDisallowAll()]),
                         {"value": "nobody", "exceptions": True})

    def test_privacy_input_keeps_exceptions(self):
        from telethon import types
        users = [types.User(id=101, access_hash=11), types.User(id=102, access_hash=12)]
        rules = [types.PrivacyValueAllowUsers(users=[101]), types.PrivacyValueDisallowChatParticipants(chats=[4]),
                 types.PrivacyValueDisallowUsers(users=[102]), types.PrivacyValueAllowContacts(),
                 types.PrivacyValueDisallowAll()]
        self.assertEqual(tg.privacy_input(rules, users, "nobody"), [
            types.InputPrivacyValueAllowUsers(users=[types.InputUser(101, 11)]),
            types.InputPrivacyValueDisallowChatParticipants(chats=[4]),
            types.InputPrivacyValueDisallowUsers(users=[types.InputUser(102, 12)]),
            types.InputPrivacyValueDisallowAll()])                              # исключения — те же и в том же порядке
        self.assertEqual(tg.privacy_input([types.PrivacyValueAllowAll()], [], "contacts"),
                         [types.InputPrivacyValueAllowContacts()])
        self.assertEqual(tg.privacy_input([], [], "all"), [types.InputPrivacyValueAllowAll()])
        for odd in ([types.PrivacyValueAllowUsers(users=[999])],               # человека нет в ответе — потерялся бы
                    [SimpleNamespace()]):                                       # незнакомое правило
            with self.assertRaises(UserError) as cm:
                tg.privacy_input(odd, users, "all")
            self.assertEqual(str(cm.exception), "Не получилось сохранить исключения — поменяй это в Telegram на телефоне")


class TgProfile(TgCase):
    def full(self, photo=None, **me):
        from telethon import types
        user = types.User(id=1, is_self=True, access_hash=1,
                          **{"first_name": "Кирилл", "username": "kirill", "phone": "972501112233", **me})
        return types.users.UserFull(full_user=types.UserFull(
            id=1, settings=types.PeerSettings(), notify_settings=types.PeerNotifySettings(), common_chats_count=0,
            about="люблю доту", profile_photo=photo), chats=[], users=[user])

    async def test_my_profile_and_update(self):
        from telethon import functions, types
        photo = types.Photo(id=5, access_hash=6, file_reference=b"r", date=None, sizes=[], dc_id=2)
        me = {"first_name": "Кирилл", "last_name": None, "username": "kirill"}

        def change(r):
            if isinstance(r, functions.account.UpdateProfileRequest):
                me.update(first_name=r.first_name, last_name=r.last_name or None)
            else:
                me.update(username=r.username or None)
            return types.User(id=1, is_self=True, access_hash=1, **me)
        t, asked = await self._tg({functions.users.GetFullUserRequest: lambda r: self.full(photo, **me),
                                   functions.account.UpdateProfileRequest: change,
                                   functions.account.UpdateUsernameRequest: change})
        said = []
        t.on_status = said.append
        self.assertEqual(await t.my_profile(), {"id": "1", "first_name": "Кирилл", "last_name": "",
                                                "about": "люблю доту", "username": "kirill", "phone": "+972501112233",
                                                "premium": False, "photo": True})
        self.assertEqual(asked[-1].id, types.InputUserSelf())
        await t.update_profile("Кирилл", "Иванов", "")
        upd = next(r for r in asked if isinstance(r, functions.account.UpdateProfileRequest))
        self.assertEqual((upd.first_name, upd.last_name, upd.about), ("Кирилл", "Иванов", ""))  # "" — убрать «о себе»
        self.assertEqual((t.me["name"], said[-1]["me"]["name"]), ("Кирилл Иванов", "Кирилл Иванов"))  # окно узнаёт сразу
        self.assertEqual((await t.set_username("kirill_2"))["username"], "kirill_2")
        self.assertEqual(t.me["username"], "kirill_2")
        self.assertEqual((await t.set_username(""))["username"], "")            # пустое — убрать @
        self.assertEqual(asked[-2].username, "")

    async def test_username_errors_in_plain_russian(self):
        from telethon import errors, functions
        t, asked = await self._tg({functions.account.CheckUsernameRequest: True,
                                   functions.account.UpdateUsernameRequest: errors.UsernameOccupiedError(request=None)})
        self.assertTrue(await t.check_username("kirill_new"))
        self.assertEqual(asked[-1].username, "kirill_new")
        with self.assertRaises(UserError) as cm:
            await t.set_username("kirill_new")
        self.assertEqual(str(cm.exception), "Это имя пользователя уже занято")
        t.client.replies[functions.account.CheckUsernameRequest] = errors.UsernamePurchaseAvailableError(request=None)
        with self.assertRaises(UserError) as cm:
            await t.check_username("kotik")
        self.assertEqual(str(cm.exception), "Это имя продаётся на Fragment — его можно только купить")
        t.client.replies[functions.account.UpdateUsernameRequest] = errors.FloodWaitError(request=None, capture=120)
        with self.assertRaises(tg.FloodWait) as cm:
            await t.set_username("kirill_new")
        self.assertEqual(cm.exception.seconds, 120)

    async def test_photo_set_delete_and_show(self):
        from telethon import errors, functions, types
        photo = types.Photo(id=5, access_hash=6, file_reference=b"r", date=None, sizes=[], dc_id=2)
        t, asked = await self._tg({functions.users.GetFullUserRequest: self.full(photo),
                                   functions.photos.UploadProfilePhotoRequest: SimpleNamespace(photo=photo),
                                   functions.photos.DeletePhotosRequest: [5]})
        uploaded, names = [], []

        async def upload_file(path, **kw):
            uploaded.append(path)
            names.append(kw.get("file_name"))
            return types.InputFile(id=9, parts=1, name="me.jpg", md5_checksum="")

        async def download_profile_photo(who, file=None, download_big=False):
            return demo.demo_png(16, 16) if who == "me" and file is bytes and download_big else None
        t.client.upload_file, t.client.download_profile_photo = upload_file, download_profile_photo
        self.assertTrue((await t.set_photo("C:/tmp/me.jpg"))["photo"])
        up = next(r for r in asked if isinstance(r, functions.photos.UploadProfilePhotoRequest))
        self.assertEqual((uploaded, up.file.id, up.video, bool(up.fallback)), (["C:/tmp/me.jpg"], 9, None, False))
        png = T.DATA / "me2.png"
        png.write_bytes(demo.demo_png(16, 16))
        await t.set_photo(str(png))
        self.assertEqual(names, ["photo.jpg", "photo.png"])                     # тип — по байтам, не по имени .bin
        await t.delete_photo()
        gone = next(r for r in asked if isinstance(r, functions.photos.DeletePhotosRequest))
        self.assertEqual(gone.id, [types.InputPhoto(5, 6, b"r")])               # снимаем именно текущее
        self.assertEqual(await t.my_photo(), ("image/png", demo.demo_png(16, 16)))
        t.client.replies[functions.users.GetFullUserRequest] = self.full(types.PhotoEmpty(id=0))
        with self.assertRaises(UserError) as cm:
            await t.delete_photo()
        self.assertEqual(str(cm.exception), "Фото профиля и так нет")
        t.client.replies[functions.photos.UploadProfilePhotoRequest] = errors.PhotoCropSizeSmallError(request=None)
        with self.assertRaises(UserError) as cm:
            await t.set_photo("C:/tmp/tiny.jpg")
        self.assertEqual(str(cm.exception), "Фото слишком маленькое — выбери побольше")

        async def broken(*a, **kw):
            raise ConnectionError("нет связи")
        t.client.download_profile_photo = broken
        with self.assertLogs("yukogram.tg", "WARNING") as logs:
            self.assertIsNone(await t.my_photo())                               # нет фото или нет связи — None
        self.assertIn("ConnectionError", logs.output[0])

    async def test_privacy_read_and_set_keeps_exceptions(self):
        from telethon import functions, types
        now = {types.InputPrivacyKeyStatusTimestamp: [types.PrivacyValueAllowContacts()],
               types.InputPrivacyKeyPhoneNumber: [types.PrivacyValueAllowUsers(users=[101]),
                                                  types.PrivacyValueDisallowAll()]}
        t, asked = await self._tg({
            functions.account.GetPrivacyRequest: lambda r: types.account.PrivacyRules(
                rules=now.get(type(r.key), [types.PrivacyValueAllowAll()]), chats=[],
                users=[types.User(id=101, access_hash=11)]),
            functions.account.SetPrivacyRequest: lambda r: types.account.PrivacyRules(
                rules=[types.PrivacyValueAllowUsers(users=[101]), types.PrivacyValueAllowContacts()], chats=[],
                users=[])})
        got = await t.privacy()
        self.assertEqual(list(got), ["last_seen", "phone", "photo", "forwards", "calls", "invites"])
        self.assertEqual((got["last_seen"], got["phone"], got["calls"]),
                         ({"value": "contacts", "exceptions": False}, {"value": "nobody", "exceptions": True},
                          {"value": "all", "exceptions": False}))
        self.assertEqual([type(r.key).__name__ for r in asked], [
            "InputPrivacyKeyStatusTimestamp", "InputPrivacyKeyPhoneNumber", "InputPrivacyKeyProfilePhoto",
            "InputPrivacyKeyForwards", "InputPrivacyKeyPhoneCall", "InputPrivacyKeyChatInvite"])
        self.assertEqual(await t.set_privacy("phone", "contacts"), {"value": "contacts", "exceptions": True})
        self.assertIsInstance(asked[-2], functions.account.GetPrivacyRequest)  # исключения — свежие, прямо перед сохранением
        s = asked[-1]
        self.assertIsInstance(s.key, types.InputPrivacyKeyPhoneNumber)
        self.assertEqual(s.rules, [types.InputPrivacyValueAllowUsers(users=[types.InputUser(101, 11)]),
                                   types.InputPrivacyValueAllowContacts()])
        n = len(asked)
        for key, value in (("voice", "nobody"), ("phone", "friends")):        # такой настройки или варианта нет
            with self.assertRaises(UserError):
                await t.set_privacy(key, value)
        self.assertEqual(len(asked), n)

    async def test_needs_telegram(self):
        t, asked = await self._tg()
        t.state = "connecting"
        for call in (t.my_profile(), t.update_profile("Я", "", ""), t.check_username("kirill"), t.privacy(),
                     t.set_privacy("phone", "all"), t.delete_photo()):
            with self.assertRaises(UserError) as cm:
                await call
            self.assertEqual(str(cm.exception), "Сначала подключи Telegram в настройках")
        self.assertIsNone(await t.my_photo())
        self.assertEqual(asked, [])


class DemoProfile(T.EngineCase):
    async def test_demo_profile_and_privacy(self):
        t = self.engine.tg
        p = await t.my_profile()
        self.assertEqual((p["id"], p["first_name"], p["last_name"], p["username"], p["photo"], p["premium"]),
                         ("1", "Ты", "(демо)", "demo", True, False))
        await t.update_profile("Ты", "Новый", "о себе")
        self.assertEqual(((await t.my_profile())["about"], t.status()["me"]["name"]), ("о себе", "Ты Новый"))
        self.assertFalse(await t.check_username("max_dota"))
        self.assertTrue(await t.check_username("new_name"))
        with self.assertRaises(UserError) as cm:
            await t.check_username("yukogram")
        self.assertEqual(str(cm.exception), "Это имя продаётся на Fragment — его можно только купить")
        with self.assertRaises(UserError):
            await t.set_username("max_dota")
        self.assertEqual(((await t.set_username("new_name"))["username"], t.me["username"]), ("new_name", "new_name"))
        self.assertIn(("username", "new_name"), t.profile_calls)
        self.assertEqual((await t.my_photo())[0], "image/png")
        png = T.DATA / "me.png"
        png.write_bytes(demo.demo_png(24, 24))
        self.assertTrue((await t.set_photo(str(png)))["photo"])
        self.assertEqual(await t.my_photo(), ("image/png", png.read_bytes()))
        self.assertFalse((await t.delete_photo())["photo"])
        self.assertIsNone(await t.my_photo())
        with self.assertRaises(UserError):
            await t.delete_photo()                                              # фото и так нет
        self.assertEqual((await t.privacy())["phone"], {"value": "nobody", "exceptions": True})
        self.assertEqual(await t.set_privacy("phone", "contacts"), {"value": "contacts", "exceptions": True})
        self.assertEqual((await t.privacy())["phone"]["value"], "contacts")
        self.assertEqual(t.profile_calls[-1], ("privacy", "phone", "contacts"))

    async def test_demo_profile_flood_wait_once(self):
        t = self.engine.tg
        demo.CHAOS["flood_wait"] = 30
        with self.assertRaises(tg.FloodWait):
            await t.update_profile("Ты", "", "")
        self.assertEqual(demo.CHAOS["flood_wait"], 0)
        self.assertEqual(t.profile_calls, [])
        await t.update_profile("Ты", "", "")
        self.assertEqual(t.profile_calls, [("profile", "Ты", "", "")])
