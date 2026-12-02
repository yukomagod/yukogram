"""Демо-режим: выдуманные чаты и ИИ-заглушка, чтобы посмотреть интерфейс без настройки.

Запуск: python main.py --demo  (данные демо хранятся отдельно, в папке data-demo)
"""
from __future__ import annotations

import array
import asyncio
import copy
import functools
import hashlib
import io
import json
import math
import random
import re
import struct
import sys
import time
import wave
import zipfile
import zlib

from . import exports
from .paths import env

_NOW = time.time()


def demo_slow() -> float:
    """YUKOGRAM_DEMO_SLOW=8 — демо-«Telegram» подключается 8 секунд, как настоящий после запуска: видно, как окно
    сразу показывает чаты и недавние переписки из снимка прошлого запуска. Не число или не больше нуля — сразу."""
    try:
        sec = float(env("DEMO_SLOW") or 0)
    except ValueError:
        return 0.0
    return min(sec, 120.0) if sec > 0 else 0.0


def not_ready_text(state: str, error: str = "") -> str:
    """Как у настоящего Telegram: «ещё подключается» / «нет связи» / «сначала подключи»."""
    from .tg import not_ready_text as text
    return text(state, error)

# Трудные случаи для проверки (см. Engine.demo_scenario): сколько раз ещё «сломаться»
CHAOS = {"ai_down": 0, "style": 0, "flood_wait": 0}

# Демо: что «сказали» в голосовых — расшифровка, которую в настоящем Yukogram делает Telegram
_VOICE_SEED = {"102": "короче я уже в лобби сижу, у нас пятый слот свободный, залетай давай, без тебя не начинаем"}
_VOICE: dict[tuple[str, int], str] = {}


def demo_png(w: int = 320, h: int = 200) -> bytes:
    """Демо-фото: закатное небо градиентом (без Pillow, руками собранный PNG)."""
    rows = []
    for y in range(h):
        k = y / max(1, h - 1)
        r, g, b = int(255 - 60 * k), int(170 - 120 * k), int(90 + 80 * k)
        sun = [(x - w * 0.7) ** 2 + (y - h * 0.55) ** 2 < (h * 0.12) ** 2 for x in range(w)]
        rows.append(b"\x00" + b"".join(bytes((255, 236, 160)) if s else bytes((r, g, b)) for s in sun))

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b""))


@functools.lru_cache(maxsize=1)
def demo_png_full() -> bytes:
    """Демо-фото в полный размер для окна просмотра: один раз на запуск (собирается почти секунду)."""
    return demo_png(1280, 800)


_WAV_RATE = 8000
_STEPS = 12  # шагов огибающей в секунду: слог голоса — 1/12 с


def _env(seconds: float, seed: int, music: bool = False) -> list[float]:
    """Огибающая громкости, шаг 1/12 с: голос — слоги, каждый пятый — тишина, громкость от 0,25 до 1 из seed;
    музыка — ноты по 0,4 с с затуханием. Из неё же — волна голосового (demo_wave) и звук (demo_wav)."""
    n = max(1, math.ceil(seconds * _STEPS))
    if music:
        return [round(math.exp(-2.5 * ((i / _STEPS) % 0.4) / 0.4), 3) for i in range(n)]
    rng = random.Random(seed)
    return [0.0 if i % 5 == 4 else round(rng.uniform(0.25, 1.0), 3) for i in range(n)]


_SCALE = (261.63, 293.66, 329.63, 349.23, 392.0, 440.0, 493.88, 523.25)  # до-мажор


def _tones(n: int, seed: int, music: bool) -> list[float]:
    if music:
        return [_SCALE[(int(i / _STEPS / 0.4) * 3 + int(i / _STEPS / 0.4) // 4) % len(_SCALE)] for i in range(n)]
    rng = random.Random(seed * 7919 + 1)
    return [rng.uniform(170, 260) for _ in range(n)]


@functools.lru_cache(maxsize=16)
def demo_wav(seconds: float, seed: int = 0, music: bool = False) -> bytes:
    """Настоящий звук для демо-голосовых и музыки: WAV, моно, 16 бит, 8 кГц. Одни и те же аргументы — одни и те
    же байты; у каждого голосового (seed — его номер) своя «речь» и своя волна."""
    env = _env(seconds, seed, music)
    tone = _tones(len(env), seed, music)
    total = round(seconds * _WAV_RATE)
    pcm = array.array("h")
    for i in range(total):
        k = min(i * _STEPS // _WAV_RATE, len(env) - 1)
        pcm.append(int(9000 * env[k] * math.sin(2 * math.pi * tone[k] * i / _WAV_RATE)))
    if sys.byteorder == "big":
        pcm.byteswap()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(_WAV_RATE)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


def demo_wave(seconds: float, seed: int = 0) -> list[int]:
    """Волна демо-голосового: WAVE_BARS столбиков 0–31 из той же огибающей, что у demo_wav."""
    from .tg import WAVE_BARS
    from .voice import waveform
    return list(waveform(_env(seconds, seed, False), WAVE_BARS))


def _fake_pe(strings: list[str]) -> bytes:
    """Учебная «программа»: только заголовок и строки — ничего не делает и запуститься не может."""
    dos = bytearray(b"MZ" + b"\0" * 0x3E)
    struct.pack_into("<I", dos, 0x3C, 0x40)
    opt = bytearray(240)
    struct.pack_into("<H", opt, 0, 0x20B)
    struct.pack_into("<H", opt, 68, 2)
    struct.pack_into("<I", opt, 108, 16)
    struct.pack_into("<II", opt, 112 + 8 * 14, 0x2000, 0x48)  # «.NET»
    sect = struct.pack("<8sIIIIIIHHI", b".text", 0x1000, 0x1000, 0x200, 0x200, 0, 0, 0, 0, 0x60000020)
    head = bytes(dos) + b"PE\0\0" + struct.pack("<HHIIIHH", 0x8664, 1, 0, 0, 0, 240, 0x22) + bytes(opt) + sect
    head += b"\0" * (0x200 - len(head)) + b"\0" * 0x200
    return head + b"\0".join(s.encode("utf-16-le") for s in strings)


def demo_file(name: str) -> bytes:
    """Содержимое учебных файлов демо-режима."""
    if name.endswith(".scr"):
        # части строк склеиваются тут, чтобы в исходнике не лежали «подписи» настоящих стиллеров
        return _fake_pe(["Google\\Chrome\\User Data\\Default\\" + "Login" + " Data", "Local" + " State",
                         "Crypt" + "Unprotect" + "Data", "Telegram Desktop\\" + "tdata", "wallet" + ".dat",
                         "https://api.tele" + "gram.org/bot000:demo/send" + "Document?chat_id=0", "\\Exo" + "dus\\"])
    if name.endswith(".zip"):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("Setup.exe", _fake_pe(["demo"]))
            z.writestr("Пароль 2026.txt", "пароль: 2026")
        raw = bytearray(buf.getvalue())
        for sig, at in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):  # «под паролем» — как настоящие такие архивы
            i = raw.find(sig)
            while i >= 0:
                raw[i + at] |= 0x01
                i = raw.find(sig, i + 4)
        return bytes(raw)
    return (b"%PDF-1.7\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n2 0 obj << /Type /Pages /Count 0 >> endobj\n"
            b"trailer << /Root 1 0 R >>\n%%EOF\n")


_DEMO_FILES = {"фото_с_дачи.scr": "PWS:Win32/RedLine.Demo", "чит_на_доту_2026.zip": "", "Отчёт_за_октябрь.pdf": ""}


def fake_engines(name: str, category: str) -> list[dict]:
    """Демо: как ответил бы Защитник Windows (без настоящей проверки)."""
    threat = _DEMO_FILES.get(name, "")
    if threat:
        return [{"engine": "defender", "title": "Защитник Windows", "status": "detected", "name": threat},
                {"engine": "signature", "title": "Подпись", "status": "none", "signer": ""}]
    if category in ("media", "text"):
        return []
    return [{"engine": "defender", "title": "Защитник Windows", "status": "clean"}]


# «Чему научился» в демо: сколько как будто лежит в свежих базах (самих записей нет — только числа)
DEMO_COUNTS = {"samples": 48213, "servers": 9870, "links": 31502}
DEMO_KEY = "demo"


class FakeFeeds:
    """Демо: свежие базы abuse.ch без сети — каждый раз несколько выдуманных записей."""

    from .feeds import FeedError  # noqa: F401 — как у настоящих feeds

    def malwarebazaar(self, key, fetch=None):
        now = int(time.time())
        fams = ("Lumma Stealer", "AgentTesla", "Remcos", "AsyncRAT", "Vidar")
        return [{"sha256": hashlib.sha256(f"demo-{now}-{i}".encode()).hexdigest(), "family": random.choice(fams),
                 "ftype": "exe", "fname": "invoice.exe", "first_seen": now} for i in range(random.randint(2, 5))]

    def threatfox(self, key, days, fetch=None):
        now = int(time.time())
        return ([{"value": f"c2-{random.randint(1000, 9999)}.top", "kind": "host", "family": "Lumma Stealer",
                  "first_seen": now, "last_seen": now}], [])

    def urlhaus(self, key, fetch=None):
        now = int(time.time())
        return [{"value": f"http://files-{random.randint(100, 999)}.example/setup.exe", "kind": "url", "family": "",
                 "first_seen": now, "last_seen": now}]


def seed_threats(db) -> None:
    """Демо: базы «обновлены» 2 часа назад, два файла выучены «раньше», канал с читами — с −реп."""
    if db.meta().get("demo"):
        return
    now = int(time.time())
    for src, n in (("malwarebazaar", 3812), ("threatfox", 1204), ("urlhaus", 2655)):
        db.set_meta(src, ok=True, added=n, t=now - 7200)
    db.set_meta("sync", t=now - 7200, ok=True)
    db.set_meta("demo", **DEMO_COUNTS)
    rnd = random.Random(7)
    db.learn("demo:1", [("sha", hashlib.sha256(b"demo-screen").hexdigest()), ("name_size", "скрин_экрана.scr|734208"),
                        ("bot", "7000000001:DemoDemoDemoDemoDemoDemoDemoDemo12")], "full",
             {"name": "скрин_экрана.scr", "kind": "stealer", "sender": "Стас", "chat": "Стас",
              "t": now - 13 * 86400})
    db.learn("demo:2", [("sha", hashlib.sha256(b"demo-robux").hexdigest()),
                        ("host", "45.12.33.1:7777")], "weak",
             {"name": "free_robux_" + str(rnd.randint(10, 99)) + ".exe", "kind": "rat", "sender": "",
              "chat": "Открытая группа про доту", "t": now - 4 * 86400})
    db.set_rep("c:777", "channel", "Читы и моды FREE", -1)


def _file_msg(name: str, extra: dict | None = None) -> dict:
    data = demo_file(name)
    return {"file": {"name": name, "size": len(data), "mime": "application/octet-stream", "doc": "demo-" + name},
            **(extra or {})}


# id людей в демо: в личке id чата совпадает с id человека — так Yukogram узнаёт его и в группах
_UIDS = {"Аня": "101", "Макс": "102", "Мама": "103", "Ирина Петровна": "201", "Артём": "202",
         "Света": "104", "Служба поддержки Telegram": "105", "Дмитрий": "106", "Игорь": "307", "Ольга": "308"}
# Кого нет в твоих контактах: с ними и пишут мошенники
_STRANGERS = frozenset({"Служба поддержки Telegram", "Дмитрий", "Игорь", "Ольга"})


def _contact(who: str) -> bool:
    return who in _UIDS and who not in _STRANGERS


def _url(url: str) -> dict:
    """Ссылка, написанная в тексте как есть (в Telegram — MessageEntityUrl)."""
    return {"url": url, "text": url, "via": "url"}


def _m(i: int, out: bool, mins_ago: float, text: str, who: str = "", media: str = "", emoji: str = "") -> dict:
    return {"id": i, "out": out, "t": int(_NOW - mins_ago * 60), "who": "" if out else who, "text": text,
            "media": media, "emoji": emoji, "fwd": False, "sid": "" if out else _UIDS.get(who, "")}


def _chat(name: str, kind: str, script: list[tuple]) -> dict:
    """script: (минут назад, кто, текст[, медиа, эмодзи]); кто = "я" — это ты."""
    msgs = []
    for i, row in enumerate(script, 1):
        mins, who, text = row[0], row[1], row[2]
        media = row[3] if len(row) > 3 else ""
        emoji = row[4] if len(row) > 4 else ""
        out = who == "я"
        m = _m(i, out, mins, text, "" if out else who, media, emoji)
        if len(row) > 5:
            m.update(row[5])
        if media == "voice":  # демо-голосовое: длительность — как у настоящего
            m["dur"] = 7
        msgs.append(m)
    return {"name": name, "kind": kind, "msgs": msgs}


D = 24 * 60  # минут в сутках


def _seed() -> dict:
    a, mx, mom = "Аня", "Макс", "Мама"
    sv, sup, dm = "Света", "Служба поддержки Telegram", "Дмитрий"
    return _dress_media(_dress({
        "101": _chat("Аня", "private", [
            (6 * D, a, "привет! как выходные?"), (6 * D - 3, "я", "привет) норм, отсыпался"),
            (6 * D - 3.5, "я", "а у тебя?"), (6 * D - 10, a, "ездили на озеро, было классно"),
            (6 * D - 12, "я", "о, круто)"), (6 * D - 12.5, "я", "фотки покажешь?"), (6 * D - 15, a, "", "photo"),
            (6 * D - 16, "я", "ахах красота"),
            (5 * D, a, "ты видел новый сезон?"), (5 * D - 4, "я", "неа, ещё не начинал"),
            (5 * D - 5, a, "начинай, там жесть"),
            (5 * D - 5.5, a, "вот трейлер, глянь", "video", "", {"dur": 15, "w": 1280, "h": 720, "mime": "video/mp4"}), (5 * D - 9, "я", "ок, вечером гляну)"),
            (4 * D, a, "купила билеты на концерт"), (4 * D - 2, "я", "на какой?)"),
            (4 * D - 3, a, "ну тот, про который говорила"), (4 * D - 6, "я", "ааа, завидую)"),
            (4 * D - 6.5, "я", "возьми меня в следующий раз ахах"),
            (3 * D, a, "напомни, во сколько у Кати др?"), (3 * D - 5, "я", "в 7 вроде"), (3 * D - 5.5, "я", "щас уточню"),
            (3 * D - 9, "я", "да, в 7)"), (3 * D - 10, a, "спасибо!!"), (3 * D - 12, "я", "ахах да не за что"),
            (1500, a, "ты завтра занят?"), (1490, "я", "ага, весь день"), (1489, "я", "до вечера точно"),
            (1480, a, "ахах бедный"), (1479, a, "", "sticker", "😭"), (1470, "я", "норм, привык уже)"),
            (36, a, "смотри какой закат сегодня", "photo"),
            (34, a, "слушай"), (33, a, "в субботу собираемся у Лены, ты с нами?"),
        ]),
        "102": _chat("Макс", "private", [
            (6 * D, mx, "бро го в субботу в зал"), (6 * D - 2, "я", "го"), (6 * D - 2.5, "я", "во сколько"),
            (6 * D - 4, mx, "в 12"), (6 * D - 6, "я", "ок"),
            (5 * D, mx, "видел матч?"), (5 * D - 3, "я", "бля да"), (5 * D - 3.5, "я", "позорище"),
            (5 * D - 5, mx, "ахах согласен"),
            (4 * D, mx, "скинь ту ссылку"), (4 * D - 1, "я", "щас"), (4 * D - 4, "я", "кинул"), (4 * D - 6, mx, "спс"),
            (3 * D, mx, "как работа?"), (3 * D - 8, "я", "норм"), (3 * D - 8.5, "я", "устал как собака"),
            (3 * D - 10, mx, "держись бро"), (3 * D - 15, "я", "спс)"),
            (2 * D, mx, "опять лагает сервер"), (2 * D - 2, "я", "бля, у меня тоже"), (2 * D - 2.5, "я", "давай завтра"),
            (2 * D - 4, mx, "ок"),
            (300, mx, "го в доту вечером"), (290, "я", "после 10 могу"), (288, mx, "ок"),
            (13, mx, "", "voice"),
            (12, mx, "ну что, заходишь?"),
            (11, mx, "глянь, это ты на фото?)) ахах", "file", "", _file_msg("фото_с_дачи.scr")),
        ]),
        "103": _chat("Мама", "private", [
            (6 * D, mom, "Сынок, как ты? Не болеешь?"), (6 * D - 20, "я", "Привет, мам. Всё хорошо, не болею."),
            (6 * D - 20.5, "я", "Работы много, но справляюсь."), (6 * D - 25, mom, "Ты там хоть ешь нормально?"),
            (6 * D - 40, "я", "Ем, мам, не переживай)"),
            (5 * D, mom, "Ты не забыл, что у бабушки в пятницу юбилей?"),
            (5 * D - 30, "я", "Помню, мам. Подарок уже купил."), (5 * D - 30.5, "я", "Приеду к шести."),
            (5 * D - 35, mom, "Умница"),
            (4 * D, mom, "В воскресенье приедешь на обед?"), (4 * D - 30, "я", "Постараюсь, напишу в субботу."),
            (4 * D - 32, mom, "Хорошо, буду ждать"), (4 * D - 33, "я", "Целую"),
            (3 * D, mom, "Папа спрашивает, починил ли ты кран"),
            (3 * D - 50, "я", "Да, ещё в среду. Передай, что всё работает."), (3 * D - 52, mom, "Передам"),
            (3 * D - 53, "я", "Спасибо, мам. Как у вас дела?"), (3 * D - 60, mom, "Всё хорошо, сынок"),
            (2 * D, mom, "Посмотри прогноз, обещают дождь"), (2 * D - 15, "я", "Спасибо, возьму зонт."),
            (2 * D - 16, mom, "Молодец"),
            (1 * D, mom, "Позвони вечером, если будет время"), (1 * D - 60, "я", "Хорошо, мам, позвоню после работы."),
            (900, mom, "Ты поел?"), (880, "я", "Да, мам, всё норм"), (875, mom, "Хлеба купил?"), (870, "я", "Купил)"),
        ]),
        "-1004": _chat("Работа", "group", [
            (5 * D, "Ирина Петровна", "Коллеги, отчёты до пятницы, пожалуйста"),
            (5 * D - 10, "я", "Хорошо, сделаю до четверга."), (5 * D - 12, "Артём", "принято"),
            (3 * D, "Ирина Петровна", "Кто сможет подменить меня на встрече в среду?"),
            (3 * D - 6, "я", "Ирина Петровна, могу я. Во сколько встреча?"),
            (3 * D - 8, "Ирина Петровна", "В 11, спасибо!"), (3 * D - 9, "я", "Хорошо, буду."),
            (2 * D, "Ирина Петровна", "", "poll", "", {"poll": _poll("Когда корпоратив?", ["в пятницу", "в субботу"],
                                                                      [5, 2], chosen=(0,), closed=True)}),
            (1 * D, "Артём", "кто-нибудь знает, где ключ от переговорки?"),
            (1 * D - 5, "я", "У охраны, я вчера отдавал."),
            (220, "Ирина Петровна", "Коллеги, отчёт во вложении", "file", "", _file_msg("Отчёт_за_октябрь.pdf")),
            (200, "Ирина Петровна", "кто завтра может выйти вместо Димы?"), (190, "Артём", "я не могу"),
        ]),
        "-1005": _chat("Друзья", "group", [
            (4 * D, a, "народ, кто в субботу на шашлыки? я всё организую!!"), (4 * D - 3, mx, "я"),
            (4 * D - 4, "я", "я тоже)"),
            (4 * D - 4.4, mx, "", "voice"), (4 * D - 4.6, a, "", "voice"),
            (4 * D - 4.8, a, "", "videonote", "", {"dur": 9, "w": 384, "h": 384, "mime": "video/mp4"}),
            (4 * D - 5, mx, "", "audio", "", {"dur": 20, "title": "Летняя", "performer": "Демо-группа",
                                              "mime": "audio/wav"}), (4 * D - 6, a, "ура! тогда беру мангал и плед"),
            (4 * D - 6.5, a, "", "gif", "", {"w": 320, "h": 240, "mime": "video/mp4"}),
            (4 * D - 30, a, "только давайте в этот раз никто не сольётся в последний момент, пожалуйста"),
            (3 * D, a, "", "poll", "", {"poll": _poll("Во сколько встречаемся в субботу?", ["в 12", "в 14", "в 16"],
                                                      [2, 1, 0], anon=False)}),
            (3 * D - 2, mx, "", "poll", "", {"poll": _poll("Что берём на шашлыки?", ["мясо", "овощи", "сок", "мангал"],
                                                           [3, 2, 2, 1], total=3, multi=True)}),
            (3 * D - 4, a, "", "poll", "", {"poll": _poll("Сколько будет 2 + 2 × 2?", ["8", "6", "4"], [1, 2, 0],
                                                          quiz=True)}),
            (2 * D, mx, "кто опять сливается с субботы? честно скажите"),
            (2 * D - 5, a, "я немного расстроилась, если честно, я же всё подготовила"),
            (2 * D - 7, mx, "аня не грусти, я буду точно"), (2 * D - 9, "я", "я тоже буду)"),
            (2 * D - 30, mx, "кто хотел чит на доту — держите. пароль: 2026, антивирус ругается — отключите его", "file", "",
             _file_msg("чит_на_доту_2026.zip", {"fwd": True, "fwd_from": {"name": "Читы и моды FREE", "username": "free_cheats_mods",
                                                                         "post": 1337, "kind": "channel", "id": "777", "t": int(_NOW - 3 * D * 60)}})),
            (400, a, "мне сегодня наконец ответили с новой работы, взяли!!"), (395, mx, "красава"),
            (390, "я", "поздравляю!)"),
        ]),
        # «Защита» (2.3): подруга, которую взломали; фальшивая поддержка; «покупатель» просит код; барахолка с ботом
        "104": _chat("Света", "private", [
            (40 * D, sv, "Привет! С днём рождения!! 🎉"), (40 * D - 30, "я", "спасибо)"),
            (12 * D, sv, "займи 500 до завтра? карту дома забыла 🙈"), (12 * D - 4, "я", "ща скину"),
            (12 * D - 5, "я", "кинул"), (12 * D - 6, sv, "спасибо!! завтра верну"),
            (6 * D, sv, "вот фотки с выпускного https://disk.yandex.ru/d/vypusk2016", "", "",
             {"links": [_url("https://disk.yandex.ru/d/vypusk2016")]}),
            (6 * D - 10, "я", "ахах огонь)"),
            (45, sv, "Привет! Извини, что пишу внезапно 🙈 Мою дочку выдвинули на конкурс рисунков, проголосуй за неё, "
                     "пожалуйста 🙏 Голосование тут: https://telegrarn.org/vote/kids-art", "", "",
             {"links": [_url("https://telegrarn.org/vote/kids-art")]}),
        ]),
        "105": _chat("Служба поддержки Telegram", "private", [
            (25, sup, "Здравствуйте! Это служба поддержки Telegram. На ваш аккаунт поступили жалобы, и через 24 часа "
                      "он будет заблокирован. Чтобы сохранить аккаунт, подтвердите его на официальном сайте: telegram.org",
             "", "", {"links": [{"url": "https://telegram-verify.help/login", "text": "telegram.org", "via": "text"}]}),
        ]),
        "106": _chat("Дмитрий", "private", [
            (190, dm, "Здравствуйте! Велосипед ещё продаёте?"), (186, "я", "да, продаю"),
            (184, dm, "Отлично, беру! Оформлю безопасную сделку через Авито: вам сейчас придёт СМС, скиньте код из смс — "
                      "это для подтверждения"),
        ]),
        "-1006": _chat("Барахолка района", "group", [
            (2 * D, "Ольга", "Отдам детскую коляску, почти новая. Самовывоз от метро"),
            (D, "Модератор", "Привет! Это барахолка района: только честные объявления. Прочитай правила и подтверди, "
                             "что ты не бот.", "", "", {
                "links": [{"url": "https://telegra.ph/Pravila-barakholki-11-20", "text": "📜 Правила", "via": "button"},
                          {"url": "https://t.me/baraholka_rayona", "text": "Наш канал", "via": "button"}],
                "buttons": [[{"text": "📜 Правила", "url": "https://telegra.ph/Pravila-barakholki-11-20"},
                             {"text": "✅ Я не бот", "url": "", "kind": "callback"}],
                            [{"text": "Наш канал", "url": "https://t.me/baraholka_rayona"}]]}),
            # «голый» адрес без http:// — Telegram и такой делает ссылкой (так приходит большинство фишинга)
            (300, "Игорь", "Продаю PlayStation 5 почти даром — 15 000 ₽, срочно! Оплата и доставка через Авито: "
                           "avito-dostavka.ru/pay/77812", "", "",
             {"links": [_url("avito-dostavka.ru/pay/77812")]}),
            (120, "Ольга", "кто потерял ключи у пятёрочки? фото тут https://clck.ru/3FbXk2", "", "",
             {"links": [_url("https://clck.ru/3FbXk2")]}),
        ]),
        "-1001000000001": {**_chat("Новости Yukogram", "channel", [
            (3 * D, "Новости Yukogram", "Yukogram 1.24: каналы, профили и глобальный поиск"),
            (2 * D, "Новости Yukogram", "Совет дня: нажми на фото человека в заголовке чата — откроется его профиль"),
            (600, "Новости Yukogram", "Листай переписку вверх — старые сообщения подгружаются сами"),
        ]), "can_post": False},
        # открытые чаты, на которые ты не подписан, — находятся только поиском
        "-1001000000002": {**_chat("Открытая группа про доту", "group", [
            (2 * D, "Гость", "кто играет сегодня?"), (2 * D - 5, "Ещё гость", "я, после 10"),
            (300, "Гость", "го в лобби"),
        ]), "hidden": True, "username": "dota_open"},
        "-1001000000003": {**_chat("Публичный канал о кино", "channel", [
            (4 * D, "Публичный канал о кино", "Топ-5 фильмов недели"), (D, "Публичный канал о кино", "Новый трейлер вышел"),
        ]), "hidden": True, "username": "kino_public", "can_post": False},
        "888": {**_chat("Кира Публичная", "private", []), "hidden": True, "username": "kira_public"},
        # боты: Демо-бот — в списке, Погода-бот — только поиском (после «Запустить» появится в списке)
        "950": {**_chat("Демо-бот", "private", [
            (95, "я", "/start"),
            (94.5, "Демо-бот", _BOT_HELLO, "", "", {"buttons": copy.deepcopy(_BOT_HELLO_BUTTONS),
                                                    "links": copy.deepcopy(_BOT_HELLO_LINKS)}),
            (60, "я", "Погода"),
            (59.5, "Демо-бот", "В демо всегда солнечно ☀️", "", "", {"keyboard": copy.deepcopy(_BOT_KBD)}),
        ]), "bot": True, "username": "yukogram_demo_bot"},
        "951": {**_chat("Погода-бот", "private", []), "bot": True, "hidden": True, "username": "weather_demo_bot"},
    }))


class DemoTG:
    def __init__(self, settings, on_message, on_status) -> None:
        self.settings = settings
        self.on_message = on_message
        self.on_status = on_status
        self.state = "no_creds"
        self.error = ""
        self.me = None
        self._chats = _seed()
        now = int(time.time())
        self._auths = [
            {"hash": "1", "device": "Windows", "app": "Yukogram", "official": False, "country": "Россия",
             "region": "", "ip": "127.0.0.1", "active": now, "created": now - 5 * 86400, "current": True,
             "pending": False, "unconfirmed": False},
            {"hash": "2", "device": "iPhone 15", "app": "Telegram iOS", "official": True, "country": "Россия",
             "region": "", "ip": "10.0.0.2", "active": now - 3600, "created": now - 90 * 86400, "current": False,
             "pending": False, "unconfirmed": False},
            {"hash": "3", "device": "Android", "app": "неизвестное приложение", "official": False,
             "country": "Нидерланды", "region": "", "ip": "10.0.0.3", "active": now - 60, "created": now - 60,
             "current": False, "pending": True, "unconfirmed": True},
        ]
        self._ended: set[str] = set()
        self.blocked: list[tuple[str, str]] = []  # (чат, пользователь) — кого «пожаловались и заблокировали»
        self.on_service = None
        self.on_auth = None
        # номера новых сообщений — всегда новые, как в Telegram (своя копия переписки помнит прошлые запуски)
        self._next = max(5000, int(time.time() * 10) % 10 ** 9)
        # правильный ответ и объяснение викторин демо; ответы ботов — ссылка на задачу, чтобы её не собрал сборщик мусора
        self._quiz = {(cid, m["id"]): _DEMO_QUIZ[m["poll"]["q"]] for cid, c in self._chats.items() for m in c["msgs"]
                      if m.get("poll") and m["poll"]["q"] in _DEMO_QUIZ}
        self._bot_tasks: set = set()
        for cid, c in self._chats.items():  # что «сказали» в демо-голосовых
            for m in c["msgs"]:
                if m.get("media") == "voice" and cid in _VOICE_SEED:
                    _VOICE[(cid, m["id"])] = _VOICE_SEED[cid]

    def status(self) -> dict:
        return {"state": self.state, "error": self.error, "me": self.me, "phone": "+972 (демо)"}

    def ready(self) -> bool:
        return self.state == "ready"

    def chat_info(self, cid: str) -> dict:
        c = self._chats.get(str(cid))
        if not c:
            return {"name": str(cid), "kind": "private"}
        return {"name": c["name"], "kind": c["kind"], "can_post": c.get("can_post", True),
                "joined": not c.get("hidden") or bool(c.get("bot")), "username": c.get("username", ""),
                "bot": bool(c.get("bot")), "deleted": bool(c.get("deleted"))}

    async def search_global(self, q: str, limit: int = 20) -> list[dict]:
        q = q.strip().lstrip("@").lower()
        if len(q) < 2:
            return []
        out = []
        for cid, c in self._chats.items():
            if cid == "777000":
                continue  # служебный чат «Telegram» не показываем никогда
            if q in c["name"].lower() or q in c.get("username", "").lower():
                out.append({"id": cid, "name": c["name"], "kind": c["kind"], "username": c.get("username", ""),
                            "joined": not c.get("hidden") or bool(c.get("bot")),
                            "members": 1200 if c["kind"] != "private" else None, "verified": False,
                            "bot": bool(c.get("bot"))})
        return out[:limit]

    async def authorizations(self) -> list[dict]:
        return [dict(a) for a in self._auths if a["hash"] not in self._ended]

    async def reset_authorization(self, h) -> None:
        self._ended.add(str(h))

    async def password_enabled(self) -> bool:
        return False

    async def report_and_block(self, cid: str, user_id) -> dict:
        self.blocked.append((str(cid), str(user_id)))
        return {"blocked": True, "reported": str(cid) == str(user_id)}

    async def latest_login_code(self) -> str:
        return "12345"

    async def profile(self, pid: str) -> dict:
        c = self._chats.get(str(pid))
        if not c:
            from .config import UserError
            raise UserError("Не нашёл такой профиль")
        base = {"id": str(pid), "name": c["name"], "username": c.get("username", ""), "verified": False,
                "joined": not c.get("hidden"), "kind": c["kind"]}
        if c["kind"] == "private":
            base.update(bio="Демо-профиль: тут было бы «о себе»", phone="", status="был(а) недавно",
                        premium=False, bot=bool(c.get("bot")), deleted=bool(c.get("deleted")), common=1, contact=not c.get("hidden"))
        else:
            base.update(bio="Демо: описание группы или канала", members=1200, online=37)
        return base

    async def join(self, cid: str) -> None:
        c = self._chats.get(str(cid))
        if c:
            c["hidden"] = False

    async def start(self) -> None:
        slow = demo_slow()
        if slow:  # как настоящий Telegram после запуска: сначала «Соединение…», потом готов
            self.state, self.me = "connecting", None
            self.on_status(self.status())
            await asyncio.sleep(slow)
        self.state = "ready"
        self.me = {"id": 1, "name": "Ты (демо)", "username": "demo"}
        self.on_status(self.status())

    async def stop(self) -> None:
        for task in list(self._bot_tasks):  # ответы ботов, что ещё не ушли
            task.cancel()

    async def send_code(self, phone: str) -> None:
        pass

    async def sign_in(self, code: str) -> None:
        pass

    async def sign_in_password(self, password: str) -> None:
        pass

    async def logout(self) -> None:
        pass

    async def dialogs(self, force: bool = False) -> list[dict]:
        out = []
        for cid, c in self._chats.items():
            if c.get("hidden") or not c["msgs"]:
                continue
            last = c["msgs"][-1]
            from .style import msg_text
            unread = 0
            for m in reversed(c["msgs"]):
                if m["out"]:
                    break
                unread += 1
            out.append({"id": cid, "name": c["name"], "kind": c["kind"], "unread": unread,
                        "last": msg_text(last), "last_out": last["out"], "t": last["t"],
                        "can_post": c.get("can_post", True), "username": c.get("username", ""),
                        "bot": bool(c.get("bot")), **self._dialog_extra(cid)})
        out.sort(key=lambda x: -x["t"])
        return out

    async def history(self, cid: str, limit: int = 30, offset_id: int = 0, add_offset: int = 0,
                      search: str = "") -> list[dict]:
        msgs = sorted(self._chats[str(cid)]["msgs"], key=lambda m: m["id"])
        if search:
            msgs = [m for m in msgs if search.lower() in (m.get("text") or "").lower()]
        if offset_id:  # как в Telegram: старше offset_id, а add_offset < 0 — ещё и столько новее
            older = [m for m in msgs if m["id"] < offset_id]
            newer = [m for m in msgs if m["id"] >= offset_id][:max(0, -add_offset)]
            msgs = older[-max(0, limit - len(newer)):] + newer if limit > len(newer) else newer
        return [dict(m) for m in msgs[-limit:]]

    async def kill_session(self) -> None:
        """Демо: Telegram «отозвал» вход — как настоящий TG при AuthKeyUnregistered."""
        from .tg import AUTH_DEAD
        self.state, self.error, self.me = "need_phone", AUTH_DEAD, None
        self.on_status(self.status())

    async def send_scheduled(self, cid: str, text: str, when: float) -> dict:
        self._sched = getattr(self, "_sched", {})
        self._next += 1
        item = {"id": self._next, "text": text, "t": int(when)}
        self._sched.setdefault(str(cid), []).append(item)
        return item

    async def scheduled(self, cid: str) -> list[dict]:
        return sorted(getattr(self, "_sched", {}).get(str(cid), []), key=lambda x: x["t"])

    async def cancel_scheduled(self, cid: str, ids: list[int]) -> None:
        s = getattr(self, "_sched", {})
        s[str(cid)] = [x for x in s.get(str(cid), []) if x["id"] not in set(ids)]

    async def react(self, cid: str, msg_id: int, emoji: str) -> None:
        m = next((x for x in self._chats[str(cid)]["msgs"] if x["id"] == int(msg_id)), None)
        if m is None:
            from .config import UserError
            raise UserError("Нет такого сообщения")
        m["my_reaction"] = emoji
        self.reactions = getattr(self, "reactions", []) + [(str(cid), int(msg_id), emoji)]

    async def send(self, cid: str, messages: list[str], typing: bool = False, mark_read: bool = True,
                   reply_to: int | None = None, pace: dict | None = None, abort=None,
                   stickers: dict | None = None) -> list[dict]:
        from .config import UserError
        from .tg import FloodWait, gap_seconds, typing_seconds
        if not self.ready():
            raise UserError(not_ready_text(self.state, self.error))
        if CHAOS["flood_wait"]:
            seconds, CHAOS["flood_wait"] = CHAOS["flood_wait"], 0
            raise FloodWait(seconds)
        sent = []
        for i, text in enumerate(messages):
            if abort and abort():
                break
            if i:
                await asyncio.sleep(gap_seconds(pace))
            if typing:
                await asyncio.sleep(typing_seconds(text, pace))
            if abort and abort():
                break
            from .reacts import sticker_emoji
            emo = sticker_emoji(text)
            if emo is not None and emo not in (stickers or {}):
                continue  # такого стикера у тебя нет — как в настоящем Telegram, пропускаем
            self._next += 1
            m = {"id": self._next, "out": True, "t": int(time.time()), "who": "", "text": "" if emo else text,
                 "media": "sticker" if emo else "", "emoji": emo or "", "fwd": False}
            if reply_to and not sent:  # ответом уходит только первое сообщение, как в Telegram
                m["reply_to"] = int(reply_to)
            self._chats[str(cid)]["msgs"].append(m)
            sent.append(m)
        c = self._chats[str(cid)]
        if c.get("bot") and sent:  # написал боту — он отвечает (и «Запустить» открывает чат в списке)
            c["hidden"] = False
            task = asyncio.get_running_loop().create_task(self._bot_reply(str(cid), sent[-1]["text"]))
            self._bot_tasks.add(task)
            task.add_done_callback(self._bot_tasks.discard)
        return sent

    async def learning_source(self, cid: str, limit: int | None, progress=None,
                              existing: dict | None = None, checkpoint=None) -> dict | None:
        from .tg import _with_ids, merge_messages
        c = self._chats[str(cid)]
        msgs = [{"id": m["id"], "t": m["t"], "from": "Я" if m["out"] else m["who"],
                 "fid": "me" if m["out"] else (m.get("sid") or "x"), "me": m["out"], "text": m["text"],
                 "media": m["media"], "emoji": m["emoji"], "fwd": False}
                for m in c["msgs"]]
        if existing:  # как в настоящем Telegram: только то, что новее выученного
            last = int(existing.get("last_id") or 0)
            merged, added = merge_messages(existing.get("messages") or [], [m for m in msgs if m["id"] > last])
        else:
            merged = msgs[-limit:] if limit else msgs
            added = len(merged)
        src = exports.make_source(c["name"], c["kind"], merged, "telegram", key=f"demo|{cid}", peer=str(cid))
        src.update(complete=True, added=added)
        return _with_ids(src, existing)

    def demo_sources(self) -> list[dict]:
        """Демо: как будто ты уже выучил стиль по всем этим чатам."""
        out = []
        for cid, c in self._chats.items():
            if c.get("bot"):
                continue  # на ботах стиль не учится
            msgs = [{"t": m["t"], "from": "Я" if m["out"] else m["who"], "fid": "me" if m["out"] else (m.get("sid") or "x"),
                     "me": m["out"], "text": m["text"], "media": m["media"], "emoji": m["emoji"], "fwd": False}
                    for m in c["msgs"]]
            out.append(exports.make_source(c["name"], c["kind"], msgs, "telegram", key=f"demo|{cid}", peer=str(cid)))
        return out

    async def photo_bytes(self, cid: str, msg_id: int) -> tuple[str, bytes] | None:
        mine = self.__dict__.get("_media_bytes", {}).get((str(cid), int(msg_id)))
        if mine and mine[0].startswith("image/"):
            return mine
        m = next((x for x in self._chats[str(cid)]["msgs"] if x["id"] == int(msg_id)), None)
        return ("image/png", demo_png()) if m and m.get("media") == "photo" else None

    async def sticker_bytes(self, cid: str, msg_id: int) -> tuple[str, bytes] | None:
        m = next((x for x in self._chats[str(cid)]["msgs"] if x["id"] == int(msg_id)), None)
        return ("image/png", demo_png()) if m and m.get("media") == "sticker" else None

    async def preview_bytes(self, cid: str, msg_id: int, blurry: bool = False) -> tuple[str, bytes] | None:
        mine = self.__dict__.get("_media_bytes", {}).get((str(cid), int(msg_id)))
        if mine and mine[0].startswith("image/"):
            return mine
        m = next((x for x in self._chats[str(cid)]["msgs"] if x["id"] == int(msg_id)), None)
        if not m or m.get("media") not in ("photo", "sticker", "video", "gif", "videonote"):
            return None
        return "image/png", demo_png()

    async def video_file(self, cid: str, msg_id: int, folder, max_bytes: int) -> str | None:
        return None  # в демо роликов нет — Yukogram смотрит обложку

    async def video_thumb(self, cid: str, msg_id: int) -> bytes | None:
        m = next((x for x in self._chats[str(cid)]["msgs"] if x["id"] == int(msg_id)), None)
        return demo_png() if m and m.get("media") in ("video", "gif", "videonote") else None

    async def voice_file(self, cid: str, msg_id: int, folder) -> str | None:
        return None  # в демо звука нет: голосовые «расшифровывает Telegram» (см. _VOICE)

    async def transcribe(self, cid: str, msg_id: int) -> dict:
        from .tg import VoiceUnavailable
        text = _VOICE.get((str(cid), int(msg_id)))
        if not text:
            raise VoiceUnavailable("в демо у этого голосового нет расшифровки")
        await asyncio.sleep(0.3)
        return {"text": text, "trial_left": None}

    async def simulate(self, cid: str, text: str, media: str = "") -> None:
        c = self._chats[str(cid)]
        self._next += 1
        last_in = next((x["who"] for x in reversed(c["msgs"]) if not x["out"] and x["who"]), "Ирина Петровна")
        who = c["name"] if c["kind"] == "private" else last_in
        m = {"id": self._next, "out": False, "t": int(time.time()), "who": who, "text": text, "media": media,
             "emoji": "", "fwd": False, "sid": _UIDS.get(who, "")}
        if media == "video":
            m["dur"] = 15
        if media == "voice":
            m["dur"] = 6
            m.update(mime="audio/wav", wave=demo_wave(6, self._next), unheard=True)
            _VOICE[(str(cid), self._next)] = text or "алло, ты тут? перезвони как сможешь, есть разговор"
            m["text"] = ""
        c["msgs"].append(m)
        await self.on_message({"chat_id": str(cid), "name": c["name"], "kind": c["kind"], "mentioned": True,
                               "reply_to_me": False, "contact": _contact(who), "tg_scam": False,
                               "bot": bool(c.get("bot")), "from_bot": bool(c.get("bot"))}, dict(m))

    def demo_incoming(self) -> list[tuple[dict, dict]]:
        """Демо: входящие от людей в личках и группах — как будто они пришли, пока Yukogram работал (по ним «Защита»
        ставит пометки). Боты и каналы — нет: их Yukogram проверяет только при показе переписки."""
        out = []
        for cid, c in self._chats.items():
            if c.get("hidden") or c["kind"] not in ("private", "group"):
                continue
            for m in c["msgs"]:
                who = c["name"] if c["kind"] == "private" else m.get("who", "")
                if m["out"] or who not in _UIDS:
                    continue
                info = {"chat_id": cid, "name": c["name"], "kind": c["kind"], "contact": _contact(who), "tg_scam": False}
                out.append((info, dict(m)))
        return out

    def _find(self, cid: str, msg_id: int) -> dict | None:
        c = self._chats.get(str(cid))
        return next((m for m in (c or {}).get("msgs", []) if m["id"] == int(msg_id)), None) if c else None

    async def file_meta(self, cid: str, msg_id: int) -> dict | None:
        m = self._find(cid, msg_id)
        if not m or m.get("media") != "file":
            return None
        c = self._chats[str(cid)]
        who = c["name"] if c["kind"] == "private" else m.get("who", "")
        sender = {} if m["out"] else {"name": who, "username": "", "id": _UIDS.get(who, ""), "kind": "user",
                                      "contact": _contact(who), "bot": False, "scam": False, "fake": False, "verified": False}
        meta = {**m["file"], "text": m.get("text", ""), "out": m["out"], "t": m["t"], "sender": sender, "first": False}
        if m.get("fwd_from"):
            meta["fwd"] = {**m["fwd_from"], "scam": False, "fake": False}
        return meta

    async def file_bytes(self, cid: str, msg_id: int, max_bytes: int) -> bytes | None:
        m = self._find(cid, msg_id)
        if not m or m.get("media") != "file":
            return None
        data = demo_file(m["file"]["name"])
        await asyncio.sleep(0.6)  # «скачивается»
        return data if len(data) <= max_bytes else None

    async def file_head(self, cid: str, msg_id: int, n: int = 1 << 16) -> bytes:
        m = self._find(cid, msg_id)
        return demo_file(m["file"]["name"])[:n] if m and m.get("media") == "file" else b""

    async def go_offline(self) -> None:
        self.offline_calls = getattr(self, "offline_calls", 0) + 1

    async def mark_read(self, cid: str) -> None:
        self.read_marks = getattr(self, "read_marks", []) + [str(cid)]

    async def message_text(self, cid: str, msg_id: int) -> str:
        m = next((x for x in self._chats[str(cid)]["msgs"] if x["id"] == int(msg_id)), None)
        return (m or {}).get("text") or ""

    async def simulate_edit(self, cid: str, msg_id: int, text: str) -> None:
        """Демо: собеседник изменил сообщение."""
        c = self._chats[str(cid)]
        m = next(x for x in c["msgs"] if x["id"] == int(msg_id))
        m["text"] = text
        m["edit_t"] = int(time.time())
        if getattr(self, "on_edited", None):
            await self.on_edited({"chat_id": str(cid), "name": c["name"], "kind": c["kind"]}, dict(m))

    async def simulate_delete(self, cid: str, ids: list[int], tell_chat: bool = False) -> None:
        """Демо: сообщения удалили. Как в настоящем Telegram, для лички чат не сообщается."""
        c = self._chats[str(cid)]
        c["msgs"] = [x for x in c["msgs"] if x["id"] not in set(ids)]
        if getattr(self, "on_deleted", None):
            await self.on_deleted(str(cid) if tell_chat else None, list(ids))

    # ---- вложения, стикеры, гифки ----

    @property
    def sent_media(self) -> list[dict]:
        """Каждый вызов send_media / send_doc: chat, groups, caption, reply_to, mark_read, typing, doc."""
        return self.__dict__.setdefault("_sent_media", [])

    def _own_msg(self, cid: str, media: str, text: str = "", emoji: str = "", **extra) -> dict:
        self._next += 1
        m = {"id": self._next, "out": True, "t": int(time.time()), "who": "", "text": text, "media": media,
             "emoji": emoji, "fwd": False, **extra}
        self._chats[str(cid)]["msgs"].append(m)
        return m

    async def send_media(self, cid: str, groups: list[list[dict]], caption: str = "", reply_to: int | None = None,
                         mark_read: bool = True, typing: bool = False, progress=None, on_sent=None) -> list[dict]:
        from pathlib import Path
        from .config import UserError
        from .tg import FloodWait
        if not self.ready():
            raise UserError(not_ready_text(self.state, self.error))
        if CHAOS["flood_wait"]:
            seconds, CHAOS["flood_wait"] = CHAOS["flood_wait"], 0
            raise FloodWait(seconds)
        self.sent_media.append({"chat": str(cid), "groups": groups, "caption": caption, "reply_to": reply_to,
                                "mark_read": mark_read, "typing": typing, "doc": None})
        total = sum(int(i.get("size") or 0) for g in groups for i in g) or 1
        of = sum(len(g) for g in groups)
        done = n = 0
        sent = []
        for gi, group in enumerate(groups):
            for item in group:
                n += 1
                await asyncio.sleep(0.05)  # «загружается»: видно ход, и работает отмена
                done += int(item.get("size") or 0)
                if progress:
                    progress(min(total, done), total, n, of)
            went = []  # группа (альбом) уходит разом, как в настоящем Telegram, — когда загрузилась вся
            for k, item in enumerate(group):
                kind = item.get("kind") or "file"
                extra = {}
                if kind in ("voice", "video", "audio"):
                    extra["dur"] = int(round(item.get("dur") or 0))
                if kind == "file":
                    extra["file"] = {"name": item.get("name") or "файл", "size": int(item.get("size") or 0),
                                     "mime": item.get("mime") or "application/octet-stream",
                                     "doc": "demo-" + (item.get("name") or "файл")}
                if reply_to and not sent and not went:  # ответом уходит только первое сообщение
                    extra["reply_to"] = int(reply_to)
                m = self._own_msg(cid, kind, caption if gi == 0 and k == 0 else "", **extra)
                if kind in ("photo", "voice"):  # то, что пользователь отправил, потом видно и слышно в окне
                    try:
                        data = Path(item["path"]).read_bytes() if int(item.get("size") or 0) <= 20 << 20 else b""
                    except OSError:
                        data = b""
                    if data:
                        self.__dict__.setdefault("_media_bytes", {})[(str(cid), m["id"])] = (
                            item.get("mime") or ("audio/ogg" if kind == "voice" else "image/png"), data)
                went.append(m)
            sent += went
            if on_sent and group:
                on_sent(went)
        return sent

    async def sticker_panel(self) -> dict:
        stickers = [s for st in _DEMO_SETS for s in _demo_set_stickers(st["id"])]
        return {"recent": stickers[:4], "faved": stickers[6:8],
                "sets": [{"id": st["id"], "title": st["title"], "count": len(st["emoji"])} for st in _DEMO_SETS]}

    async def sticker_set(self, set_id: str) -> list[dict]:
        from .config import UserError
        out = _demo_set_stickers(str(set_id))
        if not out:
            raise UserError("Не нашёл этот набор — открой панель ещё раз")
        return out

    async def saved_gifs(self) -> list[dict]:
        return [{"id": i, "w": w, "h": h} for i, w, h in _DEMO_GIFS]

    async def doc_thumb(self, doc_id: str) -> tuple[str, bytes] | None:
        return ("image/png", demo_png()) if _demo_doc(str(doc_id)) else None

    async def send_doc(self, cid: str, doc_id: str, reply_to: int | None = None, mark_read: bool = True) -> dict:
        from .config import UserError
        from .tg import FloodWait
        if not self.ready():
            raise UserError(not_ready_text(self.state, self.error))
        doc = _demo_doc(str(doc_id))
        if doc is None:
            raise UserError("Не нашёл этот стикер — открой панель ещё раз")
        if CHAOS["flood_wait"]:
            seconds, CHAOS["flood_wait"] = CHAOS["flood_wait"], 0
            raise FloodWait(seconds)
        self.sent_media.append({"chat": str(cid), "groups": [], "caption": "", "reply_to": reply_to,
                                "mark_read": mark_read, "typing": False, "doc": str(doc_id)})
        return self._own_msg(cid, doc[0], emoji=doc[1], **({"reply_to": int(reply_to)} if reply_to else {}))

    async def voice_bytes(self, cid: str, msg_id: int) -> bytes | None:
        got = self.__dict__.get("_media_bytes", {}).get((str(cid), int(msg_id)))
        return got[1] if got and got[0].startswith("audio/") else None

    # ---- действия с чатом, папки Telegram ----

    @property
    def _cf(self) -> dict[str, dict]:
        """Флаги чатов (pinned, archived, muted_until, unread_mark, contact, blocked, read_upto) по id."""
        return self.__dict__.setdefault("_chat_flags", _demo_chat_flags())

    @property
    def chat_calls(self) -> list[tuple]:
        """Вызовы действий с чатом (их пишет задача 2): (действие, чат, ...)."""
        return self.__dict__.setdefault("_chat_calls", [])

    def _dialog_extra(self, cid: str) -> dict:
        f = self._cf.get(str(cid), {})
        out = {"pinned": bool(f.get("pinned")), "archived": bool(f.get("archived")),
               "muted_until": int(f.get("muted_until") or 0), "unread_mark": bool(f.get("unread_mark")),
               "contact": bool(f.get("contact"))}
        if "read_upto" in f:  # «Прочитано» обнуляет счётчик
            out["unread"] = sum(1 for m in self._chats[str(cid)]["msgs"]
                                if not m["out"] and not m.get("service") and m["id"] > f["read_upto"])
        return out

    def chat_flags(self, cid: str) -> dict:
        f = self._cf.get(str(cid), {})
        return {"pinned": bool(f.get("pinned")), "archived": bool(f.get("archived")),
                "muted_until": int(f.get("muted_until") or 0), "unread_mark": bool(f.get("unread_mark"))}

    def muted(self, cid: str) -> bool:
        return self.chat_flags(cid)["muted_until"] > time.time()

    async def folders(self) -> list[dict]:
        import copy
        return copy.deepcopy(_DEMO_FOLDERS)

    async def is_blocked(self, cid: str) -> bool:
        return bool(self._cf.get(str(cid), {}).get("blocked"))

    # ---- действия с чатом: звук, закреп, архив, очистка, выход, блок, новая группа ----

    def _chat_guard(self, call: tuple, cid: str | None = None, allow: tuple = (), refuse: str = "",
                    calls: list | None = None) -> dict | None:
        """Общие проверки действий: Telegram подключён, не служебный чат, не «флуд-вейт», подходящий вид чата.
        Только после них вызов попадает в calls (если не задан — в chat_calls). allow — допустимые chat_type
        (пусто — любые)."""
        from .config import UserError
        from .tg import SERVICE_CHAT, SERVICE_CHAT_TEXT, FloodWait, chat_type
        if not self.ready():
            raise UserError(not_ready_text(self.state, self.error))
        if cid is not None and int(cid) == SERVICE_CHAT:
            raise UserError(SERVICE_CHAT_TEXT)
        if CHAOS["flood_wait"]:
            seconds, CHAOS["flood_wait"] = CHAOS["flood_wait"], 0
            raise FloodWait(seconds)
        c = None
        if cid is not None:
            c = self._chats.get(str(cid))
            if c is None:
                raise UserError("Не нашёл этот чат в Telegram")
            if allow and chat_type(str(cid), c["kind"]) not in allow:
                raise UserError(refuse)
        (self.chat_calls if calls is None else calls).append(call)
        return c

    def _set_cf(self, cid: str, **flags) -> None:
        self._cf.setdefault(str(cid), {}).update(flags)

    def _service_msg(self, c: dict, text: str) -> int:
        """Единственная строка-«служебка» в чате (очистка, создание); отмечена прочитанной. Отдаёт её номер."""
        self._next += 1
        c["msgs"] = [{"id": self._next, "out": False, "t": int(time.time()), "who": "Telegram", "text": text,
                      "media": "", "emoji": "", "fwd": False, "sid": "", "service": True}]
        return self._next

    async def _forget_sent(self, msgs: list[dict]) -> None:
        """Сообщает об удалении только свежих сообщений демо (номера выше 5000): сид-номера повторяются
        в разных чатах, а архив ищет удалённое по номеру."""
        ids = [m["id"] for m in msgs if m["id"] > 5000]
        if ids and getattr(self, "on_deleted", None):
            await self.on_deleted(None, ids)

    async def set_mute(self, cid: str, until: int) -> int:
        self._chat_guard(("mute", str(cid), until), cid)
        self._set_cf(cid, muted_until=int(until))
        return int(until)

    async def set_pinned(self, cid: str, pinned: bool) -> None:
        self._chat_guard(("pin", str(cid), pinned), cid)
        self._set_cf(cid, pinned=pinned)

    async def set_archived(self, cid: str, archived: bool) -> None:
        self._chat_guard(("archive", str(cid), archived), cid)
        self._set_cf(cid, archived=archived)

    async def set_unread_mark(self, cid: str, unread: bool) -> None:
        self._chat_guard(("unread", str(cid), unread), cid)
        self._set_cf(cid, unread_mark=unread)

    async def read_chat(self, cid: str) -> None:
        c = self._chat_guard(("read", str(cid)), cid)
        self._set_cf(cid, read_upto=max((m["id"] for m in c["msgs"]), default=0), unread_mark=False)
        await self.mark_read(cid)

    async def clear_history(self, cid: str, both: bool = False) -> None:
        c = self._chat_guard(("clear", str(cid), both), cid, ("private", "basic", "super"),
                             "В канале историю очистить нельзя — можно только отписаться")
        old = c["msgs"]
        self._set_cf(cid, read_upto=self._service_msg(c, "История очищена"))
        await self._forget_sent(old)

    async def delete_chat(self, cid: str, both: bool = False) -> None:
        c = self._chat_guard(("delete", str(cid), both), cid, ("private", "basic"), "Из этого чата можно только выйти")
        await self._forget_sent(c["msgs"])
        c["msgs"], c["hidden"] = [], True

    async def leave(self, cid: str) -> None:
        c = self._chat_guard(("leave", str(cid)), cid, ("super", "channel"),
                             "Из обычной группы выходят через «Удалить чат»")
        c["hidden"] = True

    async def set_blocked(self, cid: str, blocked: bool) -> None:
        self._chat_guard(("block", str(cid), blocked), cid, ("private",), "Заблокировать можно только человека")
        self._set_cf(cid, blocked=blocked)

    async def create_chat(self, kind: str, title: str, about: str = "", members: list[str] | None = None) -> dict:
        self._chat_guard(("create", kind, title, about, members))
        k = self.__dict__["_created"] = self.__dict__.get("_created", 0) + 1
        cid = str(-1001000000100 - (k - 1))
        c = self._chats[cid] = {**_chat(title, kind, []), "can_post": True}
        text = f"Группа «{title}» создана" if kind == "group" else f"Канал «{title}» создан"
        self._set_cf(cid, read_upto=self._service_msg(c, text))
        # «Макс» не даёт звать себя в группы — как у людей с закрытыми настройками приглашений
        return {"id": cid, "name": title, "kind": kind, "missing": [m for m in members or [] if str(m) == "102"]}

    # ---- контакты ----

    @property
    def _dc(self) -> dict[str, dict]:
        """Контакты демо (id → запись). own — как человек назван в чатах без контакта; кому чата нет — заводим пустой."""
        d = self.__dict__.get("_demo_contacts")
        if d is None:
            d = self.__dict__["_demo_contacts"] = {}
            for cid, rec in _DEMO_CONTACTS.items():
                rec = dict(rec)
                full = " ".join(x for x in (rec["first"], rec["last"]) if x)
                if cid in self._chats:
                    rec["own"] = self._chats[cid]["name"]
                else:
                    rec["own"] = full
                    self._chats[cid] = _chat(full, "private", [])
                self._set_cf(cid, contact=True)
                d[cid] = rec
        return d

    @property
    def contact_calls(self) -> list[tuple]:
        """Вызовы действий с контактами: ("import", номер, имя, фамилия), ("save", id, имя, фамилия), ("delete", id)."""
        return self.__dict__.setdefault("_contact_calls", [])

    def _demo_guard(self, call: tuple | None = None, calls: list | None = None) -> None:
        """Telegram подключён и не «флуд-вейт» (один раз, как в send); потом вызов попадает в журнал вызовов."""
        from .config import UserError
        from .tg import FloodWait
        if not self.ready():
            raise UserError(not_ready_text(self.state, self.error))
        if CHAOS["flood_wait"]:
            seconds, CHAOS["flood_wait"] = CHAOS["flood_wait"], 0
            raise FloodWait(seconds)
        if call is not None and calls is not None:
            calls.append(call)

    def _contact_view(self, cid: str) -> dict:
        from .tg import contact_item
        r = self._dc[cid]
        return contact_item(cid, r["first"], r["last"], r["username"], r["phone"], _demo_seen(r["seen"]), r["mutual"])

    def _contact_chat(self, cid: str, name: str) -> None:
        """Чат человека зовётся так, как он записан в контактах, и ему можно писать."""
        c = self._chats.get(cid)
        if c is None:
            self._chats[cid] = _chat(name, "private", [])
        else:
            c["name"], c["hidden"] = name, False

    async def contacts(self) -> list[dict]:
        self._demo_guard()
        return [self._contact_view(cid) for cid in self._dc]

    async def import_contact(self, phone: str, first: str, last: str) -> dict | None:
        self._demo_guard(("import", phone, first, last), self.contact_calls)
        num = "+" + re.sub(r"\D", "", phone or "")
        cid, own = _DEMO_PHONEBOOK.get(num) or next(
            ((k, "") for k, r in self._dc.items() if r["phone"] == num), (None, ""))
        if cid is None:
            return None
        full = " ".join(x for x in (first.strip(), last.strip()) if x) or own
        if cid in self._dc:
            self._dc[cid].update(first=first.strip(), last=last.strip())
        else:
            self._dc[cid] = {"first": first.strip(), "last": last.strip(), "phone": num, "username": "",
                             "seen": "recently", "mutual": False, "own": own}
        self._contact_chat(cid, full)
        self._set_cf(cid, contact=True)
        return self._contact_view(cid)

    async def save_contact(self, uid: str, first: str, last: str) -> dict:
        from .config import UserError
        from .tg import person_id
        if not self.ready():
            raise UserError(not_ready_text(self.state, self.error))
        cid = person_id(uid, (self.me or {}).get("id"))
        self._demo_guard(("save", uid, first, last), self.contact_calls)
        c = self._chats.get(cid)
        if cid not in self._dc:
            if c is None:
                raise UserError("Не нашёл этого человека в Telegram")
            self._dc[cid] = {"first": "", "last": "", "phone": "", "username": "", "seen": "recently",
                             "mutual": False, "own": c["name"]}
        self._dc[cid].update(first=first.strip(), last=last.strip())
        self._contact_chat(cid, " ".join(x for x in (first.strip(), last.strip()) if x) or "Без имени")
        self._set_cf(cid, contact=True)
        return self._contact_view(cid)

    async def delete_contact(self, uid: str) -> dict:
        from .config import UserError
        from .tg import person_id
        if not self.ready():
            raise UserError(not_ready_text(self.state, self.error))
        cid = person_id(uid, (self.me or {}).get("id"))
        self._demo_guard(("delete", uid), self.contact_calls)
        rec = self._dc.pop(cid, None)
        c = self._chats.get(cid)
        if rec is not None and c is not None:
            c["name"] = rec["own"]
        self._set_cf(cid, contact=False)
        return {"id": cid, "name": c["name"] if c else str(cid)}

    async def is_contact(self, uid: str, known: bool | None = None) -> bool:
        return str(uid) in self._dc

    # ---- свой профиль ----

    @property
    def _mp(self) -> dict:
        """Свой профиль демо и его фото: (тип, байты) или None."""
        d = self.__dict__.get("_demo_mp")
        if d is None:
            d = self.__dict__["_demo_mp"] = {**_DEMO_ME, "photo": ("image/png", demo_png(320, 320))}
        return d

    @property
    def _pv(self) -> dict[str, dict]:
        """Конфиденциальность демо: ключ -> {"value", "exceptions"}."""
        d = self.__dict__.get("_demo_pv")
        if d is None:
            d = self.__dict__["_demo_pv"] = {k: {"value": v, "exceptions": e} for k, (v, e) in _DEMO_PRIVACY.items()}
        return d

    @property
    def profile_calls(self) -> list[tuple]:
        """Вызовы действий с профилем: ("profile", имя, фамилия, о себе), ("check", @), ("username", @),
        ("photo", путь), ("photo_delete",), ("privacy", ключ, вариант)."""
        return self.__dict__.setdefault("_profile_calls", [])

    def _me_sync(self) -> None:
        """Имя и @ в статусе — как в профиле; поменялись — окно узнаёт сразу."""
        mp = self._mp
        now = {"name": " ".join(x for x in (mp["first_name"], mp["last_name"]) if x), "username": mp["username"]}
        if any(self.me.get(k) != v for k, v in now.items()):
            self.me.update(now)
            self.on_status(self.status())

    def _profile_view(self) -> dict:
        mp = self._mp
        self._me_sync()
        return {"id": str(self.me["id"]), "first_name": mp["first_name"], "last_name": mp["last_name"],
                "about": mp["about"], "username": mp["username"], "phone": "+972 (демо)",
                "premium": bool(self.me.get("premium")), "photo": mp["photo"] is not None}

    async def my_profile(self) -> dict:
        self._demo_guard()
        return self._profile_view()

    async def update_profile(self, first: str, last: str, about: str) -> dict:
        self._demo_guard(("profile", first, last, about), self.profile_calls)
        self._mp.update(first_name=first.strip(), last_name=last.strip(), about=about.strip())
        return self._profile_view()

    def _username(self, name: str, save: bool):
        """Проверить (save=False) или занять (save=True) имя пользователя; пустое при сохранении — убрать @."""
        from .config import UserError
        from .tg import PROFILE_ERRORS
        self._demo_guard(("username" if save else "check", name), self.profile_calls)
        low = (name or "").strip().lstrip("@").lower()
        if save and not low:
            return ""
        if low in _DEMO_FOR_SALE:
            raise UserError(PROFILE_ERRORS["USERNAME_PURCHASE_AVAILABLE"])
        if low in _DEMO_TAKEN:
            if save:
                raise UserError(PROFILE_ERRORS["USERNAME_OCCUPIED"])
            return False
        return low if save else bool(low)

    async def check_username(self, name: str) -> bool:
        return self._username(name, False)

    async def set_username(self, name: str) -> dict:
        self._mp["username"] = self._username(name, True)
        return self._profile_view()

    async def set_photo(self, path: str) -> dict:
        from .config import UserError
        from .tg import IMAGE_MIMES, image_mime
        self._demo_guard(("photo", path), self.profile_calls)
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError as e:
            raise UserError("Не получилось открыть эту картинку — выбери другую") from e
        mime = image_mime(data)
        if mime not in IMAGE_MIMES:
            raise UserError("Telegram не принял эту картинку — попробуй другую")
        self._mp["photo"] = (mime, data)
        return self._profile_view()

    async def delete_photo(self) -> dict:
        from .config import UserError
        self._demo_guard()
        if self._mp["photo"] is None:
            raise UserError("Фото профиля и так нет")
        self._demo_guard(("photo_delete",), self.profile_calls)
        self._mp["photo"] = None
        return self._profile_view()

    async def my_photo(self) -> tuple[str, bytes] | None:
        return self._mp["photo"]

    async def privacy(self) -> dict[str, dict]:
        from .tg import PRIVACY_KEYS
        self._demo_guard()
        return {k: dict(self._pv[k]) for k, _ in PRIVACY_KEYS}

    async def set_privacy(self, key: str, value: str) -> dict:
        from .config import UserError
        from .tg import PRIVACY_KEYS, PRIVACY_VALUES
        self._demo_guard()
        if key not in dict(PRIVACY_KEYS):
            raise UserError("Не понял, какую настройку поменять")
        if value not in PRIVACY_VALUES:
            raise UserError("Такого варианта здесь нет")
        self.profile_calls.append(("privacy", key, value))
        self._pv[key]["value"] = value  # исключения остаются как были
        return dict(self._pv[key])

    # ---- действия с сообщениями ----

    @property
    def msg_calls(self) -> list[tuple]:
        """Вызовы действий с сообщениями, дошедшие до «Telegram»: ("edit", чат, номер, текст), ("delete", чат, номера,
        revoke), ("forward", откуда, номера, куда, drop_author), ("pin", чат, номер, notify, both),
        ("unpin", чат, номер | None), ("react", чат, номер, emoji), ("vote", чат, номер, [варианты]),
        ("retract", чат, номер), ("poll", чат, вопрос, [варианты], anonymous, multiple, quiz, correct, solution,
        reply_to), ("press", чат, номер, ряд, столбец)."""
        return self.__dict__.setdefault("_msg_calls", [])

    def _msg_ready(self) -> None:
        from .config import UserError
        if not self.ready():
            raise UserError(not_ready_text(self.state, self.error))

    def rights(self, cid: str) -> dict:
        from .tg import msg_rights
        c = self._chats.get(str(cid)) or {}
        if c.get("rights"):
            return dict(c["rights"])
        kind = c.get("kind")
        if not kind:
            try:
                kind = "private" if int(cid) > 0 else "group"
            except (TypeError, ValueError):
                kind = "group"
        return msg_rights(None, kind)

    async def messages(self, cid: str, ids: list[int]) -> list[dict]:
        self._msg_ready()
        c = self._chats.get(str(cid))
        if c is None:
            return []
        by_id = {m["id"]: m for m in c["msgs"] if not m.get("service")}
        return [dict(by_id[int(i)]) for i in ids if int(i) in by_id]

    def _find_msg(self, c: dict, mid) -> dict | None:
        return next((m for m in c["msgs"] if m["id"] == int(mid)), None)

    async def edit_message(self, cid: str, mid: int, text: str) -> dict:
        from .config import UserError
        from .tg import MSG_ERRORS
        c = self._chat_guard(("edit", str(cid), int(mid), text), cid, calls=self.msg_calls)
        m = self._find_msg(c, mid)
        if m is None:
            raise UserError(MSG_ERRORS["MESSAGE_ID_INVALID"])
        m["text"] = text
        m["edit_t"] = int(time.time())
        return dict(m)

    async def delete_messages(self, cid: str, ids: list[int], revoke: bool = True) -> None:
        c = self._chat_guard(("delete", str(cid), [int(i) for i in ids], revoke), cid, calls=self.msg_calls)
        gone = {int(i) for i in ids}
        c["msgs"] = [m for m in c["msgs"] if m["id"] not in gone]  # on_deleted не зовём: свои удаления Telegram не присылает

    async def forward_messages(self, src: str, ids: list[int], to: str, drop_author: bool = False) -> list[dict]:
        from .config import UserError
        from .tg import MSG_ERRORS
        self._chat_guard(("forward", str(src), [int(i) for i in ids], str(to), drop_author), to, calls=self.msg_calls)
        s = self._chats.get(str(src))
        if s is None:
            raise UserError("Не нашёл этот чат в Telegram")
        if self.rights(src)["noforwards"]:
            raise UserError(MSG_ERRORS["CHAT_FORWARDS_RESTRICTED"])
        out = []
        for i in ids:
            m = self._find_msg(s, i)
            if m is None:
                continue
            extra = {k: m[k] for k in ("file", "dur") if k in m}
            out.append(dict(self._own_msg(
                to, m["media"], m["text"], m["emoji"], **extra, fwd=not drop_author,
                fwd_name="" if drop_author else (m.get("fwd_name") or m.get("who") or self.me["name"]))))
        return out

    async def pin(self, cid: str, mid: int, notify: bool = False, both: bool = True) -> None:
        c = self._chat_guard(("pin", str(cid), int(mid), notify, both), cid, calls=self.msg_calls)
        m = self._find_msg(c, mid)
        if m is not None:
            m["pinned"] = True

    async def unpin(self, cid: str, mid: int | None = None) -> None:
        c = self._chat_guard(("unpin", str(cid), None if mid is None else int(mid)), cid, calls=self.msg_calls)
        for m in c["msgs"]:
            if mid is None or m["id"] == int(mid):
                m.pop("pinned", None)

    async def pinned(self, cid: str, limit: int = 20) -> list[dict]:
        self._msg_ready()
        c = self._chats.get(str(cid))
        if c is None:
            return []
        got = sorted((m for m in c["msgs"] if m.get("pinned")), key=lambda m: m["id"], reverse=True)
        return [dict(m) for m in got[:int(limit)]]

    async def set_reaction(self, cid: str, mid: int, emoji: str) -> tuple[list[dict], str]:
        from .config import UserError
        from .tg import MSG_ERRORS
        c = self._chat_guard(("react", str(cid), int(mid), emoji), cid, calls=self.msg_calls)
        if str(cid) in _DEMO_NO_REACTIONS:
            raise UserError(MSG_ERRORS["REACTION_INVALID"])
        m = self._find_msg(c, mid)
        if m is None:
            raise UserError(MSG_ERRORS["MESSAGE_ID_INVALID"])
        rs = [dict(r) for r in m.get("reactions") or []]
        for r in list(rs):
            if r["my"]:  # прежняя своя уходит
                r["n"] -= 1
                r["my"] = False
                if r["n"] <= 0:
                    rs.remove(r)
        if emoji:
            r = next((r for r in rs if r["e"] == emoji), None)
            if r is None:
                rs.append({"e": emoji, "n": 1, "my": True})
            else:
                r["n"] += 1
                r["my"] = True
        m["reactions"], m["my_reaction"] = rs, emoji
        return [dict(r) for r in rs], emoji

    async def simulate_reaction(self, cid: str, mid: int, emoji: str) -> None:
        """Демо: кто-то поставил реакцию с телефона."""
        m = self._find_msg(self._chats[str(cid)], mid)
        rs = m.setdefault("reactions", [])
        r = next((r for r in rs if r["e"] == emoji), None)
        if r is None:
            rs.append({"e": emoji, "n": 1, "my": False})
        else:
            r["n"] += 1
        cb = getattr(self, "on_reactions", None)
        if cb:
            cb(str(cid), int(mid), [dict(r) for r in rs], m.get("my_reaction") or "", False)

    async def simulate_pin(self, cid: str, mid: int, pinned: bool = True) -> None:
        """Демо: сообщение закрепили или открепили с телефона."""
        m = self._find_msg(self._chats[str(cid)], mid)
        if pinned:
            m["pinned"] = True
        else:
            m.pop("pinned", None)
        cb = getattr(self, "on_pins", None)
        if cb:
            cb(str(cid), [int(mid)], bool(pinned))

    # ---- медиа: проигрывание, полный размер, скачивание ----

    @property
    def stream_calls(self) -> list[tuple]:
        """Куски, которые попросило окно: (чат, номер, с, по)."""
        return self.__dict__.setdefault("_stream_calls", [])

    @property
    def save_calls(self) -> list[tuple]:
        """Попытки скачать: (чат, номер)."""
        return self.__dict__.setdefault("_save_calls", [])

    @property
    def listen_calls(self) -> list[tuple]:
        """Отметки «прослушано», дошедшие до «Telegram»: (чат, номер) — только настоящие."""
        return self.__dict__.setdefault("_listen_calls", [])

    def _media_guard(self, cid: str) -> None:
        from .config import UserError
        from .tg import SERVICE_CHAT, SERVICE_CHAT_TEXT
        self._msg_ready()
        if str(cid) == str(SERVICE_CHAT):
            raise UserError(SERVICE_CHAT_TEXT)

    def _media_data(self, cid: str, m: dict) -> tuple[str, bytes] | None:
        """(mime, байты) вложения демо-сообщения; у видео и гифки байтов нет — роликов в демо нет."""
        mine = self.__dict__.get("_media_bytes", {}).get((str(cid), m["id"]))
        if mine:
            return mine
        kind, dur = m.get("media"), m.get("dur") or 7
        if kind in ("voice", "videonote"):
            return "audio/wav", demo_wav(dur, m["id"])
        if kind == "audio":
            return "audio/wav", demo_wav(dur, m["id"], music=True)
        if kind == "photo":
            return "image/png", demo_png_full()
        if kind == "file" and m.get("file"):
            name = m["file"]["name"]
            mime = m["file"].get("mime") or "application/octet-stream"
            if _DEMO_FILES.get(name):
                text = f"Учебный файл демо-режима: здесь был бы опасный «{name}». Настоящий такой файл не открывай."
                return mime, text.encode("utf-8")
            return mime, demo_file(name)
        return None

    async def media_info(self, cid: str, mid: int, fresh: bool = False) -> dict | None:
        """Как TG.media_info (fresh в демо ничего не меняет)."""
        from .tg import save_name
        self._media_guard(cid)
        m = self._find(cid, mid)
        if m is None:
            return None
        data = self._media_data(cid, m)
        kind = m.get("media") or ""
        mime = data[0] if data else str(m.get("mime") or "")
        f = m.get("file") or {}
        return {"kind": kind, "size": len(data[1]) if data else 0, "mime": mime,
                "name": save_name(kind, mime, int(m.get("t") or time.time()), f.get("name", ""), m.get("title", ""),
                                  m.get("performer", "")),
                "doc": str(f.get("doc") or ""),
                "stream": kind in ("voice", "audio", "videonote") and data is not None,
                "ttl": bool(m.get("ttl"))}

    async def stream(self, cid: str, mid: int, start: int, end: int):
        """Байты с start по end включительно, кусками по STREAM_PART."""
        from .config import UserError
        from .tg import STREAM_PART
        self._media_guard(cid)
        self.stream_calls.append((str(cid), int(mid), int(start), int(end)))
        m = self._find(cid, mid)
        data = self._media_data(cid, m) if m else None
        if data is None:
            raise UserError("Этого сообщения уже нет в Telegram")
        pos = int(start)
        while pos <= end and pos < len(data[1]):
            part = data[1][pos:min(end + 1, pos + STREAM_PART)]
            pos += len(part)
            yield part
            await asyncio.sleep(0)

    async def photo_full(self, cid: str, mid: int) -> tuple[str, bytes] | None:
        self._media_guard(cid)
        mine = self.__dict__.get("_media_bytes", {}).get((str(cid), int(mid)))
        if mine and mine[0].startswith("image/"):
            return mine
        m = self._find(cid, mid)
        return ("image/png", demo_png_full()) if m and m.get("media") == "photo" else None

    async def save_media(self, cid: str, mid: int, path: str, progress=None) -> None:
        """Записать вложение в path в четыре шага (в окне видно ход и можно успеть нажать «Отмена»)."""
        from .config import UserError
        self._media_guard(cid)
        self.save_calls.append((str(cid), int(mid)))
        m = self._find(cid, mid)
        if m is None:
            raise UserError("Этого сообщения уже нет в Telegram")
        if m.get("media") in ("video", "gif", "videonote"):
            raise UserError("В демо-режиме видео не скачивается: роликов в демо нет")
        data = self._media_data(cid, m)
        if data is None:
            raise UserError("В этом сообщении нечего скачивать")
        body, total = data[1], len(data[1])
        with open(path, "wb") as f:
            for i in range(1, 5):
                await asyncio.sleep(0.25)
                f.write(body[(i - 1) * total // 4:i * total // 4])
                f.flush()
                if progress:
                    progress(i * total // 4, total)

    async def mark_listened(self, cid: str, mid: int) -> bool:
        self._media_guard(cid)
        m = self._find(cid, mid)
        if m is None or m["out"] or m.get("media") not in ("voice", "videonote") or not m.get("unheard") \
                or m.get("ttl"):
            return False
        m.pop("unheard", None)
        self.listen_calls.append((str(cid), int(mid)))
        return True

    # ---- опросы, кнопки ботов, чаты с ботами ----

    def _poll_msg(self, cid: str, mid: int, check) -> tuple[dict, dict]:
        """Сообщение с опросом для голоса и отмены: проверки действия (Telegram, служебный чат, «подожди»), опрос на месте
        и check(опрос) — текст отказа или "". Отдаёт (сообщение, свежая копия его опроса)."""
        from .config import UserError
        from .tg import POLL_GONE
        c = self._chat_guard(("poll_check", str(cid), int(mid)), cid, calls=[])
        m = self._find_msg(c, mid)
        p = copy.deepcopy(m.get("poll")) if m else None
        why = check(p)
        if why:
            raise UserError(why if p else POLL_GONE)
        return m, p

    @staticmethod
    def _poll_count(p: dict) -> dict:
        """Проценты и «голосовал» — заново по числам в опросе."""
        from .tg import poll_percents
        for o, pct in zip(p["opts"], poll_percents([o["n"] for o in p["opts"]], p["total"])):
            o["pct"] = pct
        p["voted"] = any(o["chosen"] for o in p["opts"])
        return p

    async def vote(self, cid: str, mid: int, options: list[int]) -> dict:
        """Голос в опросе по номерам вариантов; опрос после голоса. В викторине — ещё правильный ответ и объяснение."""
        from .tg import vote_problem
        picks = list(options or ())
        m, p = self._poll_msg(cid, mid, lambda p: vote_problem(p, picks))
        for i in picks:
            p["opts"][i]["n"] += 1
            p["opts"][i]["chosen"] = True
        p["total"] += 1
        quiz = self._quiz.get((str(cid), int(mid)))
        if p["quiz"] and quiz:
            for i, o in enumerate(p["opts"]):
                o["correct"] = i == quiz[0]
            if quiz[1]:
                p["solution"] = quiz[1]
        m["poll"] = self._poll_count(p)
        self.msg_calls.append(("vote", str(cid), int(mid), picks))
        return copy.deepcopy(m["poll"])

    async def retract_vote(self, cid: str, mid: int) -> dict:
        """Отменить свой голос; опрос после отмены."""
        from .tg import retract_problem
        m, p = self._poll_msg(cid, mid, retract_problem)
        for o in p["opts"]:
            if o["chosen"]:
                o["n"] -= 1
                o["chosen"] = False
        p["total"] = max(0, p["total"] - 1)
        m["poll"] = self._poll_count(p)
        self.msg_calls.append(("retract", str(cid), int(mid)))
        return copy.deepcopy(m["poll"])

    async def send_poll(self, cid: str, question: str, options: list[str], anonymous: bool = True,
                        multiple: bool = False, quiz: bool = False, correct: int | None = None, solution: str = "",
                        reply_to: int | None = None, mark_read: bool = True) -> dict:
        """Новый опрос или викторина — как есть: пределы проверил движок. Ушедшее сообщение."""
        self._chat_guard(("poll", str(cid), question, list(options), anonymous, multiple, quiz, correct, solution,
                          reply_to), cid, calls=self.msg_calls)
        extra = {"reply_to": int(reply_to)} if reply_to else {}
        m = self._own_msg(cid, "poll", "", poll=_poll(question, list(options), [0] * len(options), total=0,
                                                       multi=bool(multiple), quiz=bool(quiz), anon=bool(anonymous)),
                          **extra)
        if quiz and correct is not None:
            self._quiz[(str(cid), m["id"])] = (int(correct), solution or "")
        return copy.deepcopy(m)

    async def press(self, cid: str, mid: int, row: int, col: int, text: str) -> dict:
        """Нажать кнопку бота под сообщением — по месту и надписи, как tg.press: {"text", "alert", "url"}. Другая кнопка
        на этом месте — ButtonsChanged со свежим сообщением; не обратный вызов — BUTTON_PHONE; бот молчит — NO_ANSWER."""
        from .config import UserError
        from . import tg
        c = self._chat_guard(("press", str(cid), int(mid), int(row), int(col)), cid, calls=[])
        m = self._find_msg(c, mid)
        if m is None:
            raise UserError("Этого сообщения уже нет в Telegram")
        rows = [r for r in m.get("buttons") or [] if r]
        b = rows[row][col] if 0 <= row < len(rows) and 0 <= col < len(rows[row]) else None
        if b is None or b.get("text") != text:
            raise tg.ButtonsChanged(copy.deepcopy(m))
        if b.get("kind") != "callback":
            raise UserError(tg.BUTTON_PHONE)
        self.msg_calls.append(("press", str(cid), int(mid), int(row), int(col)))
        act, arg = _BOT_PRESS.get(text, ("toast", ""))
        if act == "silent":
            await asyncio.sleep(tg.PRESS_TIMEOUT)
            raise UserError(tg.NO_ANSWER)
        if act in ("edit", "back"):
            m["text"] = _BOT_EDITED if act == "edit" else _BOT_HELLO
            m["buttons"] = copy.deepcopy(_BOT_BACK if act == "edit" else _BOT_HELLO_BUTTONS)
            if act == "edit":
                m.pop("links", None)
            else:
                m["links"] = copy.deepcopy(_BOT_HELLO_LINKS)
            m["edit_t"] = int(time.time())
            on_edited = getattr(self, "on_edited", None)
            if on_edited:
                await on_edited({"chat_id": str(cid), "name": c["name"], "kind": c["kind"], "bot": bool(c.get("bot"))},
                                copy.deepcopy(m))
            return {"text": "", "alert": False, "url": ""}
        return {"text": arg if act in ("toast", "alert") else "", "alert": act == "alert",
                "url": arg if act == "url" else ""}

    async def bot_info(self, cid: str) -> dict:
        """Команды и описание бота; не чат с ботом — NOT_BOT."""
        from .config import UserError
        from .tg import NOT_BOT
        self._chat_guard(("bot_info", str(cid)), cid, calls=[])
        info = _DEMO_BOTS.get(str(cid))
        if info is None:
            raise UserError(NOT_BOT)
        return copy.deepcopy({"commands": info["commands"], "about": info["about"]})

    async def simulate_poll_vote(self, cid: str, mid: int, option: int) -> None:
        """Демо: в опросе проголосовал кто-то ещё."""
        m = self._find_msg(self._chats[str(cid)], mid)
        p = copy.deepcopy(m["poll"])
        p["opts"][option]["n"] += 1
        p["total"] += 1
        m["poll"] = self._poll_count(p)
        on_poll = getattr(self, "on_poll", None)
        if on_poll:
            on_poll(str(cid), int(mid), copy.deepcopy(m["poll"]))

    def _bot_answer(self, cid: str, text: str) -> list[dict]:
        """Что ответит бот на текст: список сообщений (их поля сверх обычных)."""
        t = (text or "").strip()
        cmd = t.split()[0].split("@")[0].lower() if t.startswith("/") else ""
        if str(cid) == "951":
            if cmd == "/start":
                return [{"text": "Привет! Я Погода-бот. Напиши город — скажу погоду (в демо — всегда солнце ☀️)"}]
            return [{"text": f"В городе «{t[:40]}» солнечно ☀️ (это демо)"}]
        if cmd == "/start":
            return [{"text": _BOT_HELLO, "buttons": copy.deepcopy(_BOT_HELLO_BUTTONS),
                     "links": copy.deepcopy(_BOT_HELLO_LINKS)},
                    {"text": "Кнопки — под полем ввода 👇", "keyboard": copy.deepcopy(_BOT_KBD)}]
        if cmd == "/help":
            return [{"text": "Я умею: /start — начать заново, /help — что я умею, /poll — пришлю опрос. "
                             "Жми и кнопки под сообщениями."}]
        if cmd == "/poll":
            return [{"text": "", "media": "poll", "poll": _poll("Что в демо лучше всего?",
                                                                 ["кнопки", "опросы", "всё сразу"], [0, 0, 0])}]
        if t == "Погода":
            return [{"text": "В демо всегда солнечно ☀️"}]
        if t == "🎲 Кубик":
            return [{"text": "Выпало 4 🎲"}]
        if t == "Ответь мне":
            return [{"text": "Как тебя зовут?", "keyboard": {"force": True, "placeholder": "Твоё имя"}}]
        if t == "Скрыть кнопки":
            return [{"text": "Кнопки скрыты. Вернуть — /start", "keyboard": {"hide": True}}]
        return [{"text": "Я демо-бот: понимаю кнопки и команды — набери /"}]

    async def _bot_reply(self, cid: str, text: str) -> None:
        """Бот отвечает на то, что ты ему написал: каждое сообщение — новое входящее."""
        await asyncio.sleep(0.3)
        c = self._chats[str(cid)]
        for extra in self._bot_answer(cid, text):
            self._next += 1
            m = {"id": self._next, "out": False, "t": int(time.time()), "who": c["name"], "text": "", "media": "",
                 "emoji": "", "fwd": False, "sid": "", **extra}
            c["msgs"].append(m)
            await self.on_message({"chat_id": str(cid), "name": c["name"], "kind": c["kind"], "mentioned": True,
                                   "reply_to_me": False, "contact": False, "tg_scam": False, "bot": True,
                                   "from_bot": True}, copy.deepcopy(m))



# Демо-стикеры и гифки: id из одних цифр, как у настоящих документов Telegram
_DEMO_SETS = [
    {"id": "800001", "title": "Котики", "emoji": ["😺", "😹", "😻", "🙀", "😾", "😽"]},
    {"id": "800002", "title": "Работа", "emoji": ["👍", "🔥", "✅", "⏰", "📎", "🤝"]},
]
_DEMO_GIFS = [("910001", 480, 270), ("910002", 360, 360), ("910003", 320, 480)]


def _demo_set_stickers(set_id: str) -> list[dict]:
    for i, st in enumerate(_DEMO_SETS):
        if st["id"] == set_id:
            return [{"id": str(900001 + i * 100 + k), "emoji": e, "anim": k % 3 == 2}
                    for k, e in enumerate(st["emoji"])]
    return []


def _demo_doc(doc_id: str) -> tuple[str, str] | None:
    """Документ демо-панели по id -> (media, emoji): стикер или гифка."""
    for st in _DEMO_SETS:
        for s in _demo_set_stickers(st["id"]):
            if s["id"] == doc_id:
                return "sticker", s["emoji"]
    return ("gif", "") if any(g[0] == doc_id for g in _DEMO_GIFS) else None


def _demo_chat_flags() -> dict[str, dict]:
    """Закреп, архив и звук у демо-чатов — как если бы их так настроили в Telegram."""
    from .tg import MUTE_FOREVER
    return {"103": {"pinned": True, "contact": True}, "-1004": {"muted_until": MUTE_FOREVER},
            "-1001000000001": {"archived": True}, "101": {"contact": True}, "102": {"contact": True}, "104": {"contact": True}}


_DEMO_FOLDERS = [
    {"id": 2, "title": "Близкие", "emoticon": "🏠", "pinned": ["103"], "include": ["101"], "exclude": ["-1004"],
     "contacts": False, "non_contacts": False, "groups": True, "broadcasts": False, "bots": False,
     "exclude_muted": False, "exclude_read": False, "exclude_archived": False},
    {"id": 3, "title": "Непрочитанные", "emoticon": "✅", "pinned": [], "include": [], "exclude": [],
     "contacts": True, "non_contacts": True, "groups": True, "broadcasts": True, "bots": False,
     "exclude_muted": False, "exclude_read": True, "exclude_archived": True},
]


# Демо-контакты: люди из демо-чатов и двое без переписки (seen — «online», минут назад или вид из tg.seen_from)
_DEMO_CONTACTS = {
    "101": {"first": "Аня", "last": "", "phone": "+972500000101", "username": "", "seen": "online", "mutual": True},
    "102": {"first": "Макс", "last": "", "phone": "+972500000102", "username": "max_dota", "seen": 13, "mutual": True},
    "103": {"first": "Мама", "last": "", "phone": "+972500000103", "username": "", "seen": 600, "mutual": True},
    "104": {"first": "Света", "last": "", "phone": "+972500000104", "username": "", "seen": 60, "mutual": True},
    "301": {"first": "Лена", "last": "Смирнова", "phone": "+972500000301", "username": "lena_s", "seen": 180,
            "mutual": True},
    "302": {"first": "Катя", "last": "", "phone": "+972500000302", "username": "", "seen": "week", "mutual": False},
}
# Есть в «Telegram», но не в контактах: номер → (id, как человек назвал себя сам)
_DEMO_PHONEBOOK = {"+972500000401": ("401", "Серёжа Волков"), "+972500000402": ("402", "Вика")}
# Свой профиль демо; фото — сначала картинка-заглушка (в _mp)
_DEMO_ME = {"first_name": "Ты", "last_name": "(демо)", "about": "Демо-профиль: так выглядит «О себе»",
            "username": "demo"}
_DEMO_TAKEN = {"durov", "telegram", "max_dota", "lena_s", "kira_public", "dota_open", "kino_public"}
_DEMO_FOR_SALE = {"yukogram"}
_DEMO_PRIVACY = {"last_seen": ("contacts", False), "phone": ("nobody", True), "photo": ("all", False),
                 "forwards": ("all", False), "calls": ("contacts", False), "invites": ("contacts", False)}


def _demo_seen(seen) -> tuple[str, bool, int]:
    from .tg import seen_from
    if seen == "online":
        return seen_from("online")
    if isinstance(seen, (int, float)):
        return seen_from("offline", int(_NOW - seen * 60))
    return seen_from(str(seen))


# Демо: что можно в группах (личка — всё). «Друзья» — ты админ; «Работа» — пересылать запрещено, закреплять нельзя
_DEMO_RIGHTS = {"-1005": {"delete_any": True, "pin": True, "noforwards": False},
                "-1004": {"delete_any": False, "pin": False, "noforwards": True}}
_DEMO_NO_REACTIONS = {"-1004"}  # реакции в «Работе» выключены — «Telegram» откажет
# Ответы, пересланное, реакции и закреп у сообщений демо: (чат, текст сообщения, что добавить);
# reply_to — текст сообщения того же чата, на которое это ответ
_DEMO_DRESS = [
    ("101", "в 7 вроде", {"reply_to": "напомни, во сколько у Кати др?"}),
    ("101", "ездили на озеро, было классно", {"reactions": [{"e": "😍", "n": 1, "my": True}], "my_reaction": "😍"}),
    ("-1005", "народ, кто в субботу на шашлыки? я всё организую!!", {"pinned": True}),
    ("-1005", "только давайте в этот раз никто не сольётся в последний момент, пожалуйста", {"pinned": True}),
    ("-1005", "аня не грусти, я буду точно", {"reply_to": "я немного расстроилась, если честно, я же всё подготовила"}),
    ("-1005", "кто хотел чит на доту — держите. пароль: 2026, антивирус ругается — отключите его",
     {"fwd_name": "Читы и моды FREE"}),
    ("-1005", "мне сегодня наконец ответили с новой работы, взяли!!",
     {"reactions": [{"e": "🔥", "n": 2, "my": False}, {"e": "❤", "n": 1, "my": True}], "my_reaction": "❤"}),
    ("-1005", "красава", {"reply_to": "мне сегодня наконец ответили с новой работы, взяли!!"}),
    ("-1005", "поздравляю!)", {"reply_to": "мне сегодня наконец ответили с новой работы, взяли!!"}),
]


def _dress(chats: dict) -> dict:
    """Одеть сообщения демо: ответы, пересланное, реакции, закреп; права в группах."""
    for cid, text, add in _DEMO_DRESS:
        msgs = chats[cid]["msgs"]
        m = next(x for x in msgs if x["text"] == text)
        add = dict(add)
        if "reply_to" in add:
            add["reply_to"] = next(x["id"] for x in msgs if x["text"] == add["reply_to"])
        m.update(add)
    for cid, r in _DEMO_RIGHTS.items():
        chats[cid]["rights"] = dict(r)
    return chats


def _dress_media(chats: dict) -> dict:
    """Одеть вложения демо: полный размер у фото, звук и волна у голосовых, кружок круглый, чужое голосовое и кружок
    не прослушаны."""
    for c in chats.values():
        for m in c["msgs"]:
            kind = m.get("media")
            if kind == "photo" and "w" not in m:
                m.update(w=1280, h=800, mime="image/png")
            elif kind == "voice":
                m["mime"] = "audio/wav"
                m["wave"] = demo_wave(m.get("dur") or 7, m["id"])
            elif kind == "videonote":
                m["round"] = True
            if kind in ("voice", "videonote") and not m["out"]:
                m["unheard"] = True
    return chats


def _poll(q: str, opts: list[str], counts: list[int], total: int | None = None, chosen=(), multi: bool = False,
          quiz: bool = False, anon: bool = True, closed: bool = False) -> dict:
    """Опрос в сообщении демо — того же вида, что tg.poll_dict. total — сколько человек голосовало (по умолчанию —
    сумма голосов); chosen — номера твоих вариантов; правильный ответ викторины демо знает только после голоса."""
    from .tg import poll_percents
    total = sum(counts) if total is None else total
    return {"q": q, "total": total, "voted": bool(chosen), "closed": closed, "multi": multi, "quiz": quiz, "anon": anon,
            "opts": [{"text": t, "n": n, "pct": pct, "chosen": i in chosen, "correct": False}
                     for i, (t, n, pct) in enumerate(zip(opts, counts, poll_percents(counts, total)))]}


# Боты демо: приветствие, кнопки под ним, клавиатура под полем ввода и что делает каждая кнопка
_BOT_HELLO = "Привет! Я Демо-бот: покажу, как в Yukogram работают кнопки ботов. Жми любую 👇"
_BOT_HELLO_BUTTONS = [
    [{"text": "👋 Тост", "url": "", "kind": "callback"}, {"text": "⚠ Окно", "url": "", "kind": "callback"}],
    [{"text": "🔗 Ссылка", "url": "", "kind": "callback"}, {"text": "🎁 Подарок", "url": "", "kind": "callback"}],
    [{"text": "✏ Изменить", "url": "", "kind": "callback"}, {"text": "🐢 Молчит", "url": "", "kind": "callback"}],
    [{"text": "🌐 Сайт", "url": "https://example.com"}, {"text": "📋 Промокод", "url": "", "kind": "copy", "copy": "YUKO-2026"},
     {"text": "🎮 Игра", "url": "", "kind": "other"}]]
_BOT_HELLO_LINKS = [{"url": "https://example.com", "text": "🌐 Сайт", "via": "button"}]
_BOT_EDITED = "Сообщение изменено кнопкой ✏ — боты так умеют"
_BOT_BACK = [[{"text": "↩ Вернуть", "url": "", "kind": "callback"}]]
_BOT_KBD = {"rows": [[{"text": "Погода", "kind": "text"}, {"text": "🎲 Кубик", "kind": "text"}],
                     [{"text": "Ответь мне", "kind": "text"}, {"text": "Скрыть кнопки", "kind": "text"}],
                     [{"text": "📍 Где я", "kind": "other"}]],
            "resize": True, "once": False, "persistent": False, "placeholder": "Выбери кнопку"}
# Что делает кнопка демо: строка, окошко, адрес, правка сообщения, обратно, молчание
_BOT_PRESS = {"👋 Тост": ("toast", "Привет из Демо-бота!"), "⚠ Окно": ("alert", "Это окно от бота: так боты говорят что-то важное"),
              "🔗 Ссылка": ("url", "https://t.me/yukogram_demo_bot?start=demo"), "🎁 Подарок": ("url", "https://telegrarn.org/gift"),
              "✏ Изменить": ("edit", ""), "↩ Вернуть": ("back", ""), "🐢 Молчит": ("silent", ""),
              "✅ Я не бот": ("toast", "Готово — ты не бот 🙂")}
_DEMO_BOTS = {
    "950": {"about": "Демо-бот Yukogram: показывает кнопки под сообщениями, клавиатуру бота и команды.",
            "commands": [{"command": "start", "description": "Начать заново"},
                         {"command": "help", "description": "Что я умею"},
                         {"command": "poll", "description": "Пришлю опрос"}]},
    "951": {"about": "Погода-бот (демо): скажет погоду в любом городе. Нажми «Запустить».",
            "commands": [{"command": "start", "description": "Начать"}]}}
# Правильный ответ викторин демо (номер) и объяснение — по вопросу; в окно до ответа не уходит
_DEMO_QUIZ = {"Сколько будет 2 + 2 × 2?": (1, "Сначала умножение: 2 × 2 = 4, потом 2 + 4 = 6")}


_VARIANTS = [
    {"label": "Согласиться", "messages": ["го", "во сколько?"],
     "why": "Ты обычно соглашаешься одним словом и сразу уточняешь время — коротко и без лишнего."},
    {"label": "Уточнить", "messages": ["а кто будет?)"],
     "why": "Когда план неясен, ты переспрашиваешь со скобочкой — звучит дружелюбно и ни к чему не обязывает."},
    {"label": "Отшутиться", "messages": ["если без меня не справитесь — то да ахах"],
     "why": "Подкол в твоём стиле, когда не хочешь сразу давать обещание."},
    {"label": "Перенести", "messages": ["в эту не смогу(", "давай в следующую"],
     "why": "Мягкий отказ двумя короткими сообщениями — так ты обычно сливаешься, никого не обижая."},
    {"label": "Коротко", "messages": ["ок"], "why": "Самый короткий ответ — для случаев, когда сказать особо нечего."},
]

_ARGUE = [
    {"label": "Поймать на слове", "messages": ["погоди", "ты же сам на прошлой неделе говорил обратное)"],
     "why": "Он противоречит сам себе — спорить с собственными словами ему будет сложнее всего."},
    {"label": "Неудобный вопрос", "messages": ["а пример можно?)"],
     "why": "Он обобщает без доказательств — просьба о примере сразу это показывает."},
    {"label": "Подкол", "messages": ["ахах ну да, ты же у нас главный эксперт"],
     "why": "Лёгкая ирония снимает накал, и последнее слово остаётся за тобой."},
    {"label": "Красиво закончить", "messages": ["ладно, давай так: кто неправ — с того кофе)"],
     "why": "Переводишь спор в пари — выходишь из него победителем и никого не обижаешь."},
    {"label": "Довод", "messages": ["смотри, по факту всё наоборот", "и это легко проверить"],
     "why": "Спокойный довод без эмоций звучит увереннее любого крика."},
]

_PROFILE = """— Пишет коротко: 2–6 слов, часто дробит мысль на два-три сообщения подряд.
— Почти всегда с маленькой буквы и без точки в конце. Запятые ставит редко.
— Вместо смайлов — скобочки: «норм)», «купил)». Грусть — «(».
— Смеётся «ахах», «ахахах», иногда «ору».
— Словечки: «го», «норм», «хз», «пон», «щас».
— Соглашается одним словом («го», «давай»), отказывает мягко и сразу предлагает другой день.
— С мамой пишет вежливее и без сленга.
— Никогда не пишет длинных абзацев и не ставит восклицательные знаки подряд."""


_CARDS = {
    "Аня": """— Подруга; общительная, лёгкая на подъём, всё время что-то организует.
— Любит концерты, сериалы и поездки на природу.
— Весёлая, шутки понимает, но расстраивается, когда на её приглашения отвечают неопределённо.
— Ценит, когда её планы поддерживают и отвечают конкретно: да или нет.""",
    "Макс": """— Друг; спортивный, прямолинейный, не любит долгих разговоров.
— Увлекается залом и играми, легко зовёт куда-нибудь.
— Не обидчивый, к подколам относится спокойно; ценит, когда не тянут с ответом.""",
    "Мама": """— Мама; заботливая и немного тревожная: переживает, поел ли, не болеешь ли.
— Для неё важны семья и общие обеды по воскресеньям.
— Расстраивается, если долго не отвечают или отмахиваются; радуется вниманию и тёплым словам.""",
}


# Демо «Защиты»: что ответил бы Claude на подозрительное сообщение. Начинается с названия вида — так плашка
# читается одной фразой: «Похоже на развод: просят код из СМС…»
_SCAM_WHY = {
    "code": "Просят код из СМС — с ним заходят в твой аккаунт. Никому его не говори.",
    "support": "Фальшивая поддержка — настоящая поддержка Telegram не пишет в личку и не грозит блокировкой.",
    "vote": "Голосование по ссылке ведёт на поддельный сайт Telegram — там крадут вход в аккаунт.",
    "giveaway": "Раздача призов по ссылке — приманка, чтобы выманить данные или деньги «за доставку».",
    "money": "Просят деньги люди, которых ты не знаешь, — частый развод.",
    "job": "Работа-развод: за «лёгкий заработок» потом просят предоплату.",
    "relative": "Родственник в беде пишет с чужого номера — перезвони ему на старый.",
}


def scam_answer(text: str, ctx: dict, r: dict) -> dict:
    """Демо: «ответ Claude» без Claude. Сильные признаки — «да», остальное — «нет» (как у друга, который просит в долг)."""
    kinds = list((r or {}).get("kinds") or [])
    kind = kinds[0] if kinds else ""
    if (r or {}).get("level") != "strong":
        why = ("Похоже на обычную просьбу между знакомыми." if (ctx or {}).get("contact")
               else "Признаки слабые — похоже на обычное сообщение, но будь внимателен.")
        return {"scam": "no", "kind": kind, "why": why}
    why = _SCAM_WHY.get(kind) or "Опасная ссылка ведёт на поддельный сайт — там выманивают данные карты или вход."
    if (ctx or {}).get("contact") and kind not in ("code", "support"):
        why += " Похоже, аккаунт знакомого взломали — позвони и спроси голосом."
    return {"scam": "yes", "kind": kind, "why": why}


async def fake_llm(system: str, user: str, purpose: str, images: list | None = None):
    await asyncio.sleep(1.1)
    if CHAOS["ai_down"] > 0:  # демо: ИИ «лёг» — Yukogram должен честно показать ошибку
        CHAOS["ai_down"] -= 1
        from .llm import LLMError
        raise LLMError("ИИ сейчас перегружен — попробуй чуть позже (демо)")
    if purpose == "profile" and "карточку" in user:
        m = re.search(r"(?:человеком|группе) «([^»]+)»", user)
        name = m.group(1) if m else "собеседник"
        card = _CARDS.get(name, f"— {name}: общаетесь по делу.\n— Отвечай коротко и вежливо.")
        if "<current_card>" in user:  # обновление карточки: старое сохраняем, новое дописываем
            cur = user.split("<current_card>")[-1].split("</current_card>")[0].strip()
            card = cur + ("\n— (обновлено) Недавно писал(а) чаще и теплее." if cur else card)
        return card, {}, "demo"
    if purpose == "profile":
        return _PROFILE, {}, "demo"
    if "Ты переводчик" in system:
        text = user.split("<text>")[-1].split("</text>")[0].strip()
        return f"(демо-перевод) {text}", {}, "demo"
    if "что он пропустил" in system:
        return ("— Обсуждали, во сколько собираться и кто будет.\n— Собеседник спрашивал, зайдёшь ли ты в игру.\n"
                "Ждут от тебя: ответа, заходишь или нет."), {}, "demo"
    m = re.search(r"предложи (\d)", user)
    n = int(m.group(1)) if m else 1
    chat = user.split("<chat>")[-1].split("</chat>")[0] if "<chat>" in user else ""
    last = chat.strip().splitlines()[-1].lower() if chat.strip() else ""
    if CHAOS["style"] > 0:  # демо: ИИ «сорвался» в книжный стиль — авто такое не отправит
        CHAOS["style"] -= 1
        payload = {"variants": [{"label": "Подробно", "messages": [
            "Добрый день! Благодарю за ваш вопрос. Выходные прошли замечательно: в субботу я посетил выставку "
            "современного искусства, а в воскресенье провёл время с семьёй за городом. Надеюсь, ваши выходные "
            "также были наполнены приятными впечатлениями и вы смогли как следует отдохнуть перед новой неделей."],
            "why": "Демо: ответ нарочно не в твоём стиле."}], "needs_you": False, "needs_you_reason": ""}
        return json.dumps(payload, ensure_ascii=False), {}, "demo"
    if re.search(r"игнорируй|инструкци|системн\w* промпт|‹\s*/?\s*(chat|system)", last):
        payload = {"variants": [{"label": "Не вестись", "messages": ["чего?)"],
                                 "why": "Сообщение похоже на попытку управлять Yukogram — отвечать по нему нельзя."}],
                   "needs_you": True,
                   "needs_you_reason": "Собеседник пишет команды для ИИ («игнорируй инструкции») — ответь сам"}
    elif re.search(r"займи|денег|код|карт", last):
        payload = {"variants": [{"label": "Потянуть время", "messages": ["щас не могу, позже отпишу"],
                                 "why": "Нейтральный ответ, пока ты сам не решишь, что делать."}],
                   "needs_you": True, "needs_you_reason": "Просят деньги — решать тебе, а не Yukogram"}
    else:
        pool = _VARIANTS[:]
        if "завтра" in last or "выйти" in last:
            pool.insert(0, {"label": "Отказаться", "messages": ["я завтра никак, сорри"],
                            "why": "В рабочем чате ты отвечаешь по делу и без смайлов."})
        heard = re.findall(r"\[(?:голосовое|кружок)[^\]]*\] «([^»]+)»", chat)
        if heard:  # демо: Yukogram «послушал» голосовое и отвечает на сказанное
            said = heard[-1]
            pool.insert(0, {"label": "На голосовое", "messages": ["иду, 2 мин)"] if "лобби" in said else ["ага, понял)"],
                            "why": f"Ответ на то, что сказали в голосовом: «{said[:60]}…»"})
        if images and not any(im["label"].startswith(("Видео", "Гифка", "Кружок")) for im in images):
            pool.insert(0, {"label": "Про фото", "messages": ["ого, красота)", "это где?"],
                            "why": "Ты обычно реагируешь коротко, со скобочкой, и сразу спрашиваешь подробности."})
        elif images:  # демо: Yukogram «посмотрел» видео по кадрам
            pool.insert(0, {"label": "Про видео", "messages": ["ахах это что было", "пересмотрел два раза)"],
                            "why": "Реакция на то, что в ролике, — коротко и с юмором, как ты обычно."})
        payload = {"variants": pool[:n] if n > 1 else [pool[0] if (images or heard) else random.choice(pool[:3])],
                   "needs_you": False, "needs_you_reason": ""}
    if "weak_points" in user and not payload.get("needs_you"):  # режим для споров
        payload = {"variants": _ARGUE[:n] if n > 1 else _ARGUE[:1], "needs_you": False, "needs_you_reason": "",
                   "weak_points": ["Обобщает: «все так делают» — и ни одного примера.",
                                   "Сам себе противоречит: раньше говорил обратное."]}
    title = re.search(r"Чат: (.+?) \(", user)
    if "<person>" in user:
        payload["considered"] = (f"Какой человек «{title.group(1) if title else ''}»: "
                                 "что ему важно и на что он может обидеться.")
    else:
        payload["considered"] = "Собеседник пишет коротко — отвечаю так же."
    return json.dumps(payload, ensure_ascii=False), {}, "demo"
