"""Yukogram 2.9.1: тариф Claude и настоящие проценты лимитов от Anthropic, предупреждение на 90% и «Беречь лимит».

Настоящий Anthropic и настоящий файл входа Claude Code тут не трогаются никогда: HTTP подменён, ключ — выдуманный
файл во временной папке.

Запуск из корня репозитория:  python -m unittest discover -s tests -p test_limits_live.py -v
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import re
import shutil
import socket
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

import test_safety as T  # noqa: F401 — пути к app/ и временная папка данных, до импорта yukogram
from test_fast_start import call  # noqa: E402 — вызов маршрутов без сети
from test_polls_bots import NodeJS  # noqa: E402 — чистые функции окна в node

from yukogram import claude_code as cc, server  # noqa: E402

SECRET = "sk-ant-oat01-SECRET-ACCESS-TOKEN-VALUE"
REFRESH = "sk-ant-ort01-SECRET-REFRESH-TOKEN-VALUE"
EMAIL = "someone.private@example.com"
NOW = 1_800_000_000.0


def iso(ts: float, frac: str = "") -> str:
    d = dt.datetime.fromtimestamp(ts, dt.timezone.utc)
    return d.strftime("%Y-%m-%dT%H:%M:%S") + frac + "Z"


PROFILE = {"account": {"email": EMAIL, "full_name": "Private Person"},
           "organization": {"plan_display_name": "Ultra", "organization_type": "claude_max",
                            "rate_limit_tier": "default_claude_max_20x", "seat_tier": None, "name": "Private Org"}}
FIVE, WEEK = NOW + 2 * 3600, NOW + 4 * 86400
USAGE = {"five_hour": {"utilization": 12.0, "resets_at": iso(FIVE, ".123456")},
         "seven_day": {"utilization": 47, "resets_at": iso(WEEK)},
         "seven_day_oauth_apps": None, "seven_day_opus": None, "cinder_cove": {"utilization": 3, "resets_at": iso(WEEK)},
         "extra_usage": {"is_enabled": False, "monthly_limit": None, "used_credits": None, "utilization": None},
         "limits": [
             {"kind": "session", "group": "session", "percent": 12.0, "resets_at": iso(FIVE), "is_active": False},
             {"kind": "weekly_all", "group": "weekly", "percent": 47, "resets_at": iso(WEEK), "is_active": True},
             {"kind": "weekly_scoped", "group": "weekly", "percent": 9, "resets_at": iso(WEEK),
              "scope": {"model": {"display_name": "Fable"}}, "severity": "normal", "is_active": False}]}


class Net:
    """Подмена cc._http_get: запоминает, что и с какими заголовками спросили; отвечает по адресу."""

    def __init__(self, profile=PROFILE, usage=USAGE, status=200, exc=None, retry_after=None) -> None:
        self.profile, self.usage, self.status, self.exc, self.retry_after = profile, usage, status, exc, retry_after
        self.calls: list[tuple[str, dict, float]] = []

    def __call__(self, url, headers, timeout=8):
        self.calls.append((url, dict(headers), timeout))
        if self.exc:
            raise self.exc
        heads = {"retry-after": str(self.retry_after)} if self.retry_after else {}
        if self.status != 200:
            return self.status, "", heads
        body = self.profile if url.endswith("/api/oauth/profile") else self.usage
        return 200, body if isinstance(body, str) else json.dumps(body), heads


class Creds(unittest.TestCase):
    """Выдуманный ~/.claude во временной папке; сеть — подмена; кэш чистый."""

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="yukogram-live-"))
        self.cfg = self.dir / "cfg"
        self.cfg.mkdir()
        self.write()
        cc.clear_usage_cache()
        self.net = Net()
        p = mock.patch.object(cc, "_http_get", self.net)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(cc.clear_usage_cache)
        self.addCleanup(shutil.rmtree, self.dir, True)

    def write(self, expires_ms=None, sub="max", tier="default_claude_max_20x", raw=None) -> None:
        oauth = {"accessToken": SECRET, "refreshToken": REFRESH, "subscriptionType": sub, "rateLimitTier": tier,
                 "expiresAt": int(((NOW + 3600) if expires_ms is None else expires_ms) * 1000)}
        (self.cfg / ".credentials.json").write_text(raw if raw is not None else json.dumps({"claudeAiOauth": oauth}),
                                                     encoding="utf-8")

    def live(self, now=NOW, **kw) -> dict:
        return cc.live_usage(str(self.cfg), now=now, **kw)

    def assertNoSecret(self, *things) -> None:
        for t in things:
            s = t if isinstance(t, str) else json.dumps(t, ensure_ascii=False, default=str)
            for bad in (SECRET, REFRESH, EMAIL, "Private Person", "Private Org"):
                self.assertNotIn(bad, s)


class ParseUsage(unittest.TestCase):
    def by_key(self, data):
        wins, extra = cc.parse_usage(data)
        return {w["key"]: w for w in wins}, extra

    def test_full_shape_with_model_window(self) -> None:
        wins, extra = self.by_key(USAGE)
        self.assertEqual([(w["key"], w["label"], w["percent"]) for w in cc.parse_usage(USAGE)[0]],
                         [("five_hour", "5 часов", 12.0), ("seven_day", "Неделя — все модели", 47.0),
                          ("model:fable", "Неделя — Fable", 9.0)])
        self.assertEqual(wins["five_hour"]["resets_at"], int(FIVE))       # секунды unix, дробные доли отброшены
        self.assertEqual(wins["seven_day"]["resets_at"], int(WEEK))
        self.assertIsNone(extra)                                          # доплата выключена — нечего показывать

    def test_without_per_model_windows_and_without_limits_list(self) -> None:
        wins, _ = self.by_key({"five_hour": {"utilization": 3, "resets_at": iso(FIVE)},
                               "seven_day": {"utilization": 20.5, "resets_at": iso(WEEK)}})
        self.assertEqual(sorted(wins), ["five_hour", "seven_day"])
        self.assertEqual(wins["seven_day"]["percent"], 20.5)

    def test_limits_list_alone_and_legacy_opus(self) -> None:
        data = {"limits": USAGE["limits"], "seven_day_opus": {"utilization": 30, "resets_at": iso(WEEK)},
                "seven_day_sonnet": {"utilization": 2, "resets_at": iso(WEEK)}}
        wins, _ = self.by_key(data)
        self.assertEqual(wins["five_hour"]["percent"], 12.0)
        self.assertEqual(wins["seven_day"]["percent"], 47.0)
        self.assertEqual(wins["model:opus"]["label"], "Неделя — Opus")
        self.assertEqual(wins["model:sonnet"]["label"], "Неделя — Sonnet")
        self.assertEqual(wins["model:fable"]["percent"], 9.0)

    def test_same_model_in_both_shapes_listed_once(self) -> None:
        data = {"seven_day_opus": {"utilization": 30, "resets_at": iso(WEEK)},
                "limits": [{"kind": "weekly_scoped", "group": "weekly", "percent": 31, "resets_at": iso(WEEK),
                            "scope": {"model": {"display_name": "OPUS"}}}]}
        wins, _ = cc.parse_usage(data)
        self.assertEqual(len([w for w in wins if w["label"].lower().endswith("opus")]), 1)

    def test_garbage_and_missing_fields_are_dropped(self) -> None:
        for bad in (None, [], "x", 5, {}, {"five_hour": None}, {"five_hour": {"utilization": None}},
                    {"five_hour": {"utilization": "abc", "resets_at": "вчера"}}, {"limits": "no"},
                    {"limits": [None, 5, {"kind": "weekly_scoped"}, {"kind": "weekly_scoped", "percent": 4}]}):
            wins, extra = cc.parse_usage(bad)
            self.assertEqual((wins, extra), ([], None), repr(bad))

    def test_unknown_reset_time_and_out_of_range_percent(self) -> None:
        wins, _ = self.by_key({"seven_day": {"utilization": 130, "resets_at": "не дата"},
                               "five_hour": {"utilization": -4, "resets_at": None}})
        self.assertEqual(wins["seven_day"]["percent"], 100.0)
        self.assertIsNone(wins["seven_day"]["resets_at"])
        self.assertEqual(wins["five_hour"]["percent"], 0.0)

    def test_unknown_kinds_and_keys_are_ignored(self) -> None:
        wins, _ = cc.parse_usage({"wattle_ember": {"utilization": 99, "resets_at": iso(WEEK)},
                                  "limits": [{"kind": "spend", "group": "monthly", "percent": 99, "resets_at": iso(WEEK)},
                                             {"kind": "mystery", "percent": 99}]})
        self.assertEqual(wins, [])

    def test_extra_usage_in_currency_units(self) -> None:
        _, extra = cc.parse_usage({"extra_usage": {"is_enabled": True, "monthly_limit": 50000, "used_credits": 27140,
                                                   "utilization": 54.3, "currency": "usd"}})
        self.assertEqual(extra, {"enabled": True, "limit": 500.0, "used": 271.4, "percent": 54.3, "currency": "USD"})

    def test_weekly_all_is_only_the_all_models_window(self) -> None:
        wins, _ = cc.parse_usage({"five_hour": {"utilization": 99, "resets_at": iso(FIVE)},
                                  "limits": [{"kind": "weekly_all", "percent": 40, "resets_at": iso(WEEK)},
                                             {"kind": "weekly_scoped", "percent": 99, "resets_at": iso(WEEK),
                                              "scope": {"model": {"display_name": "Fable"}}}]})
        self.assertEqual(cc.weekly_all(wins)["percent"], 40.0)
        self.assertIsNone(cc.weekly_all([w for w in wins if w["key"] != "seven_day"]))
        self.assertIsNone(cc.weekly_all([]))


class PlanName(unittest.TestCase):
    def plan(self, display=None, org=None, tier=None) -> str:
        o = {k: v for k, v in (("plan_display_name", display), ("organization_type", org), ("rate_limit_tier", tier))
             if v is not None}
        return cc.parse_plan({"organization": o})

    def test_known_names(self) -> None:
        self.assertEqual(self.plan("Ultra"), "Ultra")
        self.assertEqual(self.plan("Pro"), "Pro")
        self.assertEqual(self.plan("Claude Pro"), "Pro")
        self.assertEqual(self.plan("Max 20x"), "Max 20×")
        self.assertEqual(self.plan("Max (20x)"), "Max 20×")
        self.assertEqual(self.plan("Claude Max 5x"), "Max 5×")
        self.assertEqual(self.plan("max_5x"), "Max 5×")

    def test_unknown_name_is_readable_not_guessed(self) -> None:
        self.assertEqual(self.plan("claude_team_premium"), "Team premium")
        self.assertEqual(self.plan("Claude Enterprise"), "Enterprise")
        self.assertEqual(self.plan("Nova"), "Nova")
        self.assertNotEqual(self.plan("Max 100x"), "Ultra")

    def test_without_display_name_org_type_and_tier_never_ultra(self) -> None:
        self.assertEqual(self.plan(None, "claude_max", "default_claude_max_20x"), "Max 20×")
        self.assertEqual(self.plan(None, "claude_max", "default_claude_max_5x"), "Max 5×")
        self.assertEqual(self.plan(None, "claude_max", None), "Max")
        self.assertEqual(self.plan(None, "claude_pro"), "Pro")
        self.assertEqual(self.plan(None, "claude_team"), "Team")
        self.assertEqual(self.plan(None, "claude_enterprise"), "Enterprise")
        self.assertEqual(self.plan(None, "mystery_org"), "")
        for kw in ({"org": "claude_max", "tier": "default_claude_max_20x"}, {"org": "claude_pro"}, {}):
            self.assertNotEqual(self.plan(None, **kw), "Ultra")

    def test_garbage(self) -> None:
        for bad in (None, [], "x", {}, {"organization": None}, {"organization": {"plan_display_name": 5}},
                    {"organization": {"plan_display_name": "  "}}):
            self.assertEqual(cc.parse_plan(bad), "", repr(bad))
        self.assertEqual(self.plan("x" * 300), "", "слишком длинное имя — не тариф")


class LiveUsage(Creds):
    def test_asks_anthropic_like_claude_code_and_returns_parsed_shape(self) -> None:
        res = self.live()
        self.assertEqual(res["source"], "anthropic")
        self.assertEqual(res["plan"], "Ultra")
        self.assertEqual([(w["key"], w["percent"]) for w in res["windows"]],
                         [("five_hour", 12.0), ("seven_day", 47.0), ("model:fable", 9.0)])
        self.assertEqual(res["note"], "")
        self.assertIn("extra", res)
        urls = {u: (h, t) for u, h, t in self.net.calls}
        self.assertEqual(set(urls), {"https://api.anthropic.com/api/oauth/usage",
                                     "https://api.anthropic.com/api/oauth/profile"})
        for u, (h, t) in urls.items():
            self.assertEqual(h["Authorization"], "Bearer " + SECRET)
            self.assertTrue(h["User-Agent"].startswith("Yukogram"), "честно называемся Yukogram, не Claude Code")
            self.assertEqual(t, 8)
        self.assertEqual(urls["https://api.anthropic.com/api/oauth/usage"][0]["anthropic-beta"], "oauth-2025-04-20")
        self.assertNotIn("anthropic-beta", urls["https://api.anthropic.com/api/oauth/profile"][0])
        self.assertNoSecret(res)

    def test_expired_token_falls_back_without_any_http(self) -> None:
        self.write(expires_ms=NOW - 10)
        res = self.live()
        self.assertEqual(self.net.calls, [])
        self.assertEqual((res["source"], res["windows"], res["plan"]), ("file", [], "Max 20×"))
        self.assertEqual(res["note"], "вход Claude обновится после следующего ответа ИИ")
        self.write(expires_ms=NOW + 30)  # меньше минуты до конца — тоже считаем просроченным
        cc.clear_usage_cache()
        self.assertEqual(self.live()["source"], "file")
        self.assertEqual(self.net.calls, [])
        self.assertNoSecret(res)

    def test_no_credentials_or_no_token(self) -> None:
        (self.cfg / ".credentials.json").unlink()
        res = self.live()
        self.assertEqual((res["source"], res["windows"], res["plan"]), ("file", [], ""))
        self.assertTrue(res["note"])
        self.write(raw="{не json")
        cc.clear_usage_cache()
        self.assertEqual(self.live()["source"], "file")
        self.write(raw=json.dumps({"claudeAiOauth": {"subscriptionType": "pro"}}))
        cc.clear_usage_cache()
        res = self.live()
        self.assertEqual((res["source"], res["plan"]), ("file", "Pro"))
        self.assertEqual(self.net.calls, [])

    def test_missing_expiry_is_treated_as_unknown_not_expired(self) -> None:
        self.write(raw=json.dumps({"claudeAiOauth": {"accessToken": SECRET}}))
        self.assertEqual(self.live()["source"], "anthropic")

    def test_http_errors_and_timeouts_fall_back_with_a_short_note(self) -> None:
        cases = [Net(status=500), Net(status=503), Net(exc=socket.timeout("timed out")),
                 Net(exc=OSError(f"boom Authorization: Bearer {SECRET}")), Net(usage="не json"), Net(usage="[1,2]")]
        for net in cases:
            cc.clear_usage_cache()
            with mock.patch.object(cc, "_http_get", net):
                res = self.live()
            self.assertEqual((res["source"], res["windows"]), ("file", []))
            self.assertEqual(res["plan"], "Max 20×")                      # старый тариф из файла
            self.assertTrue(0 < len(res["note"]) < 90)
            self.assertNoSecret(res)

    def test_unauthorized_asks_to_wait_for_the_next_reply(self) -> None:
        for status in (401, 403):
            cc.clear_usage_cache()
            with mock.patch.object(cc, "_http_get", Net(status=status)):
                res = self.live()
            self.assertEqual(res["note"], "вход Claude обновится после следующего ответа ИИ")

    def test_profile_failure_keeps_percents_and_file_plan(self) -> None:
        class Half(Net):
            def __call__(self, url, headers, timeout=8):
                if url.endswith("/profile"):
                    self.calls.append((url, headers, timeout))
                    return 500, "", {}
                return super().__call__(url, headers, timeout)
        with mock.patch.object(cc, "_http_get", Half()):
            res = self.live()
        self.assertEqual((res["source"], res["plan"]), ("anthropic", "Max 20×"))
        self.assertEqual(len(res["windows"]), 3)

    def test_unknown_plan_name_is_readable(self) -> None:
        with mock.patch.object(cc, "_http_get", Net(profile={"organization": {"plan_display_name": "claude_zeta_plan"}})):
            self.assertEqual(self.live()["plan"], "Zeta plan")

    def test_cache_60_seconds(self) -> None:
        first = self.live(now=NOW)
        n = len(self.net.calls)
        self.assertEqual(self.live(now=NOW + 59), first)
        self.assertEqual(len(self.net.calls), n, "минуту спустя — из кэша, без сети")
        self.live(now=NOW + 61)
        self.assertGreater(len(self.net.calls), n)
        n = len(self.net.calls)
        self.live(now=NOW + 62, force=True)
        self.assertGreater(len(self.net.calls), n, "force — мимо кэша")

    def test_failures_are_cached_too(self) -> None:
        with mock.patch.object(cc, "_http_get", Net(status=500)) as net:
            self.live(now=NOW)
            n = len(net.calls)
            self.live(now=NOW + 10)
            self.assertEqual(len(net.calls), n)

    def test_too_many_requests_backs_off_by_retry_after(self) -> None:
        with mock.patch.object(cc, "_http_get", Net(status=429, retry_after=300)) as net:
            res = self.live(now=NOW)
            n = len(net.calls)
            self.assertEqual(res["source"], "file")
            self.live(now=NOW + 200)
            self.assertEqual(len(net.calls), n, "Retry-After 300 — раньше не спрашиваем")
            self.live(now=NOW + 301)
            self.assertGreater(len(net.calls), n)

    def test_cache_is_per_config_dir(self) -> None:
        other = self.dir / "other"
        other.mkdir()
        (other / ".credentials.json").write_text(json.dumps({"claudeAiOauth": {"accessToken": "x" + SECRET}}))
        self.live()
        n = len(self.net.calls)
        cc.live_usage(str(other), now=NOW)
        self.assertGreater(len(self.net.calls), n)

    def test_token_never_reaches_logs(self) -> None:
        noisy = [Net(), Net(status=500), Net(exc=OSError(f"x {SECRET} {EMAIL}")), Net(usage="не json")]
        with self.assertLogs(level=logging.DEBUG) as cap:
            logging.getLogger("yukogram").debug("старт")  # assertLogs ругается, если логов нет совсем
            for net in noisy:
                cc.clear_usage_cache()
                with mock.patch.object(cc, "_http_get", net):
                    self.live()
            self.write(expires_ms=NOW - 1)
            cc.clear_usage_cache()
            self.live()
        self.assertNoSecret("\n".join(cap.output))

    def test_redirects_are_refused_so_the_token_stays_with_anthropic(self) -> None:
        h = cc._NoRedirect()
        req = urllib.request.Request("https://api.anthropic.com/api/oauth/usage", headers={"Authorization": "Bearer x"})
        self.assertIsNone(h.redirect_request(req, None, 302, "Found", {}, "https://evil.example/steal"))

    def test_only_https_to_the_fixed_host(self) -> None:
        self.live()
        for u, _, _ in self.net.calls:
            self.assertTrue(u.startswith("https://api.anthropic.com/api/oauth/"))


# ------------------------------------------------------------------------------------------ движок

class Engine(T.EngineCase):
    """Демо-движок: выдуманные чаты, ИИ-заглушка; настоящий ИИ и сеть не нужны."""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.engine.settings.update({"limit_guard": True, "limit_warn_reset": ""})
        self.week = int(time.time()) + 3 * 86400
        self.five = int(time.time()) + 3600

    def res(self, week=47.0, fable=9.0, five=12.0, source="anthropic", week_resets=None, plan="Ultra") -> dict:
        wins = [{"key": "five_hour", "label": "5 часов", "percent": five, "resets_at": self.five},
                {"key": "seven_day", "label": "Неделя — все модели", "percent": week,
                 "resets_at": week_resets or self.week},
                {"key": "model:fable", "label": "Неделя — Fable", "percent": fable, "resets_at": week_resets or self.week}]
        return {"plan": plan, "windows": wins if source == "anthropic" else [], "extra": None, "source": source,
                "note": "" if source == "anthropic" else "вход Claude обновится после следующего ответа ИИ"}

    def popups(self) -> list[dict]:
        return [e for e in self.drain() if e["type"] == "notify"]

    # ---- демо

    async def test_demo_values_and_trouble_case(self) -> None:
        live = await self.engine.claude_usage()
        self.assertEqual(live["plan"], "Ultra")
        self.assertEqual([(w["label"], round(w["percent"])) for w in live["windows"]],
                         [("5 часов", 12), ("Неделя — все модели", 47), ("Неделя — Fable", 9)])
        self.assertIn("live", self.engine.limits_public())
        self.assertEqual(self.engine.state()["ai"]["cc"]["plan"], "Ultra", "тариф из Anthropic, а не из файла входа")
        self.assertIsNone(self.engine._ai_blocked())
        self.drain()
        r = await self.engine.demo_scenario("limit_week", "")
        self.assertIn("96", r["message"])
        week = next(w for w in self.engine.limits_public()["live"]["windows"] if w["key"] == "seven_day")
        self.assertEqual(round(week["percent"]), 96)
        self.assertIn("беречь лимит", self.engine._ai_blocked().lower())
        self.assertEqual(len([e for e in self.popups() if "Недельный лимит Claude" in e["body"]]), 1)
        await self.engine.demo_scenario("limit_week", "")                # второй раз — вернуть как было
        self.assertIsNone(self.engine._ai_blocked())

    # ---- предупреждение 90%

    async def test_ninety_percent_notice_once_per_reset_period(self) -> None:
        self.engine._ingest_usage(self.res(week=89.9))
        self.assertEqual(self.popups(), [])
        self.engine._ingest_usage(self.res(week=90.4))
        got = self.popups()
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0]["body"].startswith("Недельный лимит Claude израсходован на 90% — сброс "))
        j = [e for e in self.journal("info") if e.get("trigger") == "limit_week90"]
        self.assertEqual(len(j), 1)
        self.engine._ingest_usage(self.res(week=93))
        self.engine._ingest_usage(self.res(week=94))
        self.assertEqual(self.popups(), [])
        self.assertEqual(len([e for e in self.journal("info") if e.get("trigger") == "limit_week90"]), 1)
        self.engine._ingest_usage(self.res(week=91, week_resets=self.week + 2))   # время сброса дрогнуло на секунды
        self.assertEqual(self.popups(), [], "тот же период — молчим")
        self.engine._ingest_usage(self.res(week=92, week_resets=self.week + 7 * 86400))
        self.assertEqual(len(self.popups()), 1, "новый период — снова предупреждаем")
        self.assertTrue(self.engine.settings["limit_warn_reset"], "запомнено на диске: перезапуск не повторит")

    async def test_notice_text_names_the_reset_time(self) -> None:
        soon = int(time.time()) + 600
        self.engine._ingest_usage(self.res(week=92, week_resets=soon))
        body = self.popups()[0]["body"]
        self.assertIn("израсходован на 92% — сброс ", body)

    async def test_fallback_and_fable_never_trigger_the_notice(self) -> None:
        self.engine._ingest_usage(self.res(source="file"))
        self.engine._ingest_usage(self.res(week=40, fable=99, five=99))
        self.assertEqual(self.popups(), [])
        self.assertIsNone(self.engine._ai_blocked(), "Fable 99% при общей неделе 40% — ничего не останавливает")

    # ---- «Беречь лимит»

    async def test_guard_blocks_at_95_and_not_below(self) -> None:
        self.engine._ingest_usage(self.res(week=94.9))
        self.assertIsNone(self.engine._ai_blocked())
        self.engine._ingest_usage(self.res(week=95))
        why = self.engine._ai_blocked()
        self.assertIn("беречь лимит", why.lower())
        self.assertIn("95%", why)
        self.assertEqual(len([e for e in self.journal("info") if e.get("trigger") == "limit_week95"]), 1)
        self.engine._ingest_usage(self.res(week=96))
        self.assertEqual(len([e for e in self.journal("info") if e.get("trigger") == "limit_week95"]), 1,
                         "в журнале — раз за период")

    async def test_guard_is_off_when_switched_off(self) -> None:
        self.engine.settings.update({"limit_guard": False})
        self.engine._ingest_usage(self.res(week=99))
        self.assertIsNone(self.engine._ai_blocked())

    async def test_guard_holds_through_failed_refreshes_until_reset(self) -> None:
        self.engine._ingest_usage(self.res(week=97))
        self.engine._ingest_usage(self.res(source="file"))               # токен просрочился — данных нет
        self.assertIn("беречь лимит", self.engine._ai_blocked().lower(), "неизвестно не значит «можно»")
        self.engine._hold_week = (time.time() - 5, 97.0)                # неделя обнулилась
        self.assertIsNone(self.engine._ai_blocked())

    async def test_fresh_lower_reading_releases_the_guard(self) -> None:
        self.engine._ingest_usage(self.res(week=97))
        self.engine._ingest_usage(self.res(week=10, week_resets=self.week + 7 * 86400))
        self.assertIsNone(self.engine._ai_blocked())

    async def test_guard_ignores_other_providers_outside_demo(self) -> None:
        self.engine._ingest_usage(self.res(week=99))
        self.engine.demo = False
        self.engine.settings.update({"llm_provider": "anthropic"})
        try:
            self.assertIsNone(self.engine._ai_blocked(), "ИИ не по подписке Claude — подписку не бережём")
        finally:
            self.engine.demo = True

    async def test_automatic_ai_is_skipped_but_clicks_still_work(self) -> None:
        self.engine._ingest_usage(self.res(week=97))
        self.engine.chat_config(self.CHAT, {"mode": "auto"})
        self.engine._live(self.CHAT)  # чат известен
        await self.engine.suggest(self.CHAT, automatic=True)
        self.assertEqual(self.fake.calls, 0, "само — не ходит к ИИ")
        waiting = (self.engine._live(self.CHAT).get("waiting") or {}).get("note", "")
        self.assertIn("беречь лимит", waiting.lower())                    # причина показана, как у остальных
        await self.incoming("привет, ты тут?")
        await asyncio.sleep(0.3)
        self.assertEqual(self.fake.calls, 0)
        res = await self.engine.suggest(self.CHAT)                         # по кнопке — работает
        self.assertEqual(self.fake.calls, 1)
        self.assertTrue(res["variants"])
        self.assertTrue(await self.engine.summary(self.CHAT))             # и сводка по кнопке

    async def test_scam_ai_reads_are_paused_too(self) -> None:
        self.engine._ingest_usage(self.res(week=97))
        self.engine.settings.update({"protect_scam_ai": True})
        self.assertIn("беречь лимит", self.engine._scam_ai_blocked({"kind": "private"}).lower())

    async def test_daily_auto_learn_waits_and_is_not_marked_done(self) -> None:
        self.engine._ingest_usage(self.res(week=97))
        self.engine.settings.update({"auto_learn": True, "auto_learn_last": ""})
        started = []
        self.engine.learn_start = lambda *a, **k: started.append(a)
        await self.engine._auto_learn()
        self.assertEqual(started, [])
        self.assertEqual(self.engine.settings["auto_learn_last"], "", "завтра попробует снова")

    async def test_limit_guard_setting_is_saved(self) -> None:
        self.assertIs(self.engine.settings["limit_guard"], True)
        self.engine.settings.update({"limit_guard": False})
        self.assertIs(self.engine.settings["limit_guard"], False)

    # ---- не демо: настоящий путь через подмену сети

    async def test_real_path_never_leaks_the_token_or_email(self) -> None:
        d = Path(tempfile.mkdtemp(prefix="yukogram-eng-"))
        self.addCleanup(shutil.rmtree, d, True)
        (d / ".credentials.json").write_text(json.dumps({"claudeAiOauth": {
            "accessToken": SECRET, "refreshToken": REFRESH, "expiresAt": int((time.time() + 3600) * 1000),
            "subscriptionType": "max", "rateLimitTier": "default_claude_max_20x"}}), encoding="utf-8")
        cc.clear_usage_cache()
        self.addCleanup(cc.clear_usage_cache)
        usage = json.loads(json.dumps(USAGE))
        usage["seven_day"]["utilization"] = 91
        usage["limits"][1]["percent"] = 91
        self.engine.demo = False
        self.engine.settings.update({"llm_provider": "claude_code"})
        try:
            with mock.patch.object(cc, "_cfg_dir", str(d)), mock.patch.object(cc, "_http_get", Net(usage=usage)), \
                    self.assertLogs(level=logging.DEBUG) as cap:
                logging.getLogger("yukogram").debug("старт")
                live = await self.engine.claude_usage(force=True)
                app = server.create_app(self.engine, 8796)
                tok = re.search(r'DV_TOKEN = "([^"]+)"', (await call(app, "GET", "/"))[2].decode("utf-8")).group(1)
                st, _, body = await call(app, "POST", "/api/claude/usage", tok, {"force": True})
                st2, _, body2 = await call(app, "GET", "/api/limits", tok)
                st3, _, body3 = await call(app, "GET", "/api/state", tok)
        finally:
            self.engine.demo = True
        self.assertEqual((st, st2, st3), (200, 200, 200))
        self.assertEqual(live["plan"], "Ultra")
        self.assertEqual(live["source"], "anthropic")
        out = [live, self.engine.limits_public(), self.engine.state(), list(self.engine.journal.recent),
               body.decode("utf-8"), body2.decode("utf-8"), body3.decode("utf-8"), "\n".join(cap.output),
               self.drain()]
        for part in out:
            s = part if isinstance(part, str) else json.dumps(part, ensure_ascii=False, default=str)
            for bad in (SECRET, REFRESH, EMAIL, "Private Person", "Private Org"):
                self.assertNotIn(bad, s)
        self.assertEqual(json.loads(body)["plan"], "Ultra")
        self.assertEqual(json.loads(body2)["live"]["plan"], "Ultra")
        self.assertEqual(len([e for e in self.journal("info") if e.get("trigger") == "limit_week90"]), 1)

    async def test_refresh_cc_keeps_the_live_plan(self) -> None:
        self.engine._ingest_usage(self.res(plan="Ultra"))
        self.assertEqual(self.engine.state()["ai"]["cc"]["plan"], "Ultra")
        self.engine.cc = {**self.engine.cc, "plan": "Max 20×"}           # status_sync снова записал тариф из файла
        self.assertEqual(self.engine.state()["ai"]["cc"]["plan"], "Ultra")
        self.engine._ingest_usage(self.res(source="file", plan="Max 20×"))
        self.assertEqual(self.engine.state()["ai"]["cc"]["plan"], "Ultra", "запасной тариф из файла не затирает настоящий")


# ------------------------------------------------------------------------------------------ окно (node)

class WebLimits(NodeJS, unittest.TestCase):
    NAMES = ("esc", "LIM_MONTHS", "limResetText", "limPctLevel", "limLiveHtml", "limLevel", "limitsMain")

    def test_reset_text(self) -> None:
        got = self.js("""(() => {
          const at = (y, mo, d, h, mi) => new Date(y, mo, d, h, mi).getTime() / 1000;
          const now = at(2026, 11, 2, 12, 0);
          return [limResetText(at(2026, 11, 2, 20, 0), now), limResetText(at(2026, 11, 2, 9, 5), now),
                  limResetText(at(2026, 11, 8, 17, 30), now), limResetText(at(2027, 0, 3, 1, 0), now),
                  limResetText(0, now), limResetText(null, now)];
        })()""")
        self.assertEqual(got, ["сброс в 20:00", "сброс в 09:05", "сброс 8 дек", "сброс 3 янв", "", ""])

    def test_levels(self) -> None:
        got = self.js("[0, 50, 79.9, 80, 94.9, 95, 100].map(limPctLevel)")
        self.assertEqual(got, ["ok", "ok", "ok", "warn", "warn", "crit", "crit"])

    LIVE = """{plan: 'Ultra', source: 'anthropic', note: '', windows: [
      {key: 'five_hour', label: '5 часов', percent: 12, resets_at: at(2026, 11, 2, 20, 0)},
      {key: 'seven_day', label: 'Неделя — все модели', percent: 47.4, resets_at: at(2026, 11, 8, 17, 0)},
      {key: 'model:fable', label: 'Неделя — <Fable>', percent: 96, resets_at: at(2026, 11, 8, 17, 0)}]}"""
    PRE = ("const at = (y, mo, d, h, mi) => new Date(y, mo, d, h, mi).getTime() / 1000;"
           "const now = at(2026, 11, 2, 12, 0);")

    def test_live_panel(self) -> None:
        html = self.js(f"(() => {{ {self.PRE} return limLiveHtml({self.LIVE}, now); }})()")
        self.assertIn("Ultra", html)
        for t in ("5 часов", "Неделя — все модели", "12%", "47%", "96%", "сброс в 20:00", "сброс 8 дек"):
            self.assertIn(t, html)
        self.assertEqual(html.count('class="ll-row'), 3)
        self.assertIn("&lt;Fable&gt;", html)                              # названия модели экранируются
        self.assertNotIn("<Fable>", html)
        self.assertIn("ll-row ok", html)
        self.assertIn("ll-row crit", html)
        self.assertIn("width:47.4%", html)
        self.assertNotIn("> <", html)

    def test_amber_and_red_rows(self) -> None:
        html = self.js(f"""(() => {{ {self.PRE} const L = {self.LIVE};
          L.windows[0].percent = 80; L.windows[1].percent = 94.9; return limLiveHtml(L, now); }})()""")
        self.assertEqual(html.count("ll-row warn"), 2)
        self.assertEqual(html.count("ll-row crit"), 1)

    def test_fallback_shows_plan_and_note_without_bars(self) -> None:
        html = self.js("""limLiveHtml({plan: 'Max 20×', source: 'file', windows: [],
                           note: 'вход Claude обновится после следующего ответа ИИ'}, 0)""")
        self.assertIn("Max 20×", html)
        self.assertIn("вход Claude обновится после следующего ответа ИИ", html)
        self.assertNotIn("ll-row", html)
        self.assertEqual(self.js("limLiveHtml(null, 0)"), "")
        self.assertEqual(self.js("limLiveHtml({plan: '', source: 'file', windows: [], note: ''}, 0)"), "")

    def test_badge_uses_the_weekly_all_models_percent(self) -> None:
        got = self.js(f"""(() => {{ {self.PRE}
          const L = {{kind: 'subscription', main: 'five_hour', windows: [{{id: 'five_hour', name: '5 часов', used: 0.99}}],
                      live: {self.LIVE}}};
          const M = limitsMain(L);
          const off = limitsMain({{kind: 'subscription', main: 'five_hour', windows: [{{id: 'five_hour', name: '5 часов', used: 0.5}}],
                      live: {{source: 'file', windows: []}}}});
          return [Math.round(M.left * 100), M.w.name, off.w.name]; }})()""")
        self.assertEqual(got, [53, "Неделя — все модели", "5 часов"])
