"""Проверка файлов: вирус это, троян, стиллер — или обычный файл, и откуда он взялся.

Что смотрим (всё на этом компьютере — сам файл никуда не отправляется):
- настоящий тип по содержимому, а не по имени: «фото.jpg», которое на деле программа, двойные расширения,
  «переворачивающий» символ в имени (RTLO), опасные типы (.exe, .scr, .bat, .lnk, .apk, образы дисков…);
- программы Windows: что они умеют — лезть в пароли браузеров, во вход Telegram Desktop и в криптокошельки,
  отправлять это в Telegram-бота или Discord, ловить нажатия клавиш, внедряться в чужие процессы, отключать
  Защитник, шифровать файлы, майнить; упаковщики, Python внутри (PyInstaller), за кого программа себя выдаёт;
- сценарии (.bat, .ps1, .vbs, .js, .hta): «скачать и запустить», скрытые окна, закодированные команды;
- архивы: что внутри (и это проверяется так же), пароль на архиве, программы, раздутые пустотой до сотен МБ;
- ярлыки .lnk, документы Office с макросами и шаблонами из интернета, PDF с JavaScript и запуском программ,
  веб-страницы со спрятанной внутри программой, приложения Android с доступом к СМС и спецвозможностям.
Сверху — Защитник Windows (его базы и облако Microsoft), подпись разработчика и, если в настройках есть ключ,
VirusTotal: туда уходит только хэш файла, не сам файл.
"""
from __future__ import annotations

import base64
import hashlib
import io
import ipaddress
import json
import math
import os
import re
import struct
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path

from . import fuzzy

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# ------------------------------------------------------------------------ типы файлов

EXEC_EXT = {".exe", ".scr", ".com", ".pif", ".cpl", ".dll", ".ocx", ".sys", ".drv", ".efi", ".xll"}
SCRIPT_EXT = {".bat", ".cmd", ".ps1", ".psm1", ".psd1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".sct",
              ".py", ".pyw", ".sh", ".ahk", ".au3", ".reg", ".inf", ".jar", ".jnlp", ".msc"}
INSTALL_EXT = {".msi", ".msp", ".msix", ".msixbundle", ".appx", ".appxbundle", ".appinstaller", ".application"}
SHORTCUT_EXT = {".lnk", ".url", ".scf", ".library-ms", ".settingcontent-ms", ".website"}
DISK_EXT = {".iso", ".img", ".vhd", ".vhdx"}
ARCHIVE_EXT = {".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".cab", ".arj", ".lzh", ".ace", ".z", ".zst"}
MACRO_EXT = {".docm", ".dotm", ".xlsm", ".xltm", ".xlam", ".pptm", ".potm", ".ppam", ".ppsm", ".sldm"}
OFFICE_EXT = {".doc", ".dot", ".xls", ".xlt", ".ppt", ".pps", ".rtf", ".docx", ".xlsx", ".pptx", ".odt", ".ods",
              ".odp"} | MACRO_EXT
ANDROID_EXT = {".apk", ".xapk", ".apks", ".apkm"}
WEB_EXT = {".html", ".htm", ".shtml", ".xhtml", ".svg", ".mht", ".mhtml"}
OTHER_RISKY = {".chm", ".one", ".iqy", ".slk", ".gadget", ".mde", ".accde", ".wiz"}
MEDIA_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".tif", ".tiff", ".ico", ".mp4", ".mov",
             ".avi", ".mkv", ".webm", ".m4v", ".mp3", ".ogg", ".oga", ".opus", ".m4a", ".wav", ".flac", ".aac",
             ".tgs", ".webm"}
TEXT_EXT = {".txt", ".csv", ".json", ".md", ".log", ".srt", ".xml", ".yml", ".yaml", ".ini", ".cfg", ".conf"}
DOC_EXT = {".pdf"} | OFFICE_EXT | {".epub", ".djvu", ".fb2"}

# Категория → насколько это само по себе рискованно открыть
RISKY_CATEGORIES = {"program", "script", "installer", "shortcut", "android", "disk", "java"}

TYPE_NAMES = {
    "pe": "программа Windows", "elf": "программа Linux", "macho": "программа macOS", "class": "программа Java",
    "zip": "архив ZIP", "rar": "архив RAR", "7z": "архив 7-Zip", "gzip": "архив GZip", "bzip2": "архив BZip2",
    "xz": "архив XZ", "tar": "архив TAR", "cab": "архив CAB", "apk": "приложение Android", "jar": "программа Java",
    "docx": "документ Word", "xlsx": "таблица Excel", "pptx": "презентация PowerPoint", "odf": "документ OpenOffice",
    "ooxml": "документ Office", "ole": "документ Office старого формата или установщик", "msi": "установщик Windows (MSI)",
    "pdf": "документ PDF", "rtf": "документ RTF", "lnk": "ярлык Windows", "png": "картинка", "jpeg": "картинка",
    "gif": "картинка", "webp": "картинка", "bmp": "картинка", "mp4": "видео", "mkv": "видео", "avi": "видео",
    "mp3": "аудио", "ogg": "аудио", "wav": "аудио", "flac": "аудио", "iso": "образ диска", "vhd": "виртуальный диск",
    "dex": "код Android", "html": "веб-страница", "svg": "картинка SVG (может содержать код)", "hta": "приложение HTML (HTA)",
    "text": "текст", "script": "сценарий", "url": "ссылка-ярлык", "data": "неизвестные данные",
}

KIND_SHORT = {
    "stealer": "стиллер", "rat": "троян удалённого доступа", "trojan": "троян", "downloader": "загрузчик вирусов",
    "ransomware": "шифровальщик", "miner": "скрытый майнер", "banker": "банковский троян", "spyware": "шпион",
    "keylogger": "кейлоггер", "virus": "вирус", "worm": "червь", "backdoor": "бэкдор", "phishing": "фишинг",
    "adware": "нежелательная программа", "hacktool": "хакерская утилита", "exploit": "эксплойт",
}
KIND_ABOUT = {
    "stealer": "крадёт пароли из браузеров, вход в Telegram, Discord и Steam, криптокошельки и отправляет их злоумышленнику",
    "rat": "даёт злоумышленнику управлять компьютером: видеть экран, файлы, нажатия клавиш",
    "trojan": "прячется под обычный файл и делает то, о чём не предупреждает",
    "downloader": "сам по себе маленький, но скачивает и запускает другие вирусы",
    "ransomware": "шифрует файлы на компьютере и требует выкуп за расшифровку",
    "miner": "тайно нагружает компьютер, добывая криптовалюту для злоумышленника",
    "banker": "читает СМС с кодами и управляет телефоном, чтобы украсть деньги с карт",
    "spyware": "следит: снимки экрана, камера, микрофон, что ты печатаешь",
    "keylogger": "записывает всё, что ты печатаешь, включая пароли",
    "virus": "заражает другие файлы на компьютере",
    "worm": "сам распространяется на другие компьютеры и диски",
    "backdoor": "оставляет злоумышленнику тайный вход в компьютер",
    "phishing": "выманивает пароль или код, притворяясь настоящим сайтом или программой",
    "adware": "показывает рекламу, ставит лишние программы или меняет настройки браузера",
    "hacktool": "инструмент для взлома — сам по себе не вирус, но опасен",
    "exploit": "использует уязвимость программы, чтобы запустить вредный код",
}

# Названия угроз у антивирусов → что это
AV_KINDS = [
    (r"ransom|lockbit|djvu|stopcrypt|\bconti\b|babuk|phobos|mallox|akira", "ransomware"),
    (r"\bpws\b|pws:|steal|redline|raccoon|vidar|lumma|azorult|formbook|agenttesla|lokibot|meduza|rhadamanthys|"
     r"risepro|mystic|grabber|whitesnake|phemedrone|arkei|erbium|blackguard", "stealer"),
    (r"bank|anubis|cerberus|ermac|hydra|sova|octo\b|emotet|qakbot|qbot|trickbot|dridex|ursnif|gozi|icedid", "banker"),
    (r"\brat\b|asyncrat|njrat|dcrat|quasar|remcos|nanocore|xworm|venomrat|darkcomet|remoteadmin|warzone|avemaria|"
     r"netwire|orcus|bitrat|gh0st|plugx|sparkrat|xenorat", "rat"),
    (r"backdoor|cobaltstrike|cobalt strike|sliver|meterpreter|metasploit", "backdoor"),
    (r"coinminer|\bminer\b|xmrig|nbminer|lolminer|silentcryptominer", "miner"),
    (r"keylog", "keylogger"),
    (r"spy", "spyware"),
    (r"download|dropper|loader|amadey|socgholish|bumblebee|pikabot|latrodectus", "downloader"),
    (r"worm|mirai|gafgyt", "worm"),
    (r"^virus|\bvirus:|infector", "virus"),
    (r"phish", "phishing"),
    (r"exploit", "exploit"),
    (r"hacktool", "hacktool"),
    (r"\bpua\b|pua:|\bpup\b|adware|unwanted|riskware|potentially|softwarebundler|browsermodifier|monitoringtool|"
     r"not-a-virus", "adware"),
    (r"trojan|malware|wacatac|generic|agent|\bml\b", "trojan"),
]


# Категории Защитника Windows (то, что до «:»), которые означают не вирус, а средство взлома или нежелательную программу
PUA_PREFIXES = {"pua", "puadlmanager", "puaminer", "puaother", "puatorrent", "pup", "adware", "browsermodifier",
                "settingsmodifier", "monitoringtool", "remoteaccess", "program", "tool", "joke", "softwarebundler",
                "riskware"}
PUA_KINDS = frozenset({"hacktool", "adware"})


def kind_from_name(name: str) -> str:
    low = (name or "").lower()
    head = re.match(r"([a-z]+):", low)
    if head:
        if head.group(1) == "hacktool":
            return "hacktool"
        if head.group(1) in PUA_PREFIXES:
            return "adware"
    for rx, kind in AV_KINDS:
        if re.search(rx, low):
            return kind
    return "trojan" if low else ""


def pick_threat(names: list[str]) -> str:
    """Из нескольких находок антивируса — настоящая угроза, а не «средство взлома» рядом с ней."""
    names = [n for n in names or [] if n]
    return next((n for n in names if not is_pua(n)), names[0] if names else "угроза")


def is_pua(name: str) -> bool:
    """Это не вирус, а средство взлома, активатор или нежелательная программа (по названию у антивируса)."""
    return bool(name) and kind_from_name(name) in PUA_KINDS


def ext_of(name: str) -> str:
    base = (name or "").strip().rstrip(". ").lower()
    i = base.rfind(".")
    return base[i:] if i > 0 and len(base) - i <= 20 else ""


def category_of(ext: str, real: str) -> str:
    if real in ("pe", "elf", "macho") or ext in EXEC_EXT:
        return "program"
    if real == "msi" or ext in INSTALL_EXT:
        return "installer"
    if real == "lnk" or ext in SHORTCUT_EXT:
        return "shortcut"
    if real == "apk" or ext in ANDROID_EXT:
        return "android"
    if real in ("jar", "class") or ext in (".jar", ".jnlp"):
        return "java"
    if real in ("iso", "vhd") or ext in DISK_EXT:
        return "disk"
    if ext in SCRIPT_EXT or real in ("script", "hta"):
        return "script"
    if real in ("zip", "rar", "7z", "gzip", "bzip2", "xz", "tar", "cab") or ext in ARCHIVE_EXT:
        return "archive"
    if real in ("pdf", "ole", "rtf", "docx", "xlsx", "pptx", "ooxml", "odf") or ext in DOC_EXT:
        return "document"
    if real in ("html", "svg") or ext in WEB_EXT:
        return "web"
    if real in ("png", "jpeg", "gif", "webp", "bmp", "mp4", "mkv", "avi", "mp3", "ogg", "wav", "flac") or ext in MEDIA_EXT:
        return "media"
    if real == "text" or ext in TEXT_EXT:
        return "text"
    if ext in OTHER_RISKY:
        return "other-risky"
    return "other"


def sniff(data: bytes) -> str:
    """Настоящий тип по первым байтам (а не по расширению)."""
    h = data[:16]
    if h[:2] == b"MZ":
        return "pe"  # программа Windows (или DOS) — заголовок PE разбирает pe_inspect
    if h[:4] == b"\x7fELF":
        return "elf"
    if h[:4] in (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xfe\xed\xfa\xce"):
        return "macho"
    if h[:4] == b"\xca\xfe\xba\xbe":
        return "class"
    if h[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"):
        return "zip"
    if h[:6] == b"Rar!\x1a\x07":
        return "rar"
    if h[:6] == b"7z\xbc\xaf\x27\x1c":
        return "7z"
    if h[:2] == b"\x1f\x8b":
        return "gzip"
    if h[:3] == b"BZh":
        return "bzip2"
    if h[:6] == b"\xfd7zXZ\x00":
        return "xz"
    if h[:4] == b"MSCF":
        return "cab"
    if h[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return "ole"
    if h[:8] == b"L\x00\x00\x00\x01\x14\x02\x00":
        return "lnk"
    if b"%PDF-" in data[:1024]:
        return "pdf"
    if h[:5] == b"{\\rtf":
        return "rtf"
    if h[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if h[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if h[:4] == b"GIF8":
        return "gif"
    if h[:4] == b"RIFF" and h[8:12] in (b"WEBP", b"AVI ", b"WAVE"):
        return {b"WEBP": "webp", b"AVI ": "avi", b"WAVE": "wav"}[h[8:12]]
    if h[4:8] == b"ftyp":
        return "mp4"
    if h[:3] == b"ID3" or h[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "mp3"
    if h[:4] == b"OggS":
        return "ogg"
    if h[:4] == b"fLaC":
        return "flac"
    if h[:4] == b"\x1aE\xdf\xa3":
        return "mkv"
    if h[:2] == b"BM" and len(data) > 26:
        return "bmp"
    if h[:4] == b"dex\n":
        return "dex"
    if h[:8] in (b"conectix", b"vhdxfile"):
        return "vhd"
    if any(data[o:o + 5] == b"CD001" for o in (0x8001, 0x8801, 0x9001)):
        return "iso"
    if len(data) > 262 and data[257:262] == b"ustar":
        return "tar"
    text = _as_text(data[:4096])
    if text is not None:
        low = text.lower()
        if "<hta:application" in low:
            return "hta"
        if "<svg" in low[:2000]:
            return "svg"
        if "<html" in low or "<!doctype html" in low or "<script" in low:
            return "html"
        if low.startswith("[internetshortcut]"):
            return "url"
        if low.startswith("#!") or low.startswith("@echo"):
            return "script"
        return "text"
    return "data"


def _as_text(chunk: bytes) -> str | None:
    """Текст ли это (UTF-8 или UTF-16), и если да — сам текст."""
    if not chunk:
        return None
    for bom, enc in ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
        if chunk.startswith(bom):
            try:
                return chunk[len(bom):].decode(enc, "ignore")
            except Exception:
                return None
    if chunk.count(b"\x00") > len(chunk) // 4 and chunk[1::2].count(0) > len(chunk) // 3:
        try:
            s = chunk.decode("utf-16-le", "ignore")
        except Exception:
            return None
        return s if sum(c.isprintable() or c in "\r\n\t" for c in s) > len(s) * 0.9 else None
    if b"\x00" in chunk:
        return None
    s = chunk.decode("utf-8", "ignore")
    good = sum(c.isprintable() or c in "\r\n\t" for c in s)
    return s if s and good > len(s) * 0.92 else None


def text_of(data: bytes, limit: int = 4 << 20) -> str:
    chunk = data[:limit]
    for bom, enc in ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
        if chunk.startswith(bom):
            return chunk[len(bom):].decode(enc, "replace")
    if chunk[1:200:2].count(0) > 60:
        return chunk.decode("utf-16-le", "replace")
    try:
        return chunk.decode("utf-8")
    except UnicodeDecodeError:
        return chunk.decode("cp1251", "replace")


def entropy(data: bytes, sample: int = 1 << 21) -> float:
    """Насколько данные похожи на случайные (0–8 бит на байт): сжатое и зашифрованное — около 8."""
    if not data:
        return 0.0
    if len(data) > sample:  # большие куски — по выборке из нескольких мест
        step = len(data) // 8
        data = b"".join(data[i * step:i * step + sample // 8] for i in range(8))
    n = len(data)
    return -sum(c / n * math.log2(c / n) for c in Counter(data).values())


_ASCII_RE = re.compile(rb"(?:[\x20-\x7e]|[\xd0\xd1][\x80-\xbf]){5,}")
_UTF16_RE = re.compile(rb"(?:[\x20-\x7e]\x00|[\x10-\xff]\x04){5,}")


def strings_text(data: bytes, limit: int = 48 << 20, lower: bool = True) -> str:
    """Все читаемые строки файла (обычные и UTF-16, как в .NET) — одним текстом, маленькими буквами
    (lower=False — как есть: для адресов и токенов, где регистр важен)."""
    chunk = data[:limit]
    parts = [b"\n".join(_ASCII_RE.findall(chunk)).decode("utf-8", "ignore")]
    wide = _UTF16_RE.findall(chunk)
    if wide:
        parts.append("\n".join(w.decode("utf-16-le", "ignore") for w in wide))
    text = "\n".join(parts)
    return text.lower() if lower else text


# ------------------------------------------------------------------------ признаки по строкам

# (что это, вес, по-человечески, образцы, сколько образцов должно совпасть)
INDICATORS = [
    ("stealer", 22, "ищет сохранённые пароли и куки браузеров",
     ("login data", "\\web data", "\\local state", "cookies.sqlite", "logins.json", "key4.db", "signons.sqlite",
      "\\network\\cookies", "user data\\default", "\\opera stable", "\\yandexbrowser"), 2),
    ("stealer", 28, "расшифровывает пароли, сохранённые в Windows и браузерах (DPAPI)",
     ("cryptunprotectdata", "win32crypt", "unprotecteddata"), 1),
    ("stealer", 34, "лезет в папку входа Telegram Desktop (tdata) — так угоняют аккаунт Telegram",
     ("\\tdata", "tdata\\", "/tdata", "d877f783d5d3ef8c", "key_datas", "telegram desktop\\"), 1),
    ("stealer", 26, "ищет криптокошельки",
     ("wallet.dat", "\\exodus\\", "electrum\\wallets", "\\atomic\\local storage", "metamask",
      "nkbihfbeogaeaoehlefnkodbefgpgknn", "\\ethereum\\keystore", "coinomi", "bfnaelmomeimhlpmgjnjophhpkkoljpa",
      "egjidjbpglichdcondbcbdnbeeppgdph", "ibnejdfjmmkpcnlpebklmnkoeoihofec", "\\armory\\", "\\bytecoin\\"), 2),
    ("stealer", 18, "ищет вход в Discord, Steam и игры",
     ("discord\\local storage", "discordcanary", "discordptb", "loginusers.vdf", "ssfn", "dqw4w9wgxcq",
      "\\riot games\\", "\\battle.net\\", "minecraft\\launcher_accounts", "roblosecurity"), 2),
    ("stealer", 30, "отправляет данные в Telegram-бота",
     ("api.telegram.org/bot", "/senddocument", "sendphoto?chat_id", "senddocument?chat_id"), 1),
    ("stealer", 26, "отправляет данные в Discord через вебхук",
     ("discord.com/api/webhooks", "discordapp.com/api/webhooks"), 1),
    ("stealer", 14, "собирает сведения о компьютере и твоём IP для отчёта",
     ("ipinfo.io", "ip-api.com", "api.ipify.org", "icanhazip", "checkip.amazonaws", "wtfismyip", "hwid"), 2),
    ("stealer", 22, "внутри Python-модули для кражи данных",
     ("browser_cookie3", "discord_webhook", "dhooks", "robloxcookie", "pyautogui.screenshot", "pycryptodome"), 1),
    ("keylogger", 24, "перехватывает нажатия клавиш",
     ("getasynckeystate", "setwindowshookex", "getkeyboardstate", "keylog", "pynput.keyboard"), 2),
    ("spyware", 12, "делает снимки экрана", ("copyfromscreen", "imagegrab", "capturescreen", "bitblt", "mss()"), 2),
    ("spyware", 14, "включает камеру или микрофон", ("capcreatecapturewindow", "avicap32", "waveinopen"), 1),
    ("trojan", 26, "внедряется в другие процессы",
     ("writeprocessmemory", "createremotethread", "ntunmapviewofsection", "zwunmapviewofsection", "queueuserapc",
      "setthreadcontext", "virtualallocex", "rtlcreateuserthread"), 3),
    ("trojan", 18, "прописывает себя в автозапуск",
     ("\\currentversion\\run", "schtasks /create", "schtasks.exe /create", "\\start menu\\programs\\startup",
      "\\currentversion\\winlogon"), 1),
    ("trojan", 34, "отключает Защитник Windows",
     ("disablerealtimemonitoring", "add-mppreference", "exclusionpath", "disableantispyware", "set-mppreference",
      "disablebehaviormonitoring"), 1),
    ("trojan", 14, "прячется от проверок в песочнице и виртуальных машинах",
     ("vboxservice", "vmtoolsd", "vboxtray", "sbiedll", "wine_get_unix_file_name", "checkremotedebuggerpresent",
      "vmwaretray", "qemu-ga"), 2),
    ("downloader", 22, "скачивает и запускает другие программы",
     ("urldownloadtofile", "downloadfile(", "downloadstring", "invoke-webrequest", "net.webclient",
      "bitsadmin /transfer", "certutil -urlcache", "start-bitstransfer"), 1),
    ("ransomware", 46, "удаляет теневые копии Windows — так делают шифровальщики",
     ("vssadmin delete shadows", "vssadmin.exe delete shadows", "shadowcopy delete", "recoveryenabled no",
      "wbadmin delete catalog", "delete shadows /all"), 1),
    ("ransomware", 30, "содержит требование выкупа",
     ("your files have been encrypted", "your files are encrypted", "ваши файлы зашифрованы", "decrypt your files",
      "how to decrypt", "readme_for_decrypt", "файлы были зашифрованы"), 1),
    ("miner", 40, "тайно майнит криптовалюту",
     ("stratum+tcp://", "stratum+ssl://", "xmrig", "--donate-level", "cryptonight", "minergate", "nicehash.com"), 1),
    ("backdoor", 16, "открывает удалённую консоль", ("reverse shell", "/bin/sh -i", "cmd.exe /k", "$client = new-object"), 1),
]
# Имена известных семейств: считаются, только если рядом есть и другие признаки (иначе «quasar» в игре — не вирус)
FAMILIES = [
    ("stealer", ("redline", "raccoon stealer", "vidar", "lumma", "stealc", "meduza", "rhadamanthys", "risepro",
                 "agenttesla", "phemedrone", "blank grabber", "blankgrabber", "luna grabber", "empyrean", "creal stealer",
                 "whitesnake", "mystic stealer", "atomic stealer", "aurora stealer", "titan stealer", "doenerium",
                 "umbral stealer", "skuld stealer", "nexus stealer", "xehook")),
    ("rat", ("asyncrat", "njrat", "dcrat", "quasarrat", "quasar.client", "remcos", "nanocore", "xworm", "venomrat",
             "darkcomet", "bitrat", "warzone rat", "ave_maria", "orcus", "netwire")),
]
PACKERS = {b"UPX0": "UPX", b"UPX1": "UPX", b".themida": "Themida", b".winlice": "WinLicense", b".vmp0": "VMProtect",
           b".vmp1": "VMProtect", b".enigma1": "Enigma Protector", b".aspack": "ASPack", b".petite": "Petite",
           b".MPRESS1": "MPRESS", b".nsp0": "NsPack", b".packed": "упаковщик"}
BRANDS = ("microsoft", "google", "adobe", "telegram", "discord", "steam", "valve", "nvidia", "intel", "kaspersky",
          "avast", "mozilla", "opera", "apple", "oracle", "zoom", "whatsapp", "yandex", "eset", "malwarebytes",
          "epic games", "riot games", "roblox", "electronic arts")
FILE_HOSTS = ("mediafire.com", "mega.nz", "dropbox.com", "drive.google.com", "cdn.discordapp.com", "gofile.io",
              "catbox.moe", "transfer.sh", "pixeldrain.com", "files.fm", "anonfiles", "yadi.sk", "disk.yandex",
              "file.io", "temp.sh", "send.cm", "qiwi.gg", "krakenfiles.com", "workupload.com", "bit.ly", "cutt.ly")
SHADY_HOSTS = ("ngrok.io", "ngrok-free.app", "duckdns.org", "ddns.net", "hopto.org", "no-ip", "serveo.net",
               "trycloudflare.com", "pastebin.com/raw", "rentry.co", "paste.ee", "raw.githubusercontent.com",
               "gist.githubusercontent.com", "transfer.sh", "anonfiles", "api.telegram.org/bot", "discord.com/api/webhooks")
BAIT_WORDS = ("чит", "cheat", "кряк", "crack", "взлом", "hack", "keygen", "активатор", "activator", "бесплатн", "free",
              "nitro", "steam", "скин", "skin", "robux", "робукс", "голосован", "это ты", "твоё фото", "твое фото",
              "посмотри фото", "глянь фото", "смотри фото", "подарок", "выиграл", "приз", "обход", "накрут", "мод ",
              "mod menu", "injector", "инжектор", "aimbot", "wallhack", "fortnite", "roblox", "роблокс", "spoofer")


def bait_in(text: str) -> str:
    """Первое слово-приманка в тексте («чит», «взлом», «это ты?»…) — только с начала слова, чтобы «отключите» не было «читом»."""
    low = (text or "").lower()
    for w in BAIT_WORDS:
        if re.search(r"(?<![а-яёa-z0-9])" + re.escape(w.strip()), low):
            return w.strip()
    return ""


def rule_of(text: str) -> str:
    """Постоянное имя приметы по её тексту: без подробностей в «…» и (…), без чисел и всего после «: »."""
    t = re.sub(r"«[^»]*»|\([^)]*\)|\d+", "", text or "").split(": ", 1)[0]
    return "t:" + hashlib.md5(" ".join(t.lower().split()).encode()).hexdigest()[:10]


def _f(level: str, text: str, w: int = 0, kind: str = "", rule: str = "", **extra) -> dict:
    """Примета: уровень, текст, вес, что это за угроза, постоянное имя и (для выученного) источник и улика."""
    return {"level": level, "text": text, "w": w, "kind": kind, "rule": rule or rule_of(text), **extra}


# Приметы «за тип файла» и «откуда» — их снимает +реп отправителя (и они же — у файлов внутри архива)
SOFT_RULES = frozenset({"type:program", "type:script", "type:runs-code", "type:android", "type:archive-program",
                        "sig:none", "origin:stranger", "origin:first"})


def is_soft(rule: str | None) -> bool:
    r = rule or ""
    return r in SOFT_RULES or (r.startswith("in:") and r[3:] in SOFT_RULES)

# ------------------------------------------------------------------------ адреса внутри файла

TLDS = frozenset((
    "com net org info biz io co me ru su ua by kz uz xyz top site online store shop app dev link live fun icu cyou sbs "
    "cfd click pw tk ml ga cf gq cc ws in us uk de fr nl pl tr br cn jp kr vn id ir pro club vip win bid loan work "
    "space website tech life world today buzz monster rest bar lol cam").split())
_URL_RX = re.compile(r"(?:https?|ftp)://[^\s\"'<>\x00\\]{4,180}", re.I)
_BOT_RX = re.compile(r"api\.telegram\.org/bot(\d{6,12}:[A-Za-z0-9_-]{30,40})")
_HOOK_RX = re.compile(r"discord(?:app)?\.com/api/webhooks/(\d{15,22})/([A-Za-z0-9_-]{30,90})")
_IPPORT_RX = re.compile(r"(?<![\d.])((?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3}):(\d{2,5})(?!\d)")
_DOMAIN_RX = re.compile(r"(?<![a-z0-9.-])((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.){1,6}([a-z]{2,10}))(?![a-z0-9-])")
IOC_KEYS = ("urls", "hosts", "domains", "ipports", "bots", "webhooks")


def norm_url(u: str) -> str:
    """Адрес для сверки: схема и сайт строчными, без «#…» и «/» в конце."""
    u = (u or "").strip().rstrip(").,;'\"")
    try:
        p = urllib.parse.urlsplit(u)
    except ValueError:
        return ""
    if not p.scheme or not p.netloc:
        return ""
    return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), p.query, ""))


def host_of(u: str) -> str:
    try:
        return (urllib.parse.urlsplit(u).hostname or "").lower()
    except ValueError:
        return ""


def iocs(text: str) -> dict:
    """Что в файле похоже на адреса злоумышленника: ссылки, их сайты, «голые» домены (только для сверки с базой),
    IP:порт, Telegram-боты, вебхуки Discord."""
    out: dict = {k: [] for k in IOC_KEYS}
    if not text:
        return out

    def add(key: str, v: str) -> None:
        lst = out[key]
        if v and v not in lst and len(lst) < 40:
            lst.append(v)

    for m in _URL_RX.finditer(text):
        u = norm_url(m.group(0))
        if u:
            add("urls", u)
            add("hosts", host_of(u))
    for m in _BOT_RX.finditer(text):
        add("bots", m.group(1))
    for m in _HOOK_RX.finditer(text):
        add("webhooks", m.group(1) + "/" + m.group(2))
    for m in _IPPORT_RX.finditer(text):
        add("ipports", f"{m.group(1)}:{m.group(2)}")
    for m in _DOMAIN_RX.finditer(text.lower()):
        if m.group(2) in TLDS:
            add("domains", m.group(1))
    return out


def merge_iocs(a: dict | None, b: dict | None) -> dict:
    """Объединить два набора адресов (без повторов, не больше 40 каждого вида)."""
    out = {}
    for k in IOC_KEYS:
        vals = list((a or {}).get(k) or [])
        for v in (b or {}).get(k) or []:
            if v not in vals and len(vals) < 40:
                vals.append(v)
        if vals:
            out[k] = vals
    return out


finding = _f  # признак для итога: уровень, текст, вес, что это за угроза


def _public_ip(host: str) -> bool:
    """Публичный IP-адрес (не 127.0.0.1, не домашняя сеть, не служебный)."""
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return False


def scan_strings(text: str) -> tuple[list[dict], list[str]]:
    """Признаки по строкам файла и адреса, которые в нём зашиты."""
    found = []
    matched_kinds = set()
    dpapi = None
    for kind, w, label, pats, need in INDICATORS:
        hits = [p for p in pats if p in text]
        if len(hits) >= need:
            sample = ", ".join(sorted({h.strip("\\/ ") for h in hits})[:3])
            if "cryptunprotectdata" in pats:
                dpapi = _f("danger" if w >= 30 else "warn", f"{label} ({sample})", w, kind)
                continue
            found.append(_f("danger" if w >= 30 else "warn", f"{label} ({sample})", w, kind))
            matched_kinds.add(kind)
    if dpapi:
        # DPAPI само по себе — не стиллер: так программы берегут и свои пароли (а имя функции есть в любой программе
        # на Go); опасно — только вместе с паролями браузеров, входом Telegram, кошельками
        if "stealer" in matched_kinds:
            found.append(dpapi)
        else:
            found.append(_f("info", "пользуется шифрованием Windows (DPAPI) — так программы берегут и свои пароли; "
                                    "само по себе не опасно", 2, rule="dpapi:alone"))
    if matched_kinds:
        for kind, names in FAMILIES:
            hits = [n for n in names if n in text]
            if hits:
                found.append(_f("danger", f"в коде имя известного вируса: {hits[0]}", 40, kind))
    urls = []
    for u in re.findall(r"(?:https?|ftp)://[^\s\"'<>\x00\\]{4,180}", text):
        u = u.rstrip(").,;")
        if u not in urls:
            urls.append(u)
        if len(urls) >= 30:
            break
    shady = [u for u in urls if any(h in u for h in SHADY_HOSTS) or _public_ip(host_of(u))]
    if shady and not any(f["text"].startswith(("отправляет данные",)) for f in found):
        found.append(_f("warn", "внутри адреса «одноразовых» серверов или голые IP: " + ", ".join(shady[:3]), 14, "trojan"))
    return found, urls


# ------------------------------------------------------------------------ программы Windows (PE)

def pe_inspect(data: bytes) -> tuple[list[dict], dict]:
    found, facts = [], {}
    try:
        off = struct.unpack_from("<I", data, 0x3C)[0]
        machine, nsec, stamp, _, _, opt_size, chars = struct.unpack_from("<HHIIIHH", data, off + 4)
        opt = off + 24
        magic = struct.unpack_from("<H", data, opt)[0]
        pe64 = magic == 0x20B
        subsystem = struct.unpack_from("<H", data, opt + 68)[0]
        dd = opt + (112 if pe64 else 96)
        ndirs = struct.unpack_from("<I", data, dd - 4)[0]

        def ddir(i: int) -> tuple[int, int]:
            if i >= ndirs:
                return 0, 0
            return struct.unpack_from("<II", data, dd + 8 * i)

        sec_at = opt + opt_size
        sections = []
        for i in range(min(nsec, 96)):
            raw = data[sec_at + 40 * i:sec_at + 40 * (i + 1)]
            if len(raw) < 40:
                break
            name = raw[:8].rstrip(b"\0")
            vsize, va, rsize, rptr = struct.unpack_from("<IIII", raw, 8)
            sections.append((name, vsize, va, rsize, rptr))
    except (struct.error, IndexError):
        return [_f("warn", "заголовок программы повреждён или нарочно испорчен", 12, "trojan")], {"pe": "broken"}
    facts["bits"] = 64 if pe64 else 32
    facts["dll"] = bool(chars & 0x2000)
    facts["gui"] = subsystem == 2
    facts["dotnet"] = ddir(14)[0] != 0
    cert_off, cert_size = ddir(4)
    facts["has_signature"] = cert_off != 0 and cert_size > 0
    if stamp and stamp > time.time() + 86400 * 30:
        found.append(_f("info", "дата сборки программы — в будущем (подделана)", 4))
    packers = sorted({PACKERS[n] for n, *_ in sections if n in PACKERS})
    end = 0
    hot = []
    for name, vsize, va, rsize, rptr in sections:
        end = max(end, rptr + rsize)
        if rsize > 4096 and name in (b".text", b"CODE", b".code"):
            e = entropy(data[rptr:rptr + rsize])
            if e > 7.3:
                hot.append(name.decode("ascii", "replace"))
    if packers:
        facts["packer"] = ", ".join(packers)
        found.append(_f("warn", f"программа упакована ({facts['packer']}) — так прячут код от антивирусов", 14, "trojan"))
    elif hot:
        found.append(_f("warn", "код программы зашифрован или сжат — так прячут его от антивирусов", 14, "trojan"))
    overlay = data[end:cert_off] if cert_off and cert_off > end else data[end:]
    if len(overlay) > 1 << 20:
        facts["overlay_mb"] = round(len(overlay) / 1048576, 1)
        zeros = overlay.count(0) if len(overlay) < 64 << 20 else overlay[:16 << 20].count(0) * len(overlay) // (16 << 20)
        if len(data) > 100 << 20 and zeros > len(overlay) * 0.9:
            found.append(_f("danger", f"программа раздута пустыми данными до {len(data) >> 20} МБ — так обходят "
                                      "антивирусы и VirusTotal, которые не проверяют слишком большие файлы", 36, "trojan"))
    head = data[:16 << 20]
    if b"MEI\x0c\x0b\x0a\x0b\x0e" in data[-4096:] or b"pyi-runtime-tmpdir" in head or b"_MEIPASS" in head:
        facts["built"] = "Python (PyInstaller)"
        found.append(_f("info", "собрана из Python-скрипта (PyInstaller) — так часто собирают стиллеры", 8))
    elif b"AU3!EA06" in head or b">>>AUTOIT SCRIPT<<<" in head or b"AutoIt v3" in head:
        facts["built"] = "AutoIt"
        found.append(_f("warn", "написана на AutoIt — на нём часто собирают вирусы", 20, "trojan"))
    elif b"Go build ID" in head or b"go.buildid" in head:
        facts["built"] = "Go"
    elif b"Nullsoft Install System" in head or b"NullsoftInst" in head:
        facts["built"] = "установщик NSIS"
    elif b"Inno Setup Setup Data" in data or b"Inno Setup" in head:
        facts["built"] = "установщик Inno Setup"
    elif b";!@Install@!UTF-8!" in data or b"7zSFX" in head or b"7-Zip SFX" in head:
        facts["built"] = "самораспаковывающийся архив 7-Zip"
        found.append(_f("warn", "это архив, который сам распаковывается и запускает что-то внутри", 14, "downloader"))
    elif b"WinRAR SFX" in head:
        facts["built"] = "самораспаковывающийся архив WinRAR"
        found.append(_f("warn", "это архив, который сам распаковывается и запускает что-то внутри", 14, "downloader"))
    elif b"IExpress" in head and b"wextract" in head.lower():
        facts["built"] = "пакет IExpress"
        found.append(_f("warn", "пакет IExpress: при запуске молча распаковывает и запускает файлы", 14, "downloader"))
    if facts["dotnet"]:
        facts.setdefault("built", ".NET")
        low = head.lower()
        for marker, name in ((b"confusedbyattribute", "ConfuserEx"), (b"smartassembly", "SmartAssembly"),
                             (b"eziriz", ".NET Reactor"), (b"babel", "Babel"), (b"obfuscar", "Obfuscar")):
            if marker in low:
                found.append(_f("warn", f"код запутан обфускатором ({name}), чтобы его нельзя было прочитать", 12, "trojan"))
                break
    # сведения о версии — только из ресурсов самой программы: внутри бывают чужие библиотеки со своими
    # (у Yukogram.exe — WebView2Loader.dll от Microsoft)
    rsrc = next(((rptr, rsize) for name, vsize, va, rsize, rptr in sections if name == b".rsrc"), None)
    vi = version_info(data[rsrc[0]:rsrc[0] + rsrc[1]]) if rsrc else {}
    facts.update({k: v for k, v in vi.items() if v})
    return found, facts


def version_info(data: bytes) -> dict:
    """Сведения о программе из её ресурсов: кто сделал, как называется, исходное имя файла."""
    out = {}
    for key, field in (("CompanyName", "company"), ("ProductName", "product"), ("FileDescription", "description"),
                       ("OriginalFilename", "original")):
        k = key.encode("utf-16-le") + b"\x00\x00"
        i = data.find(k)
        if i < 0:
            continue
        j = i + len(k)
        while j < len(data) and data[j:j + 2] == b"\x00\x00" and j - i < len(k) + 6:
            j += 2
        end = data.find(b"\x00\x00", j)
        while end > 0 and (end - j) % 2:
            end = data.find(b"\x00\x00", end + 1)
        if end > j:
            out[field] = data[j:end].decode("utf-16-le", "ignore").strip()[:120]
    return out


# ------------------------------------------------------------------------ сценарии

SCRIPT_RULES = [
    ("download", ("invoke-webrequest", "iwr ", "downloadstring", "downloadfile", "net.webclient", "start-bitstransfer",
                  "bitsadmin /transfer", "certutil -urlcache", "certutil.exe -urlcache", "curl ", "wget ",
                  "msxml2.xmlhttp", "winhttp.winhttprequest", "urldownloadtofile", "invoke-restmethod",
                  "microsoft.xmlhttp", "adodb.stream")),
    ("execute", ("iex", "invoke-expression", "start-process", "shell.application", "wscript.shell", ".run ", ".run(",
                 "shellexecute", "cmd /c", "cmd.exe /c", "powershell -", "powershell.exe", "rundll32", "regsvr32",
                 "mshta", "wmic process call create", "createobject(\"wscript.shell\")", "start \"\" ", "start /b")),
    ("hide", ("-windowstyle hidden", "-w hidden", "-win hidden", "-nop ", "-noprofile", "-ep bypass",
              "-executionpolicy bypass", "-encodedcommand", "-enc ", "frombase64string", "[char]", "-join",
              "string.fromcharcode", "eval(", "atob(", "unescape(", "chrw(", "strreverse(", "replace(", "-bxor")),
    ("defender", ("add-mppreference", "set-mppreference", "exclusionpath", "disablerealtimemonitoring",
                  "tamperprotection", "sc stop windefend", "net stop windefend")),
    ("persist", ("currentversion\\run", "\\startup\\", "schtasks /create", "new-scheduledtask", "register-scheduledtask",
                 "reg add hkcu\\software\\microsoft\\windows\\currentversion\\run")),
]


def script_inspect(text: str, ext: str) -> list[dict]:
    low = text.lower()
    found = []
    hit = {name: [p.strip() for p in pats if p in low] for name, pats in SCRIPT_RULES}
    if hit["download"] and hit["execute"]:
        found.append(_f("danger", f"скачивает из интернета и запускает программу ({hit['download'][0]} + {hit['execute'][0]})",
                        40, "downloader"))
    elif hit["download"]:
        found.append(_f("warn", f"скачивает что-то из интернета ({hit['download'][0]})", 16, "downloader"))
    if hit["defender"]:
        found.append(_f("danger", f"отключает Защитник Windows или добавляет себя в исключения ({hit['defender'][0]})",
                        40, "trojan"))
    if hit["persist"]:
        found.append(_f("warn", f"прописывает себя в автозапуск ({hit['persist'][0]})", 18, "trojan"))
    if len(hit["hide"]) >= 2 and hit["execute"]:
        found.append(_f("warn", f"прячет окно или запутывает команды ({', '.join(hit['hide'][:3])})", 20, "trojan"))
    blob = re.search(r"[A-Za-z0-9+/]{400,}={0,2}", text)
    if blob:
        raw = _b64(blob.group(0))
        if raw[:2] == b"MZ":
            found.append(_f("danger", "внутри сценария закодирована целая программа Windows", 44, "downloader"))
        elif raw:
            inner = raw.decode("utf-16-le", "ignore") if raw[1:40:2].count(0) > 10 else raw.decode("utf-8", "ignore")
            if inner and sum(c.isprintable() for c in inner[:400]) > 300:
                sub = script_inspect(inner, ext)
                for f in sub:
                    found.append(_f(f["level"], "в закодированной части: " + f["text"], f["w"], f["kind"]))
                if not sub:
                    found.append(_f("warn", "внутри длинный закодированный кусок — так прячут содержимое", 12, "trojan"))
            else:
                found.append(_f("warn", "внутри длинный закодированный кусок — так прячут содержимое", 12, "trojan"))
    if ext in (".hta",) or "<hta:application" in low:
        found.append(_f("warn", "приложение HTML (.hta) запускается с полным доступом к компьютеру", 20, "trojan"))
    sfound, _ = scan_strings(low)
    found.extend(f for f in sfound if not f["text"].startswith(("скачивает и запускает другие",)))
    return found


def _b64(s: str) -> bytes:
    try:
        return base64.b64decode(s + "=" * (-len(s) % 4), validate=False)[:2 << 20]
    except Exception:
        return b""


# ------------------------------------------------------------------------ ярлыки

LNK_RUNNERS = ("powershell", "pwsh", "cmd.exe", "mshta", "wscript", "cscript", "rundll32", "regsvr32", "certutil",
               "bitsadmin", "msiexec", "conhost", "forfiles", "curl.exe", "explorer.exe")


def lnk_parse(data: bytes) -> dict:
    """Ярлык Windows: куда на самом деле ведёт и с какими параметрами."""
    out = {"target": "", "args": "", "workdir": "", "icon": ""}
    try:
        flags = struct.unpack_from("<I", data, 0x14)[0]
        pos = 0x4C
        if flags & 0x01:  # HasLinkTargetIDList
            pos += 2 + struct.unpack_from("<H", data, pos)[0]
        if flags & 0x02:  # HasLinkInfo
            size = struct.unpack_from("<I", data, pos)[0]
            info = data[pos:pos + size]
            local_off = struct.unpack_from("<I", info, 16)[0]
            if local_off:
                end = info.find(b"\0", local_off)
                out["target"] = info[local_off:end].decode("cp1251", "replace")
            pos += size
        unicode_ = bool(flags & 0x80)
        for name, bit in (("name", 0x04), ("relpath", 0x08), ("workdir", 0x10), ("args", 0x20), ("icon", 0x40)):
            if flags & bit:
                n = struct.unpack_from("<H", data, pos)[0]
                pos += 2
                size = n * 2 if unicode_ else n
                raw = data[pos:pos + size]
                pos += size
                out[name] = raw.decode("utf-16-le" if unicode_ else "cp1251", "replace")
        if not out["target"] and out.get("relpath"):
            out["target"] = out["relpath"]
    except (struct.error, IndexError):
        pass
    if not out["target"]:  # путь мог быть только в списке ID — ищем имя программы в байтах
        m = re.search(rb"([A-Za-z]:\\[^\x00]{3,200}?\.(?:exe|bat|cmd|com|ps1|vbs|js|hta|dll))", data, re.I)
        if m:
            out["target"] = m.group(1).decode("cp1251", "replace")
        else:
            m = re.search(r"([\w.-]{2,40}\.(?:exe|bat|cmd|ps1|vbs|js|hta))", data.decode("utf-16-le", "ignore"), re.I)
            out["target"] = m.group(1) if m else ""
    return out


def lnk_inspect(data: bytes) -> tuple[list[dict], dict]:
    info = lnk_parse(data)
    found = []
    target = (info["target"] or "").lower()
    args = info["args"] or ""
    runner = next((r for r in LNK_RUNNERS if r in target), "")
    if runner and args.strip():
        found.append(_f("danger", f"ярлык запускает {Path(target).name or runner} с командой — так открывают вирус "
                                  "одним щелчком", 40, "downloader"))
        found.extend(script_inspect(args, ".ps1"))
    elif runner:
        found.append(_f("warn", f"ярлык запускает {Path(target).name or runner}", 18, "trojan"))
    if len(args) > 250:
        found.append(_f("warn", f"у ярлыка очень длинная скрытая команда ({len(args)} символов)", 14, "trojan"))
    icon = (info.get("icon") or "").lower()
    if icon and any(x in icon for x in ("acrobat", "winword", "excel", "msedge", "imageres", "shell32", "chrome")) and runner:
        found.append(_f("warn", "у ярлыка значок документа или папки — чтобы его открыли, не задумываясь", 12, "trojan"))
    return found, {"lnk_target": info["target"], "lnk_args": args[:400]}


# ------------------------------------------------------------------------ документы

def ole_inspect(data: bytes) -> tuple[list[dict], dict]:
    found, facts = [], {}
    low = data.lower()
    if "_VBA_PROJECT".encode("utf-16-le") in data or b"_VBA_PROJECT" in data or "Macros".encode("utf-16-le") in data:
        facts["macros"] = True
        found.append(_f("warn", "в документе есть макросы — не нажимай «Включить содержимое»", 24, "trojan"))
        if any(k in low for k in (b"autoopen", b"auto_open", b"document_open", b"workbook_open", b"autoexec")):
            found.append(_f("danger", "макрос запускается сам при открытии документа", 22, "downloader"))
    if b"equation.3" in low or b"equation native" in low:
        found.append(_f("danger", "внутри объект «Формула 3.0» — через него заражают старые версии Office", 36, "exploit"))
    if "SummaryInformation".encode("utf-16-le") in data and ("Property".encode("utf-16-le") in data
                                                              or b"MsiInstaller" in data or b"Windows Installer" in data):
        facts["msi"] = True
    if "Ole10Native".encode("utf-16-le") in data:
        found.append(_f("warn", "в документ встроен файл", 14, "trojan"))
    return found, facts


def rtf_inspect(data: bytes) -> list[dict]:
    low = data[:8 << 20].lower()
    found = []
    if b"\\objdata" in low or b"\\object" in low:
        found.append(_f("warn", "в RTF встроен объект — так приходят эксплойты для Word", 20, "exploit"))
    if b"equation.3" in low or b"0002ce02" in low:
        found.append(_f("danger", "внутри объект «Формула 3.0» — через него заражают старые версии Office", 36, "exploit"))
    return found


def pdf_inspect(data: bytes) -> tuple[list[dict], dict]:
    found, facts = [], {}
    low = data[:32 << 20]
    has = {k: low.count(k) for k in (b"/JavaScript", b"/JS", b"/OpenAction", b"/AA", b"/Launch", b"/EmbeddedFile",
                                     b"/RichMedia", b"/XFA")}
    if has[b"/Launch"]:
        found.append(_f("danger", "PDF умеет запускать программы на компьютере (/Launch)", 40, "downloader"))
    if has[b"/JavaScript"] or has[b"/JS"]:
        auto = has[b"/OpenAction"] or has[b"/AA"]
        found.append(_f("warn", "в PDF есть JavaScript" + (", который запускается сам при открытии" if auto else ""),
                        24 if auto else 12, "exploit"))
    if has[b"/EmbeddedFile"]:
        names = re.findall(rb"/F\s*\(([^)]{1,120})\)", low)
        bad = [n.decode("latin-1") for n in names if ext_of(n.decode("latin-1")) in EXEC_EXT | SCRIPT_EXT]
        if bad:
            found.append(_f("danger", "внутри PDF спрятана программа: " + ", ".join(bad[:3]), 40, "downloader"))
        else:
            found.append(_f("info", "к PDF приложен файл", 4))
    urls = [u.decode("latin-1") for u in re.findall(rb"/URI\s*\((https?://[^)]{4,200})\)", low)]
    if urls:
        facts["urls"] = list(dict.fromkeys(urls))[:10]
    return found, facts


def html_inspect(text: str) -> list[dict]:
    low = text.lower()
    found = []
    if re.search(r"(?:tvqqaa|tvpqaa|tvroaa|uesdba)[a-z0-9+/]{200,}", low) or "data:application/octet-stream;base64" in low \
            or "data:application/x-msdownload" in low or "msSaveOrOpenBlob".lower() in low and "atob(" in low:
        found.append(_f("danger", "страница прячет внутри программу или архив и скачивает их при открытии", 44, "downloader"))
    if "<hta:application" in low:
        found.append(_f("danger", "это приложение HTA: запускается с полным доступом к компьютеру", 30, "trojan"))
    if re.search(r'type=["\']?password', low):
        brand = next((b for b in ("telegram", "госуслуги", "сбер", "тинькофф", "т-банк", "vk.com", "вконтакте", "google",
                                  "microsoft", "outlook", "steam", "discord", "instagram", "binance") if b in low), "")
        found.append(_f("warn", "страница просит ввести пароль" + (f" и выдаёт себя за «{brand}»" if brand else "")
                        + " — так выманивают входы", 26 if brand else 16, "phishing"))
    if low.count("eval(") + low.count("atob(") + low.count("fromcharcode") >= 3:
        found.append(_f("warn", "в странице запутанный код (eval, atob, fromCharCode)", 14, "trojan"))
    return found


# ------------------------------------------------------------------------ архивы и всё, что внутри zip

APK_PERMS = {
    "READ_SMS": "читать СМС", "RECEIVE_SMS": "получать СМС", "SEND_SMS": "отправлять СМС",
    "BIND_ACCESSIBILITY_SERVICE": "спецвозможности — управлять экраном и нажимать за тебя",
    "BIND_DEVICE_ADMIN": "права администратора телефона", "SYSTEM_ALERT_WINDOW": "окна поверх других приложений",
    "REQUEST_INSTALL_PACKAGES": "ставить другие приложения", "BIND_NOTIFICATION_LISTENER_SERVICE": "читать уведомления",
    "READ_CONTACTS": "читать контакты", "READ_CALL_LOG": "журнал звонков", "RECORD_AUDIO": "микрофон",
    "CAMERA": "камеру", "QUERY_ALL_PACKAGES": "видеть все приложения", "CALL_PHONE": "звонить",
}


def apk_inspect(manifest: bytes) -> list[dict]:
    perms = []
    for p in APK_PERMS:
        for enc in ("utf-16-le", "utf-8"):
            if p.encode(enc) in manifest:
                perms.append(p)
                break
    found = []
    sms = [p for p in perms if "SMS" in p]
    strong = [p for p in perms if p in ("BIND_ACCESSIBILITY_SERVICE", "BIND_DEVICE_ADMIN", "BIND_NOTIFICATION_LISTENER_SERVICE")]
    if sms and strong:
        found.append(_f("danger", "приложение просит СМС и " + ", ".join(APK_PERMS[p] for p in strong)
                        + " — так работают банковские трояны: читают коды и сами подтверждают переводы", 50, "banker"))
    elif strong:
        found.append(_f("warn", "приложение просит " + ", ".join(APK_PERMS[p] for p in strong), 26, "banker"))
    elif sms:
        found.append(_f("warn", "приложение просит доступ к СМС (" + ", ".join(APK_PERMS[p] for p in sms) + ")", 22, "banker"))
    spy = [p for p in perms if p in ("READ_CONTACTS", "READ_CALL_LOG", "RECORD_AUDIO", "CAMERA")]
    if len(spy) >= 3:
        found.append(_f("warn", "просит " + ", ".join(APK_PERMS[p] for p in spy) + " — набор шпионского приложения", 16, "spyware"))
    found.append(_f("warn", "приложение для Android прислали файлом: ставь приложения только из Google Play или RuStore", 12))
    return found


def _password_candidates(text: str) -> list[str]:
    out = []
    for m in re.finditer(r"(?:пароль|пасс|pass(?:word)?|pwd|код)\s*(?:от архива)?\s*[:=—-]?\s*[«\"']?([^\s«»\"']{2,40})", text or "", re.I):
        out.append(m.group(1).strip(".,;!)"))
    return out[:4]


def zip_inspect(data: bytes, text: str, depth: int) -> tuple[list[dict], dict]:
    found, facts = [], {}
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        infos = z.infolist()
    except (zipfile.BadZipFile, ValueError, OSError, NotImplementedError):
        return [_f("warn", "архив повреждён или нарочно испорчен — антивирусы его не откроют", 12)], {}
    names = [i.filename for i in infos]
    low = {n.lower() for n in names}
    if "androidmanifest.xml" in low:
        facts["real"] = "apk"
        try:
            manifest = z.read(next(i for i in infos if i.filename.lower() == "androidmanifest.xml"))
        except Exception:
            manifest = b""
        found.extend(apk_inspect(manifest))
        return found, facts
    if "meta-inf/manifest.mf" in low and any(n.endswith(".class") for n in low):
        facts["real"] = "jar"
        found.append(_f("warn", "программа Java — запускается двойным щелчком, если на компьютере есть Java", 20))
        blob = b"".join(z.read(i)[:200000] for i in infos[:300] if i.filename.endswith(".class") and i.file_size < 2 << 20)
        sfound, _ = scan_strings(strings_text(blob))
        found.extend(sfound)
        return found, facts
    if "[content_types].xml" in low:
        facts["real"] = "ooxml"
        return ooxml_inspect(z, infos), facts
    facts["inner"] = []
    encrypted = [i for i in infos if i.flag_bits & 0x1]
    total = sum(i.file_size for i in infos)
    if encrypted:
        facts["encrypted"] = True
        found.append(_f("warn", "архив под паролем — антивирусы не видят, что внутри; так часто прячут вирусы", 24, "trojan"))
    if total > 2 << 30 or any(i.compress_size and i.file_size / max(1, i.compress_size) > 1000 for i in infos):
        found.append(_f("warn", "архив распаковывается в огромный объём (архив-бомба или раздутая программа)", 14))
    pwds = _password_candidates(text) if encrypted else []
    risky_inside = []
    budget = 96 << 20
    for i in infos[:400]:
        name = i.filename
        e = ext_of(name)
        flag = ""
        if e in EXEC_EXT | SCRIPT_EXT | SHORTCUT_EXT | INSTALL_EXT | ANDROID_EXT | DISK_EXT:
            flag = "risky"
            risky_inside.append(name)
        elif e in ARCHIVE_EXT:
            flag = "archive"
        if ".." in name.replace("\\", "/").split("/"):
            found.append(_f("warn", f"в архиве путь с выходом из папки ({name}) — так подменяют файлы при распаковке", 16))
        if e in EXEC_EXT and i.file_size > 150 << 20 and i.compress_size and i.file_size / i.compress_size > 20:
            found.append(_f("danger", f"«{Path(name).name}» раздут пустыми данными до {i.file_size >> 20} МБ — так обходят "
                                      "антивирусы и VirusTotal", 36, "trojan"))
        facts["inner"].append({"name": name[-120:], "size": i.file_size, "enc": bool(i.flag_bits & 0x1), "flag": flag})
        if depth < 2 and i.file_size and i.file_size <= min(budget, 48 << 20) and (flag or e in DOC_EXT | WEB_EXT or not e):
            try:
                inner = None
                if i.flag_bits & 0x1:
                    for p in pwds:
                        try:
                            inner = z.read(i, pwd=p.encode("utf-8"))
                            facts["password"] = p
                            break
                        except (RuntimeError, zipfile.BadZipFile, ValueError, NotImplementedError):
                            continue
                else:
                    inner = z.read(i)
                if inner is not None:
                    budget -= len(inner)
                    sub = inspect(Path(name).name, inner, depth=depth + 1)
                    for f in sub["findings"]:
                        if f["level"] in ("danger", "warn"):
                            found.append(_f(f["level"], f"внутри «{Path(name).name}»: {f['text']}", f["w"], f["kind"],
                                            rule="in:" + (f.get("rule") or "")))
                    if sub["facts"].get("iocs"):
                        facts["iocs"] = merge_iocs(facts.get("iocs"), sub["facts"]["iocs"])
                    if flag == "risky" and len(facts.setdefault("inner_hashes", [])) < 5:
                        facts["inner_hashes"].append({
                            "name": Path(name).name[-120:], "size": len(inner),
                            "sha256": hashlib.sha256(inner).hexdigest(), "tlsh": fuzzy.tlsh(inner),
                            "imphash": fuzzy.imphash(inner) if inner[:2] == b"MZ" else ""})
            except Exception:
                pass
    if risky_inside:
        sample = ", ".join(Path(n).name for n in risky_inside[:3])
        w = 36 if encrypted else 26
        found.append(_f("warn", f"внутри программа или сценарий: {sample}" + (" и ещё" if len(risky_inside) > 3 else ""), w,
                        rule="type:archive-program"))
    facts["inner"] = facts["inner"][:60]
    facts["inner_count"] = len(infos)
    return found, facts


def ooxml_inspect(z: zipfile.ZipFile, infos) -> list[dict]:
    found = []
    names = [i.filename.lower() for i in infos]
    if any(n.endswith("vbaproject.bin") for n in names):
        found.append(_f("warn", "в документе есть макросы — не нажимай «Включить содержимое»", 24, "trojan"))
    if any("activex" in n for n in names):
        found.append(_f("warn", "в документе элементы ActiveX — они могут запускать код", 16, "trojan"))
    if any("/embeddings/" in n and (n.endswith(".exe") or "oleobject" in n or "package" in n) for n in names):
        found.append(_f("warn", "в документ встроен файл или объект", 14, "trojan"))
    for i in infos:
        n = i.filename.lower()
        if n.endswith(".rels") and i.file_size < 1 << 20:
            try:
                rel = z.read(i).decode("utf-8", "ignore").lower()
            except Exception:
                continue
            for m in re.finditer(r"<relationship[^>]+>", rel):
                tag = m.group(0)
                if 'targetmode="external"' in tag and "hyperlink" not in tag:
                    target = re.search(r'target="([^"]+)"', tag)
                    t = target.group(1) if target else ""
                    if "attachedtemplate" in tag or t.startswith(("http", "\\\\", "file:")):
                        found.append(_f("danger", "документ при открытии подгружает шаблон или объект из интернета: "
                                                  + t[:120], 40, "downloader"))
                        break
        if n in ("word/document.xml",) and i.file_size < 16 << 20:
            try:
                body = z.read(i).lower()
            except Exception:
                continue
            if b"ddeauto" in body or b" dde " in body:
                found.append(_f("danger", "в документе поле DDE — оно запускает команды при открытии", 40, "downloader"))
    return found


def rar_names(data: bytes) -> tuple[list[str], bool]:
    """Имена файлов в RAR (если заголовки не зашифрованы) и стоит ли пароль."""
    names, encrypted = [], False
    if data[:7] == b"Rar!\x1a\x07\x00":  # RAR 4
        pos = 7
        while pos + 7 <= len(data) and len(names) < 300:
            try:
                crc, htype, flags, hsize = struct.unpack_from("<HBHH", data, pos)
            except struct.error:
                break
            if hsize < 7:
                break
            if htype == 0x73 and flags & 0x80:
                return names, True  # пароль на заголовки — имён не видно
            add = 0
            if htype == 0x74:
                pack_size, unp_size, _, _, _, _, _, name_size, _ = struct.unpack_from("<IIBIIBBHI", data, pos + 7)
                if flags & 0x100:
                    pack_size += struct.unpack_from("<I", data, pos + 32)[0] << 32
                name_at = pos + 32 + (8 if flags & 0x100 else 0)
                raw = data[name_at:name_at + name_size]
                names.append(raw.split(b"\0")[0].decode("cp866", "replace"))
                encrypted = encrypted or bool(flags & 0x04)
                add = pack_size
            elif flags & 0x8000:
                add = struct.unpack_from("<I", data, pos + 7)[0]
            pos += hsize + add
        return names, encrypted
    if data[:8] == b"Rar!\x1a\x07\x01\x00":  # RAR 5
        def vint(p: int) -> tuple[int, int]:
            v, s = 0, 0
            while p < len(data):
                b = data[p]
                v |= (b & 0x7F) << s
                p += 1
                if not b & 0x80:
                    break
                s += 7
            return v, p
        pos = 8
        while pos + 4 < len(data) and len(names) < 300:
            p = pos + 4
            hsize, p = vint(p)
            body_start = p
            htype, p = vint(p)
            hflags, p = vint(p)
            extra = data_size = 0
            if hflags & 0x01:
                extra, p = vint(p)
            if hflags & 0x02:
                data_size, p = vint(p)
            if htype == 4:
                return names, True  # заголовок шифрования — всё под паролем
            if htype == 2:
                fflags, p = vint(p)
                _, p = vint(p)  # распакованный размер
                _, p = vint(p)  # атрибуты
                if fflags & 0x02:
                    p += 4
                if fflags & 0x04:
                    p += 4
                _, p = vint(p)  # сжатие
                _, p = vint(p)  # ОС
                nlen, p = vint(p)
                names.append(data[p:p + nlen].decode("utf-8", "replace"))
                ex = data[body_start + hsize - extra:body_start + hsize] if extra else b""
                if b"\x01" in ex[:4]:
                    encrypted = True
            if hsize <= 0:
                break
            pos = body_start + hsize + data_size
        return names, encrypted
    return names, encrypted


def iso_names(data: bytes) -> list[str]:
    found = re.findall(rb"([A-Z0-9_~\-]{1,40}\.(?:EXE|LNK|DLL|BAT|CMD|JS|VBS|HTA|PS1|SCR|MSI|COM|PIF));1", data[:64 << 20])
    names = [n.decode("ascii") for n in found]
    for m in re.finditer(rb"(?:\x00[\x20-\x7e]){1,60}\x00\.\x00(?:e\x00x\x00e|l\x00n\x00k|d\x00l\x00l|b\x00a\x00t|"
                         rb"j\x00s|v\x00b\x00s|h\x00t\x00a|s\x00c\x00r|m\x00s\x00i)", data[:64 << 20], re.I):
        names.append(m.group(0).decode("utf-16-be", "ignore"))
    return list(dict.fromkeys(names))[:30]


# ------------------------------------------------------------------------ имя файла

def name_inspect(name: str, ext: str, real: str, category: str) -> list[dict]:
    found = []
    if any(c in name for c in "\u202e\u202d\u200f\u202b\u2066\u2067\u2068\u061c"):
        shown = name.replace("\u202e", "").replace("\u202d", "")
        found.append(_f("danger", f"в имени спрятан символ, который переворачивает текст: на экране «{shown}», а на "
                                  f"самом деле файл заканчивается на {ext or 'другое расширение'}", 50, "trojan"))
    parts = name.lower().rstrip(". ").split(".")
    if len(parts) >= 3 and "." + parts[-2] in DOC_EXT | MEDIA_EXT | TEXT_EXT and ext in EXEC_EXT | SCRIPT_EXT | SHORTCUT_EXT:
        found.append(_f("danger", f"двойное расширение: файл выдаёт себя за .{parts[-2]}, а на деле {ext}", 45, "trojan"))
    if re.search(r"\s{6,}\.\w+$", name) or re.search(r"_{12,}\.\w+$", name):
        found.append(_f("danger", "перед расширением много пробелов — чтобы настоящее расширение не было видно", 40, "trojan"))
    expected = {"pe": EXEC_EXT | INSTALL_EXT | {".bin", ".dat", "", ".pyd", ".node", ".ax", ".mui", ".winmd", ".bpl",
                                                 ".exe_", ".dll_", ".tmp"}, "lnk": SHORTCUT_EXT}
    if real in expected and ext not in expected[real]:
        found.append(_f("danger", f"это {TYPE_NAMES[real]}, хотя называется «…{ext}» — файл притворяется другим", 48, "trojan"))
    if category == "program" and re.search(r"фото|photo|img_|image|скрин|screen|видео|video|док|doc|pdf|резюме|"
                                            r"resume|счёт|счет|invoice|договор", name.lower()):
        found.append(_f("warn", "программа названа как фото или документ — так маскируют вирусы", 18, "trojan"))
    if ext == ".scr":
        found.append(_f("warn", "заставка .scr — это обычная программа; так часто прячут вирусы", 16, "trojan"))
    return found


# ------------------------------------------------------------------------ главное: разбор файла

def inspect(name: str, data: bytes, text: str = "", size: int | None = None, depth: int = 0) -> dict:
    """Разбор файла по содержимому: тип, признаки опасности, сведения. Без антивирусов и без сети."""
    size = len(data) if size is None else size
    partial = len(data) < size
    ext = ext_of(name)
    real = sniff(data) if data else "data"
    found: list[dict] = []
    facts: dict = {"name": name, "ext": ext, "size": size, "partial": partial}
    if real == "zip":
        zf, zfacts = zip_inspect(data, text, depth) if not partial else ([], {})
        real = zfacts.pop("real", "zip")
        if real == "ooxml":
            real = {".docx": "docx", ".docm": "docx", ".xlsx": "xlsx", ".xlsm": "xlsx", ".pptx": "pptx",
                    ".pptm": "pptx"}.get(ext, "ooxml")
        found += zf
        facts.update(zfacts)
    elif real == "ole":
        of, ofacts = ole_inspect(data)
        found += of
        if ofacts.pop("msi", False):
            real = "msi"
        facts.update(ofacts)
    facts["real"] = real
    facts["type"] = TYPE_NAMES.get(real, "файл")
    category = category_of(ext, real)
    facts["category"] = category
    found += name_inspect(name, ext, real, category)
    if not data:
        return {"findings": found, "facts": facts}
    if depth == 0 and not partial:
        facts["sha256"] = hashlib.sha256(data).hexdigest()
        if category != "media":
            facts["tlsh"] = fuzzy.tlsh(data)
    ioc_src = ""
    if real == "pe":
        pf, pfacts = pe_inspect(data)
        found += pf
        facts.update(pfacts)
        if depth == 0:
            facts["imphash"] = fuzzy.imphash(data)
        ioc_src = strings_text(data, lower=False)
        sfound, urls = scan_strings(ioc_src.lower())
        found += sfound
        if urls:
            facts["urls"] = urls[:12]
        if category == "program":
            found.append(_f("warn", "это программа Windows: при запуске она получит доступ ко всему на компьютере", 20,
                            rule="type:program"))
    elif real in ("elf", "macho"):
        ioc_src = strings_text(data, lower=False)
        sfound, urls = scan_strings(ioc_src.lower())
        found += sfound
        found.append(_f("info", f"это {TYPE_NAMES[real]} — на Windows сама не запустится", 2))
    elif real == "lnk":
        lf, lfacts = lnk_inspect(data)
        found += lf
        facts.update(lfacts)
        facts["sample"] = f"Ярлык ведёт на: {lfacts.get('lnk_target')}\nПараметры: {lfacts.get('lnk_args')}"
        ioc_src = facts["sample"]
    elif real == "url":
        t = text_of(data, 1 << 16)
        m = re.search(r"(?im)^url=(.+)$", t)
        url = m.group(1).strip() if m else ""
        facts["urls"] = [url] if url else []
        ioc_src = url
        if url.lower().startswith(("file:", "\\\\", "smb:")):
            found.append(_f("danger", f"ссылка-ярлык ведёт на файл на чужом сервере ({url[:80]}) — так крадут пароль Windows "
                                      "или запускают программу", 40, "trojan"))
        elif url:
            found.append(_f("info", f"ссылка-ярлык ведёт на {url[:120]}", 4))
    elif real in ("script", "text", "hta") and (category in ("script", "web") or real != "text"):
        ioc_src = text_of(data)
        found += script_inspect(ioc_src, ext)
        if category == "script":
            found.append(_f("warn", "это сценарий: при запуске он выполняет команды на компьютере", 16,
                            rule="type:script"))
            facts["type"] = f"сценарий {ext}".strip()
        facts["sample"] = text_of(data, 1 << 16)[:3000]
    elif real in ("html", "svg", "hta") or category == "web":
        t = text_of(data)
        ioc_src = t
        facts["sample"] = t[:3000]
        found += html_inspect(t)
        found += [f for f in script_inspect(t, ext) if f["level"] == "danger"]
    elif real == "pdf":
        pf, pfacts = pdf_inspect(data)
        found += pf
        facts.update(pfacts)
    elif real == "rtf":
        found += rtf_inspect(data)
    elif real == "rar":
        names, enc = rar_names(data)
        facts["inner"] = [{"name": n[-120:], "size": 0, "enc": enc,
                           "flag": "risky" if ext_of(n) in EXEC_EXT | SCRIPT_EXT | SHORTCUT_EXT | INSTALL_EXT else ""}
                          for n in names[:60]]
        facts["inner_count"] = len(names)
        if enc:
            facts["encrypted"] = True
            found.append(_f("warn", "архив под паролем — антивирусы не видят, что внутри; так часто прячут вирусы", 24, "trojan"))
        risky = [n for n in names if ext_of(n) in EXEC_EXT | SCRIPT_EXT | SHORTCUT_EXT | INSTALL_EXT]
        if risky:
            found.append(_f("warn", "внутри программа или сценарий: " + ", ".join(Path(n).name for n in risky[:3]),
                            rule="type:archive-program", w=
                            36 if enc else 26))
    elif real == "7z":
        found.append(_f("info", "архив 7-Zip — что внутри, проверит Защитник Windows", 2))
    elif real in ("iso", "vhd"):
        names = iso_names(data) if real == "iso" else []
        found.append(_f("warn", "образ диска: Windows откроет его как отдельный диск, и файлы внутри потеряют пометку "
                                "«скачано из интернета» — так обходят защиту", 22, "trojan"))
        if names:
            facts["inner"] = [{"name": n, "size": 0, "enc": False, "flag": "risky"} for n in names]
            found.append(_f("danger" if any(n.lower().endswith(".lnk") for n in names) else "warn",
                            "внутри образа: " + ", ".join(names[:4]), 24, "trojan"))
    elif real == "class":
        ioc_src = strings_text(data, lower=False)
        sfound, _ = scan_strings(ioc_src.lower())
        found += sfound
    if not ioc_src and category not in ("media", "archive") and real not in ("zip", "rar", "7z", "apk", "jar"):
        ioc_src = strings_text(data[:8 << 20], lower=False)
    if ioc_src:
        facts["iocs"] = merge_iocs(facts.get("iocs"), iocs(ioc_src))
    if category == "android" and real != "apk":
        found.append(_f("warn", "приложение для Android прислали файлом: ставь приложения только из Google Play или RuStore", 12,
                        rule="type:android"))
    if category in ("other-risky",):
        found.append(_f("warn", f"файлы {ext} умеют запускать код — открывай, только если ждал его", 18,
                        rule="type:runs-code"))
    if category == "media" and real in ("png", "jpeg", "gif", "webp", "mp4", "mp3", "ogg", "mkv", "avi", "wav", "flac", "bmp"):
        tail = data[-(1 << 20):]
        if b"MZ" in tail and b"This program cannot be run" in tail:
            found.append(_f("warn", "в конец картинки дописана программа — сама она не запустится, но это странно", 18, "trojan"))
    return {"findings": found, "facts": facts}


def context_findings(text: str, facts: dict) -> list[dict]:
    """Что подозрительного в самом сообщении: пароль от архива, приманки вроде «это ты на фото?»."""
    low = (text or "").lower()
    category = facts.get("category", "")
    found = []
    if not low:
        return found
    if _password_candidates(text) and (category == "archive" or facts.get("encrypted")):
        found.append(_f("warn", "в сообщении — пароль от архива: так рассылают вирусы, чтобы антивирус не заглянул внутрь",
                        16, "trojan"))
    av = r"(антивирус|защитник|defender|avast|касперск|eset|nod32)"
    off = r"(отключ|выключ|убер|удали|disable|turn off)"
    if re.search(off + r"\w*\s+(?:\w+\s+){0,2}" + av, low) or re.search(av + r"\w*[^.!?\n]{0,40}" + off, low):
        found.append(_f("danger", "в сообщении просят отключить антивирус — так делают только те, кто рассылает вирусы",
                        40, "trojan"))
    bait = bait_in(low)
    if bait and category in RISKY_CATEGORIES | {"archive", "other-risky"}:
        found.append(_f("warn", f"в сообщении приманка («{bait}») — так уговаривают открыть файл", 12))
    return found


# ------------------------------------------------------------------------ итог

LEVEL_ORDER = {"danger": 3, "warn": 2, "info": 1, "ok": 0}


def verdict(rep: dict, engines: list[dict] | None = None, origin: list[dict] | None = None,
            tune: dict | None = None, mark: str = "", trust: int = 0) -> dict:
    """Итог по разбору, антивирусам и тому, откуда файл: безопасно / осторожно / опасно и что это.

    tune — поправки весов примет после ложных тревог ({имя приметы: множитель}); mark — отметка пользователя для этого
    файла («bad» — это вирус, «safe» — ложная тревога); trust — ±реп отправителя (1 — свой, −1 — не доверяю)."""
    engines = engines or []
    found = [dict(f) for f in list(rep["findings"]) + list(origin or [])]
    facts = rep["facts"]
    category = facts.get("category", "other")
    risky = category in RISKY_CATEGORIES | {"archive", "other-risky"}
    detected, hard_by = [], ""
    sig = next((e for e in engines if e.get("engine") == "signature"), None)
    trusted = bool(sig and sig.get("status") == "valid")
    for e in engines:
        st, label = e.get("status"), e.get("name") or e.get("label") or ""
        if st == "detected":
            kind = kind_from_name(label)
            if kind in PUA_KINDS:
                found.append(_f("warn", f"{e['title']}: {label or 'нежелательная программа'} — средство взлома или "
                                        "нежелательная программа", 30, kind, rule="engine:pua", src="engine"))
                continue
            detected.append(e)
            hard_by = hard_by or e["title"]
            found.append(_f("danger", f"{e['title']}: {label or 'угроза'}", 80, kind, rule="engine:detected",
                            src="engine", hard=True))
        elif st == "removed":
            detected.append(e)
            hard_by = hard_by or e["title"]
            found.append(_f("danger", f"{e['title']} удалил файл сразу, как только его увидел — это угроза", 80,
                            "trojan", rule="engine:removed", src="engine", hard=True))
        elif st == "suspicious":
            found.append(_f("warn", f"{e['title']}: {e.get('detail') or 'подозрительный'}", 24,
                            kind_from_name(e.get("label") or ""), rule="engine:suspicious", src="engine"))
        elif st == "clean" and e.get("engine") in ("defender", "amsi"):
            found.append(_f("ok", f"{e['title']}: угроз не найдено", -6, rule="engine:clean", src="engine"))
        elif st == "clean" and e.get("engine") == "virustotal":
            found.append(_f("ok", f"VirusTotal: {e.get('detail') or 'ни один антивирус не считает опасным'}", -10,
                            rule="engine:vt-clean", src="engine"))
    company = (facts.get("company") or facts.get("description") or "").lower()
    if category == "program" and not trusted and any(b in company for b in BRANDS):
        brand = next(b for b in BRANDS if b in company)
        found.append(_f("danger" if sig and sig.get("status") in ("none", "broken") else "warn",
                        f"программа выдаёт себя за «{brand.title()}», но не подписана этой компанией", 30, "trojan"))
    if sig:
        if sig.get("status") == "valid":
            found.append(_f("ok", f"подписана разработчиком: {sig.get('signer') or 'подпись действительна'}", -30,
                            rule="sig:valid", src="engine"))
        elif sig.get("status") == "broken":
            found.append(_f("danger", "подпись разработчика повреждена — файл изменили после подписи", 40, "trojan",
                            rule="sig:broken", src="engine"))
        elif sig.get("status") == "untrusted":
            found.append(_f("warn", "подпись есть, но ей нельзя доверять (самодельная или отозванная)", 12,
                            rule="sig:untrusted", src="engine"))
        elif sig.get("status") == "none" and category == "program":
            found.append(_f("info", "у программы нет подписи разработчика", 6, rule="sig:none"))
    if mark == "bad":
        found.append(_f("danger", "ты отметил: это вирус", 90, rule="mark:bad", src="mark"))
    hard = bool(detected) or any(f.get("hard") for f in found)
    if not hard_by:
        hard_by = next((f.get("by") or "" for f in found if f.get("hard")), "")
    soft_dropped = False
    if trust > 0:
        kept = [f for f in found if not is_soft(f.get("rule"))]
        soft_dropped, found = len(kept) != len(found), kept
    if trust < 0 and risky:
        found.append(_f("warn", "ты пометил его −реп", 20, rule="rep:minus", src="rep"))
    if tune:
        for f in found:
            m = tune.get(f.get("rule") or "")
            if m and f["w"] > 0 and not f.get("hard") and f.get("src") != "engine":
                f["w"] = int(round(f["w"] * m))
    score = sum(f["w"] for f in found)
    kinds = Counter()
    for f in found:
        if f.get("kind") and f["w"] > 0:
            kinds[f["kind"]] += f["w"]
    strong = any(f["level"] == "danger" and f["w"] >= 40 for f in found)
    if detected:
        status = "danger"
    elif score >= 60 or strong:
        status = "danger"
    elif score >= 25:
        status = "warn"
    elif category in RISKY_CATEGORIES and not trusted and trust <= 0:
        status = "warn"
    elif trust < 0 and risky:
        status = "warn"
    elif facts.get("partial") and category not in ("media", "text", "document"):
        status = "unknown"
    else:
        status = "ok"
    if trusted and status == "warn" and not any(f["level"] == "danger" for f in found) and score < 40:
        status = "ok"
    if trust > 0 and status == "warn" and not any(f["level"] in ("warn", "danger") and f["w"] > 0 for f in found):
        status = "ok"
    kind = ""
    for e in detected:
        kind = kind_from_name(e.get("name") or e.get("label") or "") or kind
        if kind:
            break
    if not kind and kinds and status in ("danger", "warn"):
        best, w = kinds.most_common(1)[0]
        if w >= 25 or status == "danger":
            kind = best
    pua = status == "warn" and any(f.get("rule") == "engine:pua" for f in found)
    if pua:
        kind = next(f["kind"] for f in found if f.get("rule") == "engine:pua")
    title = {
        "danger": f"Опасно: {KIND_SHORT[kind]}" if kind in KIND_SHORT else "Опасно: похоже на вирус",
        "warn": "Осторожно: средство взлома или нежелательная программа" if pua else
                f"Подозрительно: похоже на {KIND_SHORT[kind]}" if kind in KIND_SHORT and score >= 40 else
                ("Осторожно: программа" if category in RISKY_CATEGORIES else "Осторожно"),
        "ok": "Похоже, безопасно",
        "unknown": "Проверить полностью не вышло",
    }[status]
    top: list[dict] = []
    if mark == "safe":
        if hard:
            top.append({"level": "info", "src": "mark",
                        "text": f"ты отметил «Ложная тревога», но файл знает {hard_by or 'антивирус'} — щит остаётся"})
        else:
            status, kind, title = "ok", "", "Безопасно — ты отметил"
            top.append({"level": "ok", "text": "ты отметил: ложная тревога", "src": "mark"})
    if trust > 0:
        if status == "danger":
            top.append({"level": "danger", "src": "rep", "text": "у тебя он +реп, но файл опасен: возможно, его аккаунт "
                                                                 "взломан — спроси у него другим способом"})
        elif status == "ok" and mark != "safe" and (risky or soft_dropped):
            title = "Безопасно: от своего"
            top.append({"level": "ok", "text": "у тебя он +реп — запускай, только если ждал этот файл от него", "src": "rep"})
    found.sort(key=lambda f: (-LEVEL_ORDER.get(f["level"], 0), -abs(f["w"])))
    seen, reasons = set(), list(top)
    for f in found:
        if f["text"] in seen:
            continue
        seen.add(f["text"])
        reasons.append({"level": f["level"], "text": f["text"], "src": f.get("src", "")})
    evidence = list(dict.fromkeys(f["ev"] for f in found if f.get("ev")))
    rules = sorted({f["rule"] for f in found if f.get("rule") and f["w"] > 0})
    return {"status": status, "kind": kind, "kind_about": KIND_ABOUT.get(kind, ""), "title": title,
            "score": max(0, min(100, score)), "reasons": reasons[:24], "hard": hard, "hard_by": hard_by,
            "rules": rules, "evidence": evidence}


# ------------------------------------------------------------------------ антивирусы, подпись, VirusTotal

def _mpcmdrun() -> str:
    roots = []
    pd = os.environ.get("ProgramData") or r"C:\ProgramData"
    plat = Path(pd) / "Microsoft" / "Windows Defender" / "Platform"
    try:
        roots += sorted((p / "MpCmdRun.exe" for p in plat.iterdir() if (p / "MpCmdRun.exe").is_file()), reverse=True)
    except OSError:
        pass
    pf = os.environ.get("ProgramFiles") or r"C:\Program Files"
    roots.append(Path(pf) / "Windows Defender" / "MpCmdRun.exe")
    return next((str(p) for p in roots if p.is_file()), "")


def defender(path: str, timeout: int = 180) -> dict:
    """Проверка Защитником Windows (его базы и облако Microsoft). Файл не удаляется — только проверка."""
    res = {"engine": "defender", "title": "Защитник Windows"}
    if os.name != "nt":
        return {**res, "status": "unavailable", "detail": "есть только в Windows"}
    exe = _mpcmdrun()
    if not exe:
        return {**res, "status": "unavailable", "detail": "не найден"}
    if not os.path.exists(path):
        return {**res, "status": "removed"}
    try:
        r = subprocess.run([exe, "-Scan", "-ScanType", "3", "-File", path, "-DisableRemediation"], capture_output=True,
                           timeout=timeout, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as e:
        return {**res, "status": "error", "detail": str(e)[:160]}
    out = (r.stdout or b"").decode("utf-8", "replace") + (r.stderr or b"").decode("utf-8", "replace")
    names = re.findall(r"(?im)^\s*Threat\s*:\s*(\S.*?)\s*$", out)
    if r.returncode == 2 or names:
        return {**res, "status": "detected", "name": pick_threat(names), "names": names[:5]}
    if r.returncode == 0:
        return {**res, "status": "clean"}
    if not os.path.exists(path):
        return {**res, "status": "removed"}
    code = re.search(r"0x[0-9a-f]{8}", out, re.I)
    return {**res, "status": "unavailable" if code and code.group(0).lower() in ("0x800106ba", "0x80508023") else "error",
            "detail": (code.group(0) if code else f"код {r.returncode}")}


def amsi(data: bytes, name: str) -> dict:
    """Проверка через AMSI — то же, что смотрит установленный антивирус (если Защитник выключен — другой)."""
    res = {"engine": "amsi", "title": "Антивирус Windows"}
    if os.name != "nt":
        return {**res, "status": "unavailable"}
    import ctypes
    try:
        lib = ctypes.WinDLL("amsi")
    except OSError:
        return {**res, "status": "unavailable"}
    lib.AmsiInitialize.argtypes = (ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p))
    lib.AmsiInitialize.restype = ctypes.c_long
    lib.AmsiOpenSession.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
    lib.AmsiOpenSession.restype = ctypes.c_long
    lib.AmsiScanBuffer.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_wchar_p, ctypes.c_void_p,
                                   ctypes.POINTER(ctypes.c_int))
    lib.AmsiScanBuffer.restype = ctypes.c_long
    lib.AmsiCloseSession.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
    lib.AmsiUninitialize.argtypes = (ctypes.c_void_p,)
    ctx, session, result = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_int(0)
    if lib.AmsiInitialize("Yukogram", ctypes.byref(ctx)) != 0:
        return {**res, "status": "unavailable"}
    try:
        lib.AmsiOpenSession(ctx, ctypes.byref(session))
        buf = ctypes.create_string_buffer(data, len(data))
        hr = lib.AmsiScanBuffer(ctx, buf, len(data), name, session, ctypes.byref(result))
        lib.AmsiCloseSession(ctx, session)
    finally:
        lib.AmsiUninitialize(ctx)
    if hr != 0:
        return {**res, "status": "error"}
    if result.value >= 32768:
        return {**res, "status": "detected", "name": "угроза"}
    if 16384 <= result.value < 20480:
        return {**res, "status": "detected", "name": "заблокировано политикой"}
    return {**res, "status": "clean"}


SIGN_PS = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
           "$s=Get-AuthenticodeSignature -LiteralPath $env:FC_PATH;"
           "$s.Status.ToString();"
           "if($s.SignerCertificate){$s.SignerCertificate.GetNameInfo('SimpleName',$false)}")


def signature(path: str) -> dict:
    """Подпись разработчика (Authenticode): действительна ли и кто подписал."""
    res = {"engine": "signature", "title": "Подпись"}
    if os.name != "nt":
        return {**res, "status": "unknown"}
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SIGN_PS], capture_output=True,
                           timeout=60, env={**os.environ, "FC_PATH": path}, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return {**res, "status": "unknown"}
    lines = [x.strip() for x in (r.stdout or b"").decode("utf-8", "replace").splitlines() if x.strip()]
    st = lines[0] if lines else ""
    signer = lines[1] if len(lines) > 1 else ""
    status = {"Valid": "valid", "NotSigned": "none", "HashMismatch": "broken", "NotTrusted": "untrusted",
              "UnknownError": "untrusted"}.get(st, "unknown")
    return {**res, "status": status, "signer": signer[:120]}


def virustotal(sha256: str, key: str, timeout: int = 20) -> dict:
    """Что знает о файле VirusTotal — по хэшу (сам файл туда не уходит)."""
    res = {"engine": "virustotal", "title": "VirusTotal", "link": f"https://www.virustotal.com/gui/file/{sha256}"}
    req = urllib.request.Request(f"https://www.virustotal.com/api/v3/files/{sha256}",
                                 headers={"x-apikey": key, "accept": "application/json", "User-Agent": "Yukogram"})
    try:
        from .llm import _CTX
        with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {**res, "status": "unknown", "detail": "этого файла нет в базе — его ещё никто не проверял (новый или редкий)"}
        if e.code in (401, 403):
            return {**res, "status": "error", "detail": "ключ VirusTotal не подходит — проверь его в настройках"}
        if e.code == 429:
            return {**res, "status": "error", "detail": "исчерпан лимит бесплатного ключа (4 проверки в минуту, 500 в день)"}
        return {**res, "status": "error", "detail": f"ошибка {e.code}"}
    except (urllib.error.URLError, OSError, ValueError) as e:
        return {**res, "status": "error", "detail": f"нет связи с VirusTotal ({str(e)[:80]})"}
    a = (data.get("data") or {}).get("attributes") or {}
    stats = a.get("last_analysis_stats") or {}
    mal, sus = int(stats.get("malicious") or 0), int(stats.get("suspicious") or 0)
    total = sum(int(stats.get(k) or 0) for k in ("malicious", "suspicious", "undetected", "harmless"))
    label = ((a.get("popular_threat_classification") or {}).get("suggested_threat_label") or "")
    first = a.get("first_submission_date")
    out = {**res, "malicious": mal, "total": total, "label": label, "first_seen": first,
           "names": (a.get("names") or [])[:4]}
    if mal >= 3:
        return {**out, "status": "detected", "name": f"{mal} из {total} антивирусов" + (f" · {label}" if label else "")}
    if mal or sus:
        return {**out, "status": "suspicious", "detail": f"{mal + sus} из {total} антивирусов сомневаются"}
    return {**out, "status": "clean", "detail": f"0 из {total} антивирусов считают опасным"}


def zone(path: str) -> dict | None:
    """Пометка Windows «скачано из интернета»: откуда и со страницы какого сайта."""
    try:
        with open(path + ":Zone.Identifier", encoding="utf-8", errors="replace") as f:
            text = f.read(8192)
    except OSError:
        return None
    out = {}
    for key, field in (("ZoneId", "zone"), ("HostUrl", "host"), ("ReferrerUrl", "referrer")):
        m = re.search(rf"(?im)^{key}=(.+)$", text)
        if m:
            out[field] = m.group(1).strip()
    return out or None


def origin_from_zone(z: dict | None, category: str) -> tuple[list[dict], list[dict]]:
    """Строки «откуда файл» и признаки по ним — для файла с компьютера."""
    rows, found = [], []
    if not z:
        rows.append({"label": "Откуда", "value": "пометки «скачано из интернета» нет — файл создан на этом компьютере "
                                                  "или скопирован с диска, флешки, из архива", "level": ""})
        return rows, found
    host, ref = z.get("host", ""), z.get("referrer", "")
    zone_name = {"0": "этот компьютер", "1": "локальная сеть", "2": "надёжный сайт", "3": "интернет",
                 "4": "опасный сайт"}.get(z.get("zone", ""), "интернет")
    if host:
        rows.append({"label": "Скачан с", "value": host[:300], "level": ""})
    if ref and ref != host:
        rows.append({"label": "Со страницы", "value": ref[:300], "level": ""})
    if not host and not ref:
        rows.append({"label": "Откуда", "value": f"помечен как полученный из зоны «{zone_name}», адрес не сохранился", "level": ""})
    where = (host + " " + ref).lower()
    if "cdn.discordapp.com" in where or "media.discordapp.net" in where:
        found.append(_f("warn", "скачан из вложений Discord — частый путь стиллеров", 12))
    elif any(h in where for h in FILE_HOSTS) and category in RISKY_CATEGORIES | {"archive"}:
        found.append(_f("warn", "скачан с файлообменника — проверь, что ссылку дал надёжный человек", 8))
    if z.get("zone") == "4":
        found.append(_f("danger", "Windows пометила источник как опасный сайт", 40))
    return rows, found


def downloads_dir() -> Path:
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]
            g = GUID(0x374DE290, 0x123F, 0x4565, (ctypes.c_ubyte * 8)(0x91, 0x64, 0x39, 0xC4, 0x92, 0x5E, 0x46, 0x7B))
            p = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)) == 0:
                path = Path(p.value)
                ctypes.windll.ole32.CoTaskMemFree(p)
                return path
        except Exception:
            pass
    return Path.home() / "Downloads"


def recent_downloads(limit: int = 24) -> list[dict]:
    folder = downloads_dir()
    try:
        items = [p for p in folder.iterdir() if p.is_file() and not p.name.lower().endswith((".crdownload", ".part", ".tmp"))]
    except OSError:
        return []
    items.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    out = []
    for p in items[:limit]:
        z = zone(str(p)) or {}
        e = ext_of(p.name)
        out.append({"path": str(p), "name": p.name, "size": p.stat().st_size, "t": int(p.stat().st_mtime),
                    "host": urllib.parse.urlparse(z.get("host") or z.get("referrer") or "").hostname or "",
                    "risky": category_of(e, "") in RISKY_CATEGORIES | {"archive", "other-risky"}})
    return out


PICK_PS = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;Add-Type -AssemblyName System.Windows.Forms;"
           "$f=New-Object System.Windows.Forms.Form -Property @{TopMost=$true;ShowInTaskbar=$false};"
           "$d=New-Object System.Windows.Forms.OpenFileDialog;$d.Title='Yukogram: какой файл проверить?';"
           "$d.InitialDirectory=$env:FC_DIR;$d.Filter='Все файлы (*.*)|*.*';"
           "if($d.ShowDialog($f) -eq 'OK'){$d.FileName}")


def pick_file() -> str | None:
    """Обычное окно Windows «Открыть файл» — чтобы знать путь (а значит, и откуда файл скачан)."""
    if os.name != "nt":
        return None
    try:
        r = subprocess.run(["powershell.exe", "-STA", "-NoProfile", "-NonInteractive", "-Command", PICK_PS],
                           capture_output=True, timeout=900, env={**os.environ, "FC_DIR": str(downloads_dir())},
                           creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    path = (r.stdout or b"").decode("utf-8", "replace").strip().splitlines()
    return path[-1].strip() if path and os.path.isfile(path[-1].strip()) else None


# ------------------------------------------------------------------------ хранилище проверок

class Checks:
    """Сделанные проверки: по сообщению, по документу Telegram (один и тот же файл, пересланный в разные чаты)
    и по хэшу. Хранятся только итоги, сами файлы — нет."""

    KEEP = 600

    def __init__(self, path: Path) -> None:
        self.path = path
        from .config import load_json
        raw = load_json(path, {})
        self.items: dict = raw.get("items", {}) if isinstance(raw, dict) else {}
        self.docs: dict = raw.get("docs", {}) if isinstance(raw, dict) else {}

    def save(self) -> None:
        from .config import save_json
        if len(self.items) > self.KEEP:
            for k in sorted(self.items, key=lambda k: self.items[k].get("t", 0))[:len(self.items) - self.KEEP]:
                self.items.pop(k, None)
            self.docs = {d: k for d, k in self.docs.items() if k in self.items}
        try:
            save_json(self.path, {"items": self.items, "docs": self.docs})
        except OSError:
            pass

    def get(self, key: str) -> dict | None:
        return self.items.get(key)

    def by_doc(self, doc_id: str) -> dict | None:
        k = self.docs.get(str(doc_id)) if doc_id else None
        return self.items.get(k) if k else None

    def put(self, key: str, report: dict, doc_id: str = "") -> None:
        self.items[key] = report
        if doc_id:
            self.docs[str(doc_id)] = key
        self.save()

    def recent(self, n: int = 40) -> list[dict]:
        rows = sorted(self.items.values(), key=lambda r: -r.get("t", 0))[:n]
        return [{k: r.get(k) for k in ("key", "t", "status", "kind", "title", "name", "chat", "cid", "mid")} for r in rows]


def badge(report: dict | None) -> dict | None:
    """Коротко — для значка у файла в переписке."""
    if not report:
        return None
    return {"status": report.get("status"), "kind": report.get("kind", ""), "title": report.get("title", ""),
            "t": report.get("t", 0)}
