"""Yukogram 2.9.1: тариф Claude из конфига Claude Code, проценты лимитов из событий rate_limit_event,
предупреждение на 90% и «Беречь лимит».

Yukogram НЕ берёт ключ входа Claude Code и ничего не спрашивает у Anthropic сам: тариф читается из
~/.claude.json (только planDisplayName), проценты приходят вместе с ответами Claude Code. Настоящие файлы Claude Code
в тестах не трогаются — только выдуманные во временной папке.

Запуск из корня репозитория:  python -m unittest discover -s tests -p test_limits_live.py -v
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import test_safety as T  # noqa: F401 — пути к app/ и временная папка данных, до импорта yukogram
from test_polls_bots import NodeJS  # noqa: E402 — чистые функции окна в node

from yukogram import claude_code as cc  # noqa: E402

EMAIL = "someone.private@example.com"
NAME = "Private Person"
UUID = "11111111-2222-3333-4444-555555555555"
SECRET_BITS = (EMAIL, NAME, UUID, "Private Org", "sk-ant-oat01-SECRET")


def claude_json(plan="Ultra", **extra) -> str:
    acct = {"emailAddress": EMAIL, "displayName": NAME, "accountUuid": UUID, "organizationUuid": UUID,
            "organizationName": "Private Org", "organizationType": "claude_max", "planDisplayName": plan, **extra}
    if plan is None:
        acct.pop("planDisplayName")
    return json.dumps({"oauthAccount": acct, "userID": UUID, "primaryApiKey": "sk-ant-oat01-SECRET"})


class FakeHome(unittest.TestCase):
    """Выдуманный домашний каталог: ~/.claude.json и ~/.claude/.credentials.json."""

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="yukogram-plan-"))
        self.home = self.dir / "home"
        self.home.mkdir()
        self.cfgdir = self.dir / "cfg"
        self.cfgdir.mkdir()
        self.addCleanup(shutil.rmtree, self.dir, True)
        for p in (mock.patch.object(cc.Path, "home", classmethod(lambda c: self.home)),
                  mock.patch.dict(os.environ, {}, clear=False)):
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
        cc.clear_plan_cache()
        self.addCleanup(cc.clear_plan_cache)

    def write(self, text: str, where: Path | None = None) -> Path:
        p = (where or self.home) / ".claude.json"
        p.write_text(text, encoding="utf-8")
        return p

    def assertNoSecret(self, *things) -> None:
        for t in things:
            s = t if isinstance(t, str) else json.dumps(t, ensure_ascii=False, default=str)
            for bad in SECRET_BITS:
                self.assertNotIn(bad, s)


class DisplayPlan(FakeHome):
    def test_reads_plan_display_name_only(self) -> None:
        self.write(claude_json("Ultra"))
        with self.assertLogs(level=logging.DEBUG) as cap:
            logging.getLogger("yukogram").debug("старт")
            got = cc.display_plan()
        self.assertEqual(got, "Ultra")
        self.assertNoSecret(got, "\n".join(cap.output))

    def test_known_and_unknown_names(self) -> None:
        for raw, want in (("Pro", "Pro"), ("Claude Pro", "Pro"), ("Max 20x", "Max 20×"), ("Max (5x)", "Max 5×"),
                          ("claude_team_premium", "Team premium"), ("Nova", "Nova")):
            self.write(claude_json(raw))
            cc.clear_plan_cache()
            self.assertEqual(cc.display_plan(), want, raw)

    def test_missing_file_key_or_garbage_gives_empty(self) -> None:
        self.assertEqual(cc.display_plan(), "")                         # файла нет
        for text in ("{не json", "[]", "5", json.dumps({"oauthAccount": 5}), json.dumps({"oauthAccount": {}}),
                     claude_json(None), claude_json(5), claude_json("  "), claude_json("x" * 300)):
            self.write(text)
            cc.clear_plan_cache()
            self.assertEqual(cc.display_plan(), "", text[:40])

    def test_config_dir_env_is_honoured_like_claude_code(self) -> None:
        self.write(claude_json("Pro"))                                   # в домашнем каталоге
        self.write(claude_json("Ultra"), self.cfgdir)                    # в CLAUDE_CONFIG_DIR
        self.assertEqual(cc.display_plan(), "Pro")
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.cfgdir)}):
            self.assertEqual(cc.display_plan(), "Ultra")
        self.assertEqual(cc.display_plan(), "Pro")

    def test_cache_follows_file_mtime(self) -> None:
        p = self.write(claude_json("Pro"))
        self.assertEqual(cc.display_plan(), "Pro")
        with mock.patch.object(cc.json, "load", side_effect=AssertionError("файл не менялся — не читаем")):
            self.assertEqual(cc.display_plan(), "Pro")
        p.write_text(claude_json("Ultra"), encoding="utf-8")
        os.utime(p, (time.time() + 5, time.time() + 5))
        self.assertEqual(cc.display_plan(), "Ultra")

    def test_plan_cache_keeps_nothing_but_the_plan(self) -> None:
        self.write(claude_json("Ultra"))
        cc.display_plan()
        self.assertNoSecret(repr(cc._plan_cache))


class StatusPlan(FakeHome):
    def status(self, sub="max") -> dict:
        data = {"loggedIn": True, "authMethod": "claude.ai", "email": "me@example.com", "subscriptionType": sub,
                "configDirectory": str(self.home / ".claude")}
        (self.home / ".claude").mkdir(exist_ok=True)
        (self.home / ".claude" / ".credentials.json").write_text(json.dumps({"claudeAiOauth": {
            "accessToken": "sk-ant-oat01-SECRET", "subscriptionType": sub,
            "rateLimitTier": "default_claude_max_20x"}}), encoding="utf-8")
        with mock.patch.object(cc, "find_binary", lambda p="": "claude-fake"), \
                mock.patch.object(cc, "_run", lambda *a, **k: (0, json.dumps(data), "")):
            return cc.status_sync("")

    def test_ultra_from_claude_json_beats_max_20x_from_credentials(self) -> None:
        self.write(claude_json("Ultra"))
        st = self.status()
        self.assertEqual(st["plan"], "Ultra")
        self.assertNoSecret({k: v for k, v in st.items() if k != "account"})

    def test_falls_back_to_credentials_plan(self) -> None:
        self.assertEqual(self.status()["plan"], "Max 20×")               # нет ~/.claude.json
        self.write(claude_json(None))
        cc.clear_plan_cache()
        self.assertEqual(self.status()["plan"], "Max 20×")               # в нём нет planDisplayName

    def test_no_http_and_no_token_access_left_in_claude_code_py(self) -> None:
        src = (T.ROOT / "app" / "yukogram" / "claude_code.py").read_text(encoding="utf-8")
        for bad in ("accessToken", "expiresAt", "_http_get", "urllib.request", "api.anthropic.com", "live_usage"):
            self.assertNotIn(bad, src)
        self.assertEqual(src.count(".credentials.json"), 1, "файл входа открывает только _creds_plan")


# ------------------------------------------------------------------------------------------ движок

class Engine(T.EngineCase):
    """Демо-движок: выдуманные чаты, ИИ-заглушка; проценты — как их присылает Claude Code (доли 0–1)."""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.engine.settings.update({"limit_guard": True, "limit_warn_reset": "", "limit_guard_reset": ""})
        self.week = int(time.time()) + 3 * 86400
        self.five = int(time.time()) + 3600

    def event(self, week=0.47, five=0.12, fable=0.09, week_resets=None) -> None:
        """Как rate_limit_event из потока Claude Code."""
        wr = week_resets or self.week
        wins = {"five_hour": {"utilization": five, "resetsAt": self.five},
                "seven_day": {"utilization": week, "resetsAt": wr}}
        if fable is not None:
            wins["seven_day_overage_included"] = {"utilization": fable, "resetsAt": wr}
        self.engine.limits.claude_code({"status": "allowed", "rateLimitType": "five_hour", "resetsAt": self.five,
                                        "utilization": five, "unifiedWindows": wins})
        self.engine._week_check()

    def popups(self) -> list[dict]:
        return [e for e in self.drain() if e["type"] == "notify"]

    def triggers(self, name: str) -> list[dict]:
        return [e for e in self.journal("info") if e.get("trigger") == name]

    # ---- демо: одни и те же числа везде

    async def test_demo_numbers_are_consistent(self) -> None:
        self.engine.settings.update({"llm_provider": "claude_code"})  # только чтобы увидеть окна подписки; ИИ не зовём
        self.engine._demo_limits()
        pub = self.engine.limits_public()
        by = {w["id"]: w for w in pub["windows"]}
        self.assertEqual([round(by[k]["used"] * 100) for k in ("five_hour", "seven_day", "seven_day_overage_included")],
                         [12, 47, 9])
        self.assertEqual([by[k]["name"] for k in by],
                         ["5 часов", "Неделя — все модели", "Неделя — Fable"])
        self.assertEqual(self.engine.state()["ai"]["cc"]["plan"], "Ultra")
        self.assertNotIn("live", pub)
        self.assertIsNone(self.engine._ai_blocked())

    async def test_demo_trouble_case_warns_and_pauses_then_returns(self) -> None:
        self.engine.settings.update({"llm_provider": "claude_code"})
        self.engine._demo_limits()
        self.drain()
        r = await self.engine.demo_scenario("limit_week", "")
        self.assertIn("96", r["message"])
        week = next(w for w in self.engine.limits_public()["windows"] if w["id"] == "seven_day")
        self.assertEqual(round(week["used"] * 100), 96)
        self.assertIn("беречь лимит", self.engine._ai_blocked().lower())
        self.assertEqual(len([e for e in self.popups() if "Недельный лимит Claude" in e["body"]]), 1)
        await self.engine.demo_scenario("limit_week", "")
        self.assertIsNone(self.engine._ai_blocked())

    # ---- предупреждение 90%

    async def test_ninety_percent_notice_once_per_reset_period(self) -> None:
        self.event(week=0.899)
        self.assertEqual(self.popups(), [])
        self.event(week=0.904)
        got = self.popups()
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0]["body"].startswith("Недельный лимит Claude израсходован на 90% — сброс "))
        self.assertEqual(len(self.triggers("limit_week90")), 1)
        self.event(week=0.93)
        self.event(week=0.94)
        self.assertEqual(self.popups(), [])
        self.assertEqual(len(self.triggers("limit_week90")), 1)
        self.event(week=0.91, week_resets=self.week + 2)                 # время сброса дрогнуло на секунды
        self.event(week=0.91, week_resets=self.week + 1800)              # и даже на полчаса
        self.assertEqual(self.popups(), [], "тот же период — молчим")
        self.event(week=0.92, week_resets=self.week + 7 * 86400)
        self.assertEqual(len(self.popups()), 1, "новый период — снова предупреждаем")
        self.assertTrue(self.engine.settings["limit_warn_reset"])

    async def test_notice_survives_restart_via_settings(self) -> None:
        self.event(week=0.91)
        self.popups()
        saved = (self.engine.settings["limit_warn_reset"], self.engine.settings["limit_guard_reset"])
        self.engine.settings.update({"limit_warn_reset": saved[0], "limit_guard_reset": saved[1]})
        self.engine._week_check()                                         # «после перезапуска»: состояние — в настройках
        self.assertEqual(self.popups(), [])

    async def test_period_wording_and_other_windows_never_trigger(self) -> None:
        self.event(week=0.40, five=0.99, fable=0.99)
        self.assertEqual(self.popups(), [])
        self.assertIsNone(self.engine._ai_blocked(), "Fable и 5 часов на 99% при общей неделе 40% — ничего не стоп")

    # ---- «Беречь лимит»

    async def test_guard_blocks_at_95_and_not_below(self) -> None:
        self.event(week=0.949)
        self.assertIsNone(self.engine._ai_blocked())
        self.event(week=0.95)
        why = self.engine._ai_blocked()
        self.assertIn("беречь лимит", why.lower())
        self.assertIn("95%", why)
        self.assertEqual(len(self.triggers("limit_week95")), 1)
        self.event(week=0.96)
        self.assertEqual(len(self.triggers("limit_week95")), 1, "в журнале — раз за период")

    async def test_guard_journal_note_is_not_repeated_after_restart(self) -> None:
        self.event(week=0.97)
        self.assertEqual(len(self.triggers("limit_week95")), 1)
        self.engine._week_logged_at = None                                # забыли в памяти — осталось в настройках
        self.engine._week_check()
        self.assertEqual(len(self.triggers("limit_week95")), 1)

    async def test_guard_is_off_when_switched_off(self) -> None:
        self.engine.settings.update({"limit_guard": False})
        self.event(week=0.99)
        self.assertIsNone(self.engine._ai_blocked())

    async def test_guard_holds_until_reset_even_without_new_events(self) -> None:
        self.event(week=0.97)
        self.assertIn("беречь лимит", self.engine._ai_blocked().lower(), "новых событий нет — неизвестно не «можно»")
        self.engine.limits.data["claude_code"]["windows"]["seven_day"]["resets"] = time.time() - 5
        self.assertIsNone(self.engine._ai_blocked(), "неделя обнулилась")

    async def test_fresh_lower_reading_releases_the_guard(self) -> None:
        self.event(week=0.97)
        self.event(week=0.10, week_resets=self.week + 7 * 86400)
        self.assertIsNone(self.engine._ai_blocked())

    async def test_guard_ignores_other_providers_outside_demo(self) -> None:
        self.event(week=0.99)
        self.engine.demo = False
        self.engine.settings.update({"llm_provider": "anthropic"})
        try:
            self.assertIsNone(self.engine._ai_blocked(), "ИИ не по подписке Claude — подписку не бережём")
        finally:
            self.engine.demo = True

    async def test_automatic_ai_is_skipped_but_clicks_still_work(self) -> None:
        self.event(week=0.97)
        self.engine.chat_config(self.CHAT, {"mode": "auto"})
        self.engine._live(self.CHAT)
        await self.engine.suggest(self.CHAT, automatic=True)
        self.assertEqual(self.fake.calls, 0, "само — не ходит к ИИ")
        waiting = (self.engine._live(self.CHAT).get("waiting") or {}).get("note", "")
        self.assertIn("беречь лимит", waiting.lower())
        await self.incoming("привет, ты тут?")
        await asyncio.sleep(0.3)
        self.assertEqual(self.fake.calls, 0)
        res = await self.engine.suggest(self.CHAT)                         # по кнопке — работает
        self.assertEqual(self.fake.calls, 1)
        self.assertTrue(res["variants"])
        self.assertTrue(await self.engine.summary(self.CHAT))

    async def test_scam_ai_reads_are_paused_too(self) -> None:
        self.event(week=0.97)
        self.engine.settings.update({"protect_scam_ai": True})
        self.assertIn("беречь лимит", self.engine._scam_ai_blocked({"kind": "private"}).lower())

    async def test_daily_auto_learn_waits_and_is_not_marked_done(self) -> None:
        self.event(week=0.97)
        self.engine.settings.update({"auto_learn": True, "auto_learn_last": ""})
        started = []
        self.engine.learn_start = lambda *a, **k: started.append(a)
        await self.engine._auto_learn()
        self.assertEqual(started, [])
        self.assertEqual(self.engine.settings["auto_learn_last"], "", "завтра попробует снова")

    async def test_nothing_goes_to_anthropic_and_no_extra_route(self) -> None:
        from yukogram import server
        src = (T.ROOT / "app" / "yukogram" / "server.py").read_text(encoding="utf-8")
        self.assertNotIn("/api/claude/usage", src)
        self.assertFalse(hasattr(self.engine, "claude_usage"))
        self.assertTrue(server)

    async def test_public_output_has_only_percent_data(self) -> None:
        self.event(week=0.92)
        s = json.dumps([self.engine.limits_public(), self.engine.state()], ensure_ascii=False, default=str)
        for bad in SECRET_BITS:
            self.assertNotIn(bad, s)


# ------------------------------------------------------------------------------------------ окно (node)

class WebLimits(NodeJS, unittest.TestCase):
    NAMES = ("esc", "plural", "fmtNum", "LIM_MONTHS", "limResetText", "limPctLevel", "limRowsHtml", "limLevel",
             "limitsMain")

    PRE = ("const at = (y, mo, d, h, mi) => new Date(y, mo, d, h, mi).getTime() / 1000;"
           "const now = at(2026, 11, 2, 12, 0);"
           "const L = {kind: 'subscription', main: 'five_hour', windows: ["
           "{id: 'five_hour', name: '5 часов', used: 0.12, resets: at(2026, 11, 2, 20, 0), requests: 3},"
           "{id: 'seven_day', name: 'Неделя — все модели', used: 0.474, resets: at(2026, 11, 8, 17, 0), requests: 41},"
           "{id: 'seven_day_overage_included', name: 'Неделя — <Fable>', used: 0.96, resets: at(2026, 11, 8, 17, 0), requests: 0}]};")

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
        self.assertEqual(self.js("[0, 50, 79.9, 80, 94.9, 95, 100].map((p) => limPctLevel(p))"),
                         ["ok", "ok", "ok", "warn", "warn", "crit", "crit"])

    def test_rows_show_one_set_of_numbers(self) -> None:
        html = self.js(f"(() => {{ {self.PRE} return limRowsHtml(L, 'Ultra', now); }})()")
        self.assertIn("Ultra", html)
        for t in ("5 часов", "Неделя — все модели", "использовано 12% · осталось 88%",
                  "использовано 47% · осталось 53%", "использовано 96% · осталось 4%",
                  "сброс в 20:00", "сброс 8 дек"):
            self.assertIn(t, html)
        self.assertEqual(html.count('class="ll-row'), 3)
        self.assertIn("&lt;Fable&gt;", html)
        self.assertNotIn("<Fable>", html)
        self.assertIn("ll-row ok", html)
        self.assertIn("ll-row crit", html)
        self.assertIn("width:47.4%", html)
        self.assertNotIn("liquid", html)
        self.assertNotIn("> <", html)

    def test_requests_sit_under_their_window(self) -> None:
        html = self.js(f"(() => {{ {self.PRE} return limRowsHtml(L, '', now); }})()")
        rows = html.split('<div class="ll-row')[1:]
        self.assertIn("Yukogram за это окно: 3 запроса", rows[0])
        self.assertIn("Yukogram за это окно: 41 запрос", rows[1])
        self.assertNotIn("Yukogram за это окно", rows[0].replace("Yukogram за это окно: 3 запроса", ""))
        self.assertNotIn("Plan", html)
        self.assertNotIn("ll-plan", html, "без тарифа строки тарифа нет")

    def test_amber_and_red_rows(self) -> None:
        html = self.js(f"""(() => {{ {self.PRE} L.windows[0].used = 0.8; L.windows[1].used = 0.949;
          return limRowsHtml(L, '', now); }})()""")
        self.assertEqual(html.count("ll-row warn"), 2)
        self.assertEqual(html.count("ll-row crit"), 1)

    def test_empty_gives_nothing_but_plan(self) -> None:
        self.assertEqual(self.js("limRowsHtml({windows: []}, '', 0)"), "")
        self.assertIn("Ultra", self.js("limRowsHtml({windows: []}, 'Ultra', 0)"))

    def test_badge_is_the_weekly_all_models_percent_left(self) -> None:
        got = self.js(f"""(() => {{ {self.PRE}
          const M = limitsMain(L);
          const noWeek = limitsMain({{kind: 'subscription', main: 'five_hour', windows: [L.windows[0]]}});
          return [Math.round(M.left * 100), M.w.name, noWeek.w.name]; }})()""")
        self.assertEqual(got, [53, "Неделя — все модели", "5 часов"])
