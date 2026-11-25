"""Твой стиль: корпус переписок, статистика привычек, примеры и поиск похожих ситуаций."""
from __future__ import annotations

import hashlib
import math
import random
import re
import statistics
import threading
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .config import UserError, atomic_write_text, data_path, load_json, save_json

MEDIA_RU = {"sticker": "стикер", "photo": "фото", "voice": "голосовое", "videonote": "кружок",
            "video": "видео", "gif": "гифка", "audio": "аудио", "file": "файл", "poll": "опрос",
            "geo": "геолокация", "contact": "контакт", "dice": "кубик", "other": "вложение"}

EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF☀-➿\U0001F1E6-\U0001F1FF⭐⭕‼⁉]")
LAUGH_RE = re.compile(r"(?<![а-яёa-z])(а?(?:ха){2,}х?|(?:ах){2,}а?х?|х[ае]х[аеx]*|пх[ах]{2,}|лол|ору|ржу|ржака|хд|xd)(?![а-яёa-z])", re.I)
MAT_RE = re.compile(r"(?<![а-яё])(ху[йеёяию]|пизд|бля|ёб|еб[аеуил]|сук[аи]|нах[уе]|пох[уе]|залуп|муда|пидор|гандон)", re.I)
WORD_RE = re.compile(r"[a-zа-яё]+", re.I)
URL_RE = re.compile(r"https?://\S+|t\.me/\S+", re.I)
HEB_RE = re.compile(r"[֐-׿]")
FORMAL_RE = re.compile(r"(?<![а-яё])(вы|вас|вам|вами|ваш[а-яё]*)(?![а-яё])", re.I)
INFORMAL_RE = re.compile(r"(?<![а-яё])(ты|тебя|тебе|тобой|тво[йеёия][а-яё]*)(?![а-яё])", re.I)
MIN_MINE = 12  # меньше твоих сообщений в чате — о манере с этим человеком судить рано
COMPARE_MIN = 25  # сколько твоих сообщений в других чатах нужно, чтобы сравнивать с ними
LAT_RE = re.compile(r"[a-zA-Z]")

STOP = set("""
и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по только ее её мне было вот от
меня еще ещё нет о из ему теперь когда даже ну ли если уже или ни быть был него до вас нибудь уж вам ведь
там потом себя ничего ей может они тут где есть надо ней для мы тебя их чем была сам чтоб без чего раз
тоже себе под будет ж тогда кто этот того потому этого какой ним здесь этом один мой тем чтобы нее сейчас
были куда всех можно при об хоть после над больше тот через эти нас про всего них какая много эту моя
этой перед том такой им всю это тебе мной тобой то-то вот-вот the a to is and i you it of in that
""".split())


def media_label(kind: str, emoji: str = "") -> str:
    name = MEDIA_RU.get(kind, "вложение")
    return f"[{name} {emoji}]" if emoji else f"[{name}]"


def _dur(sec) -> str:
    try:
        s = int(sec or 0)
    except (TypeError, ValueError):
        return ""
    return f" {s // 60}:{s % 60:02d}" if s > 0 else ""


def msg_text(m: dict) -> str:
    """Текст сообщения для показа ИИ, с пометкой о медиа.

    Голосовое или кружок, которые расшифровал Telegram, — вместе с расшифровкой ("heard");
    не расшифрованное — с пометкой почему ("heard_error"); фото, приложенное к запросу, — с номером ("photo_no").
    """
    text = (m.get("text") or "").strip()
    kind = m.get("media")
    if not kind:
        return text
    if kind in ("video", "gif", "videonote") and (m.get("video_no") or m.get("video_error")):
        name = MEDIA_RU.get(kind, "видео")
        if m.get("video_no"):
            head = f"[{name} №{m['video_no']}{_dur(m.get('dur'))} — кадры приложены к запросу"
            head += f"; {m['video_note']}]" if m.get("video_note") else "]"
        else:
            head = f"[{name}{_dur(m.get('dur'))} — {m['video_error']}]"
        speech = f" речь: «{m['heard']}»" if m.get("heard") else (
            f" (речь не расшифрована: {m['heard_error']})" if m.get("heard_error") else "")
        return f"{head}{speech} {text}".strip()
    if kind in ("voice", "videonote") and (m.get("heard") or m.get("heard_error")):
        name = MEDIA_RU.get(kind, "вложение")
        body = f"«{m['heard']}»" if m.get("heard") else f"(не расшифровано: {m['heard_error']})"
        return f"[{name}{_dur(m.get('dur'))}] {body} {text}".strip()
    if kind == "photo" and m.get("photo_no"):
        return f"[фото №{m['photo_no']} — приложено к запросу] {text}".strip()
    if kind == "sticker" and m.get("sticker_no"):
        emo = f" {m['emoji']}" if m.get("emoji") else ""
        return f"[стикер №{m['sticker_no']}{emo} — картинка приложена к запросу] {text}".strip()
    return f"{media_label(kind, m.get('emoji', ''))} {text}".strip()


def _short(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _clean(text: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", (text or "").strip())


def _usable_mine(m: dict) -> bool:
    text = (m.get("text") or "").strip()
    return bool(text) and not m.get("fwd") and len(text) <= 600 and bool(URL_RE.sub("", text).strip())


# --------------------------------------------------------------------------
# Статистика привычек
# --------------------------------------------------------------------------

def compute_stats(msgs: list[str], turn_sizes: list[int], chats: int) -> dict:
    n = len(msgs)
    if n == 0:
        return {"n": 0}
    word_counts = [len(WORD_RE.findall(t)) for t in msgs]
    starts = [t for t in msgs if t[:1].isalpha()]
    long_msgs = [t for t, w in zip(msgs, word_counts) if w >= 6]
    emojis = [EMOJI_RE.findall(t) for t in msgs]
    laughs = [LAUGH_RE.findall(t) for t in msgs]
    words = Counter(w.lower() for t in msgs for w in WORD_RE.findall(URL_RE.sub(" ", t)))
    shorts = Counter(t.strip().lower() for t, w in zip(msgs, word_counts) if 0 < w <= 3 and len(t) <= 25)

    def share(cond) -> float:
        return round(sum(1 for t in msgs if cond(t)) / n, 3)

    return {
        "n": n,
        "chats": chats,
        "turns": len(turn_sizes),
        "avg_len": round(sum(len(t) for t in msgs) / n),
        "med_len": round(statistics.median(len(t) for t in msgs)),
        "avg_words": round(sum(word_counts) / n, 1),
        "burst_avg": round(sum(turn_sizes) / max(1, len(turn_sizes)), 1),
        "burst_multi": round(sum(1 for s in turn_sizes if s > 1) / max(1, len(turn_sizes)), 3),
        "lower_start": round(sum(1 for t in starts if t[0].islower()) / max(1, len(starts)), 3),
        "end_period": share(lambda t: t.endswith(".") and not t.endswith("..")),
        "ellipsis": share(lambda t: "..." in t or "…" in t),
        "commas": round(sum(1 for t in long_msgs if "," in t) / max(1, len(long_msgs)), 3),
        "question": share(lambda t: "?" in t),
        "exclaim": share(lambda t: "!" in t),
        "caps": share(lambda t: sum(c.isalpha() for c in t) >= 4 and t.upper() == t),
        "smile": share(lambda t: t.count(")") > t.count("(")),
        "sad": share(lambda t: t.count("(") > t.count(")")),
        "emoji": round(sum(1 for e in emojis if e) / n, 3),
        "top_emoji": [e for e, _ in Counter(x for es in emojis for x in es).most_common(8)],
        "laugh": round(sum(1 for x in laughs if x) / n, 3),
        "laugh_forms": [w for w, _ in Counter(x.lower()[:10] for xs in laughs for x in xs).most_common(5)],
        "mat": share(lambda t: bool(MAT_RE.search(t))),
        "latin": share(lambda t: bool(LAT_RE.search(URL_RE.sub("", t)))),
        "hebrew": share(lambda t: bool(HEB_RE.search(t))),
        "top_words": [w for w, _ in words.most_common(120) if w not in STOP and len(w) >= 2][:30],
        "top_short": [w for w, c in shorts.most_common(25) if c >= 2][:15],
    }


def stats_text(s: dict) -> str:
    if not s.get("n"):
        return "Статистики пока нет: загрузи переписки."

    def pct(x: float) -> str:
        return f"{round(x * 100)}%"

    lines = [
        f"Проанализировано его сообщений: {s['n']} (чатов: {s['chats']}).",
        f"Длина: в среднем {s['avg_len']} символов, медиана {s['med_len']} (≈{s['avg_words']} слова).",
        f"Серии: в среднем {s['burst_avg']} сообщения за раз; несколько сообщений подряд — "
        f"в {pct(s['burst_multi'])} ответов.",
        f"С маленькой буквы: {pct(s['lower_start'])}. Точка в конце: {pct(s['end_period'])}. "
        f"Многоточие: {pct(s['ellipsis'])}. Запятые в длинных фразах: {pct(s['commas'])}.",
        f"Знак «?»: {pct(s['question'])}. Знак «!»: {pct(s['exclaim'])}. Капс: {pct(s['caps'])}.",
        f"Скобочки-улыбки «)»: {pct(s['smile'])}. Грустные «(»: {pct(s['sad'])}.",
        f"Эмодзи: в {pct(s['emoji'])} сообщений"
        + (f", чаще всего {' '.join(s['top_emoji'])}" if s["top_emoji"] else "") + ".",
        f"Смех: в {pct(s['laugh'])} сообщений"
        + (f", обычно так: {', '.join(s['laugh_forms'])}" if s["laugh_forms"] else "") + ".",
        f"Мат: в {pct(s['mat'])} сообщений.",
    ]
    if s["latin"] >= 0.05:
        lines.append(f"Латиница: в {pct(s['latin'])} сообщений.")
    if s["hebrew"] >= 0.02:
        lines.append(f"Иврит: в {pct(s['hebrew'])} сообщений.")
    if s["top_words"]:
        lines.append("Частые слова: " + ", ".join(s["top_words"][:25]) + ".")
    if s["top_short"]:
        lines.append("Частые короткие ответы: " + ", ".join(f"«{w}»" for w in s["top_short"]) + ".")
    return "\n".join(lines)


def polish(messages: list[str], s: dict) -> list[str]:
    """Подгоняет точки и заглавные буквы под твои привычки."""
    if not s.get("n") or s["n"] < 50:
        return [m.strip() for m in messages if m.strip()]
    out = []
    for text in messages:
        t = text.strip()
        if not t:
            continue
        if s["end_period"] < 0.05 and t.endswith(".") and not t.endswith(".."):
            t = t[:-1].rstrip()
        if s["lower_start"] >= 0.9 and t[0].isupper() and (len(t) == 1 or not t[1].isupper()):
            t = t[0].lower() + t[1:]
        if t:
            out.append(t)
    return out


# --------------------------------------------------------------------------
# Поиск похожих ситуаций (TF-IDF по буквенным триграммам, без лишних библиотек)
# --------------------------------------------------------------------------

def _grams(text: str) -> Counter:
    c: Counter = Counter()
    for w in WORD_RE.findall(text.lower().replace("ё", "е")):
        w = f" {w} "
        if len(w) <= 4:
            c[w] += 1
        else:
            for i in range(len(w) - 2):
                c[w[i:i + 3]] += 1
    for e in EMOJI_RE.findall(text):
        c[e] += 1
    if "?" in text:
        c["?"] += 1
    return c


class Index:
    def __init__(self, docs: list[str]) -> None:
        self.n = len(docs)
        self.post: dict[str, list[tuple[int, int]]] = defaultdict(list)
        grams = []
        for i, d in enumerate(docs):
            g = _grams(d)
            grams.append(g)
            for k, v in g.items():
                self.post[k].append((i, v))
        self.idf = {k: math.log((self.n + 1) / (len(p) + 0.5)) for k, p in self.post.items()}
        self.norm = [math.sqrt(sum((v * self.idf[k]) ** 2 for k, v in g.items())) or 1.0 for g in grams]

    def search(self, text: str, top: int = 300) -> list[tuple[int, float]]:
        q = _grams(text)
        if not q or not self.n:
            return []
        scores: dict[int, float] = defaultdict(float)
        qnorm = 0.0
        too_common = max(50, self.n * 0.25)
        for k, v in q.items():
            idf = self.idf.get(k)
            if idf is None:
                continue
            w = v * idf
            qnorm += w * w
            plist = self.post[k]
            if len(plist) > too_common:
                continue
            for doc, tf in plist:
                scores[doc] += w * tf * idf
        if not scores:
            return []
        qnorm = math.sqrt(qnorm) or 1.0
        res = sorted(((d, s / (self.norm[d] * qnorm)) for d, s in scores.items()), key=lambda x: -x[1])
        return res[:top]


def format_pairs(pairs: list[dict], max_ctx: int = 2, with_chat: bool = True) -> str:
    blocks = []
    for p in pairs:
        lines = []
        if with_chat:
            lines.append(f"[чат: {p['chat']}]")
        ctx = p["ctx"][-max_ctx:]
        if not ctx:
            lines.append("(он сам начинает разговор)")
        for c in ctx:
            lines.append(f"{'Я' if c['me'] else c['who']}: {_short(c['text'], 220)}")
        for r in p["reply"]:
            lines.append(f"Я: {_short(r, 300)}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


# --------------------------------------------------------------------------
# Реплики и пары «что тебе написали → что ты ответил»
# --------------------------------------------------------------------------

def make_turns(msgs: list[dict], is_me) -> list[dict]:
    """Склеивает подряд идущие сообщения одного автора в одну реплику."""
    turns: list[dict] = []
    for m in msgs:
        me = is_me(m)
        who = "Я" if me else (m.get("from") or "?")
        last = turns[-1] if turns else None
        if last and last["me"] == me and last["who"] == who and m["t"] - last["t_end"] <= 180:
            last["items"].append(m)
            last["t_end"] = m["t"]
        else:
            turns.append({"me": me, "who": who, "items": [m], "t": m["t"], "t_end": m["t"]})
    return turns


def make_pairs(sid: str, title: str, msgs: list[dict], is_me) -> tuple[list, list, list, int]:
    """Пары для примеров, твои тексты, размеры твоих серий и сколько всего твоих сообщений."""
    turns = make_turns(msgs, is_me)
    pairs, mine, sizes, my_total = [], [], [], 0
    for i, tr in enumerate(turns):
        if not tr["me"]:
            continue
        my_total += len(tr["items"])
        texts = [_clean(m["text"]) for m in tr["items"] if _usable_mine(m)]
        texts = [t for t in texts if t]
        if not texts:
            continue
        mine.extend(texts)
        sizes.append(len(texts))
        ctx = []
        j = i - 1
        while j >= 0 and len(ctx) < 3 and tr["t"] - turns[j]["t_end"] <= 12 * 3600:
            t = turns[j]
            text = " / ".join(x for x in (msg_text(m) for m in t["items"]) if x)
            ctx.insert(0, {"me": t["me"], "who": t["who"], "text": _short(text, 400)})
            j -= 1
        pairs.append({"src": sid, "chat": title, "ctx": ctx, "reply": texts, "t": tr["t"]})
    return pairs, mine, sizes, my_total


def word_counts(texts: list[str]) -> Counter:
    return Counter(w.lower() for t in texts for w in WORD_RE.findall(URL_RE.sub(" ", t)))


def formal_counts(texts: list[str]) -> tuple[int, int]:
    """Сколько сообщений на «вы» и сколько на «ты»."""
    formal = informal = 0
    for t in texts:
        if INFORMAL_RE.search(t):
            informal += 1
        elif FORMAL_RE.search(t):
            formal += 1
    return formal, informal


def distinctive_words(here: Counter, usual: Counter, k: int = 10) -> list[str]:
    """Слова, которые в этом чате встречаются заметно чаще, чем в остальных."""
    total_here = sum(here.values()) or 1
    total_usual = sum(usual.values()) or 1
    scored = []
    for w, c in here.most_common(400):
        if c < 3 or w in STOP or len(w) < 2:
            continue
        ratio = (c / total_here) / ((usual.get(w, 0) + 0.5) / total_usual)
        if ratio >= 2.5:
            scored.append((ratio * math.log1p(c), w))
    scored.sort(reverse=True)
    return [w for _, w in scored[:k]]


def their_stats(msgs: list[dict]) -> dict:
    """Как пишет собеседник."""
    n_all = len(msgs)
    if not n_all:
        return {"n": 0}
    texts = [(m.get("text") or "").strip() for m in msgs if not m.get("fwd")]
    texts = [t for t in texts if t]
    n = len(texts) or 1
    media = Counter(m.get("media") for m in msgs if m.get("media"))
    starts = [t for t in texts if t[:1].isalpha()]
    emojis = [EMOJI_RE.findall(t) for t in texts]
    formal, informal = formal_counts(texts)
    return {
        "n": n_all,
        "texts": len(texts),
        "med_len": round(statistics.median(len(t) for t in texts)) if texts else 0,
        "lower_start": round(sum(1 for t in starts if t[0].islower()) / max(1, len(starts)), 3),
        "emoji": round(sum(1 for e in emojis if e) / n, 3),
        "top_emoji": [e for e, _ in Counter(x for es in emojis for x in es).most_common(5)],
        "smile": round(sum(1 for t in texts if t.count(")") > t.count("(")) / n, 3),
        "laugh": round(sum(1 for t in texts if LAUGH_RE.search(t)) / n, 3),
        "mat": round(sum(1 for t in texts if MAT_RE.search(t)) / n, 3),
        "question": round(sum(1 for t in texts if "?" in t) / n, 3),
        "voice": round((media["voice"] + media["videonote"]) / n_all, 3),
        "sticker": round(media["sticker"] / n_all, 3),
        "formal": formal,
        "informal": informal,
    }


def _pct(x: float) -> str:
    return f"{round(x * 100)}%"


def _chars(n: int) -> str:
    n = int(n)
    word = "символ" if n % 10 == 1 and n % 100 != 11 else "символа" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "символов"
    return f"{n} {word}"


def _more_less(here: float, usual: float, min_abs: float, ratio: float = 2.0) -> int:
    """1 — заметно чаще, чем обычно, -1 — заметно реже, 0 — примерно так же."""
    if here - usual >= min_abs and here >= usual * ratio:
        return 1
    if usual - here >= min_abs and here * ratio <= usual:
        return -1
    return 0


def person_lines(p: dict, o: dict, kind: str, formal_here: tuple[int, int], formal_usual: tuple[int, int]) -> list[str]:
    """Чем манера в этом чате отличается от обычной. Фразы безличные — подходят и для ИИ, и для экрана."""
    lines: list[str] = []
    cmp = bool(o.get("n", 0) >= COMPARE_MIN)
    other = "в других чатах"
    if cmp:
        if p["med_len"] <= o["med_len"] * 0.7 and o["med_len"] - p["med_len"] >= 4:
            lines.append(f"Короче, чем обычно: около {_chars(p['med_len'])} ({other} — {o['med_len']}).")
        elif p["med_len"] >= o["med_len"] * 1.4 and p["med_len"] - o["med_len"] >= 6:
            lines.append(f"Длиннее, чем обычно: около {_chars(p['med_len'])} ({other} — {o['med_len']}).")
        else:
            lines.append(f"Длина как обычно: около {_chars(p['med_len'])}.")
        d = p["burst_multi"] - o["burst_multi"]
        if d >= 0.15:
            lines.append(f"Чаще несколькими сообщениями подряд: {_pct(p['burst_multi'])} ответов ({other} — {_pct(o['burst_multi'])}).")
        elif d <= -0.15:
            lines.append(f"Реже несколькими сообщениями подряд: {_pct(p['burst_multi'])} ответов ({other} — {_pct(o['burst_multi'])}).")
        if o["mat"] >= 0.03 and p["mat"] * 2.5 <= o["mat"]:
            lines.append(("Без мата" if p["mat"] < 0.005 else f"Почти без мата: {_pct(p['mat'])} сообщений")
                         + f" ({other} — {_pct(o['mat'])}).")
        elif p["mat"] >= 0.04 and p["mat"] >= o["mat"] * 2:
            lines.append(f"Мата больше, чем обычно: {_pct(p['mat'])} сообщений ({other} — {_pct(o['mat'])}).")
        c = _more_less(p["emoji"], o["emoji"], 0.05)
        if c > 0:
            lines.append(f"Больше эмодзи: {_pct(p['emoji'])} сообщений ({other} — {_pct(o['emoji'])})"
                         + (f", чаще всего {' '.join(p['top_emoji'][:4])}" if p["top_emoji"] else "") + ".")
        elif c < 0:
            lines.append(f"Почти без эмодзи: {_pct(p['emoji'])} ({other} — {_pct(o['emoji'])}).")
        c = _more_less(p["smile"], o["smile"], 0.07)
        if c:
            lines.append(f"Скобочки «)» — {'чаще' if c > 0 else 'реже'}: {_pct(p['smile'])} ({other} — {_pct(o['smile'])}).")
        c = _more_less(p["laugh"], o["laugh"], 0.05)
        if c:
            forms = f" ({', '.join(p['laugh_forms'][:3])})" if c > 0 and p["laugh_forms"] else ""
            lines.append(f"Смех{forms} — {'чаще' if c > 0 else 'реже'}: {_pct(p['laugh'])} ({other} — {_pct(o['laugh'])}).")
        if p["lower_start"] <= 0.4 and o["lower_start"] >= 0.65:
            lines.append(f"С заглавной буквы ({other} — с маленькой).")
        elif p["lower_start"] >= 0.65 and o["lower_start"] <= 0.4:
            lines.append(f"С маленькой буквы ({other} — с заглавной).")
        d = p["end_period"] - o["end_period"]
        if abs(d) >= 0.2:
            lines.append(f"Точка в конце — {'чаще' if d > 0 else 'реже'}: {_pct(p['end_period'])} ({other} — {_pct(o['end_period'])}).")
        c = _more_less(p["exclaim"], o["exclaim"], 0.08)
        if c:
            lines.append(f"Восклицательные знаки — {'чаще' if c > 0 else 'реже'}: {_pct(p['exclaim'])} ({other} — {_pct(o['exclaim'])}).")
    else:
        lines.append(f"Длина: около {_chars(p['med_len'])}, ≈{str(p['avg_words']).replace('.', ',')} слова.")
        if p["burst_multi"] >= 0.3:
            lines.append(f"Часто несколькими сообщениями подряд: {_pct(p['burst_multi'])} ответов.")
        if p["lower_start"] >= 0.8:
            lines.append("С маленькой буквы.")
        elif p["lower_start"] <= 0.2:
            lines.append("С заглавной буквы.")
        if p["end_period"] >= 0.4:
            lines.append(f"Часто с точкой в конце: {_pct(p['end_period'])}.")
        if p["mat"] >= 0.03:
            lines.append(f"С матом: {_pct(p['mat'])} сообщений.")
        elif p["n"] >= 30:
            lines.append("Без мата.")
        if p["emoji"] >= 0.1:
            lines.append(f"Эмодзи в {_pct(p['emoji'])} сообщений" + (f": {' '.join(p['top_emoji'][:4])}" if p["top_emoji"] else "") + ".")
        if p["smile"] >= 0.1:
            lines.append(f"Скобочки «)» — в {_pct(p['smile'])} сообщений.")
        if p["laugh"] >= 0.08:
            lines.append(f"Смех — в {_pct(p['laugh'])} сообщений" + (f": {', '.join(p['laugh_forms'][:3])}" if p["laugh_forms"] else "") + ".")
    if kind == "private":
        f, i = formal_here
        if f + i >= 4 and f / (f + i) >= 0.6:
            lines.append("Обращение на «вы».")
        else:
            fo, io = formal_usual
            if f + i >= 6 and i / (f + i) >= 0.85 and fo + io >= 6 and fo / (fo + io) >= 0.2:
                lines.append("Обращение на «ты».")
    if p.get("top_short"):
        lines.append("Частые короткие ответы здесь: " + ", ".join(f"«{w}»" for w in p["top_short"][:6]) + ".")
    return lines


def their_lines(t: dict) -> list[str]:
    """Как пишет собеседник — короткими фразами."""
    if t.get("texts", 0) < 8:
        return []
    out = []
    med = t["med_len"]
    size = "коротко" if med <= 20 else "длинно" if med >= 80 else "средне"
    out.append(f"Пишет {size}: около {_chars(med)}.")
    if t["lower_start"] >= 0.8:
        out.append("С маленькой буквы.")
    if t["emoji"] >= 0.15:
        out.append(f"Часто с эмодзи: {_pct(t['emoji'])}" + (f", {' '.join(t['top_emoji'][:4])}" if t["top_emoji"] else "") + ".")
    if t["smile"] >= 0.2:
        out.append("Часто ставит «)».")
    if t["laugh"] >= 0.1:
        out.append(f"Часто смеётся: {_pct(t['laugh'])} сообщений.")
    if t["mat"] >= 0.05:
        out.append("Бывает с матом.")
    if t["voice"] >= 0.1:
        out.append(f"Часто присылает голосовые и кружки: {_pct(t['voice'])} сообщений.")
    if t["sticker"] >= 0.1:
        out.append(f"Часто присылает стикеры: {_pct(t['sticker'])} сообщений.")
    if t["question"] >= 0.35:
        out.append("Много спрашивает.")
    f, i = t["formal"], t["informal"]
    if f + i >= 3 and f / (f + i) >= 0.6:
        out.append("Обращается на «вы».")
    return out


def analyze_chat(msgs: list[dict], is_me, title: str, kind: str, usual: dict, usual_words: Counter,
                 usual_formal: tuple[int, int]) -> dict:
    """Всё о переписке с одним собеседником: как ты пишешь здесь, как пишет он, примеры."""
    msgs = sorted((m for m in msgs if m.get("t") is not None), key=lambda m: m["t"])
    pairs, mine, sizes, my_total = make_pairs("chat", title, msgs, is_me)
    p = compute_stats(mine, sizes, 1)
    theirs = [m for m in msgs if not is_me(m)]
    t = their_stats(theirs)
    enough = len(mine) >= MIN_MINE
    here_words = word_counts(mine)
    compared = enough and usual.get("n", 0) >= COMPARE_MIN
    words = distinctive_words(here_words, usual_words) if compared else []
    words_kind = "distinct"
    if not words:
        words, words_kind = (p.get("top_words") or [])[:10], "top"
    doc_ids = [i for i, x in enumerate(pairs) if x["ctx"] and not x["ctx"][-1]["me"]]
    # Что писал собеседник — чтобы в споре можно было поймать его на слове
    their_docs = [{"t": m["t"], "who": m.get("from") or "", "text": _short(m["text"], 300)}
                  for m in theirs if len((m.get("text") or "").strip()) >= 12 and not m.get("fwd")]
    return {
        "mine": len(mine), "my_total": my_total, "count": len(msgs),
        "since": msgs[0]["t"] if msgs else 0, "until": msgs[-1]["t"] if msgs else 0,
        "enough": enough, "compared": compared,
        "stats": p, "their": t,
        "lines": person_lines(p, usual, kind, formal_counts(mine), usual_formal) if enough else [],
        "their_lines": their_lines(t) if kind == "private" else [],
        "words": words, "words_kind": words_kind,
        "pairs": pairs, "doc_ids": doc_ids,
        "index": Index([pairs[i]["ctx"][-1]["text"] for i in doc_ids]),
        "their_docs": their_docs, "their_index": Index([d["text"] for d in their_docs]),
    }


def their_quotes(pm: dict, query: str, k: int = 6, before: float | None = None) -> list[dict]:
    """Что собеседник раньше писал на ту же тему — для «поймать на слове»."""
    docs = pm.get("their_docs") or []
    if not docs or not query.strip():
        return []
    out = []
    for d, score in pm["their_index"].search(query, top=60):
        if score < 0.08:
            break
        doc = docs[d]
        if before is not None and doc["t"] >= before:
            continue
        out.append(doc)
        if len(out) >= k:
            break
    out.sort(key=lambda x: x["t"])
    return out


def person_examples(pm: dict, query: str, k: int = 8, before: float | None = None) -> list[dict]:
    """Примеры твоих ответов именно этому человеку: похожие на текущую ситуацию и самые свежие."""
    pairs = pm.get("pairs") or []
    if not pairs:
        return []
    ok = [before is None or p["t"] < before for p in pairs]
    chosen: list[int] = []
    if query.strip() and pm.get("doc_ids"):
        for d, score in pm["index"].search(query, top=60):
            if score < 0.06:
                break
            i = pm["doc_ids"][d]
            if ok[i] and i not in chosen:
                chosen.append(i)
            if len(chosen) >= max(1, k - 3):
                break
    for i in sorted(range(len(pairs)), key=lambda i: -pairs[i]["t"]):
        if len(chosen) >= k:
            break
        if ok[i] and pairs[i]["ctx"] and i not in chosen:
            chosen.append(i)
    seen, out = set(), []
    for i in sorted(chosen, key=lambda i: pairs[i]["t"]):
        key = " ".join(pairs[i]["reply"]).lower()[:60]
        if key not in seen:
            seen.add(key)
            out.append(pairs[i])
    return out


# --------------------------------------------------------------------------
# Модель стиля
# --------------------------------------------------------------------------

@dataclass
class _State:
    pairs: list = field(default_factory=list)
    stats: dict = field(default_factory=lambda: {"n": 0})
    doc_ids: list = field(default_factory=list)
    index: Index = field(default_factory=lambda: Index([]))
    anchors: list = field(default_factory=list)
    counts: dict = field(default_factory=dict)  # id источника → (всего, твоих)
    words: Counter = field(default_factory=Counter)  # твои слова по всем чатам
    formal: tuple = (0, 0)  # твоих сообщений на «вы» и на «ты»
    mine_src: dict = field(default_factory=dict)  # id источника → (твои тексты, размеры серий)


class StyleModel:
    ANCHORS = 60

    def __init__(self) -> None:
        self.src_dir = data_path("style", "sources", "_").parent
        self.owner_file = data_path("style", "owner.json")
        self.profile_file = data_path("style", "profile.md")
        self.version = 0
        self.state = _State()
        self._lock = threading.Lock()
        self.reload()

    def reload(self) -> None:
        """(Пере)читывает стиль с диска — при запуске и после загрузки из файла."""
        owner = load_json(self.owner_file, {"fids": [], "names": []})
        self.owner = owner if isinstance(owner, dict) else {"fids": [], "names": []}
        try:
            self.profile = self.profile_file.read_text(encoding="utf-8")
        except OSError:
            self.profile = ""
        sources: dict[str, dict] = {}
        for f in sorted(self.src_dir.glob("*.json")):
            src = load_json(f, None)
            if isinstance(src, dict) and src.get("id") and isinstance(src.get("messages"), list):
                sources[src["id"]] = src
        self.sources = sources
        self.build()

    # ---- кто из авторов — ты ----

    def is_me(self, m: dict) -> bool:
        if "me" in m:
            return bool(m["me"])
        fids, names = self.owner.get("fids", []), self.owner.get("names", [])
        fid = m.get("fid")
        if fid and fids:
            return fid in fids
        return bool(names) and m.get("from") in names

    def owner_known(self) -> bool:
        return bool(self.owner.get("fids") or self.owner.get("names"))

    def needs_owner(self) -> bool:
        exported = [s for s in list(self.sources.values()) if s.get("origin") == "export"]
        if not exported:
            return False
        return not any(self.state.counts.get(s["id"], (0, 0))[1] for s in exported)

    def authors(self) -> list[dict]:
        stat: dict[str, dict] = {}
        for s in list(self.sources.values()):
            if s.get("origin") != "export":
                continue
            for m in s["messages"]:
                key = m.get("fid") or m.get("from") or "?"
                a = stat.setdefault(key, {"key": key, "name": m.get("from") or "?", "fid": m.get("fid", ""),
                                          "count": 0, "chats": set()})
                a["count"] += 1
                a["chats"].add(s["id"])
        out = sorted(stat.values(), key=lambda a: (-len(a["chats"]), -a["count"]))[:20]
        return [{**a, "chats": len(a["chats"])} for a in out]

    def set_owner_key(self, key: str) -> None:
        for a in self.authors():
            if a["key"] == key:
                self.set_owner([a["fid"]] if a["fid"] else [], [a["name"]])
                return
        raise UserError("Не нашёл такого автора в загруженных переписках")

    def set_owner(self, fids: list[str], names: list[str]) -> None:
        self.owner = {"fids": [f for f in fids if f], "names": [n for n in names if n]}
        save_json(self.owner_file, self.owner)
        self.build()

    def guess_owner(self, me: dict | None = None, hint: dict | None = None) -> bool:
        """Пытается сам понять, кто ты в загруженных переписках."""
        if self.owner_known() and not self.needs_owner():
            return True
        if hint and hint.get("fid"):
            self.set_owner([hint["fid"]], [hint.get("name", "")])
            return True
        authors = self.authors()
        if me:
            fid = f"user{me['id']}"
            if any(a["fid"] == fid for a in authors):
                self.set_owner([fid], [me.get("name", "")])
                return True
            named = [a for a in authors if a["name"] == me.get("name")]
            if len(named) == 1:
                self.set_owner([], [named[0]["name"]])
                return True
        n_exports = sum(1 for s in list(self.sources.values()) if s.get("origin") == "export")
        everywhere = [a for a in authors if a["chats"] == n_exports]
        if n_exports >= 2 and len(everywhere) == 1:
            a = everywhere[0]
            self.set_owner([a["fid"]] if a["fid"] else [], [a["name"]])
            return True
        return False

    # ---- источники ----

    def add_sources(self, sources: list[dict], rebuild: bool = True) -> None:
        for src in sources:
            save_json(self.src_dir / f"{src['id']}.json", src)
            self.sources[src["id"]] = src
        if rebuild:
            self.build()

    def remove_source(self, sid: str) -> None:
        self.sources.pop(sid, None)
        try:
            (self.src_dir / f"{sid}.json").unlink()
        except OSError:
            pass
        self.build()

    def set_profile(self, text: str) -> None:
        self.profile = (text or "").strip()
        atomic_write_text(self.profile_file, self.profile)  # портрет — главное, обрывок вместо него не годится
        self.version += 1

    # ---- сборка корпуса ----

    def build(self) -> None:
        with self._lock:
            pairs, mine, sizes, chats, counts, mine_src = [], [], [], set(), {}, {}
            for sid, src in list(self.sources.items()):
                msgs = src.get("messages") or []
                p, m, sz, my_total = make_pairs(sid, src.get("title", ""), msgs, self.is_me)
                if m:
                    chats.add(sid)
                    mine_src[sid] = (m, sz)
                pairs.extend(p)
                mine.extend(m)
                sizes.extend(sz)
                counts[sid] = (len(msgs), my_total)
            doc_ids = [i for i, p in enumerate(pairs) if p["ctx"] and not p["ctx"][-1]["me"]]
            st = _State(pairs=pairs, stats=compute_stats(mine, sizes, len(chats)), doc_ids=doc_ids,
                        index=Index([pairs[i]["ctx"][-1]["text"] for i in doc_ids]), counts=counts,
                        words=word_counts(mine), formal=formal_counts(mine), mine_src=mine_src)
            st.anchors = self._pick_anchors(st, self.ANCHORS)
            self.state = st
            self.version += 1

    # ---- переписка с одним человеком ----

    @staticmethod
    def _sid(prefix: str, base: str) -> str:
        return prefix + hashlib.sha1(base.encode("utf-8")).hexdigest()[:12]

    def chat_sources(self, key: str) -> list[dict]:
        """Выученные переписки с этим чатом (из Telegram или из экспорта)."""
        key = str(key)
        if key.startswith("src:"):
            s = self.sources.get(key[4:])
            return [s] if s else []
        bare = key[4:] if key.startswith("-100") else key.lstrip("-")
        ids = {self._sid("tg-", f"tg|{key}"), self._sid("tg-", f"demo|{key}"), self._sid("exp-", f"chat|{bare}")}
        return [s for s in list(self.sources.values())
                if s.get("peer") == key or (not s.get("peer") and s["id"] in ids)]

    def backfill_peers(self, chat_ids: list[str]) -> int:
        """Старые выученные переписки не знали id чата — узнаём его по списку чатов из Telegram."""
        legacy = {s["id"]: s for s in list(self.sources.values()) if not s.get("peer")}
        if not legacy:
            return 0
        n = 0
        for cid in chat_ids:
            cid = str(cid)
            bare = cid[4:] if cid.startswith("-100") else cid.lstrip("-")
            for sid in (self._sid("tg-", f"tg|{cid}"), self._sid("exp-", f"chat|{bare}")):
                src = legacy.pop(sid, None)
                if src is not None:
                    src["peer"] = cid
                    try:
                        save_json(self.src_dir / f"{sid}.json", src)
                    except OSError:
                        pass
                    n += 1
        return n

    def others(self, exclude: set) -> tuple[dict, Counter, tuple]:
        """Твоя манера во всех чатах, кроме указанных, — чтобы сравнить с ней один чат."""
        st = self.state
        if not exclude or not any(sid in st.mine_src for sid in exclude):
            return st.stats, st.words, st.formal
        texts, sizes, n = [], [], 0
        for sid, (t, sz) in st.mine_src.items():
            if sid in exclude:
                continue
            texts.extend(t)
            sizes.extend(sz)
            n += 1
        return compute_stats(texts, sizes, n), word_counts(texts), formal_counts(texts)

    @staticmethod
    def _pick_anchors(st: _State, n: int) -> list[int]:
        rng = random.Random(1337)
        by_chat: dict[str, list[int]] = defaultdict(list)
        for i in st.doc_ids:
            if sum(len(r) for r in st.pairs[i]["reply"]) <= 280:
                by_chat[st.pairs[i]["src"]].append(i)
        pools = []
        for ids in by_chat.values():
            ids.sort(key=lambda i: -st.pairs[i]["t"])
            recent = ids[:300]
            rng.shuffle(recent)
            pools.append(recent)
        pools.sort(key=len, reverse=True)
        out: list[int] = []
        while len(out) < n and any(pools):
            for p in pools:
                if p and len(out) < n:
                    out.append(p.pop())
        out.sort(key=lambda i: st.pairs[i]["t"])
        return out

    # ---- то, что нужно мозгу ----

    @property
    def stats(self) -> dict:
        return self.state.stats

    @property
    def pairs(self) -> list[dict]:
        return self.state.pairs

    def anchors_text(self) -> str:
        st = self.state
        return format_pairs([st.pairs[i] for i in st.anchors], max_ctx=2, with_chat=True)

    def similar(self, query: str, chat_title: str = "", k: int = 12, exclude: set | None = None) -> list[dict]:
        st = self.state
        if not st.doc_ids or not query.strip():
            return []
        anchors = set(st.anchors)
        exclude = exclude or set()
        scored = []
        for d, score in st.index.search(query):
            pi = st.doc_ids[d]
            if pi in anchors or st.pairs[pi]["src"] in exclude:
                continue
            if chat_title and st.pairs[pi]["chat"] == chat_title:
                score *= 1.3
            scored.append((score, pi))
        scored.sort(key=lambda x: -x[0])
        out, seen = [], set()
        for score, pi in scored:
            p = st.pairs[pi]
            key = " ".join(p["reply"]).lower()[:60]
            if key in seen:
                continue
            seen.add(key)
            out.append(p)
            if len(out) >= k:
                break
        return out

    def profile_sample(self, max_chars: int = 36000) -> str:
        st = self.state
        rng = random.Random(7)
        by_chat: dict[str, list[int]] = defaultdict(list)
        for i, p in enumerate(st.pairs):
            by_chat[p["src"]].append(i)
        pools = []
        for ids in by_chat.values():
            ids.sort(key=lambda i: -st.pairs[i]["t"])
            ids = ids[:600]
            rng.shuffle(ids)
            pools.append(ids)
        out, total, full = [], 0, False
        while any(pools) and not full:
            for p in pools:
                if not p:
                    continue
                text = format_pairs([st.pairs[p.pop()]], max_ctx=1, with_chat=False)
                if total + len(text) > max_chars:
                    full = True
                    break
                out.append(text)
                total += len(text) + 2
        return "\n\n".join(out)

    def summary(self) -> dict:
        st = self.state
        sources = []
        for s in list(self.sources.values()):
            total, mine = st.counts.get(s["id"], (len(s.get("messages", [])), 0))
            sources.append({"id": s["id"], "title": s.get("title", ""), "kind": s.get("kind", ""),
                            "origin": s.get("origin", ""), "count": total, "mine": mine,
                            "imported": s.get("imported", 0), "peer": s.get("peer", "")})
        sources.sort(key=lambda x: -x["mine"])
        needs = self.needs_owner()
        return {"sources": sources, "pairs": len(st.pairs), "stats": st.stats,
                "stats_text": stats_text(st.stats), "profile": self.profile, "owner": self.owner,
                "needs_owner": needs, "authors": self.authors() if needs else []}
