"""Снимок списка чатов — чтобы при запуске чаты были видны сразу, как в Telegram и AyuGram.

Пока Yukogram подключается к Telegram (обычно 5–20 секунд), окно показывает список чатов, каким он был в прошлый
раз: имена и виды чатов, закреп, архив, звук, последнюю строку и время, непрочитанные, вкладки папок Telegram, —
и последние сообщения недавно открытых чатов. Когда Telegram подключится, всё это заменяется свежим.

Снимок обновляется после каждой загрузки списка чатов и с новыми сообщениями (на диск — с задержкой, пачкой)
и при выходе из программы. В нём имена и тексты, поэтому на диске он зашифрован средствами Windows (DPAPI, как
ключи в settings.json): скопированный на другой компьютер или в облако файл ничего не выдаст. На других системах
(и с переменной YUKOGRAM_NO_DPAPI) он лежит как есть — так же, как ключи. Служебный чат Telegram (777000, коды
входа) сюда не попадает никогда. Испорченный, чужой или старого формата снимок молча не читается: список просто
придёт из Telegram, как раньше.
"""
from __future__ import annotations

import copy
import json
import logging
import threading
import time
from collections import OrderedDict
from pathlib import Path

from . import secure
from .config import atomic_write_bytes, safe_json
from .style import media_label

log = logging.getLogger("yukogram")

FILE = "chats-snapshot.bin"
FORMAT = 1
MAX_CHATS = 300     # столько чатов Yukogram и так берёт у Telegram
RECENT_CHATS = 20   # переписки хранятся у стольких последних открытых чатов
RECENT_MSGS = 50    # по столько сообщений: столько окно показывает, открывая чат
SERVICE = 777000    # служебный чат Telegram с кодами входа
# Это Yukogram знает сам (режим, тон, «важный», что он сейчас делает): окну идёт свежее, а не из снимка
ENGINE_FIELDS = frozenset({"mode", "tone", "star", "flag"})
# Пометки окна у сообщений (фильтр, проверка файла, развод, цитата, правки, расшифровка) наводятся заново при показе
MSG_MARKS = frozenset({"filtered", "fc", "scam", "reply", "edits", "heard"})
_DPAPI, _PLAIN = b"YKS1D", b"YKS1P"  # в начале файла: зашифрован / как есть (DPAPI нет)
_ENTROPY = b"Yukogram chats snapshot v1"  # своя «соль»: ключи из settings.json им не расшифровать, и наоборот


def _is_service(cid) -> bool:
    try:
        return int(str(cid)) == SERVICE
    except (TypeError, ValueError):
        return False


def _is_channel(cid) -> bool:
    """Супергруппа или канал: номера сообщений у них свои (как archive.is_channel)."""
    return str(cid).startswith("-100")


def _clean_chat(item) -> dict | None:
    """Чат из списка — без того, что Yukogram знает сам. Негодный (не словарь, без номера или имени)
    и служебный — None."""
    if not isinstance(item, dict):
        return None
    cid, name = item.get("id"), item.get("name")
    if not isinstance(cid, str) or not cid or not isinstance(name, str) or _is_service(cid):
        return None
    return {k: copy.deepcopy(v) for k, v in item.items() if k not in ENGINE_FIELDS}


def _clean_msg(m) -> dict | None:
    if not isinstance(m, dict) or type(m.get("id")) is not int:
        return None
    return {k: copy.deepcopy(v) for k, v in m.items() if k not in MSG_MARKS}


def _line(m: dict) -> str:
    """Последняя строка в списке чатов — как её показывает Telegram: «[фото] подпись»."""
    text = str(m.get("text") or "")
    if m.get("media"):
        text = f"{media_label(str(m['media']), str(m.get('emoji') or ''))} {text}"
    return " ".join(text.split())[:120]


def _same(a: dict, b: dict) -> bool:
    return a["id"] == b["id"] and bool(a.get("out")) == bool(b.get("out"))


class Snapshot:
    """Снимок: в памяти — для окна, на диске — зашифрованным файлом. Методы можно звать из цикла asyncio: на диск
    пишет поток таймера (как у Protect), окно этого не ждёт."""

    SAVE_DELAY = 5.0    # сек: загрузили список или открыли чат — пишем через столько (пачка изменений = одна запись)
    QUIET_DELAY = 60.0  # сек: новые сообщения — не чаще раза в минуту, чтобы шумная группа не гоняла диск (решили мы)

    def __init__(self, path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()  # данные
        self._disk = threading.Lock()   # запись файла: по очереди (берётся раньше замка данных)
        self._timer: threading.Timer | None = None
        self._due = 0.0
        self._dirty = False
        self.me = ""  # чей это снимок: номер аккаунта Telegram
        self._chats: list[dict] = []
        self._folders: list[dict] = []
        self._recent: OrderedDict[str, list[dict]] = OrderedDict()  # чат → последние сообщения; свежеоткрытый — в конце
        self._gen = 0        # сколько раз снимок стирали (clear)
        self._file_gen = -1  # с каким _gen записан файл на диске
        self._clearing: threading.Thread | None = None  # стирает файл в фоне (clear)
        self._load()

    # ---- чтение файла ----

    def _load(self) -> None:
        try:
            raw = self.path.read_bytes()
        except OSError:
            return
        try:
            if raw.startswith(_DPAPI):
                raw = secure.unprotect_bytes(raw[len(_DPAPI):], _ENTROPY)
            elif raw.startswith(_PLAIN):
                raw = raw[len(_PLAIN):]
            else:
                return
            data = json.loads(raw.decode("utf-8"))
        except Exception:  # noqa: BLE001 — испорчен или зашифрован другим пользователем Windows: молча не читаем
            return
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            return
        chats, folders, recent = data.get("chats"), data.get("folders"), data.get("recent")
        self._chats = [c for c in map(_clean_chat, chats if isinstance(chats, list) else []) if c][:MAX_CHATS]
        self._folders = [f for f in (folders if isinstance(folders, list) else []) if isinstance(f, dict)]
        for pair in recent if isinstance(recent, list) else []:
            if not (isinstance(pair, list) and len(pair) == 2 and isinstance(pair[0], str) and pair[0]
                    and not _is_service(pair[0]) and isinstance(pair[1], list)):
                continue
            msgs = [m for m in map(_clean_msg, pair[1]) if m]
            if msgs:
                self._recent[pair[0]] = msgs[-RECENT_MSGS:]
        while len(self._recent) > RECENT_CHATS:
            self._recent.popitem(last=False)
        me = data.get("me")
        self.me = me if isinstance(me, str) else ""

    # ---- для окна (копии: правки снаружи снимок не меняют) ----

    def chats(self) -> list[dict]:
        with self._lock:
            return copy.deepcopy(self._chats)

    def folders(self) -> list[dict]:
        with self._lock:
            return copy.deepcopy(self._folders)

    def chat(self, cid) -> dict | None:
        cid = str(cid)
        with self._lock:
            c = next((x for x in self._chats if x["id"] == cid), None)
            return copy.deepcopy(c) if c is not None else None

    def history(self, cid) -> list[dict] | None:
        """Последние сообщения недавно открытого чата (старые сверху) — или None, если их в снимке нет."""
        with self._lock:
            got = self._recent.get(str(cid))
            return copy.deepcopy(got) if got is not None else None

    # ---- что поменялось ----

    def set_chats(self, items, me: str = "") -> None:
        """Свежий список чатов из Telegram — после каждой его загрузки."""
        clean = [c for c in map(_clean_chat, items or []) if c][:MAX_CHATS]
        me = str(me or "")
        with self._lock:
            if clean == self._chats and (not me or me == self.me):
                return
            self._chats = clean
            if me:
                self.me = me
            self._save(self.SAVE_DELAY)

    def set_folders(self, folders) -> None:
        """Папки Telegram (вкладки над списком) — когда пришли свежие."""
        clean = [copy.deepcopy(f) for f in folders or [] if isinstance(f, dict)]
        with self._lock:
            if clean == self._folders:
                return
            self._folders = clean
            self._save(self.SAVE_DELAY)

    def remember(self, cid, msgs) -> None:
        """Открыли чат: его последние сообщения (как их отдал Telegram) — в снимок, чат становится самым недавним."""
        cid = str(cid)
        if _is_service(cid):
            return
        clean = [m for m in map(_clean_msg, msgs or []) if m][-RECENT_MSGS:]
        with self._lock:
            self._recent.pop(cid, None)
            if clean:
                self._recent[cid] = clean
            while len(self._recent) > RECENT_CHATS:
                self._recent.popitem(last=False)
            self._save(self.SAVE_DELAY)

    def forget(self, cid) -> None:
        """Переписку этого чата — из снимка долой (в чате выключили «Сохранять сообщения»); сам чат в списке остаётся."""
        with self._lock:
            if self._recent.pop(str(cid), None) is not None:
                self._save(self.SAVE_DELAY)

    def keep_recent(self, keeps) -> None:
        """Оставить переписки только тех чатов, где keeps(чат) — правда (правила «Сохранять сообщения»)."""
        with self._lock:
            gone = [cid for cid in self._recent if not keeps(cid)]
            for cid in gone:
                del self._recent[cid]
            if gone:
                self._save(self.SAVE_DELAY)

    def note(self, cid, msg, name: str = "", kind: str = "", keep: bool = True) -> None:
        """Новое сообщение (входящее или своё): последняя строка, время и непрочитанные в списке — как их меняет окно,
        и переписка, если чат недавно открывали. Незнакомый чат с именем — наверх списка. keep=False — сообщения
        этого чата не хранятся (выключено «Сохранять сообщения»): меняется только строка в списке."""
        cid = str(cid)
        m = _clean_msg(msg)
        if m is None or _is_service(cid):
            return
        with self._lock:
            if not keep and self._recent.pop(cid, None) is not None:
                self._save(self.SAVE_DELAY)
            hist = self._recent.get(cid)
            if hist is not None:
                if any(_same(x, m) for x in hist):
                    return  # это сообщение снимок уже видел
                hist.append(m)
                del hist[:-RECENT_MSGS]
            i = next((k for k, x in enumerate(self._chats) if x["id"] == cid), None)
            if i is None and name:
                self._chats.insert(0, {"id": cid, "name": str(name), "kind": str(kind or "private"), "unread": 0,
                                       "last": "", "last_out": False, "t": 0, "can_post": True, "username": "",
                                       "pinned": False, "archived": False, "muted_until": 0, "unread_mark": False})
                del self._chats[MAX_CHATS:]
                i = 0
            if i is not None:
                c = self._chats[i]
                c.update(last=_line(m), last_out=bool(m.get("out")), t=int(m.get("t") or time.time()))
                if not m.get("out"):
                    c["unread"] = int(c.get("unread") or 0) + 1
                if i and not c.get("pinned"):  # как в окне: незакреплённый чат с новым сообщением — наверх
                    self._chats.insert(0, self._chats.pop(i))
            if hist is not None or i is not None:
                self._save(self.QUIET_DELAY)

    def patch(self, cid, msg) -> None:
        """Сообщение изменили — в снимке оно новое."""
        m = _clean_msg(msg)
        if m is None:
            return
        with self._lock:
            for x in self._recent.get(str(cid)) or []:
                if _same(x, m):
                    x.update(m)
                    self._save(self.QUIET_DELAY)
                    return

    def drop(self, chat, ids) -> None:
        """Сообщения удалили — из снимка их тоже долой. chat=None: Telegram не сказал, из какого чата (лички и обычные
        группы — номера там общие на весь аккаунт), как и в своей копии переписки."""
        try:
            gone = {int(i) for i in ids or []}
        except (TypeError, ValueError):
            return
        in_channel = chat is not None and _is_channel(chat)
        with self._lock:
            changed = False
            for cid, hist in self._recent.items():
                if (cid != str(chat)) if in_channel else _is_channel(cid):
                    continue
                keep = [m for m in hist if m["id"] not in gone]
                if len(keep) != len(hist):
                    hist[:] = keep
                    changed = True
            if changed:
                self._save(self.SAVE_DELAY)

    def clear(self) -> None:
        """Забыть всё и стереть файл: вход в Telegram больше не действует, вошёл другой аккаунт, данные из файла.
        В памяти — сразу; файл стирается в фоне (его может держать запись или антивирус), цикл asyncio не ждёт.
        flush() дожидается этого стирания — при выходе из программы снимок прежнего аккаунта не останется."""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            self._dirty = False
            self.me = ""
            self._chats, self._folders = [], []
            self._recent.clear()
            self._gen += 1
            gen = self._gen
            t = self._clearing = threading.Thread(target=self._drop_file, args=(gen,), name="yukogram-snapshot-clear",
                                                  daemon=True)
        t.start()

    def _drop_file(self, gen: int) -> None:
        with self._disk:  # запись, которая уже идёт, закончится раньше — и файл не воскреснет
            with self._lock:
                if self._file_gen == gen:
                    return  # после clear() уже записан новый снимок (другой аккаунт) — его не трогаем
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass
            except OSError as e:
                log.warning("Снимок списка чатов не стёрся: %s", type(e).__name__)

    # ---- запись на диск ----

    def _save(self, delay: float) -> None:
        """(Под замком данных.) Что-то поменялось — записать через delay сек, но не позже уже назначенной записи."""
        self._dirty = True
        due = time.monotonic() + delay
        if self._timer is not None:
            if self._due <= due + 0.5:
                return
            self._timer.cancel()
        self._due = due
        self._timer = threading.Timer(delay, self.flush)
        self._timer.daemon = True
        self._timer.start()

    def flush(self) -> None:
        """Записать, что накопилось (по таймеру, при выходе из программы и в тестах). Сбой не роняет ни таймер, ни
        выход: снимок — только ускорение запуска. Сначала дожидается стирания после clear(). Engine зовёт его
        в потоке (asyncio.to_thread): запись — с fsync, а антивирус может ненадолго держать файл."""
        clearing = self._clearing
        if clearing is not None and clearing is not threading.current_thread():
            clearing.join(10)
        with self._disk:
            while True:
                with self._lock:
                    t, self._timer = self._timer, None
                    if t is not None:
                        t.cancel()
                    dirty, self._dirty = self._dirty, False
                    if not dirty:
                        return
                    gen = self._gen
                    try:
                        text = safe_json({"format": FORMAT, "app": "yukogram", "saved": int(time.time()), "me": self.me,
                                          "chats": self._chats, "folders": self._folders,
                                          "recent": [[k, v] for k, v in self._recent.items()]},
                                         default=lambda _o: None, separators=(",", ":"))
                    except Exception as e:  # noqa: BLE001
                        log.warning("Снимок списка чатов не собрался для записи (%s)", type(e).__name__)
                        return
                if not self._write(text):
                    return
                with self._lock:
                    self._file_gen = gen

    def _write(self, text: str) -> bool:
        data = text.encode("utf-8")
        if secure.available():
            try:
                blob = _DPAPI + secure.protect_bytes(data, _ENTROPY)
            except secure.SecureError as e:  # открытым текстом не пишем: без снимка запуск просто чуть дольше
                log.warning("Снимок списка чатов не зашифровался — не записан (%s)", type(e).__name__)
                return False
        else:
            blob = _PLAIN + data
        try:
            atomic_write_bytes(self.path, blob)
        except OSError as e:
            with self._lock:
                self._dirty = True  # попробуем при следующем изменении или при выходе
            log.warning("Снимок списка чатов не записался на диск (%s)", type(e).__name__)
            return False
        return True
