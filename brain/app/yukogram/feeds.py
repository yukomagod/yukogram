"""Свежие базы вирусов abuse.ch — скачать и разобрать. Сверка с ними идёт только на этом компьютере.

- MalwareBazaar: вредоносные файлы за последние 48 часов (хэш, семейство, тип, имя, imphash, TLSH);
- ThreatFox: адреса серверов вирусов (сайты, IP:порт, ссылки) и хэши, с названием семейства;
- URLhaus: ссылки, с которых раздают вирусы (за 30 дней).

Нужен бесплатный личный ключ (auth.abuse.ch). Наружу уходит только запрос на скачивание списка с этим ключом —
ни файлы, ни их хэши никуда не отправляются. Ключ никогда не попадает в тексты ошибок и в журнал.
"""
from __future__ import annotations

import calendar
import csv
import gzip
import http.client
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib

from . import filecheck

MB_URL = "https://mb-api.abuse.ch/v2/files/exports/{key}/recent.csv"
TF_URL = "https://threatfox-api.abuse.ch/api/v1/"
UH_URL = "https://urlhaus-api.abuse.ch/v2/files/exports/{key}/recent.csv"
LIMIT = 60 << 20
EMPTY = {"", "n/a", "na", "none", "null", "-"}


class FeedError(Exception):
    """Не вышло обновить базу. kind: auth — ключ не подходит, limit — просят подождать, net — нет связи,
    format — пришло не то, что ждали."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


def http_get(url: str, data: bytes | None = None, headers: dict | None = None, limit: int = LIMIT,
             timeout: int = 90) -> bytes:
    from .llm import _CTX
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "Yukogram", **(headers or {})},
                                 method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
        raw = r.read(limit + 1)
    if len(raw) > limit:
        raise FeedError("format", "список слишком большой — пропускаю это обновление")
    return raw


def _get(url: str, key: str, fetch=None, data: bytes | None = None, headers: dict | None = None) -> bytes:
    def hide(text: str) -> str:
        return text.replace(key, "***") if key else text

    try:
        return (fetch or http_get)(url, data=data, headers=headers)
    except FeedError:
        raise
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise FeedError("auth", "ключ abuse.ch не подходит — проверь его в настройках") from None
        if e.code == 429:
            raise FeedError("limit", "abuse.ch просит подождать: слишком частые обновления") from None
        raise FeedError("net", f"abuse.ch ответил ошибкой {e.code}") from None
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError, EOFError) as e:
        raise FeedError("net", "нет связи с abuse.ch" + (f" ({hide(str(e))[:80]})" if str(e) else "")) from None


def _unpack(raw: bytes) -> bytes:
    """Ответ может прийти в zip или gzip — достаём первый файл."""
    if raw[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                names = [i for i in z.infolist() if not i.is_dir()]
                if names:
                    return z.read(names[0])[:LIMIT]
        except (zipfile.BadZipFile, OSError, RuntimeError, EOFError, zlib.error):
            raise FeedError("format", "abuse.ch прислал испорченный архив") from None
    if raw[:2] == b"\x1f\x8b":
        try:
            return gzip.decompress(raw)[:LIMIT]
        except (OSError, EOFError, zlib.error):
            raise FeedError("format", "abuse.ch прислал испорченный архив") from None
    return raw


def _text(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="replace")
    if not text.strip():
        raise FeedError("format", "abuse.ch прислал пустой ответ")
    head = text.lstrip()[:200].lower()
    if head.startswith(("<!doctype html", "<html")) or "<body" in head:
        raise FeedError("format", "abuse.ch прислал страницу вместо списка — возможно, ключ не подходит")
    return text


def parse_csv(text: str) -> list[dict]:
    """CSV в стиле abuse.ch: шапка — в последней строке-комментарии «# "a","b"» перед данными (или первой строкой)."""
    lines = text.splitlines()
    header, start = None, None
    for i, line in enumerate(lines):
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):
            body = s.lstrip("#").strip()
            if "," in body:
                header = body
            continue
        start = i
        break
    if start is None:
        return []
    reader = csv.reader((ln for ln in lines[start:] if ln.strip() and not ln.lstrip().startswith("#")),
                        skipinitialspace=True)
    cols = next(csv.reader([header], skipinitialspace=True)) if header is not None else next(reader, [])
    cols = [c.strip().strip('"').strip().lower() for c in cols]
    out = []
    for row in reader:
        out.append({c: (row[i].strip() if i < len(row) else "") for i, c in enumerate(cols)})
    return out


def _v(row: dict, *names: str) -> str:
    for n in names:
        v = (row.get(n) or "").strip()
        if v.lower() not in EMPTY:
            return v
    return ""


def _ts(s) -> int:
    """«2026-11-24 10:00:00 UTC» → время в секундах (UTC). Непонятное — сейчас."""
    try:
        return int(calendar.timegm(time.strptime(str(s).strip()[:19], "%Y-%m-%d %H:%M:%S")))
    except (ValueError, TypeError):
        return int(time.time())


_FAMILY_PATTERNS = [rx for rx, kind in filecheck.AV_KINDS if kind != "trojan"]


def _family_tag(tags: str) -> str:
    """Название семейства из меток URLhaus («exe,RedLineStealer» → RedLineStealer)."""
    for t in (x.strip() for x in (tags or "").split(",")):
        if t and any(re.search(rx, t.lower()) for rx in _FAMILY_PATTERNS):
            return t
    return ""


def malwarebazaar(key: str, fetch=None) -> list[dict]:
    """Вредоносные файлы за 48 часов → строки для ThreatDB.add_samples."""
    url = MB_URL.format(key=urllib.parse.quote(key, safe=""))
    rows = parse_csv(_text(_unpack(_get(url, key, fetch))))
    if not rows or not any(k in rows[0] for k in ("sha256_hash", "sha256")):
        raise FeedError("format", "MalwareBazaar прислал не тот список — возможно, ключ не подходит")
    out = []
    for r in rows:
        sha = _v(r, "sha256_hash", "sha256").lower()
        if len(sha) != 64:
            continue
        out.append({"sha256": sha, "family": _v(r, "signature"), "ftype": _v(r, "file_type_guess", "file_type"),
                    "fname": _v(r, "file_name"), "first_seen": _ts(_v(r, "first_seen_utc", "first_seen")),
                    "imphash": _v(r, "imphash").lower(), "tlsh": _v(r, "tlsh").upper()})
    if not out:
        raise FeedError("format", "в списке MalwareBazaar нет ни одного хэша")
    return out


def threatfox(key: str, days: int, fetch=None) -> tuple[list[dict], list[dict]]:
    """Адреса серверов вирусов за days дней → (строки для add_iocs, строки для add_samples из хэшей)."""
    body = json.dumps({"query": "get_iocs", "days": int(days)}).encode()
    raw = _get(TF_URL, key, fetch, data=body, headers={"Auth-Key": key, "Content-Type": "application/json"})
    try:
        j = json.loads(_text(_unpack(raw)))
    except ValueError:
        raise FeedError("format", "ThreatFox прислал непонятный ответ") from None
    status = str(j.get("query_status") or "") if isinstance(j, dict) else ""
    if "auth" in status:
        raise FeedError("auth", "ключ abuse.ch не подходит — проверь его в настройках")
    if status == "no_result":
        return [], []
    if status != "ok" or not isinstance(j.get("data"), list):
        raise FeedError("format", "ThreatFox прислал непонятный ответ")
    iocs, samples = [], []
    for d in j["data"]:
        if not isinstance(d, dict):
            continue
        kind, value = d.get("ioc_type") or "", str(d.get("ioc") or "").strip()
        family = d.get("malware_printable") or ""
        first = _ts(d.get("first_seen"))
        last = _ts(d.get("last_seen")) if d.get("last_seen") else first
        if kind == "url":
            value, kind = filecheck.norm_url(value), "url"
        elif kind == "domain":
            value, kind = value.lower(), "host"
        elif kind == "ip:port":
            value, kind = value.lower(), "ipport"
        elif kind == "sha256_hash":
            if len(value) == 64:
                samples.append({"sha256": value.lower(), "family": family, "first_seen": first})
            continue
        else:
            continue
        if value:
            iocs.append({"value": value, "kind": kind, "family": family, "first_seen": first, "last_seen": last})
    return iocs, samples


def urlhaus(key: str, fetch=None) -> list[dict]:
    """Ссылки, с которых раздают вирусы (30 дней) → строки для add_iocs."""
    url = UH_URL.format(key=urllib.parse.quote(key, safe=""))
    rows = parse_csv(_text(_unpack(_get(url, key, fetch))))
    if not rows or "url" not in rows[0]:
        raise FeedError("format", "URLhaus прислал не тот список — возможно, ключ не подходит")
    out = []
    for r in rows:
        u = filecheck.norm_url(_v(r, "url"))
        if not u:
            continue
        first = _ts(_v(r, "dateadded", "date_added"))
        out.append({"value": u, "kind": "url", "family": _family_tag(_v(r, "tags")), "first_seen": first,
                    "last_seen": first})
    return out
