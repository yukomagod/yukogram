"""Запросы к ИИ: Claude по подписке (через Claude Code), Claude API по ключу или OpenAI-совместимый сервис.

Используется только стандартная библиотека Python (urllib, subprocess), запросы идут в отдельном потоке.
"""
from __future__ import annotations

import asyncio
import json
import os
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request

from . import claude_code
from .config import DATA_DIR, UserError

ANTHROPIC_URL = (os.environ.get("YUKOGRAM_ANTHROPIC_URL") or os.environ.get("DVOINIK_ANTHROPIC_URL")
                 or "https://api.anthropic.com").rstrip("/")
ANTHROPIC_VERSION = "2023-06-01"

CLAUDE_MODELS = [
    {"id": "claude-haiku-5-5", "name": "Claude Haiku 5.5", "note": "быстро и дёшево, доли цента за ответ"},
    {"id": "claude-sonnet-5-5", "name": "Claude Sonnet 5.5", "note": "тоньше чувствует стиль, 1–2 цента за ответ"},
    {"id": "claude-opus-5-5", "name": "Claude Opus 5.5", "note": "максимум качества, несколько центов за ответ"},
]

# Подмена ИИ для демо-режима (см. demo.py)
FAKE = None


class LLMError(UserError):
    """Ошибка ИИ. kind: service — ИИ недоступен (сеть, лимиты, перегрузка); auth — нет входа (Claude Code
    вышел из аккаунта, ключ не подходит): само не пройдёт;
    format — ответ не разобрался; refusal — модель отказалась отвечать."""

    def __init__(self, message: str = "", kind: str = "service") -> None:
        super().__init__(message)
        self.kind = kind


# Уровень усилий: чем выше, тем дольше модель думает перед ответом
EFFORTS = ("auto", "low", "medium", "high", "xhigh", "max")
# лимит токенов на ответ (вместе с размышлениями) и время ожидания, сек
_BUDGET = {
    "reply": {"auto": (16000, 300), "low": (4000, 120), "medium": (8000, 180), "high": (16000, 300),
              "xhigh": (32000, 600), "max": (32000, 600)},
    "profile": {"auto": (32000, 600), "low": (12000, 300), "medium": (16000, 400), "high": (32000, 600),
                "xhigh": (48000, 900), "max": (64000, 900)},
    # ответ — один короткий JSON, думать подолгу незачем
    "scam": {"auto": (1500, 40), "low": (1500, 40), "medium": (2500, 60), "high": (4000, 90),
             "xhigh": (6000, 120), "max": (6000, 120)},
}
# пары (модель, уровень), которые модель не приняла, — больше их не отправляем
_bad_effort: set[tuple[str, str]] = set()


def pick_effort(settings, purpose: str, override: str | None = None) -> str:
    if purpose == "scam":
        level = override or "low"
    else:
        level = override or (settings["effort"] if purpose == "reply" else settings["profile_effort"])
    return level if level in EFFORTS else "low"


def _ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    # плюс корни из certifi (идёт в app/lib): Windows кладёт корневой сертификат в своё хранилище, только когда он
    # ей понадобился, а Python видит лишь уже положенные — так не открывался urlhaus-api.abuse.ch (SwissSign)
    try:
        import certifi
        ctx.load_verify_locations(certifi.where())
    except Exception:
        pass
    return ctx


_ctx_made: ssl.SSLContext | None = None
_ctx_lock = threading.Lock()


def _ctx() -> ssl.SSLContext:
    """Контекст TLS — при первом запросе, а не при запуске: корни certifi читаются полсекунды, окно их не ждёт."""
    global _ctx_made
    if _ctx_made is None:
        with _ctx_lock:
            if _ctx_made is None:
                _ctx_made = _ssl_context()
    return _ctx_made


def __getattr__(name: str):
    if name == "_CTX":  # `from .llm import _CTX` (проверка файлов, базы, лимиты, распознавание речи) — как раньше
        return _ctx()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# Кому сообщать заголовки ответов сервиса ИИ (там остаток запросов и токенов): функция(провайдер, заголовки)
on_headers = None


def _report(provider: str | None, headers) -> None:
    if provider and on_headers is not None and headers is not None:
        try:
            on_headers(provider, dict(headers.items()))
        except Exception:  # лимиты — только для показа, ответу мешать не должны
            pass


def _request(url: str, headers: dict, body: dict | None = None, timeout: int = 120,
             provider: str | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ctx()) as resp:
            _report(provider, resp.headers)
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        _report(provider, e.headers)
        raw = e.read().decode("utf-8", "replace")
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = {"error": {"message": raw[:300]}}
        return e.code, payload if isinstance(payload, dict) else {"error": {"message": str(payload)[:300]}}
    except urllib.error.URLError as e:
        reason = getattr(e, "reason", e)
        if "CERTIFICATE_VERIFY_FAILED" in str(reason):
            raise LLMError("Не удалось проверить сертификат сервера ИИ. На macOS запусти "
                           "«Install Certificates.command» из папки Python.")
        raise LLMError(f"Нет связи с ИИ ({reason}). Проверь интернет.")
    except (TimeoutError, socket.timeout):
        raise LLMError("ИИ слишком долго не отвечал — попробуй ещё раз")
    except ValueError:
        raise LLMError("Сервер ИИ прислал непонятный ответ")


def _err_msg(data: dict) -> str:
    err = data.get("error") if isinstance(data, dict) else None
    if isinstance(err, dict):
        return str(err.get("message") or err.get("type") or "")
    return str(err or data)[:300]


def _friendly(status: int, msg: str, who: str) -> str:
    low = msg.lower()
    if status == 401:
        return f"Ключ {who} не подходит — проверь его в настройках"
    if "credit balance" in low or "billing" in low or status == 402:
        return "На балансе Claude API закончились деньги — пополни на platform.claude.com в разделе Billing"
    if status == 404 or "model" in low and "not" in low and "found" in low:
        return f"Модель не найдена — выбери другую в настройках ({msg[:120]})"
    if status == 403:
        return f"Нет доступа: {msg[:200]}"
    if status == 429:
        return "Слишком много запросов к ИИ — подожди минуту"
    if status in (500, 502, 503, 529):
        return "ИИ сейчас перегружен — попробуй чуть позже"
    return f"Ошибка ИИ ({status}): {msg[:300]}"


def claude_content(user: str, images: list[dict] | None):
    """Сообщение для Claude: сначала фото (у каждого — подпись, чьё и когда), потом текст запроса.

    images — [{"mime", "data" (base64), "label"}]. Без фото — просто строка, как раньше."""
    if not images:
        return user
    blocks: list[dict] = []
    for im in images:
        blocks.append({"type": "text", "text": im["label"]})
        blocks.append({"type": "image", "source": {"type": "base64", "media_type": im["mime"], "data": im["data"]}})
    blocks.append({"type": "text", "text": user})
    return blocks


def _anthropic_sync(key: str, model: str, system: str, user: str, max_tokens: int, effort: str | None,
                    timeout: int = 120, images: list[dict] | None = None) -> tuple[str, dict, str | None]:
    headers = {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION, "content-type": "application/json"}
    body = {
        "model": model,
        "max_tokens": max_tokens,
        # Длинная неизменная часть (твой стиль) кэшируется — повторные запросы дешевле
        "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": claude_content(user, images)}],
    }
    use_effort = bool(effort) and (model, effort) not in _bad_effort
    for attempt in range(4):
        if use_effort:
            body["output_config"] = {"effort": effort}
        else:
            body.pop("output_config", None)
        status, data = _request(f"{ANTHROPIC_URL}/v1/messages", headers, body, timeout, provider="anthropic")
        if status == 200:
            if data.get("stop_reason") == "refusal":
                raise LLMError("ИИ отказался отвечать на это сообщение — тут лучше ответить самому", kind="refusal")
            text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
            if not text.strip():
                if data.get("stop_reason") == "max_tokens":
                    raise LLMError("ИИ не уложился в лимит ответа — попробуй ещё раз", kind="format")
                raise LLMError("ИИ вернул пустой ответ — попробуй ещё раз", kind="format")
            return text, data.get("usage") or {}, (effort if use_effort else None)
        msg = _err_msg(data)
        if status == 400 and use_effort and ("effort" in msg or "output_config" in msg):
            _bad_effort.add((model, effort))  # этот уровень модель не поддерживает — берём её обычный
            use_effort = False
            continue
        if status in (429, 500, 502, 503, 529) and attempt < 2:
            time.sleep(2 + attempt * 3)
            continue
        raise LLMError(_friendly(status, msg, "Claude"), kind="auth" if status == 401 else "service")
    raise LLMError("ИИ сейчас перегружен — попробуй чуть позже")


# У OpenAI-совместимых сервисов уровни называются чуть иначе
_OPENAI_EFFORT = {"low": "low", "medium": "medium", "high": "high", "xhigh": "high", "max": "high"}


def _openai_content(user: str, images: list[dict] | None):
    if not images:
        return user
    parts: list[dict] = []
    for im in images:
        parts.append({"type": "text", "text": im["label"]})
        parts.append({"type": "image_url", "image_url": {"url": f"data:{im['mime']};base64,{im['data']}"}})
    parts.append({"type": "text", "text": user})
    return parts


def _openai_sync(base: str, key: str, model: str, system: str, user: str, max_tokens: int, timeout: int = 120,
                 effort: str | None = None, images: list[dict] | None = None) -> tuple[str, dict, str | None]:
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    body = {"model": model, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": _openai_content(user, images)}]}
    if effort in _OPENAI_EFFORT and (model, effort) not in _bad_effort:
        body["reasoning_effort"] = _OPENAI_EFFORT[effort]
    for attempt in range(5):
        status, data = _request(base.rstrip("/") + "/chat/completions", headers, body, timeout, provider="openai")
        if status == 200:
            try:
                text = data["choices"][0]["message"]["content"] or ""
            except (KeyError, IndexError, TypeError):
                raise LLMError("Сервис ИИ вернул непонятный ответ")
            if isinstance(text, list):
                text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
            if not text.strip():
                raise LLMError("ИИ вернул пустой ответ — попробуй ещё раз")
            return text, data.get("usage") or {}, (effort if "reasoning_effort" in body else None)
        msg = _err_msg(data)
        if status == 400 and "reasoning_effort" in body and ("reasoning" in msg or "effort" in msg):
            _bad_effort.add((model, effort))  # модель не умеет «рассуждать» — отправляем без уровня
            body.pop("reasoning_effort")
            continue
        if status == 400 and "max_tokens" in msg and "max_tokens" in body:
            body["max_completion_tokens"] = body.pop("max_tokens")
            continue
        if status in (429, 500, 502, 503) and attempt < 2:
            time.sleep(2 + attempt * 3)
            continue
        raise LLMError(_friendly(status, msg, "сервиса ИИ"), kind="auth" if status == 401 else "service")
    raise LLMError("Сервис ИИ сейчас не отвечает — попробуй позже")


def is_configured(settings) -> bool:
    if settings["llm_provider"] == "openai":
        return bool(settings["openai_base"] and settings["openai_model"])
    if settings["llm_provider"] == "claude_code":
        return claude_code.find_binary(settings["claude_path"]) is not None
    return bool(settings["anthropic_key"])


_cc_slots: asyncio.Semaphore | None = None


async def _claude_code(settings, system: str, user: str, purpose: str,
                       effort: str, images: list[dict] | None = None) -> tuple[str, dict, str, str | None]:
    global _cc_slots
    binary = claude_code.find_binary(settings["claude_path"])
    if not binary:
        raise LLMError(claude_code.NOT_INSTALLED)
    if purpose == "reply":
        model = settings["cc_model"]
    else:
        model = settings["cc_profile_model"] or settings["cc_model"]
    timeout = _BUDGET[purpose][effort][1] + 60  # плюс запуск самой программы
    if _cc_slots is None:
        # Claude Code — по одному: два процесса, которые одновременно продлевают вход в аккаунт,
        # могут его сломать (Claude Code тогда выходит из аккаунта сам)
        _cc_slots = asyncio.Semaphore(1)
    cancel = threading.Event()
    async with _cc_slots:
        try:
            text, usage, used = await asyncio.to_thread(
                claude_code.complete_sync, binary, DATA_DIR / "claude-code", system, user, model,
                None if effort == "auto" else effort, timeout, cancel, images)
        except asyncio.CancelledError:
            cancel.set()  # ответ больше не нужен (сменили режим, пришло новое сообщение) — Claude Code закрываем
            raise
        except claude_code.ClaudeCodeError as e:
            # Вышел из аккаунта — это не «ИИ перегружен»: само не пройдёт, нужно войти заново
            raise LLMError(str(e), kind="auth" if str(e) == claude_code.NOT_LOGGED_IN else "service")
    return text, usage, f"подписка/{model}", used


async def warm_up(settings, system: str) -> bool:
    """Пришло сообщение — запускаем Claude Code заранее под ответ, пока Yukogram ждёт, допишет ли собеседник.

    Только когда другой запрос к Claude Code не идёт (рядом с ним заранее запущенный процесс не держим)."""
    if settings["llm_provider"] != "claude_code" or FAKE is not None and not is_configured(settings):
        return False
    if _cc_slots is not None and _cc_slots.locked():
        return False
    binary = claude_code.find_binary(settings["claude_path"])
    if not binary:
        return False
    level = pick_effort(settings, "reply")
    try:
        ok = await asyncio.to_thread(claude_code.warm_up, binary, DATA_DIR / "claude-code", system,
                                     settings["cc_model"], None if level == "auto" else level)
    except claude_code.ClaudeCodeError:
        return False
    if ok:  # если ответ так и не понадобится — процесс не висит дольше, чем нужно
        asyncio.get_running_loop().call_later(claude_code.WARM_TTL + 5, _reap_warm)
    return ok


def _reap_warm() -> None:
    asyncio.ensure_future(asyncio.to_thread(claude_code.drop_warm, True))


async def complete(settings, system: str, user: str, purpose: str = "reply",
                   effort: str | None = None, images: list[dict] | None = None) -> tuple[str, dict, str, str | None]:
    """Возвращает (текст ответа, расход токенов, модель, уровень усилий, который реально применился).

    effort — разовая замена уровня из настроек (например, в «Проверке»); None — как в настройках.
    images — фото для ИИ: [{"mime", "data" (base64), "label"}], уходят перед текстом запроса.
    """
    level = pick_effort(settings, purpose, effort)
    if FAKE is not None and not is_configured(settings):
        text, usage, model = await FAKE(system, user, purpose, images)
        return text, usage, model, None if level == "auto" else level
    if settings["llm_provider"] == "claude_code":
        return await _claude_code(settings, system, user, purpose, level, images)
    max_tokens, timeout = _BUDGET[purpose][level]
    send = None if level == "auto" else level
    if settings["llm_provider"] == "openai":
        base, model = settings["openai_base"], settings["openai_model"]
        if not base or not model:
            raise LLMError("Укажи адрес сервиса и модель ИИ в настройках")
        text, usage, used = await asyncio.to_thread(_openai_sync, base, settings["openai_key"], model, system, user,
                                                    min(max_tokens, 8000 if purpose == "reply" else 16000),
                                                    timeout, send, images)
        return text, usage, model, used
    key = settings["anthropic_key"]
    if not key:
        raise LLMError("Добавь ключ Claude API в настройках")
    model = settings["model"] if purpose == "reply" else (settings["profile_model"] or settings["model"])
    text, usage, used = await asyncio.to_thread(_anthropic_sync, key, model, system, user, max_tokens, send, timeout,
                                                images)
    return text, usage, model, used


async def probe_limits(settings) -> None:
    """По кнопке «Проверить сейчас»: крошечный запрос, чтобы узнать свежие лимиты.
    Подписка — самой лёгкой моделью Claude Code; API — тем же запросом, что и проверка ключа."""
    prov = settings["llm_provider"]
    if FAKE is not None and not is_configured(settings):
        return
    if prov == "claude_code":
        global _cc_slots
        binary = claude_code.find_binary(settings["claude_path"])
        if not binary:
            raise LLMError(claude_code.NOT_INSTALLED)
        if _cc_slots is None:
            _cc_slots = asyncio.Semaphore(1)
        async with _cc_slots:
            try:
                await asyncio.to_thread(claude_code.complete_sync, binary, DATA_DIR / "claude-code",
                                        "Ты отвечаешь одним словом.", "Ответь словом «ок».", "haiku", None, 90)
            except claude_code.ClaudeCodeError as e:
                raise LLMError(str(e))
        return
    if prov == "openai":
        base = settings["openai_base"]
        if not base or not settings["openai_model"]:
            raise LLMError("Укажи адрес сервиса и модель ИИ в настройках")
        await asyncio.to_thread(_openai_sync, base, settings["openai_key"], settings["openai_model"],
                                "Ты отвечаешь одним словом.", "Ответь словом «ок».", 16, 60)
        return
    if not settings["anthropic_key"]:
        raise LLMError("Добавь ключ Claude API в настройках")
    await asyncio.to_thread(_anthropic_sync, settings["anthropic_key"], settings["model"],
                            "Ты отвечаешь одним словом.", "Ответь словом «ок».", 16, None, 60)


async def check(settings) -> dict:
    """Проверяет ключ (или вход в Claude Code) и возвращает список доступных моделей."""
    if settings["llm_provider"] == "claude_code":
        st = await asyncio.to_thread(claude_code.status_sync, settings["claude_path"])
        if not st["found"]:
            raise LLMError(claude_code.NOT_INSTALLED)
        if st["logged_in"] is False:
            raise LLMError(claude_code.NOT_LOGGED_IN)
        text, _, _, _ = await _claude_code(settings, "Ты отвечаешь одним словом.", "Ответь словом «работает».",
                                           "reply", "low")
        return {"ok": True, "models": [m["id"] for m in claude_code.MODELS], "status": {**st, "logged_in": True},
                "reply": text.strip()[:60]}
    if settings["llm_provider"] == "openai":
        base = settings["openai_base"]
        if not base:
            raise LLMError("Укажи адрес сервиса")
        headers = {"Authorization": f"Bearer {settings['openai_key']}"} if settings["openai_key"] else {}
        status, data = await asyncio.to_thread(_request, base.rstrip("/") + "/models", headers, None, 30)
    else:
        key = settings["anthropic_key"]
        if not key:
            raise LLMError("Сначала вставь ключ")
        headers = {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}
        status, data = await asyncio.to_thread(_request, f"{ANTHROPIC_URL}/v1/models?limit=100", headers, None, 30)
    if status != 200:
        raise LLMError(_friendly(status, _err_msg(data), "Claude" if settings["llm_provider"] != "openai"
                                 else "сервиса ИИ"))
    models = [m.get("id") for m in data.get("data", []) if isinstance(m, dict) and m.get("id")]
    return {"ok": True, "models": models}
