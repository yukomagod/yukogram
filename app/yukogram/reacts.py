"""Реакции и стикеры в ответах Yukogram.

Реакция — одна эмодзи на последнее сообщение собеседника (как ты ставишь 😂 или 👍 вместо ответа).
Стикер — отдельным сообщением «[стикер 😂]»: Yukogram отправляет твой же стикер с этим эмодзи (тот, который ты
сам отправлял, — так он точно из твоих наборов). Чужих стикеров и выдуманных эмодзи не бывает: неизвестное
просто выбрасывается.
"""
from __future__ import annotations

import re

# Обычные реакции Telegram (без Premium). Грубые (🖕) — не предлагаем.
REACTIONS = ("👍 👎 ❤ 🔥 🥰 👏 😁 🤔 🤯 😱 🤬 😢 🎉 🤩 🤮 💩 🙏 👌 🕊 🤡 🥱 🥴 😍 🐳 ❤‍🔥 🌚 🌭 💯 🤣 ⚡ 🍌 🏆 "
             "💔 🤨 😐 🍓 🍾 💋 😈 😴 😭 🤓 👻 👨‍💻 👀 🎃 🙈 😇 😨 🤝 ✍ 🤗 🫡 🎅 🎄 ☃ 💅 🤪 🗿 🆒 💘 🙉 🦄 😘 "
             "💊 🙊 😎 👾 🤷‍♂ 🤷 🤷‍♀ 😡").split()

STICKER_RE = re.compile(r"^\[\s*(?:стикер|sticker)\s*([^\]]*?)\s*\]$", re.IGNORECASE)


def norm(emoji: str) -> str:
    """Эмодзи без «вариантного» знака (❤️ → ❤): так Telegram и сравнивает реакции."""
    return (emoji or "").replace("️", "").strip()


REACTION_SET = {norm(r) for r in REACTIONS}


def reaction_ok(emoji: str) -> str:
    """Допустимая реакция (нормализованная) или ''."""
    e = norm(emoji)
    return e if e in REACTION_SET else ""


def sticker_emoji(text: str) -> str | None:
    """«[стикер 😂]» → «😂»; не стикер — None."""
    m = STICKER_RE.match((text or "").strip())
    return norm(m.group(1)) if m else None


def sticker_token(emoji: str) -> str:
    return f"[стикер {norm(emoji)}]"
