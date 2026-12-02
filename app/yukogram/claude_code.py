"""Claude по подписке: ответы пишет официальный Claude Code, в который ты вошёл своим аккаунтом.

Yukogram запускает программу `claude` в неинтерактивном режиме (`claude -p`), как обычный скрипт.
Ключи и токены Yukogram не видит и не хранит — вход целиком на стороне Claude Code.
Каждый ответ расходует лимиты подписки (5-часовой и недельный), общие с чатами Claude.
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

log = logging.getLogger("yukogram")

MODELS = [
    {"id": "haiku", "name": "Haiku", "note": "быстро и почти не тратит лимиты"},
    {"id": "sonnet", "name": "Sonnet", "note": "тоньше чувствует стиль, лимиты тратит заметнее"},
    {"id": "opus", "name": "Opus", "note": "максимум качества, лимиты уходят быстрее всего"},
]

INSTALL_PS = "irm https://claude.ai/install.ps1 | iex"
INSTALL_SH = "curl -fsSL https://claude.ai/install.sh | bash"

NOT_INSTALLED = ("Claude Code не найден на этом компьютере. Установи его (кнопка в Настройках → ИИ) "
                 "и войди своим аккаунтом Claude.")
NOT_LOGGED_IN = "Claude Code не вошёл в аккаунт. Нажми «Войти в Claude» в Настройках → ИИ."

# Необязательные флаги: если установленная версия Claude Code их не знает — запоминаем и обходимся без них
OPTIONAL_FLAGS = ("--safe-mode", "--no-session-persistence", "--strict-mcp-config", "--disable-slash-commands",
                  "--effort")
_dropped: set[str] = set()
# пары (модель, уровень усилий), которые модель не приняла
_bad_effort: set[tuple[str, str]] = set()


class ClaudeCodeError(Exception):
    pass


class Cancelled(ClaudeCodeError):
    """Ответ больше не нужен — Claude Code остановлен."""


def find_binary(custom: str = "") -> str | None:
    """Ищет программу claude: в PATH и в стандартных местах установки."""
    if custom and Path(custom).is_file():
        return custom
    found = shutil.which("claude")
    if found:
        return found
    home = Path.home()
    candidates = [home / ".local" / "bin" / "claude.exe", home / ".local" / "bin" / "claude"]
    for env, rel in (("APPDATA", ("npm", "claude.cmd")),
                     ("LOCALAPPDATA", ("Microsoft", "WinGet", "Links", "claude.exe"))):
        if os.environ.get(env):
            candidates.append(Path(os.environ[env]).joinpath(*rel))
    candidates += [Path("/opt/homebrew/bin/claude"), Path("/usr/local/bin/claude")]
    for c in candidates:
        if c.is_file():
            return str(c)
    return None


def _env() -> dict:
    env = dict(os.environ)
    # Хотим именно вход по подписке, а не случайно найденный API-ключ
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
              "CLAUDE_CODE_USE_FOUNDRY", "CLAUDECODE"):
        env.pop(k, None)
    return env


def _kill(p: subprocess.Popen) -> None:
    """Останавливает Claude Code вместе с дочерними процессами (claude.cmd запускает node)."""
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, timeout=10,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        p.kill()
    except OSError:
        pass
    try:
        p.communicate(timeout=5)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass


def _spawn(args: list[str], cwd: str | None) -> subprocess.Popen:
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW  # без мелькающего чёрного окна
    try:
        return subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd,
                                env=_env(), **kwargs)
    except FileNotFoundError:
        raise ClaudeCodeError(NOT_INSTALLED)
    except OSError as e:
        raise ClaudeCodeError(f"Не получилось запустить Claude Code: {e}")


# --------------------------------------------------------------------------
# Заранее запущенный Claude Code. Сама программа запускается ~2–3 секунды — ещё до того, как спросит ИИ.
# Когда приходит сообщение, Yukogram запускает её сразу (пока ждёт, допишет ли собеседник), и она ждёт запроса
# во входном потоке (--input-format stream-json). Запрос — и через долю секунды уже идёт к ИИ.
# Такой процесс один, живёт не дольше WARM_TTL и используется ровно один раз.
# --------------------------------------------------------------------------

WARM_TTL = 300
_warm: dict | None = None  # {"args": tuple, "proc": Popen, "t": monotonic}
_warm_lock = threading.Lock()


def _take_warm(args: list[str]) -> subprocess.Popen | None:
    """Готовый процесс ровно с этими параметрами — или None. Неподходящий останавливается: рядом с запросом,
    который идёт другим процессом, заранее запущенный не держим (два процесса могут разойтись во входе)."""
    global _warm
    with _warm_lock:
        w, _warm = _warm, None
    if w is None:
        return None
    p = w["proc"]
    if w["args"] == tuple(args) and p.poll() is None and time.monotonic() - w["t"] < WARM_TTL:
        return p
    _kill(p)
    return None


def warm_up(binary: str, workdir: Path, system: str, model: str, effort: str | None) -> bool:
    """Запускает Claude Code заранее под следующий ответ. True — процесс готов (новый или уже был)."""
    global _warm
    if "stream-input" in _dropped:
        return False  # старый Claude Code: запрос во входном потоке не принимает
    args = _args(binary, _system_file(workdir, system), model, effort, stream=True)[0]
    with _warm_lock:
        w = _warm
        if w and w["args"] == tuple(args) and w["proc"].poll() is None and time.monotonic() - w["t"] < WARM_TTL:
            return True
        _warm = None
    if w:
        _kill(w["proc"])
    p = _spawn(args, str(workdir))
    with _warm_lock:
        old, _warm = _warm, {"args": tuple(args), "proc": p, "t": time.monotonic()}
    if old:
        _kill(old["proc"])
    return True


def drop_warm(stale_only: bool = False) -> None:
    """Останавливает заранее запущенный Claude Code (stale_only — только если он уже слишком долго ждёт)."""
    global _warm
    with _warm_lock:
        w = _warm
        if w is None or (stale_only and time.monotonic() - w["t"] < WARM_TTL and w["proc"].poll() is None):
            return
        _warm = None
    _kill(w["proc"])


def _run(args: list[str], stdin_text: str | None, cwd: str | None, timeout: int,
         cancel: threading.Event | None = None, warm: bool = False) -> tuple[int, str, str]:
    """Запускает claude и ждёт ответа. cancel — флаг «ответ больше не нужен»: процесс останавливается сразу.
    warm — можно взять заранее запущенный процесс с теми же параметрами."""
    p = _take_warm(args) if warm else None
    if p is None:
        p = _spawn(args, cwd)
    deadline = time.monotonic() + timeout
    data: bytes | None = (stdin_text or "").encode("utf-8")
    while True:
        try:
            out, err = p.communicate(input=data, timeout=0.5)
            break
        except subprocess.TimeoutExpired:
            data = None  # запрос уже отдан — при повторе передавать его нельзя
            if cancel is not None and cancel.is_set():
                _kill(p)
                raise Cancelled("Ответ больше не нужен")
            if time.monotonic() > deadline:
                _kill(p)
                raise ClaudeCodeError("Claude Code слишком долго не отвечал — попробуй ещё раз")
        except OSError as e:
            _kill(p)
            raise ClaudeCodeError(f"Не получилось поговорить с Claude Code: {e}")
    return p.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def _parse_json(out: str) -> dict | None:
    out = out.strip()
    if not out:
        return None
    try:
        data = json.loads(out)
        return data if isinstance(data, dict) else None
    except ValueError:
        pass
    for line in reversed(out.splitlines()):  # вдруг перед JSON напечаталось что-то ещё
        line = line.strip()
        if line.startswith("{"):
            try:
                data = json.loads(line)
                if isinstance(data, dict):
                    return data
            except ValueError:
                continue
    return None


def friendly(msg: str) -> str:
    low = msg.lower()
    if any(s in low for s in ("not logged in", "/login", "please log in", "invalid api key", "oauth",
                              "authentication", "unauthorized", "login required")):
        return NOT_LOGGED_IN
    if any(s in low for s in ("usage limit", "limit reached", "hit your limit", "rate limit", "limit will reset",
                              "resets at", "out of extra usage", "weekly limit")):
        return ("Закончился лимит подписки Claude (" + msg.strip()[:160] + "). Он сбросится сам. "
                "Пока можно переключиться на ключ API в Настройках → ИИ.")
    if "model" in low and any(s in low for s in ("not found", "not available", "invalid model", "not supported",
                                                 "does not have access")):
        return "Эта модель недоступна в твоей подписке — выбери другую в Настройках → ИИ."
    if "credit balance" in low:
        return "Claude Code просит пополнить баланс — значит, он вошёл по API-ключу, а не по подписке. Войди заново."
    return "Claude Code: " + (msg.strip()[:300] or "неизвестная ошибка")


def _unknown_flag(text: str) -> str | None:
    m = re.search(r"unknown option '?(--[\w-]+)", text)
    if m:
        return m.group(1)
    return None


def _system_file(workdir: Path, system: str) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)
    name = "system-" + hashlib.sha1(system.encode("utf-8")).hexdigest()[:12] + ".txt"
    path = workdir / name
    if not path.exists():
        path.write_text(system, encoding="utf-8")
        now = time.time()
        for old in workdir.glob("system-*.txt"):  # старые версии промпта (их уже никто не читает)
            try:
                if old.name != name and now - old.stat().st_mtime > 600:
                    old.unlink()
            except OSError:
                pass
    else:
        os.utime(path)
    return path


def stream_message(user: str, images: list[dict]) -> str:
    """Запрос с фото для `claude -p --input-format stream-json`: одна строка JSON с блоками, как в Claude API."""
    content: list[dict] = []
    for im in images:
        content.append({"type": "text", "text": im["label"]})
        content.append({"type": "image", "source": {"type": "base64", "media_type": im["mime"], "data": im["data"]}})
    content.append({"type": "text", "text": user})
    return json.dumps({"type": "user", "message": {"role": "user", "content": content}}, ensure_ascii=False) + "\n"


def parse_stream(out: str) -> dict | None:
    """Итог из потока `--output-format stream-json`: последнее событие с type=result (те же поля, что у json)."""
    result = None
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if isinstance(ev, dict) and ev.get("type") == "result":
            result = ev
    return result


def parse_rate_limit(out: str) -> dict | None:
    """Последнее событие rate_limit_event в потоке: сколько израсходовано из лимитов подписки и когда обнулится."""
    info = None
    for line in out.splitlines():
        if '"rate_limit_event"' not in line:
            continue
        try:
            ev = json.loads(line.strip())
        except ValueError:
            continue
        if isinstance(ev, dict) and ev.get("type") == "rate_limit_event" and isinstance(ev.get("rate_limit_info"), dict):
            info = ev["rate_limit_info"]
    return info


# Кому сообщать свежие лимиты подписки (ставит Yukogram при запуске): функция(rate_limit_info). Зовётся из потока.
on_limits = None


def _report_limits(out: str) -> None:
    info = parse_rate_limit(out)
    if info and on_limits is not None:
        try:
            on_limits(info)
        except Exception:
            log.exception("Лимиты Claude")


STREAM_FLAGS = ("--input-format", "--verbose")


def _args(binary: str, sys_file: Path, model: str, effort: str | None, stream: bool) -> tuple[list[str], bool]:
    """Параметры запуска `claude -p` и применён ли уровень усилий."""
    use_effort = bool(effort) and "--effort" not in _dropped and (model, effort) not in _bad_effort
    args = [binary, "-p"]
    if stream:
        args += ["--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
    else:
        args += ["--output-format", "json"]
    args += ["--model", model, "--max-turns", "1", "--tools", "", "--system-prompt-file", str(sys_file)]
    for flag in OPTIONAL_FLAGS:
        if flag in _dropped:
            continue
        if flag == "--effort":
            if use_effort:
                args += [flag, effort]
        else:
            args.append(flag)
    return args, use_effort


def complete_sync(binary: str, workdir: Path, system: str, user: str, model: str, effort: str | None,
                  timeout: int, cancel: threading.Event | None = None,
                  images: list[dict] | None = None) -> tuple[str, dict, str | None]:
    """Один ответ через `claude -p`. Возвращает (текст, расход токенов, применённый уровень усилий).

    Запрос уходит потоком JSON (--input-format stream-json): так можно передать фото блоками, как в Claude API,
    и взять заранее запущенный процесс (см. warm_up). Совсем старый Claude Code так не умеет — тогда запрос
    уходит обычным текстом, а фото — нет (пишем в журнал)."""
    sys_file = _system_file(workdir, system)
    last_err = ""
    for _ in range(len(OPTIONAL_FLAGS) + 3):
        if cancel is not None and cancel.is_set():
            raise Cancelled("Ответ больше не нужен")
        stream = "stream-input" not in _dropped
        args, use_effort = _args(binary, sys_file, model, effort, stream)
        code, out, err = _run(args, stream_message(user, images or []) if stream else user, str(workdir), timeout,
                              cancel, warm=stream)
        bad = _unknown_flag(err + "\n" + out)
        if stream and bad in STREAM_FLAGS:
            _dropped.add("stream-input")  # старый Claude Code: потоком не принимает — фото не передать
            if images:
                log.warning("Эта версия Claude Code не принимает фото (%s) — Yukogram отвечает без них. "
                            "Обнови Claude Code.", bad)
            continue
        if bad in OPTIONAL_FLAGS and bad not in _dropped:
            _dropped.add(bad)  # старая версия Claude Code не знает этот флаг
            continue
        if stream:
            _report_limits(out)  # и при отказе «лимит исчерпан» — тогда видно, до какого часа
        data = parse_stream(out) if stream else _parse_json(out)
        result = str((data or {}).get("result") or "")
        failed = data is None or data.get("is_error") or data.get("subtype") not in (None, "success")
        if failed:
            last_err = (err or out).strip() if data is None else (result or str(data.get("subtype") or "ошибка"))
            if use_effort and "effort" in last_err.lower():
                _bad_effort.add((model, effort))  # этот уровень модель не поддерживает — берём её обычный
                continue
            raise ClaudeCodeError(friendly(last_err or f"код выхода {code}"))
        if not result.strip():
            raise ClaudeCodeError("Claude Code вернул пустой ответ — попробуй ещё раз")
        return result, data.get("usage") or {}, (effort if use_effort else None)
    raise ClaudeCodeError(friendly(last_err or "не удалось подобрать параметры запуска"))


def _creds_plan(config_dir: str) -> tuple[str, str]:
    """(тип подписки, уровень лимитов) из файла входа Claude Code. Берём ровно эти два поля, остальное
    (в том числе ключи доступа) сразу выбрасываем и нигде не храним. Любая ошибка — просто пусто."""
    try:
        base = Path(config_dir) if config_dir else Path.home() / ".claude"
        with open(base / ".credentials.json", "r", encoding="utf-8") as f:
            oauth = json.load(f).get("claudeAiOauth")
        if not isinstance(oauth, dict):
            return "", ""
        sub, tier = oauth.get("subscriptionType"), oauth.get("rateLimitTier")
        return (sub if isinstance(sub, str) else ""), (tier if isinstance(tier, str) else "")
    except (OSError, ValueError, AttributeError, TypeError):
        return "", ""


def plan_name(sub: str, tier: str = "") -> str:
    """Как назвать подписку по-русски: «Pro», «Max 20×», «Max 5×», «Max», «Team»… Неизвестно — пустая строка."""
    sub, tier = (sub or "").strip().lower(), (tier or "").lower()
    if not sub:
        return ""
    if sub == "max":
        return "Max 20×" if "20x" in tier else "Max 5×" if "5x" in tier else "Max"
    return sub.capitalize()


# ------------------------------------------------------------------ тариф и лимиты прямо от Anthropic
#
# Так их спрашивает и сам Claude Code (разобрано по установленной программе, см. docs): тариф —
# GET /api/oauth/profile (organization.plan_display_name — «Ultra», «Max 20×»…), проценты — GET /api/oauth/usage
# (five_hour, seven_day, … и limits[] с моделями). Ключ доступа берём из файла входа Claude Code и держим только
# в памяти на время запроса: он уходит лишь на api.anthropic.com по HTTPS, нигде не пишется, не логируется и
# не возвращается. Обновлять ключ (/v1/oauth/token) не пытаемся — это разлогинило бы Claude Code.

API_HOST = "https://api.anthropic.com"
OAUTH_BETA = "oauth-2025-04-20"
USAGE_TIMEOUT = 8
USAGE_CACHE = 60            # секунд: чаще Anthropic не спрашиваем
PLAN_CACHE = 3600           # тариф меняется редко
TOKEN_MARGIN = 60           # ключ, которому осталось меньше минуты, считаем просроченным
NOTE_EXPIRED = "вход Claude обновится после следующего ответа ИИ"
NOTE_NO_LOGIN = "нет входа Claude Code — войди в Настройках → ИИ"
NOTE_DOWN = "Anthropic сейчас не отвечает — показываю то, что известно"
NOTE_BUSY = "Anthropic просит не спрашивать так часто — повторю позже"

_cfg_dir = ""               # папка входа из `claude auth status` (путь, не секрет)
_usage_cache: dict[str, tuple[float, dict, bool]] = {}   # папка → (до какого времени годится, ответ, это отсрочка 429)
_plan_cache: dict[str, tuple[float, str]] = {}
_usage_lock = threading.Lock()


def _config_dir() -> str:
    return _cfg_dir or os.environ.get("CLAUDE_CONFIG_DIR", "").strip() or str(Path.home() / ".claude")


def clear_usage_cache() -> None:
    with _usage_lock:
        _usage_cache.clear()
        _plan_cache.clear()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Переадресации не идём: urllib повторил бы заголовок с ключом на чужой адрес."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _http_get(url: str, headers: dict, timeout: float = USAGE_TIMEOUT) -> tuple[int, str, dict]:
    """GET по HTTPS с тем TLS-контекстом, что и весь Yukogram: (код, тело, заголовки ответа). Нет связи — OSError."""
    from . import llm  # позже, чтобы не кружить: llm сам импортирует этот модуль
    if not url.startswith(API_HOST + "/"):
        raise OSError("чужой адрес")
    opener = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=llm._ctx()))
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with opener.open(req, timeout=timeout) as r:
            return r.status, r.read(2_000_000).decode("utf-8", "replace"), {k.lower(): v for k, v in r.headers.items()}
    except urllib.error.HTTPError as e:
        return e.code, "", {k.lower(): v for k, v in (e.headers or {}).items()}


def _read_oauth(config_dir: str) -> tuple[str, float | None, str]:
    """(ключ доступа, до какого времени действует — unix-секунды или None, тариф из файла). Всё — в память."""
    try:
        with open(Path(config_dir) / ".credentials.json", "r", encoding="utf-8") as f:
            oauth = json.load(f).get("claudeAiOauth")
    except (OSError, ValueError, AttributeError, TypeError):
        return "", None, ""
    if not isinstance(oauth, dict):
        return "", None, ""
    token, exp = oauth.get("accessToken"), oauth.get("expiresAt")
    sub, tier = oauth.get("subscriptionType"), oauth.get("rateLimitTier")
    plan = plan_name(sub if isinstance(sub, str) else "", tier if isinstance(tier, str) else "")
    expires = exp / 1000 if isinstance(exp, (int, float)) and not isinstance(exp, bool) and exp > 0 else None
    return (token if isinstance(token, str) else ""), expires, plan


def _num(v) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x and abs(x) != float("inf") else None


def _pct(v) -> float | None:
    x = _num(v)
    return None if x is None else round(max(0.0, min(100.0, x)), 2)


def _when(v) -> int | None:
    """Когда обнулится: дата ISO 8601 (с «Z» и дробными секундами) или число — в unix-секунды."""
    if isinstance(v, str) and v.strip():
        try:
            d = dt.datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return int(d.timestamp())
    x = _num(v)
    if x is None or x <= 0:
        return None
    return int(x / 1000 if x > 1e12 else x)


MODEL_LEGACY = {"seven_day_opus": "Opus", "seven_day_sonnet": "Sonnet"}


def parse_usage(data) -> tuple[list[dict], dict | None]:
    """Ответ /api/oauth/usage → (окна, доплата). Лишние и непонятные поля пропускаем. Проценты — 0–100.

    Окно: {key, label, percent, resets_at (unix-секунды или None)}. Ключи: five_hour, seven_day (все модели),
    model:<имя> (неделя по модели). Одну модель в двух видах ответа показываем один раз."""
    if not isinstance(data, dict):
        return [], None
    found: dict[str, dict] = {}

    def put(key: str, label: str, percent, resets) -> None:
        p = _pct(percent)
        if p is not None and key not in found:
            found[key] = {"key": key, "label": label, "percent": p, "resets_at": _when(resets)}

    def top(name: str) -> dict:
        w = data.get(name)
        return w if isinstance(w, dict) else {}
    for key, label in (("five_hour", "5 часов"), ("seven_day", "Неделя — все модели")):
        put(key, label, top(key).get("utilization"), top(key).get("resets_at"))
    for name, model in MODEL_LEGACY.items():
        put("model:" + model.lower(), f"Неделя — {model}", top(name).get("utilization"), top(name).get("resets_at"))
    rows = data.get("limits")
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        kind = row.get("kind")
        if kind == "session":
            put("five_hour", "5 часов", row.get("percent"), row.get("resets_at"))
        elif kind == "weekly_all":
            put("seven_day", "Неделя — все модели", row.get("percent"), row.get("resets_at"))
        elif kind == "weekly_scoped":
            scope = row.get("scope")
            model = (scope.get("model") if isinstance(scope, dict) else None) or {}
            name = model.get("display_name") if isinstance(model, dict) else None
            if isinstance(name, str) and name.strip() and len(name.strip()) <= 40:
                name = name.strip()
                put("model:" + name.lower(), f"Неделя — {name}", row.get("percent"), row.get("resets_at"))
    order = {"five_hour": 0, "seven_day": 1}
    windows = sorted(found.values(), key=lambda w: order.get(w["key"], 2))  # sorted устойчива: модели — как пришли
    extra = None
    raw = data.get("extra_usage")
    if isinstance(raw, dict):
        used, limit = _num(raw.get("used_credits")), _num(raw.get("monthly_limit"))
        if raw.get("is_enabled") is True or used is not None or limit is not None:
            cur = raw.get("currency")
            extra = {"enabled": raw.get("is_enabled") is True,
                     "limit": None if limit is None else round(limit / 100, 2),   # в ответе — центы
                     "used": None if used is None else round(used / 100, 2),
                     "percent": _pct(raw.get("utilization")),
                     "currency": cur.strip().upper() if isinstance(cur, str) and cur.strip() else "USD"}
    return windows, extra


def weekly_all(windows) -> dict | None:
    """Недельное окно «все модели» — по нему Yukogram предупреждает и бережёт лимит (не по окну одной модели)."""
    return next((w for w in windows or [] if isinstance(w, dict) and w.get("key") == "seven_day"), None)


_PLAN_OK = re.compile(r"^[\w][\w .+()×-]{0,38}$")


def _plan_readable(raw: str) -> str:
    s = re.sub(r"[_\s]+", " ", raw.replace("(", " ").replace(")", " ")).strip()
    s = re.sub(r"^(claude|anthropic)\s+", "", s, flags=re.I).strip()
    m = re.fullmatch(r"max\s*(5|20)\s*[x×]", s, flags=re.I)
    if m:
        return f"Max {m.group(1)}×"
    if not s:
        return ""
    return s[:1].upper() + s[1:] if s == s.lower() else s


def parse_plan(profile) -> str:
    """Тариф так, как его называет Anthropic (organization.plan_display_name); нет — по типу организации.
    Неизвестное название — читаемо, без приставок; «Ultra» никогда не угадываем."""
    org = profile.get("organization") if isinstance(profile, dict) else None
    if not isinstance(org, dict):
        return ""
    name = org.get("plan_display_name")
    if isinstance(name, str) and _PLAN_OK.match(name.strip()):
        got = _plan_readable(name.strip())
        if got:
            return got
    kind, tier = org.get("organization_type"), str(org.get("rate_limit_tier") or "").lower()
    if kind == "claude_max":
        return "Max 20×" if "20x" in tier else "Max 5×" if "5x" in tier else "Max"
    return {"claude_pro": "Pro", "claude_team": "Team", "claude_enterprise": "Enterprise"}.get(kind, "")


def _fallback(plan: str, note: str, now: float) -> dict:
    return {"plan": plan, "windows": [], "extra": None, "source": "file", "note": note, "updated": now}


def _fetch_usage(cfg: str, now: float) -> tuple[dict, float, bool]:
    """(ответ, на сколько секунд запомнить, это отсрочка 429). Любая беда — запасной ответ с короткой заметкой."""
    token, expires, file_plan = _read_oauth(cfg)
    if not token:
        return _fallback(file_plan, NOTE_NO_LOGIN, now), 0, False
    if expires is not None and now >= expires - TOKEN_MARGIN:
        return _fallback(file_plan, NOTE_EXPIRED, now), 0, False
    head = {"Authorization": f"Bearer {token}", "User-Agent": "Yukogram", "Content-Type": "application/json"}
    try:
        status, body, resp = _http_get(API_HOST + "/api/oauth/usage", {**head, "anthropic-beta": OAUTH_BETA},
                                       USAGE_TIMEOUT)
    except (OSError, ValueError) as e:
        log.info("Лимиты Claude: нет ответа (%s)", type(e).__name__)
        return _fallback(file_plan, NOTE_DOWN, now), USAGE_CACHE, False
    if status in (401, 403):
        return _fallback(file_plan, NOTE_EXPIRED, now), USAGE_CACHE, False
    if status == 429:
        wait = _num(resp.get("retry-after"))
        return _fallback(file_plan, NOTE_BUSY, now), max(USAGE_CACHE, min(wait or 300, 3600)), True
    try:
        data = json.loads(body) if status == 200 else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        log.info("Лимиты Claude: Anthropic ответил %s", status)
        return _fallback(file_plan, NOTE_DOWN, now), USAGE_CACHE, False
    windows, extra = parse_usage(data)
    cached = _plan_cache.get(cfg)
    plan = cached[1] if cached and now < cached[0] else ""
    if not plan:
        try:
            st, pbody, _ = _http_get(API_HOST + "/api/oauth/profile", {**head, "Cache-Control": "no-cache"},
                                     USAGE_TIMEOUT)
            plan = parse_plan(json.loads(pbody)) if st == 200 else ""
        except (OSError, ValueError):
            plan = ""
        if plan:
            _plan_cache[cfg] = (now + PLAN_CACHE, plan)
    return {"plan": plan or file_plan, "windows": windows, "extra": extra, "source": "anthropic", "note": "",
            "updated": now}, USAGE_CACHE, False


def live_usage(config_dir: str = "", now: float | None = None, force: bool = False) -> dict:
    """Тариф и проценты лимитов от Anthropic: {plan, windows, extra, source: "anthropic"|"file", note, updated}.

    Минуту держим в кэше (force — спросить сразу, кроме отсрочки после 429). Любая ошибка — запасной ответ с
    тарифом из файла входа и короткой заметкой. Зовут из потока: сеть."""
    now = time.time() if now is None else now
    cfg = config_dir or _config_dir()
    with _usage_lock:  # один запрос за раз: остальные получат уже готовый ответ
        hit = _usage_cache.get(cfg)
        if hit and now < hit[0] and (not force or hit[2]):
            return copy.deepcopy(hit[1])
        res, ttl, busy = _fetch_usage(cfg, now)
        if ttl > 0:
            _usage_cache[cfg] = (now + ttl, res, busy)
        else:
            _usage_cache.pop(cfg, None)
        return copy.deepcopy(res)


def status_sync(custom_path: str = "") -> dict:
    """Установлен ли Claude Code и вошёл ли он в аккаунт."""
    binary = find_binary(custom_path)
    if not binary:
        return {"found": False, "path": "", "logged_in": False, "method": "none", "account": "", "plan": ""}
    info = {"found": True, "path": binary, "logged_in": None, "method": "", "account": "", "plan": ""}
    try:
        code, out, err = _run([binary, "auth", "status"], None, None, 30)
    except ClaudeCodeError as e:
        return {**info, "error": str(e)}
    data = _parse_json(out)
    if data is None:
        if "unknown" in (err + out).lower():
            return info  # старая версия без «auth status» — узнаем при первом ответе
        return {**info, "logged_in": code == 0}
    method = str(data.get("authMethod") or "")
    logged = code == 0 and method not in ("", "none")
    if "loggedIn" in data:
        logged = bool(data.get("loggedIn")) and code == 0
    account = str(data.get("email") or data.get("account") or "")
    sub = str(data.get("subscriptionType") or data.get("plan") or "")
    cfg = data.get("configDirectory")
    c_sub, c_tier = _creds_plan(cfg if isinstance(cfg, str) else "")
    plan = plan_name(c_sub or sub, c_tier if c_sub.lower() == sub.lower() or not sub else "")
    global _cfg_dir
    if isinstance(cfg, str) and cfg.strip():
        _cfg_dir = cfg.strip()  # живые лимиты читают вход из той же папки (это путь, не секрет)
    return {**info, "logged_in": logged, "method": method, "account": account.strip(), "plan": plan}


def open_login(custom_path: str = "") -> str:
    """Открывает окно со входом в аккаунт Claude (только Windows)."""
    binary = find_binary(custom_path)
    if not binary:
        raise ClaudeCodeError(NOT_INSTALLED)
    if os.name != "nt":
        return f"Открой терминал и выполни: {binary} auth login"
    subprocess.Popen([binary, "auth", "login"], creationflags=subprocess.CREATE_NEW_CONSOLE, env=_env())
    return "Открылось окно входа. Войди своим аккаунтом Claude в браузере, потом вернись сюда и нажми «Проверить»."


def open_installer() -> str:
    """Запускает официальный установщик Claude Code в отдельном окне PowerShell (только Windows)."""
    if os.name != "nt":
        return f"Открой терминал и выполни: {INSTALL_SH}"
    subprocess.Popen(["powershell.exe", "-NoExit", "-NoProfile", "-Command", INSTALL_PS],
                     creationflags=subprocess.CREATE_NEW_CONSOLE)
    return ("Открылось окно установки. Когда оно напишет, что всё готово, закрой его и нажми «Войти в Claude».")
