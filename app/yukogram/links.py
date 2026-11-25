"""Проверка одной ссылки на месте, без сети (Yukogram 2.3.0).

check() смотрит только на сам адрес: подделки под известные сайты, хитрости с «@» и подписью, голый IP, программы,
сокращатели и (если дали базу) списки угроз. Сайт никогда не открывается.

Как отличаем подделку от настоящего сайта:
- сайт бренда и его поддомены (BRANDS) всегда чистые, в том числе кириллические (госуслуги.рф);
- метка, где перемешаны латиница с кириллицей/греческим, — подмена букв; полностью кириллический адрес сам по себе
  не подозрителен;
- «слова бренда» берутся из названий его сайтов (telegram, sberbank, avito…). Слово короче 4 букв (vk, ok, ya, wb, mts)
  и «mail» как слишком обычные в метках не ищем — их ловим только целым адресом цепочкой меток
  (`ok.ru.login.site`, `vk.com.pay.site`);
- слово бренда в чужом адресе («steamdb.info») само по себе — только «warn»: так живут и честные сайты. «danger» — если
  рядом «фишинговое» слово (login, gift, bonus, dostavka…) или в чужом адресе целиком записан официальный домен
  бренда (`telegram.org.verify-login.site`). Слово ищем целым между «-»/«_» и в начале слитной метки (от 5 букв: «steamdb», но не «mysteamy»);
- «почти такое же»: подмены rn→m, 0→o, 1→l/i, vv→w, а для слов от 6 букв ещё одна опечатка (Дамерау–Левенштейн ≤ 1).
  Пятибуквенные (avito, tbank) — только по подменам: «apply» не должен быть похож на «apple».
"""
from __future__ import annotations

import ipaddress
import re
import unicodedata
import urllib.parse

from .filecheck import norm_url
from .learning import GENERIC_HOSTS

try:  # IDNA 2008 (app/lib): раскрывает метки xn-- так же строго, как браузер
    import idna as _idna
except ImportError:  # pragma: no cover — без app/lib: те же проверки вручную (_plain)
    _idna = None

# (название, официальные домены). Поддомены тоже официальные.
BRANDS: list[tuple[str, tuple[str, ...]]] = [
    ("Telegram", ("telegram.org", "t.me", "telegram.me", "telegra.ph", "telegram.dog")),
    ("Т-Банк", ("tbank.ru", "tinkoff.ru", "tinkoff.com")),
    ("Сбер", ("sberbank.ru", "sber.ru", "sberbank.com", "сбербанк.рф", "сбер.рф")),
    ("Госуслуги", ("gosuslugi.ru", "госуслуги.рф")),
    ("ВКонтакте", ("vk.com", "vk.ru", "vk.me", "vk.cc", "vkontakte.ru")),
    ("Яндекс", ("yandex.ru", "ya.ru", "yandex.com", "yandex.net", "yandex.kz", "yandex.by", "yandex.ua", "ya.cc", "yandexcloud.net", "yastatic.net")),
    ("Ozon", ("ozon.ru", "ozon.by", "ozon.kz", "ozon.com", "ozon.travel", "ozon.bank")),
    ("Wildberries", ("wildberries.ru", "wb.ru", "wildberries.by", "wildberries.kz")),
    ("Авито", ("avito.ru", "avito.st")),
    ("Steam", ("steampowered.com", "steamcommunity.com", "steamstatic.com", "steamgames.com")),
    ("Discord", ("discord.com", "discord.gg", "discordapp.com", "discordapp.net", "discord.media", "discordstatic.com")),
    ("Roblox", ("roblox.com",)),
    ("Mail.ru", ("mail.ru",)),
    ("Одноклассники", ("ok.ru", "odnoklassniki.ru")),
    ("Google", ("google.com", "google.ru", "gmail.com", "googleapis.com", "googleusercontent.com", "gstatic.com",
                "googletagmanager.com", "google-analytics.com", "googlevideo.com", "google.de")),
    ("YouTube", ("youtube.com", "youtu.be", "youtube-nocookie.com", "ytimg.com")),
    ("Microsoft", ("microsoft.com", "live.com", "outlook.com", "microsoftonline.com", "windows.net", "azure.com",
                  "office.com", "bing.com", "msn.com")),
    ("WhatsApp", ("whatsapp.com", "whatsapp.net", "wa.me")),
    ("Instagram", ("instagram.com", "cdninstagram.com")),
    ("Facebook", ("facebook.com", "fb.com", "facebook.net", "fbcdn.net")),
    ("TikTok", ("tiktok.com",)),
    ("PayPal", ("paypal.com", "paypalobjects.com")),
    ("Binance", ("binance.com",)),
    ("Amazon", ("amazon.com", "amazonaws.com", "amazon.de", "amazon.co.uk", "ssl-images-amazon.com")),
    ("Netflix", ("netflix.com",)),
    ("GitHub", ("github.com", "githubusercontent.com", "github.io")),
    ("Альфа-Банк", ("alfabank.ru",)),
    ("ВТБ", ("vtb.ru",)),
    ("Райффайзен", ("raiffeisen.ru",)),
    ("Газпромбанк", ("gazprombank.ru",)),
    ("Почта России", ("pochta.ru",)),
    ("РЖД", ("rzd.ru",)),
    ("Мос.ру", ("mos.ru",)),
    ("ФНС", ("nalog.gov.ru", "nalog.ru")),
    ("СДЭК", ("cdek.ru",)),
    ("Boxberry", ("boxberry.ru",)),
    ("МегаФон", ("megafon.ru",)),
    ("МТС", ("mts.ru",)),
    ("Билайн", ("beeline.ru",)),
    ("Tele2", ("tele2.ru",)),
    ("AliExpress", ("aliexpress.com", "aliexpress.ru")),
    ("Lamoda", ("lamoda.ru",)),
    ("Кинопоиск", ("kinopoisk.ru",)),
    ("hh.ru", ("hh.ru",)),
    ("RuTube", ("rutube.ru",)),
]

SHORTENERS = frozenset({
    "bit.ly", "clck.ru", "tinyurl.com", "t.co", "cutt.ly", "is.gd", "goo.gl", "ow.ly", "rb.gy", "tiny.cc",
    "u.to", "shorturl.at", "clc.to", "bitly.com", "s.id", "v.gd", "t.ly", "qr.net", "shorturl.asia", "tr.im", "lnkd.in",
})
DOWNLOAD_EXT = frozenset({"exe", "scr", "apk", "bat", "cmd", "msi", "js", "vbs", "ps1", "lnk", "hta", "jar"})

# Вторые уровни, под которыми «сайт» — три метки (shop.example.co.uk → example.co.uk)
_SECOND_LEVEL = frozenset({
    "co.uk", "org.uk", "me.uk", "ac.uk", "com.ru", "msk.ru", "spb.ru", "org.ru", "net.ru", "pp.ru", "nov.ru", "com.ua",
    "net.ua", "org.ua", "in.ua", "kiev.ua", "com.kz", "org.kz", "com.by", "com.br", "com.au", "co.jp", "co.il", "com.tr",
    "com.cn", "co.in", "co.nz", "co.za", "com.mx", "com.ar", "com.sg", "com.hk", "com.tw", "gov.ru",
})
# Площадки, где поддомен может занять кто угодно: сам адрес площадки чистый, а поддомен проверяем как чужой сайт
SHARED_HOSTING = frozenset({
    "github.io", "githubusercontent.com", "amazonaws.com", "windows.net", "googleusercontent.com", "sites.google.com",
    "pages.dev", "vercel.app", "netlify.app", "web.app", "firebaseapp.com", "herokuapp.com", "blogspot.com", "glitch.me",
    "workers.dev", "azurewebsites.net", "onrender.com", "repl.co", "weebly.com", "wixsite.com", "000webhostapp.com",
})
# Слишком обычные слова: ищем бренд по ним только целым адресом
_COMMON_WORDS = frozenset({"mail", "telegra", "live", "windows", "azure", "office", "bing", "msn", "gstatic", "ytimg",
                           "fbcdn"})
# Слова, которые «почти такие же» у честных сайтов (poshta.ua): только точные подмены
_NO_TYPO = frozenset({"pochta"})
# Слова-приманки: вместе со словом бренда в чужом адресе — уже подделка
PHISH_WORDS = frozenset({
    "login", "signin", "verify", "secure", "auth", "account", "support", "help", "gift", "premium", "bonus", "promo",
    "free", "prize", "nft", "stars", "wallet", "pay", "oplata", "dostavka", "delivery", "vote", "golos",
})
# Названия брендов, которых нет среди меток их официальных доменов (магазин Steam — steampowered)
_EXTRA_WORDS = {"steam": "Steam"}
_SUBST = (("rn", "m"), ("vv", "w"), ("0", "o"), ("1", "l"), ("1", "i"))
_LOOK = str.maketrans({  # кириллица и греческий, неотличимые от латиницы → латиница
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "к": "k", "м": "m", "н": "h", "т": "t",
    "в": "b", "і": "i", "ј": "j", "ѕ": "s", "ԁ": "d", "ӏ": "l", "ο": "o", "α": "a", "ν": "v", "ρ": "p", "ι": "i",
    "κ": "k", "τ": "t", "ε": "e", "υ": "u", "χ": "x",
})
_NUMERIC_HOST = re.compile(r"^(0x[0-9a-f]+|\d+)$")
# Подпись «report.pdf», «README.md», «main.py», «style.css» — имя файла, а не сайт (если в ней нет схемы, «www.»
# или пути: «point.md/news» — уже адрес). Зоны, где живут настоящие сайты (.io, .ai, .me, .cc, .pl…), сюда не входят
_FILEISH_TLD = DOWNLOAD_EXT | {
    "pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "odt", "ods", "odp", "rtf", "txt", "csv", "tsv", "epub", "djvu",
    "fb2", "zip", "rar", "7z", "tar", "gz", "tgz", "bz2", "xz", "iso", "dmg", "deb", "rpm", "jpg", "jpeg", "png", "gif",
    "webp", "svg", "bmp", "ico", "heic", "tif", "tiff", "psd", "mp3", "wav", "flac", "ogg", "m4a", "aac", "opus", "mp4",
    "avi", "mkv", "webm", "mov", "wmv", "flv", "m4v",
    "md", "rst", "html", "htm", "css", "scss", "sass", "less", "mjs", "cjs", "jsx", "ts", "tsx", "vue", "svelte",
    "json", "yaml", "yml", "toml", "xml", "ini", "cfg", "conf", "env", "log", "lock", "sql", "sqlite", "db", "csproj",
    "sln", "py", "pyi", "pyc", "ipynb", "go", "rs", "java", "kt", "kts", "gradle", "scala", "swift", "dart", "rb",
    "php", "lua", "cpp", "hpp", "cxx", "hxx", "cs", "fs", "vb", "sh", "bash", "zsh", "psm1", "bak", "tmp", "diff",
    "patch", "dll",
}
# «Голый» адрес без схемы — Telegram и его делает ссылкой («telegrarn.org/login»): сайт (domain.tld, в том числе
# кириллица и xn--; точкой браузер считает и «。．｡») или IPv4 в начале, дальше — порт, путь («/» или «\»), «?» или «#».
# Слова, mailto:, tg:// — не адрес
_BARE = re.compile(
    r"(?:(?:[^\W_](?:[\w-]{0,61}[^\W_])?[.。．｡])+(?:[^\W\d_]{2,63}|xn--[a-z0-9-]{1,59})"
    r"|\d{1,3}(?:\.\d{1,3}){3})(?::\d{1,5})?(?:[/\\?#]\S*)?", re.I)
# Как браузер читает http(s)-адрес (Python видел бы другой сайт): после схемы любые «/» и «\» — это «//», до «?» и «#»
# «\» — это «/»; в адресе сайта %xx раскрываются, буквы приводятся (NFKC: полноширинные → обычные), «。．｡» — точки,
# невидимые символы (мягкий перенос, пробел нулевой ширины…) выбрасываются
_SCHEME_SLASHES = re.compile(r"(https?):[/\\]*", re.I)
_AUTHORITY = re.compile(r"(?i)https?:[/\\]*([^/?#]*)")  # адрес сайта как написан, до первого «/», «?» или «#»
_DOTS = str.maketrans({"。": ".", "．": ".", "｡": "."})
_IGNORED = dict.fromkeys([0xAD, 0x34F, 0x1806, 0x180B, 0x180C, 0x180D, 0x180F, 0x200B, 0x2060, 0x2061, 0x2062, 0x2063,
                          0x2064, 0xFEFF, *range(0xFE00, 0xFE10), *range(0xE0100, 0xE01F0)])
_DEFAULT_PORT = {"http": 80, "https": 443}
_DOT_SEGS = (".", "%2e")
_DOTDOT_SEGS = ("..", ".%2e", "%2e.", "%2e%2e")
# %xx, которые меняют смысл адреса («/», «?», «#», «&», «=», «%»): для сверки с базами их не раскрываем
_RESERVED_ESC = re.compile(r"(%(?:2[fF]|3[fF]|23|26|3[dD]|25))")


def _unquote(s: str) -> str:
    parts = _RESERVED_ESC.split(s)
    return "".join(p if i % 2 else urllib.parse.unquote(p) for i, p in enumerate(parts))


def _plain(label: str) -> bool:
    """Метку можно показывать: без одиночных суррогатов, управляющих символов (переворот текста, невидимые)
    и неназначенных кодов, в форме NFC."""
    return (all(unicodedata.category(c) not in ("Cs", "Cf", "Cc", "Co", "Cn") for c in label)
            and unicodedata.normalize("NFC", label) == label)


def _safe_text(s) -> str:
    """Текст вердикта для окна, журнала и JSON: одиночный суррогат → «�», управляющие символы (переворот текста,
    невидимые) убраны — иначе «gro.margelet.evil.com» с символом переворота впереди читался бы
    как «moc.live.telegram.org»."""
    return "".join("\N{REPLACEMENT CHARACTER}" if unicodedata.category(c) == "Cs" else ""
                   if unicodedata.category(c) in ("Cf", "Cc") else c for c in str(s or ""))


def _browser_url(url: str) -> str:
    m = _SCHEME_SLASHES.match(url)
    if not m:
        return url
    rest = url[m.end():]
    cut = min([i for i in (rest.find("?"), rest.find("#")) if i >= 0], default=len(rest))
    return m.group(1).lower() + "://" + rest[:cut].replace("\\", "/") + rest[cut:]


def _browser_host(host: str) -> str:
    h = unicodedata.normalize("NFKC", urllib.parse.unquote(host or "")).translate(_DOTS).translate(_IGNORED)
    return h.lower().strip(".")


def _no_dots(path: str) -> str:
    """Путь без сегментов «.» и «..» («%2e» — тоже точка): так его отправит браузер (RFC 3986, 5.2.4)."""
    segs = path.split("/")
    if not any(s.lower() in _DOT_SEGS + _DOTDOT_SEGS for s in segs):
        return path
    out: list[str] = []
    last = len(segs) - 1
    for i, s in enumerate(segs):
        low = s.lower()
        if low in _DOT_SEGS or low in _DOTDOT_SEGS:
            if low in _DOTDOT_SEGS and len(out) > 1:
                out.pop()
            if i == last:
                out.append("")
            continue
        out.append(s)
    return "/".join(out)


def _url_forms(scheme: str, user: str, host: str, port, path: str, query: str) -> list[str]:
    """Одна ссылка во всех видах, в каких её могли записать в базу и в каких её откроет браузер: порт по умолчанию
    указан или нет, путь и параметры как есть и с раскрытыми %xx, с «..» и без. Первым — ссылка как она есть."""
    default = _DEFAULT_PORT.get(scheme)
    ports = [port] if port not in (None, default) else ([port] + [p for p in (None, default) if p != port])
    paths: list[str] = []
    for p in (path, _no_dots(path)):
        for v in (p, _unquote(p)):
            if v not in paths:
                paths.append(v)
    queries = [query] + ([_unquote(query)] if _unquote(query) != query else [])
    hostpart = f"[{host}]" if ":" in host else host
    out: list[str] = []
    for pt in ports:
        netloc = (user + "@" if user else "") + hostpart + (f":{pt}" if pt else "")
        for pa in paths:
            for q in queries:
                u = norm_url(urllib.parse.urlunsplit((scheme, netloc, pa, q, "")))
                if u and u not in out:
                    out.append(u)
    return out


def _decode(host: str) -> str:
    """Сайт в читаемом виде: метки xn-- раскрываем в юникод по IDNA 2008, как браузер (IDNA-2003 в Python не раскрыл
    бы метку с «ß» — и подделка осталась бы непроверенной). Метку, которая раскрывается в одиночный суррогат,
    переворот текста или другой недопустимый символ, оставляем как есть — xn--."""
    out = []
    for lab in host.split("."):
        if lab.startswith("xn--"):
            try:
                uni = _idna.decode(lab) if _idna else lab[4:].encode("ascii").decode("punycode")
                if _plain(uni):
                    lab = uni.lower()
            except Exception:  # noqa: BLE001 — метка не раскрывается: показываем xn--
                pass
        out.append(lab)
    return ".".join(out)


def _ascii(host: str) -> str:
    """Сайт так, как он уходит в сеть: метки не из ASCII — в punycode (IDNA 2008, как у браузера: «ß» не становится
    «ss»; то, что IDNA 2008 не принимает, — просто punycode). Результат — только ASCII."""
    out = []
    for lab in host.split("."):
        if lab.isascii():
            out.append(lab)
            continue
        try:
            out.append(_idna.encode(lab).decode("ascii") if _idna else "")
        except Exception:  # noqa: BLE001
            out.append("")
        if not out[-1]:
            try:
                out[-1] = "xn--" + lab.encode("punycode").decode("ascii")
            except Exception:  # noqa: BLE001
                return ""
    return ".".join(out)


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return bool(_NUMERIC_HOST.match(host))


def site_of(host: str) -> str:
    """Регистрируемая часть: последние 2 метки, 3 для co.uk, com.ru, msk.ru и подобных."""
    host = (host or "").strip().lower().strip(".")
    if not host or _is_ip(host):
        return host
    labels = host.split(".")
    if len(labels) <= 2:
        return host
    n = 3 if ".".join(labels[-2:]) in _SECOND_LEVEL else 2
    return ".".join(labels[-n:])


_OFFICIAL: dict = {}      # официальный домен → индекс бренда
_WORDS: dict = {}         # слово бренда → индекс бренда
for _i, (_name, _doms) in enumerate(BRANDS):
    for _d in _doms:
        _OFFICIAL[_d] = _i
        _w = site_of(_d).split(".")[0]
        if len(_w) >= 4 and "-" not in _w and _w not in _COMMON_WORDS:
            _WORDS[_w] = _i
for _w, _n in _EXTRA_WORDS.items():
    _WORDS[_w] = next(i for i, b in enumerate(BRANDS) if b[0] == _n)
_BY_LEN: dict = {}
for _w in _WORDS:
    _BY_LEN.setdefault(len(_w), []).append(_w)


def _official_brand(host: str):
    """Индекс бренда, если сайт — его официальный домен или поддомен."""
    labels = host.split(".")
    for k in range(len(labels)):
        i = _OFFICIAL.get(".".join(labels[k:]))
        if i is not None:
            return i
    return None


def _hosting_prefix(host: str):
    """Для адреса на площадке — метки поддомена (пусто для самой площадки), иначе None."""
    labels = host.split(".")
    for k in range(len(labels)):
        if ".".join(labels[k:]) in SHARED_HOSTING:
            return labels[:k]
    return None


def _dl(a: str, b: str) -> int:
    """Расстояние Дамерау–Левенштейна (с соседними перестановками)."""
    if a == b:
        return 0
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if prev2 is not None and i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return prev[-1]


def _variants(tok: str) -> set:
    out = {tok}
    for a, b in _SUBST:
        out.add(tok.replace(a, b))
    both = tok
    for a, b in _SUBST:
        if (a, b) != ("1", "i"):
            both = both.replace(a, b)
    out.add(both)
    return out


def _scripts(label: str) -> set:
    s = set()
    for ch in label:
        if ch.isalpha():
            n = unicodedata.name(ch, "")
            s.add("LATIN" if n.startswith("LATIN") else "CYRILLIC" if n.startswith("CYRILLIC")
                  else "GREEK" if n.startswith("GREEK") else "OTHER")
    return s


def _tokens(labels) -> list:
    return [t for lab in labels for t in re.split(r"[-_]", lab) if t]


def _brand_in_host(uhost: str):
    """(индекс бренда, вид, слово) для подделки в названии сайта или None.
    Вид: "lookalike" (подмена букв, опечатка), "chain" (чужой адрес с целым официальным доменом), "word" (слово бренда)."""
    labels = uhost.split(".")
    body = labels[:-1] or labels  # без зоны
    # официальный адрес целиком цепочкой меток, не в конце: telegram.org.verify.site, ok.ru.login.site
    for k in range(len(labels)):
        for n in (2, 3):
            if k + n < len(labels):
                i = _OFFICIAL.get(".".join(labels[k:k + n]))
                if i is not None:
                    return i, "chain", ".".join(labels[k:k + n])
    for lab in body:  # подмена букв: в «латинском» виде это слово бренда
        if not lab.isascii():
            sk = lab.translate(_LOOK)
            if sk != lab:
                for tok in _tokens([sk]):
                    if tok in _WORDS:
                        return _WORDS[tok], "lookalike", tok
    toks = _tokens(body)
    for tok in toks:
        if tok in _WORDS:
            return _WORDS[tok], "word", tok
    for tok in toks:
        for v in _variants(tok):
            if v != tok and v in _WORDS:
                return _WORDS[v], "lookalike", v
            if len(v) >= 6:
                for n in (len(v) - 1, len(v), len(v) + 1):
                    for w in _BY_LEN.get(n, ()):
                        if len(w) >= 6 and w not in _NO_TYPO and _dl(v, w) <= 1:
                            return _WORDS[w], "lookalike", w
    for lab in body:  # слово бренда в начале слитной метки (steamdb, telegramchannels)
        for w, i in _WORDS.items():
            if len(w) >= 5 and lab.startswith(w):
                return i, "word", w
    return None


def _has_phish_word(uhost: str) -> bool:
    toks = _tokens(uhost.split("."))
    return any(t in PHISH_WORDS or any(len(w) >= 5 and w in t for w in PHISH_WORDS) for t in toks)


def _shown_host(shown: str) -> str:
    """Если подпись выглядит как адрес сайта — его сайт (без www.), иначе пусто.

    Адрес, набранный человеком: со схемой, с «www.», с путём («t.me/durov») — или «сайт.зона» с зоной строчными
    буквами («telegram.org», «Госуслуги.рф»). «README.md», «main.py» — имена файлов; «ASP.NET», «Mr.Smith» — названия
    и имена (зона не строчными), кроме официальных сайтов брендов («TELEGRAM.ORG», «VK.COM»); «3.14», «2.4.10» —
    числа (сайт из цифр — только IPv4 целиком)."""
    s = (shown or "").strip().strip("<>()[]\"'«».,;").replace("\\", "/")
    if not s or re.search(r"\s", s):
        return ""
    has_scheme = bool(re.match(r"^[a-z][a-z0-9+.-]*://", s, re.I))
    if not has_scheme:
        s = "//" + s
    try:
        parts = urllib.parse.urlsplit(s)
        host = _browser_host(parts.hostname or "")  # подпись читаем так же, как адрес
    except ValueError:
        return ""
    tld = host.rsplit(".", 1)[-1]
    if "." not in host or len(tld) < 2:
        return ""
    if tld.isdigit():
        try:
            if ipaddress.ip_address(host).version != 4:
                return ""
        except ValueError:
            return ""
    typed = has_scheme or host.startswith("www.") or bool(parts.path)
    if not typed:
        written = unicodedata.normalize("NFKC", urllib.parse.unquote(parts.netloc.rpartition("@")[2]))
        written = re.sub(r":\d*$", "", written.translate(_DOTS).translate(_IGNORED)).strip(".")
        if tld in _FILEISH_TLD:
            return ""
        if written.rsplit(".", 1)[-1] != tld and _official_brand(_decode(host)) is None:
            return ""
    host = _decode(host)
    return host[4:] if host.startswith("www.") else host


def _same_place(a: str, b: str) -> bool:
    a = a[4:] if a.startswith("www.") else a
    b = b[4:] if b.startswith("www.") else b
    if a == b or site_of(a) == site_of(b):
        return True
    ia, ib = _official_brand(a), _official_brand(b)
    return ia is not None and ia == ib


def _family(row) -> str:
    try:
        return str(row["family"] or "").strip()
    except (KeyError, IndexError, TypeError):
        return ""


def _base_hit(urls: list[str], host: str, port, db):
    """Семейство (может быть пустым), если ссылка (в любом из видов urls) или её сайт есть в базах; None — если нет."""
    hosts = [] if not host or host in GENERIC_HOSTS else [host]
    ipports = []
    if _is_ip(host):
        ipports = [f"{host}:{port}"] if port else [f"{host}:80", f"{host}:443"]
    rows = db.ioc_hits(urls=urls, hosts=hosts, ipports=ipports) or []
    if not rows:
        return None
    for r in rows:
        if _family(r):
            return _family(r)
    return ""


def _backslash_level(written: str, host: str) -> str:
    """«\\» в адресе сайта, как он написан. Подменяет или прячет сайт — человек (и простые программы) видит одно,
    браузер откроет другое: «\\@другой.сайт», «\\.другой.сайт» — "danger". Просто «\\» вместо «/», а сайт тот же
    («example.com\\path») — "warn". Нет «\\» — ""."""
    if "\\" not in written:
        return ""
    seen = written.rpartition("@")[2]  # сайт для глаза — после последней «@»
    head, _, rest = seen.partition("\\")
    head = re.sub(r":\d*$", "", head).strip("[]")  # без порта
    return "warn" if _browser_host(head) == host and not rest.startswith(".") else "danger"


def _res(level="", why="", rule="", host="", real="") -> dict:
    # всё, что уходит в окно, журнал и JSON, — без одиночных суррогатов и управляющих символов
    return {"level": level, "why": _safe_text(why), "rule": rule, "host": _safe_text(host), "real": _safe_text(real)}


def check(url: str, shown: str = "", db=None) -> dict:
    """Вердикт по одной ссылке: {"level": "danger"|"warn"|"info"|"", "why", "rule", "host", "real"}.

    host — сайт в читаемом виде (кириллица как есть), real — он же в том виде, как уходит в сеть (xn--…).
    «Голый» адрес без схемы (telegrarn.org/login, 1.2.3.4:8080) проверяется как http://… — так его откроет браузер.
    Всё остальное, что не http(s) (mailto:, tg://, просто слова), — level "". Никогда не бросает исключений."""
    try:
        return _check(url, shown, db)
    except Exception:  # noqa: BLE001 — защита не должна ронять разбор сообщений
        return _res()


def _check(url, shown, db) -> dict:
    url = url.strip() if isinstance(url, str) else ""
    shown = shown if isinstance(shown, str) else ""
    bare = _BARE.fullmatch(url) is not None
    if bare:
        url = "http://" + url
    auth = _AUTHORITY.match(url)
    written = auth.group(1) if auth else ""  # адрес сайта, как он написан («\» ещё на месте)
    url = _browser_url(url)  # дальше всё — по тому адресу, который откроет браузер
    try:
        p = urllib.parse.urlsplit(url)
        host = _browser_host(p.hostname or "")
    except ValueError:
        return _res()
    if p.scheme.lower() not in ("http", "https") or not host:
        return _res()
    try:
        port = p.port
    except ValueError:
        port = None
    uhost = _decode(host)
    real = _ascii(uhost)
    slash = _backslash_level(written, host)

    def out(level, why, rule):
        if slash == "warn" and level in ("", "info"):  # «\» вместо «/» у того же сайта — не меньше «осторожно»
            level, rule = "warn", "backslash"
            why = f"в адресе «\\» вместо «/» — так честные ссылки не пишут; откроется {uhost}"
        return _res(level, why, rule, uhost, real)

    if db is not None:
        user = p.netloc.rpartition("@")[0]
        forms = _url_forms(p.scheme.lower(), user, real, port, p.path, p.query)
        if bare:  # «голый» адрес мог попасть в базу и с https://
            forms += [u for u in _url_forms("https", user, real, port, p.path, p.query) if u not in forms]
        try:
            fam = _base_hit(forms, real, port, db)
        except Exception:  # noqa: BLE001 — база недоступна: проверяем по адресу
            fam = None
        if fam is not None:
            return out("danger", f"ссылка из базы вирусов ({fam})" if fam else "ссылка из базы вирусов", "db")
    if slash == "danger":
        return out("danger", f"в адресе спрятан трюк с обратной косой чертой: на самом деле ссылка ведёт на {uhost}",
                   "backslash")
    if "@" in p.netloc:
        return out("danger", f"в адресе «@»: на самом деле ссылка ведёт на {uhost}", "at")
    sh = _shown_host(shown)
    if sh and not _same_place(sh, uhost):
        return out("danger", f"подписано {shown.strip()}, а ведёт на {uhost}", "shown")
    last = p.path.rsplit("/", 1)[-1]
    ext = last.rsplit(".", 1)[-1].lower() if "." in last else ""
    exe = ("warn", f"ссылка скачивает программу (.{ext})", "exe") if ext in DOWNLOAD_EXT else ("", "", "")
    sub = _hosting_prefix(uhost)
    if (sub is None and _official_brand(uhost) is not None) or sub == []:
        # свой сайт бренда или сама площадка: подделок тут нет, программу отмечаем, но «.js» на их CDN — обычное дело
        return out(*(exe if ext != "js" else ("", "", "")))
    for lab in uhost.split("."):
        if len(_scripts(lab) - {"OTHER"}) > 1:
            return out("danger", "в названии сайта перемешаны буквы разных алфавитов — это подделка", "mixed")
    hit = _brand_in_host(uhost if sub is None else ".".join(sub + ["_"]))
    if hit:
        name = BRANDS[hit[0]][0]
        if hit[1] == "lookalike":
            return out("danger", f"похоже на подделку {name}", "lookalike")
        if hit[1] == "chain" or _has_phish_word(uhost if sub is None else ".".join(sub)):
            return out("danger", f"в адресе есть «{hit[2]}», но это не сайт {name}", "brand")
        return out("warn", f"в адресе есть «{hit[2]}», но это не сайт {name}", "brand")
    if _is_ip(host):
        return out("warn", "ссылка на голый IP-адрес, а не на сайт", "ip")
    if exe[0]:
        return out(*exe)
    if uhost in SHORTENERS or site_of(uhost) in SHORTENERS:
        return out("info", "сокращённая ссылка: не видно, куда она ведёт", "short")
    return out("", "", "")


def check_message(links: list[dict], db=None, cap: int = 30) -> list[dict]:
    """Все ссылки сообщения, копии словарей + `verdict`. Настоящий вердикт получают первые `cap` разных пар
    (url, shown); повтор берёт готовый вердикт, остальные — `{"level": "", "unchecked": True}` без проверки.
    Подпись берётся из `shown` (или `text`)."""
    out, done = [], {}
    for ln in links or []:
        if not isinstance(ln, dict):
            continue
        url = ln.get("url") or ""
        shown = ln.get("shown") or ln.get("text") or ""
        key = (url, shown)
        if key in done:
            v = done[key]
        elif len(done) < cap:
            v = done[key] = check(url, shown, db)
        else:
            v = {**_res(), "unchecked": True}
        out.append({**ln, "verdict": v})
    return out
