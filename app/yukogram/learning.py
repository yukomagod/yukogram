"""Анализатор учится: сверка файла с базами и выученным, решение «учиться ли на нём», обучение и ±реп.

Чему верим:
- подтверждённый вирус (Защитник, VirusTotal, точное совпадение с базой, адрес из базы внутри файла, отметка
  «Это вирус») учит в полную силу;
- «опасно» только по нашему собственному разбору учит на ступень слабее (вес × 0,6, «осторожно» вместо «опасно»);
- выученное само не размножается: файл, опасный лишь из-за сходства с выученным, ничему не учит;
- средства взлома и «нежелательные» программы (PUA) не учат и отправителя не отмечают.
"""
from __future__ import annotations

import ipaddress
import time

from . import filecheck, fuzzy
from .threatdb import ThreatDB

DAY = 86400
WEAK = 0.6
SENDER_DAYS = 90
WAVE_SECONDS = DAY
WAVE_SENDERS = 3
WEAK_CAP = 54  # слабое выученное вместе весит не больше этого — само по себе «опасно» не даёт

# Общие DNS-серверы: их адреса бывают в любых программах
RESOLVERS = frozenset({"8.8.8.8", "8.8.4.4", "1.1.1.1", "1.0.0.1", "9.9.9.9", "149.112.112.112", "208.67.222.222",
                       "208.67.220.220", "77.88.8.8", "77.88.8.1", "94.140.14.14", "94.140.15.15"})

# Общие сайты: целиком адрес сверяем, а «тот же сервер» по ним — нет
GENERIC_HOSTS = frozenset({
    "api.telegram.org", "t.me", "telegram.org", "telegram.me", "discord.com", "discordapp.com", "cdn.discordapp.com",
    "media.discordapp.net", "discord.gg", "github.com", "raw.githubusercontent.com", "objects.githubusercontent.com",
    "gitlab.com", "pastebin.com", "google.com", "www.google.com", "drive.google.com", "docs.google.com", "dropbox.com",
    "www.dropbox.com", "dl.dropboxusercontent.com", "microsoft.com", "www.microsoft.com", "windows.net",
    "mediafire.com", "www.mediafire.com", "mega.nz", "onedrive.live.com", "1drv.ms", "yandex.ru", "disk.yandex.ru",
    "steamcommunity.com", "store.steampowered.com", "api.ipify.org", "ip-api.com", "ipinfo.io", "icanhazip.com",
    "checkip.amazonaws.com", "www.w3.org", "schemas.microsoft.com", "schemas.xmlsoap.org", "go.microsoft.com",
})
# Сайты, которые бывают внутри любых программ (сертификаты, схемы, магазины) — не учим их как «сервер злоумышленника»
BENIGN_SUFFIXES = (
    "microsoft.com", "windows.com", "windowsupdate.com", "live.com", "msn.com", "office.com", "azure.com", "w3.org",
    "xmlsoap.org", "digicert.com", "verisign.com", "symantec.com", "globalsign.com", "globalsign.net", "sectigo.com",
    "comodoca.com", "usertrust.com", "letsencrypt.org", "lencr.org", "entrust.net", "godaddy.com", "thawte.com",
    "apple.com", "google.com", "gstatic.com", "googleapis.com", "github.com", "githubusercontent.com", "gitlab.com",
    "telegram.org", "t.me", "discord.com", "discordapp.com", "discordapp.net", "discord.gg", "ipify.org", "ip-api.com",
    "ipinfo.io", "icanhazip.com", "amazonaws.com", "cloudflare.com", "openssl.org", "mozilla.org", "python.org",
    "pastebin.com", "dropbox.com", "mediafire.com", "mega.nz", "yandex.ru", "mail.ru", "vk.com", "steamcommunity.com",
    "steampowered.com", "nuget.org", "apache.org", "adobe.com", "oracle.com", "java.com", "example.com", "example.org",
    "example.net", "localhost",
)
GENERIC_BUILDS = {"установщик NSIS", "установщик Inno Setup", "самораспаковывающийся архив 7-Zip",
                  "самораспаковывающийся архив WinRAR", "пакет IExpress"}

KIND_GEN = {
    "stealer": "стиллера", "rat": "трояна удалённого доступа", "trojan": "трояна", "downloader": "загрузчика вирусов",
    "ransomware": "шифровальщика", "miner": "скрытого майнера", "banker": "банковского трояна", "spyware": "шпиона",
    "keylogger": "кейлоггера", "virus": "вируса", "worm": "червя", "backdoor": "бэкдора", "phishing": "фишинга",
    "adware": "нежелательной программы", "hacktool": "хакерской утилиты", "exploit": "эксплойта",
}
MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября",
          "декабря")


def entity_of(who: dict | None) -> str:
    """Кто это для ±реп и памяти: «u:<id>» — человек, «c:<id>» — канал или группа, "" — скрытый отправитель."""
    who = who or {}
    ident = str(who.get("id") or "").strip()
    if not ident:
        return ""
    return ("u:" if who.get("kind", "user") == "user" else "c:") + ident


def entity_from_sid(sid) -> str:
    """Отправитель сообщения по его id из Telegram: «-100…» и «-…» — канал или группа, иначе человек."""
    s = str(sid or "").strip()
    if not s or s == "0":
        return ""
    if s.startswith("-100"):
        return "c:" + s[4:]
    if s.startswith("-"):
        return "c:" + s[1:]
    return "u:" + s


def public_ip(value: str) -> bool:
    """Публичный IPv4-адрес (можно с портом), не локальный, не служебный и не общий DNS."""
    ip = (value or "").split(":")[0]
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return (a.version == 4 and a.is_global and not a.is_multicast and not a.is_reserved and not a.is_unspecified
            and ip not in RESOLVERS)


def server_marks(io: dict | None) -> list[str]:
    """Адреса серверов, которые можно выучить и узнавать: только публичные IP (с портом или без).
    Домены и ссылки не учим — в любой программе полно обычных адресов (установщики, .NET, схемы, видео);
    адреса серверов вирусов по доменам знает база abuse.ch."""
    io = io or {}
    out: list[str] = []
    for v in list(io.get("ipports") or []) + list(io.get("hosts") or []):
        v = str(v).lower()
        if public_ip(v) and v not in out:
            out.append(v)
    return out


def benign_host(host: str) -> bool:
    h = (host or "").lower().split(":")[0]
    return not h or h in GENERIC_HOSTS or any(h == s or h.endswith("." + s) for s in BENIGN_SUFFIXES)


def _when(t: int) -> str:
    lt = time.localtime(int(t or 0))
    return f"{lt.tm_mday} {MONTHS[lt.tm_mon - 1]}"


def _ago(t: int) -> str:
    days = max(0, int((time.time() - int(t or 0)) // DAY))
    if days == 0:
        return "сегодня"
    if days == 1:
        return "вчера"
    return f"{days} {_plural(days, 'день', 'дня', 'дней')} назад"


def _plural(n: int, one: str, few: str, many: str) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def _generic_imphash(facts: dict) -> bool:
    return bool(facts.get("dotnet")) or facts.get("built") in GENERIC_BUILDS


def _family_kind(family: str) -> str:
    return filecheck.kind_from_name(family) if family else ""


class Learner:
    def __init__(self, db: ThreatDB) -> None:
        self.db = db

    # ------------------------------------------------------------------ ±реп

    def trust(self, sender: dict | None, fwd: dict | None) -> int:
        """±реп отправителя и канала-источника: −1 сильнее +1; 0 — отметок нет."""
        marks = [self.db.rep_of(e) for e in (entity_of(sender), entity_of(fwd)) if e]
        marks = [m for m in marks if m]
        return min(marks) if marks else 0

    # ------------------------------------------------------------------ сверка

    def match(self, facts: dict, caption: dict | None, sender: dict | None, fwd: dict | None, key: str,
              recent: list[dict] | None = None, bases: bool = True, since: int = 0) -> list[dict]:
        """Что анализатор знает про этот файл: совпадения с базами abuse.ch и с выученным на своих файлах.
        bases=False — базы не смотрим (их находки уже есть в отчёте); since — только то, что в базах появилось позже."""
        facts = facts or {}
        caption = caption or {}
        found: list[dict] = []
        found += self._hashes(facts, key, bases)
        found += self._similar(facts, key, bases, since)
        found += self._imphash(facts, key, bases)
        found += self._marks(facts, key)
        if bases:
            found += self._base_iocs(facts.get("iocs") or {}, True, since)
            found += self._base_iocs(caption, False, since)
        found += self._senders(sender, fwd, key)
        found += self._wave(facts, sender, key, recent or [])
        return self._limit_learned(found)

    @staticmethod
    def _limit_learned(found: list[dict]) -> list[dict]:
        """От одного источника — одна, самая сильная примета; слабое выученное вместе — не больше WEAK_CAP."""
        best: dict[str, dict] = {}
        rest: list[dict] = []
        for f in found:
            ev = str(f.get("ev") or "")
            if f.get("src") == "learned" and ev.startswith("R:"):
                if ev not in best or f["w"] > best[ev]["w"]:
                    best[ev] = f
            else:
                rest.append(f)
        out, weak = [], 0
        for f in sorted(best.values(), key=lambda f: -f["w"]):
            if f.get("weak"):
                if weak + f["w"] > WEAK_CAP:
                    continue
                weak += f["w"]
            out.append(f)
        return rest + out

    def _learned(self, row: dict, strength_full: tuple[str, int], text: str, rule: str) -> dict:
        level, w = strength_full
        if row.get("strength") != "full":
            w = int(round(w * WEAK))
            level = "warn"
        info = row.get("info") or {}
        return filecheck.finding(level, text, w, info.get("kind", ""), rule=rule, src="learned",
                                 ev="R:" + str(row.get("report_key") or ""), weak=row.get("strength") != "full")

    @staticmethod
    def _about(row: dict) -> tuple[str, str, str]:
        info = row.get("info") or {}
        kind = info.get("kind", "")
        return (KIND_GEN.get(kind, "опасного файла"), info.get("name") or "файл",
                _when(info.get("t") or row.get("t") or 0))

    def _hashes(self, facts: dict, key: str, bases: bool = True) -> list[dict]:
        out = []
        items = []
        if facts.get("sha256"):
            items.append(("", facts["sha256"]))
        for ih in facts.get("inner_hashes") or []:
            if ih.get("sha256"):
                items.append((ih.get("name") or "файл", ih["sha256"]))
        for inner, sha in items:
            where = f"внутри «{inner}»: " if inner else ""
            s = self.db.sample(sha) if bases else None
            if s:
                fam = s.get("family") or "вредоносный файл"
                out.append(filecheck.finding(
                    "danger", f"{where}есть в базе abuse.ch: {fam}, найден {_ago(s.get('first_seen'))}", 90,
                    _family_kind(s.get("family", "")) or "trojan", rule="base:exact", src="base-exact", hard=True,
                    by="база abuse.ch", ev="mb:" + sha[:16], inside=True))
            for row in self.db.learned_matches("sha", [sha], exclude_key=key)[:1]:
                gen, name, when = self._about(row)
                info = row.get("info") or {}
                who = f" от {info['sender']}" if info.get("sender") else ""
                short = filecheck.KIND_SHORT.get(info.get("kind", ""), "опасный файл")
                out.append(self._learned(row, ("danger", 90), f"{where}этот файл уже попадался: {short} «{name}»{who}, "
                                                              f"{when}", "learn:sha"))
        for row in self.db.learned_matches("name_size", [self._name_size(facts)], exclude_key=key)[:1]:
            gen, name, when = self._about(row)
            out.append(self._learned(row, ("danger", 60), f"то же имя и размер, что у {gen} «{name}» от {when}",
                                     "learn:name-size"))
        return out

    @staticmethod
    def _name_size(facts: dict) -> str:
        name, size = (facts.get("name") or "").strip().lower(), int(facts.get("size") or 0)
        return f"{name}|{size}" if name and size else ""

    def _similar(self, facts: dict, key: str, bases: bool = True, since: int = 0) -> list[dict]:
        out = []
        prints = []
        if facts.get("tlsh"):
            prints.append(("", facts["tlsh"]))
        for ih in facts.get("inner_hashes") or []:
            if ih.get("tlsh"):
                prints.append((ih.get("name") or "файл", ih["tlsh"]))
        own = self.db.learned_tlsh(exclude_key=key) if prints else []
        for inner, h in prints:
            where = f"внутри «{inner}»: " if inner else ""
            hits = self.db.similar(h, 60, since) if bases else []
            if hits:
                dist, row = hits[0]
                fam = row.get("family") or "вредоносный файл"
                strong = dist <= 30
                out.append(filecheck.finding(
                    "danger" if strong else "warn",
                    f"{where}похож на {fam} из базы abuse.ch на {fuzzy.similarity(dist)}%", 50 if strong else 20,
                    _family_kind(row.get("family", "")), rule="base:tlsh", src="base-fuzzy", ev="mbt:" + row["sha256"][:16]))
            best = None
            for row in own:
                d = fuzzy.tlsh_diff(h, row["value"])
                if d <= 60 and (best is None or d < best[0]):
                    best = (d, row)
            if best:
                dist, row = best
                gen, name, when = self._about(row)
                short = filecheck.KIND_SHORT.get((row.get("info") or {}).get("kind", ""), "опасный файл")
                full = ("danger", 50) if dist <= 30 else ("warn", 20)
                out.append(self._learned(row, full, f"{where}похож на «{name}» ({short}) на {fuzzy.similarity(dist)}%",
                                         "learn:tlsh"))
        return out

    def _imphash(self, facts: dict, key: str, bases: bool = True) -> list[dict]:
        imp = facts.get("imphash") or ""
        if not imp or _generic_imphash(facts):
            return []
        out = []
        fams = self.db.imphash_families(imp) if bases else []
        if 1 <= len(fams) <= 2:
            out.append(filecheck.finding("warn", f"программа собрана так же, как {fams[0]} из базы abuse.ch (imphash)",
                                         18, _family_kind(fams[0]), rule="base:imphash", src="base-fuzzy",
                                         ev="mbi:" + imp))
        for row in self.db.learned_matches("imphash", [imp], exclude_key=key)[:1]:
            gen, name, when = self._about(row)
            short = filecheck.KIND_SHORT.get((row.get("info") or {}).get("kind", ""), "опасный файл")
            out.append(self._learned(row, ("warn", 18), f"программа собрана так же, как {short} «{name}» (imphash)",
                                     "learn:imphash"))
        return out

    def _marks(self, facts: dict, key: str) -> list[dict]:
        """Почерк: те же боты, вебхуки, адреса, что у пойманного раньше."""
        io = facts.get("iocs") or {}
        out = []
        checks = (
            ("bot", io.get("bots") or [], "тот же Telegram-бот, что у {gen} «{name}» от {when}"),
            ("webhook", io.get("webhooks") or [], "тот же вебхук Discord, что у {gen} «{name}» от {when}"),
            ("host", server_marks(io), "тот же сервер ({value}), что у {gen} «{name}» от {when}"),
        )
        for kind, values, text in checks:
            if not values:
                continue
            for row in self.db.learned_matches(kind, values, exclude_key=key)[:1]:
                gen, name, when = self._about(row)
                out.append(self._learned(row, ("danger", 60),
                                         text.format(gen=gen, name=name, when=when, value=row["value"][:80]),
                                         "learn:" + kind))
        return out

    def _base_iocs(self, io: dict, inside: bool, since: int = 0) -> list[dict]:
        if not io:
            return []
        hosts = [h for h in (io.get("hosts") or []) + (io.get("domains") or []) if h not in GENERIC_HOSTS]
        hits = self.db.ioc_hits(urls=io.get("urls") or [], hosts=hosts, ipports=io.get("ipports") or [], since=since)
        out, seen = [], set()
        where = "внутри файла" if inside else "в подписи"
        for h in hits:
            source = "urlhaus" if h.get("source") == "urlhaus" else "threatfox"
            if source in seen:
                continue
            seen.add(source)
            fam = h.get("family") or ""
            value = h["value"][:80]
            if source == "threatfox":
                text = f"{where} — адрес сервера {fam or 'вируса'} из базы abuse.ch: {value}"
                w = 60
            else:
                text = f"{where} — ссылка, с которой раздают вирусы (база abuse.ch): {value}"
                w = 45
            out.append(filecheck.finding("danger", text, w, _family_kind(fam) or "trojan",
                                         rule=f"base:{source}" + ("" if inside else ":caption"), src="base-ioc",
                                         inside=inside, ev=f"{source[:2]}:{h['value'][:60]}"))
        return out

    def _senders(self, sender: dict | None, fwd: dict | None, key: str) -> list[dict]:
        out = []
        since = int(time.time()) - SENDER_DAYS * DAY
        who = entity_of(sender)
        if who:
            flags = self.db.sender_flags(who, exclude_key=key, since=since)
            if flags:
                f = flags[0]
                name = (sender or {}).get("name") or f.get("name") or "Этот человек"
                text = f"{name} уже присылал опасный файл {_when(f['t'])}"
                if (sender or {}).get("contact") or f.get("contact"):
                    text += " — возможно, его аккаунт взломан: спроси у него другим способом"
                out.append(filecheck.finding("warn", text, 20, "", rule="learn:sender", src="learned",
                                             ev="R:" + str(f.get("report_key") or "")))
        chan = entity_of(fwd)
        if chan and chan != who:
            flags = self.db.sender_flags(chan, exclude_key=key, since=since)
            if flags:
                f = flags[0]
                name = (fwd or {}).get("name") or f.get("name") or "канал"
                out.append(filecheck.finding("warn", f"из канала «{name}» уже приходил опасный файл {_when(f['t'])}",
                                             20, "", rule="learn:channel", src="learned",
                                             ev="R:" + str(f.get("report_key") or "")))
        return out

    def _wave(self, facts: dict, sender: dict | None, key: str, recent: list[dict]) -> list[dict]:
        sha, h = facts.get("sha256") or "", facts.get("tlsh") or ""
        if not (sha or h) or not recent:
            return []
        now = int(time.time())
        senders = {str((sender or {}).get("id") or "")} - {""}
        for r in recent:
            if r.get("key") == key or now - int(r.get("t") or 0) > WAVE_SECONDS:
                continue
            same = (sha and r.get("sha256") == sha) or (h and r.get("tlsh") and fuzzy.tlsh_diff(h, r["tlsh"]) <= 30)
            sid = str((r.get("sender") or {}).get("id") or "")
            if same and sid:
                senders.add(sid)
        n = len(senders)
        if n < WAVE_SENDERS:
            return []
        return [filecheck.finding("warn", f"этот же файл за сутки прислали {n} {_plural(n, 'разный человек', 'разных человека', 'разных человек')} — так "
                                          "рассылают вирусы", 22, "", rule="learn:wave", src="learned")]

    # ------------------------------------------------------------------ учиться ли

    def teach_level(self, content: dict, engines: list[dict], found: list[dict], tune: dict | None, mark: str) -> str:
        """full — подтверждённый вирус, weak — опасен только по нашему разбору, "" — не учиться."""
        if mark == "bad":
            return "full"
        if mark == "safe":
            return ""  # ты сказал — ложная тревога: на таком файле не учимся
        engines = engines or []
        names = [(e, e.get("name") or e.get("label") or "") for e in engines]
        if any(e.get("status") == "detected" and filecheck.is_pua(n) for e, n in names):
            return ""
        if any(e.get("status") == "removed" or (e.get("status") == "detected" and not filecheck.is_pua(n))
               for e, n in names):
            return "full"
        if any(f.get("src") == "base-exact" or (f.get("src") == "base-ioc" and f.get("inside")) for f in found or []):
            return "full"
        own = [f for f in found or [] if f.get("src") not in ("learned", "base-fuzzy", "rep", "mark", "base-ioc")]
        v0 = filecheck.verdict(content, engines, own, tune=tune)
        return "weak" if v0["status"] == "danger" else ""

    # ------------------------------------------------------------------ обучение

    def teach(self, report: dict, facts: dict, level: str, sender: dict | None, fwd: dict | None) -> list[str]:
        """Запомнить приметы файла (сначала забыв прежнее из этого же отчёта). Возвращает улики L…/S…."""
        key = report["key"]
        self.db.forget(key)
        if level not in ("full", "weak"):
            return []
        facts = facts or {}
        items: list[tuple[str, str]] = []
        if facts.get("sha256"):
            items.append(("sha", facts["sha256"]))
        if facts.get("tlsh"):
            items.append(("tlsh", facts["tlsh"]))
        if facts.get("imphash") and not _generic_imphash(facts):
            items.append(("imphash", facts["imphash"]))
        for ih in facts.get("inner_hashes") or []:
            items += [("sha", ih["sha256"])] if ih.get("sha256") else []
            items += [("tlsh", ih["tlsh"])] if ih.get("tlsh") else []
            items += [("imphash", ih["imphash"])] if ih.get("imphash") else []
        io = facts.get("iocs") or {}
        items += [("bot", b) for b in io.get("bots") or []]
        items += [("webhook", w) for w in io.get("webhooks") or []]
        items += [("host", h) for h in server_marks(io)]
        ns = self._name_size(facts)
        if ns:
            items.append(("name_size", ns))
        sender = sender or {}
        info = {"name": report.get("name") or facts.get("name") or "", "kind": report.get("kind") or "",
                "sender": sender.get("name") or "", "chat": report.get("chat") or "",
                "t": int(report.get("t") or time.time())}
        ids = self.db.learn(key, items, level, info)
        t = int(report.get("t") or time.time())
        who = entity_of(sender)
        if who:
            ids.append(self.db.flag_sender(who, sender.get("name") or "", bool(sender.get("contact")), key, t))
        chan = entity_of(fwd)
        if chan and chan != who:
            ids.append(self.db.flag_sender(chan, (fwd or {}).get("name") or "", False, key, t))
        return ids
