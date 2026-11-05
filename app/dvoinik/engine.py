"""Логика Двойника: подсказки, авто-ответы, паузы, обучение и журнал."""
from __future__ import annotations

import asyncio
import logging
import os
import random
import subprocess
import sys
import time
import uuid
from collections import defaultdict, deque

from . import __version__, autostart, backup, claude_code, exports, llm, migrate
from .brain import Brain, query_from, sandbox_history
from .config import DATA_DIR, Chats, Journal, Settings, Tones, Usage, UserError
from .people import RECENT_LIMIT, People, user_id
from .style import StyleModel, msg_text, their_quotes

log = logging.getLogger("dvoinik")

LEARN_MAX = 1_000_000  # предел сообщений на чат при обучении (0 в запросе — весь чат)
GROUP_MSGS_IN_REPLY = 20  # сколько свежих сообщений собеседника из общих групп видит ИИ в личке


def _person_used(person: dict | None) -> bool:
    """Было ли в запросе к ИИ хоть что-то о том, какой человек собеседник."""
    return bool(person and any(person.get(k) for k in ("card", "their", "members", "groups")))


class Bus:
    """Раздаёт события всем открытым вкладкам интерфейса."""

    def __init__(self) -> None:
        self.subs: set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self.subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self.subs.discard(q)

    def emit(self, event_type: str, /, **data) -> None:
        event = {**data, "type": event_type, "ts": time.time()}
        for q in list(self.subs):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass


class Engine:
    def __init__(self, demo: bool = False) -> None:
        self.demo = demo
        self.settings = Settings()
        self.tones = Tones()
        self.chats = Chats()
        self.journal = Journal()
        self.usage = Usage()
        self.style = StyleModel()
        self.people = People(self.style)
        self.brain = Brain(self.settings, self.style, self.usage)
        self.bus = Bus()
        if demo:
            from .demo import DemoTG, fake_llm
            self.tg = DemoTG(self.settings, self._on_message, self._on_tg_status)
            llm.FAKE = fake_llm
            if not self.style.sources:  # демо: как будто стиль уже выучен по выдуманным чатам
                self.style.add_sources(self.tg.demo_sources())
        else:
            from .tg import TG
            self.tg = TG(self.settings, self._on_message, self._on_tg_status)
        self.live: dict[str, dict] = {}
        self._debounce: dict[str, asyncio.Task] = {}
        self._pause_until: dict[str, float] = {}
        self._auto_times: dict[str, deque] = defaultdict(deque)
        self._ours: dict[str, list] = defaultdict(list)
        self._jobs: dict[str, dict] = {}
        self._tasks: set[asyncio.Task] = set()
        self._style_lock = asyncio.Lock()
        self.learning: dict | None = None
        self.cc: dict = {"found": None, "logged_in": None, "path": "", "method": "", "account": ""}
        self._person_locks: dict[str, asyncio.Lock] = {}
        self.autostart: dict = {"available": False, "reason": "", "mode": "off", "other": False}
        self.migrated = None if demo else migrate.load_info(DATA_DIR)
        if self.migrated and not self.migrated.get("journaled"):
            ver = self.migrated.get("from_version")
            self.journal.add("info", "", "", f"Стиль, настройки и вход в Telegram перенесены из прошлой версии"
                             f"{' ' + ver if ver else ''}", self.migrated.get("from", ""))
            self.migrated["journaled"] = True
            migrate.save_info(DATA_DIR, self.migrated)

    # ------------------------------------------------------------------ запуск

    async def start(self) -> None:
        self._spawn(self.tg.start())
        self._spawn(self.refresh_cc())
        self._spawn(self._autostart_refresh())

    # ------------------------------------------------------------------ автозапуск

    async def _autostart_refresh(self) -> None:
        if self.demo:
            self.autostart = {"available": False, "reason": "В демо-режиме автозапуск не настраивается.",
                              "mode": "off", "other": False}
            return
        try:
            if await asyncio.to_thread(autostart.refresh):
                log.info("Автозапуск теперь запускает эту копию Двойника: %s", autostart.exe_path())
                self._log("info", "", "Автозапуск переключён на эту версию Двойника", autostart.exe_path())
            self.autostart = await asyncio.to_thread(autostart.state)
        except OSError as e:
            log.warning("Не получилось прочитать автозапуск: %s", e)
        self._emit_state()

    async def set_autostart(self, mode: str) -> dict:
        if self.demo:
            raise UserError("В демо-режиме автозапуск не настраивается")
        try:
            res = await asyncio.to_thread(autostart.set_mode, mode)
        except ValueError:
            raise UserError("Неизвестный режим автозапуска")
        except RuntimeError as e:
            raise UserError(str(e))
        except OSError as e:
            raise UserError(f"Windows не дала изменить автозапуск: {e}")
        self.autostart = {k: res[k] for k in ("available", "reason", "mode", "other")}
        text = {"off": "Автозапуск выключен", "tray": "Автозапуск: тихо, у часов",
                "window": "Автозапуск: с окном"}[mode]
        self._log("info", "", text, ", ".join(res.get("removed") or []))
        self._emit_state()
        return res

    async def refresh_cc(self) -> dict:
        """Проверяет, установлен ли Claude Code и вошёл ли он в аккаунт (для ИИ по подписке)."""
        if self.demo or self.settings["llm_provider"] != "claude_code":
            return self.cc
        self.cc = await asyncio.to_thread(claude_code.status_sync, self.settings["claude_path"])
        self._emit_state()
        return self.cc

    async def stop(self) -> None:
        tasks = list(self._debounce.values()) + list(self._tasks)
        tasks += [j["task"] for j in self._jobs.values() if j.get("task")]
        for t in tasks:
            t.cancel()
        await self.tg.stop()

    def _spawn(self, coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._tasks.add(task)

        def done(t: asyncio.Task) -> None:
            self._tasks.discard(t)
            if not t.cancelled() and t.exception() is not None:
                log.error("Фоновая задача завершилась с ошибкой", exc_info=t.exception())
        task.add_done_callback(done)
        return task

    async def _style_op(self, fn, *args):
        async with self._style_lock:
            return await asyncio.to_thread(fn, *args)

    # ------------------------------------------------------------------ общее состояние

    def state(self) -> dict:
        st = self.style.stats
        return {
            "version": __version__,
            "demo": self.demo,
            "tg": self.tg.status(),
            "ai": self._ai_state(),
            "style": {"messages": st.get("n", 0), "chats": st.get("chats", 0),
                      "profile": bool(self.style.profile), "needs_owner": self.style.needs_owner()},
            "usage": self.usage.summary(),
            "settings": self.settings.public(),
            "tones": self.tones.list(),
            "models": llm.CLAUDE_MODELS,
            "cc_models": claude_code.MODELS,
            "cc_install": claude_code.INSTALL_PS if os.name == "nt" else claude_code.INSTALL_SH,
            "windows": os.name == "nt",
            "learning": self.learning,
            "data_dir": str(DATA_DIR),
            "autostart": self.autostart,
            "migrated": self._migrated_public(),
        }

    def _migrated_public(self) -> dict | None:
        m = self.migrated
        if not m or m.get("seen"):
            return None
        return {"from": m.get("from", ""), "from_version": m.get("from_version", ""), "files": m.get("files", 0),
                "skipped": len(m.get("skipped") or [])}

    def migrated_ack(self) -> None:
        if self.migrated:
            self.migrated["seen"] = True
            migrate.save_info(DATA_DIR, self.migrated)

    def _ai_state(self) -> dict:
        prov = self.settings["llm_provider"]
        if prov == "claude_code":
            ready = bool(self.cc.get("found")) and self.cc.get("logged_in") is not False
            model = self.settings["cc_model"]
        elif prov == "openai":
            ready, model = llm.is_configured(self.settings), self.settings["openai_model"]
        else:
            ready, model = llm.is_configured(self.settings), self.settings["model"]
        return {"ready": ready or self.demo, "provider": prov, "model": model, "cc": self.cc}

    def _emit_state(self) -> None:
        self.bus.emit("state", state=self.state())

    def _on_tg_status(self, status: dict) -> None:
        self.bus.emit("tg", status=status)
        if status["state"] == "ready" and status.get("me") and self.style.needs_owner():
            self._spawn(self._guess_owner(status["me"]))

    async def _guess_owner(self, me: dict) -> None:
        if await self._style_op(self.style.guess_owner, me, None):
            self._emit_state()
            self.bus.emit("style", summary=self.style.summary())

    # ------------------------------------------------------------------ живое состояние чатов

    def _live(self, cid: str) -> dict:
        return self.live.setdefault(cid, {"suggest": None, "job": None, "busy": False, "waiting": None, "error": None})

    @staticmethod
    def _job_public(job: dict | None) -> dict | None:
        if not job:
            return None
        return {k: job.get(k) for k in ("id", "chat_id", "messages", "why", "label", "send_at", "created",
                                         "status", "reason", "manual")}

    def _pace(self) -> dict:
        """Как Двойник печатает — общие настройки для авто-ответов и отправки из подсказок."""
        return {"speed": self.settings["typing_speed"], "max": self.settings["typing_max"],
                "gap": self.settings["typing_gap"]}

    def live_public(self, cid: str) -> dict:
        lv = self._live(cid)
        return {**lv, "job": self._job_public(lv["job"]),
                "paused_until": self._pause_until.get(cid, 0) if self._pause_until.get(cid, 0) > time.time() else 0}

    def _emit_live(self, cid: str) -> None:
        self.bus.emit("live", chat_id=cid, live=self.live_public(cid))

    def _notify(self, cid: str, body: str, level: str = "info") -> None:
        name = self.tg.chat_info(cid)["name"]
        self.bus.emit("notify", chat_id=cid, title=name, body=body, level=level)

    def _log(self, kind: str, cid: str, text: str = "", note: str = "") -> None:
        entry = self.journal.add(kind, cid, self.tg.chat_info(cid)["name"] if cid else "", text, note)
        self.bus.emit("journal", entry=entry)

    # ------------------------------------------------------------------ входящие сообщения

    def _is_ours(self, cid: str, text: str) -> bool:
        now = time.time()
        items = [(t, exp) for t, exp in self._ours[cid] if exp > now]
        for i, (t, _) in enumerate(items):
            if t == text:
                items.pop(i)
                self._ours[cid] = items
                return True
        self._ours[cid] = items
        return False

    def _remember_ours(self, cid: str, texts: list[str]) -> None:
        exp = time.time() + 60
        self._ours[cid].extend((t, exp) for t in texts)

    async def _on_message(self, info: dict, msg: dict) -> None:
        cid = info["chat_id"]
        self.bus.emit("message", chat_id=cid, name=info["name"], kind=info["kind"], msg=msg)
        cfg = self.chats.get(cid)
        if msg["out"]:
            if not self._is_ours(cid, msg.get("text", "")):
                self._manual_reply(cid, cfg)
            return
        if cfg["mode"] == "off":
            return
        if info["kind"] == "group" and self.settings["groups_only_mentions"] \
                and not (info.get("mentioned") or info.get("reply_to_me")):
            return
        lv = self._live(cid)
        job = lv["job"]
        if job and job["status"] == "waiting" and not job.get("manual"):
            self._cancel_job(job, "пришло новое сообщение — Двойник перепишет ответ")
        old = self._debounce.pop(cid, None)
        if old:
            old.cancel()
        self._debounce[cid] = asyncio.create_task(self._after_pause(cid))

    def _manual_reply(self, cid: str, cfg: dict) -> None:
        """Ты ответил сам (с телефона или из Telegram) — Двойник не вмешивается."""
        if cfg["mode"] == "off":
            return
        minutes = self.settings["auto_pause_on_manual"]
        if minutes:
            self._pause_until[cid] = time.time() + minutes * 60
        t = self._debounce.pop(cid, None)
        if t:
            t.cancel()
        lv = self._live(cid)
        if lv["job"] and lv["job"]["status"] == "waiting":
            self._cancel_job(lv["job"], "ты ответил сам")
        lv.update(suggest=None, waiting=None, error=None)
        self._emit_live(cid)

    async def _after_pause(self, cid: str) -> None:
        try:
            await asyncio.sleep(self.settings["wait_typing"])
        except asyncio.CancelledError:
            return
        if self._debounce.get(cid) is asyncio.current_task():
            self._debounce.pop(cid, None)
        cfg = self.chats.get(cid)
        mode = cfg["mode"]
        if mode == "auto" and self.tones.get(cfg["tone"]).get("argue"):
            # В споре Двойник сам не отвечает: последнее слово — за тобой
            await self.suggest(cid, note="В споре Двойник не отвечает сам — выбери вариант.", automatic=True)
            return
        if mode == "auto":
            reason = self._auto_blocked(cid)
            if reason is None:
                await self._run_auto(cid)
                return
            if self.settings["auto_suggest"]:
                await self.suggest(cid, note=f"Авто сейчас не отвечает: {reason}", automatic=True)
            else:
                self._mark_waiting(cid, f"Авто сейчас не отвечает: {reason}")
        elif mode == "suggest":
            if self.settings["auto_suggest"]:
                await self.suggest(cid, automatic=True)
            else:
                self._mark_waiting(cid, "")

    def _mark_waiting(self, cid: str, note: str) -> None:
        lv = self._live(cid)
        lv["waiting"] = {"t": time.time(), "note": note}
        self._emit_live(cid)
        self._notify(cid, "Новое сообщение — открой чат, чтобы подобрать ответ")

    def _auto_blocked(self, cid: str) -> str | None:
        if self.settings["paused"]:
            return "авто-ответы на паузе"
        if not self.tg.ready():
            return "Telegram не подключён"
        until = self._pause_until.get(cid, 0)
        if until > time.time():
            return f"ты недавно писал сам, Двойник молчит до {time.strftime('%H:%M', time.localtime(until))}"
        q = self._auto_times[cid]
        while q and q[0] < time.time() - 3600:
            q.popleft()
        if len(q) >= self.settings["auto_max_per_hour"]:
            return "в этом чате достигнут лимит авто-ответов за час"
        return None

    # ------------------------------------------------------------------ генерация

    async def _generate(self, cid: str, *, tone_id: str | None = None, hint: str = "", n: int = 1,
                        for_auto: bool = False, to: int | None = None) -> dict | None:
        cfg = self.chats.get(cid)
        info = self.tg.chat_info(cid)
        tone = self.tones.get(tone_id or cfg["tone"])
        argue = bool(tone.get("argue"))
        if for_auto and argue:
            return None  # в споре — только варианты, сам Двойник не отвечает
        limit = max(self.settings["history_len"], 60) if argue else self.settings["history_len"]
        history = [m for m in await self.tg.history(cid, limit) if m.get("text") or m.get("media")]
        if not history:
            raise UserError("В этом чате пока нет сообщений")
        if for_auto and history[-1]["out"]:
            return None
        target = None
        if to and info["kind"] == "group":  # в группе ты выбрал, кому отвечать
            target = next((m for m in history if m.get("id") == to and not m.get("out")), None)
            if target is None:
                raise UserError("Не нашёл сообщение этого участника — выбери, кому ответить, ещё раз")
        person = await self._person_ctx(cid, info["name"], info["kind"], history, argue=argue, target=target)
        res = await self.brain.generate(chat_title=info["name"], chat_kind=info["kind"], note=cfg["note"],
                                        history=history, tone=tone, hint=hint, n=n, for_auto=for_auto,
                                        person=person, target=target)
        if target:
            text = msg_text(target)
            res["to"] = {"id": target["id"], "name": target.get("who", ""),
                         "text": text if len(text) <= 80 else text[:80] + "…"}
        res.update(tone=tone["id"], hint=hint, id=uuid.uuid4().hex[:10], created=time.time(), argue=argue,
                   person_used=_person_used(person))
        self.bus.emit("usage", usage=self.usage.summary())
        return res

    def _set_busy(self, cid: str, busy: bool) -> None:
        lv = self._live(cid)
        lv["busy"] = busy
        if busy:
            lv["error"] = None
        self._emit_live(cid)

    def _fail(self, cid: str, e: Exception) -> None:
        msg = str(e) if isinstance(e, UserError) else f"Не получилось: {e}"
        if not isinstance(e, UserError):
            log.exception("Ошибка генерации", exc_info=e)
        lv = self._live(cid)
        lv["error"] = msg
        self._emit_live(cid)
        self._log("error", cid, "", msg)

    async def suggest(self, cid: str, tone_id: str | None = None, hint: str = "", n: int | None = None,
                      note: str = "", automatic: bool = False, to: int | None = None) -> dict | None:
        lv = self._live(cid)
        if lv["busy"]:
            return None
        self._set_busy(cid, True)
        try:
            res = await self._generate(cid, tone_id=tone_id, hint=hint, n=n or self.settings["variants"], to=to)
        except Exception as e:
            self._live(cid)["busy"] = False
            self._fail(cid, e)
            return None
        lv = self._live(cid)
        lv.update(busy=False, waiting=None, suggest={**res, "note": note})
        self._emit_live(cid)
        if automatic:
            first = " / ".join(res["variants"][0]["messages"])
            if res["needs_you"]:
                self._notify(cid, f"Тут лучше ответить тебе: {res['reason'] or 'важный момент'}", "warn")
            else:
                self._notify(cid, f"Вариант: {first}")
        return lv["suggest"]

    async def _run_auto(self, cid: str) -> None:
        self._set_busy(cid, True)
        try:
            res = await self._generate(cid, n=1, for_auto=True)
        except Exception as e:
            self._live(cid)["busy"] = False
            self._fail(cid, e)
            return
        lv = self._live(cid)
        lv["busy"] = False
        if res is None:
            self._emit_live(cid)
            return
        v = res["variants"][0]
        if res["needs_you"] and self.settings["auto_ask_if_unsure"]:
            lv["suggest"] = {**res, "note": "Двойник не стал отвечать сам"}
            self._emit_live(cid)
            self._log("needs_you", cid, "\n".join(v["messages"]), res["reason"])
            self._notify(cid, f"Нужен ты: {res['reason'] or 'важный момент'}", "warn")
            return
        delay = random.uniform(self.settings["auto_delay_min"], self.settings["auto_delay_max"])
        now = time.time()
        job = {"id": uuid.uuid4().hex[:10], "chat_id": cid, "messages": v["messages"], "why": v["why"],
               "label": v["label"], "created": now, "send_at": now + delay, "status": "waiting", "reason": "",
               "go": asyncio.Event()}
        job["task"] = asyncio.create_task(self._job_runner(job))
        self._jobs[job["id"]] = job
        lv.update(job=job, suggest=None, waiting=None)
        self._emit_live(cid)

    async def _job_runner(self, job: dict) -> None:
        cid = job["chat_id"]
        try:
            try:
                await asyncio.wait_for(job["go"].wait(), timeout=max(0.0, job["send_at"] - time.time()))
            except asyncio.TimeoutError:
                pass
            if job["status"] != "waiting":
                return
            reason = None if job.get("forced") or job.get("manual") else self._auto_blocked(cid)
            if reason:
                self._cancel_job(job, reason, cancel_task=False)
                return
            job["status"] = "sending"
            self._emit_live(cid)
            self._remember_ours(cid, job["messages"])
            manual = bool(job.get("manual"))
            sent = await self.tg.send(cid, job["messages"],
                                      typing=self.settings["send_typing" if manual else "auto_typing"],
                                      mark_read=True if manual else self.settings["auto_mark_read"],
                                      reply_to=job.get("reply_to"), pace=self._pace())
            job["status"] = "sent"
            if not manual:
                self._auto_times[cid].append(time.time())
            for m in sent:
                self.bus.emit("message", chat_id=cid, name=self.tg.chat_info(cid)["name"], msg=m)
            if manual:
                self._log("you_sent", cid, "\n".join(job["messages"]), "через Двойника, с паузой")
            else:
                self._log("auto_sent", cid, "\n".join(job["messages"]), job["why"])
        except asyncio.CancelledError:
            raise
        except Exception as e:
            job["status"] = "error"
            job["reason"] = str(e)
            self._fail(cid, e)
        finally:
            self._jobs.pop(job["id"], None)
            lv = self._live(cid)
            if lv["job"] is job and job["status"] != "waiting":
                self.bus.emit("job_done", chat_id=cid, job=self._job_public(job))
                lv["job"] = None
                self._emit_live(cid)

    def _cancel_job(self, job: dict, reason: str, cancel_task: bool = True) -> None:
        if job["status"] != "waiting":
            return
        cid = job["chat_id"]
        job["status"] = "cancelled"
        job["reason"] = reason
        if cancel_task and job.get("task"):
            job["task"].cancel()
        self._jobs.pop(job["id"], None)
        lv = self._live(cid)
        if lv["job"] is job:
            lv["job"] = None
        self.bus.emit("job_done", chat_id=cid, job=self._job_public(job))
        self._emit_live(cid)
        self._log("cancelled", cid, "\n".join(job["messages"]), reason)

    # ------------------------------------------------------------------ действия из интерфейса

    async def send(self, cid: str, messages: list[str], reply_to: int | None = None) -> None:
        msgs = [str(m).strip() for m in messages or [] if str(m).strip()]
        if not msgs:
            raise UserError("Пустое сообщение")
        lv = self._live(cid)
        if lv["job"] and lv["job"]["status"] == "waiting":
            self._cancel_job(lv["job"], "ты выбрал другой ответ")
        lo, hi = self.settings["send_delay_min"], self.settings["send_delay_max"]
        if max(lo, hi) > 0:
            # Как в авто-ответе: отсчёт, который можно отменить, потом «печатает…» и отправка
            now = time.time()
            job = {"id": uuid.uuid4().hex[:10], "chat_id": cid, "messages": msgs, "why": "", "label": "",
                   "created": now, "send_at": now + random.uniform(min(lo, hi), max(lo, hi)), "status": "waiting",
                   "reason": "", "manual": True, "reply_to": reply_to, "go": asyncio.Event()}
            job["task"] = asyncio.create_task(self._job_runner(job))
            self._jobs[job["id"]] = job
            lv.update(job=job, suggest=None, waiting=None, error=None)
            self._emit_live(cid)
            return
        self._remember_ours(cid, msgs)
        sent = await self.tg.send(cid, msgs, typing=self.settings["send_typing"], mark_read=True,
                                  reply_to=reply_to, pace=self._pace())
        for m in sent:
            self.bus.emit("message", chat_id=cid, name=self.tg.chat_info(cid)["name"], msg=m)
        lv.update(suggest=None, waiting=None, error=None)
        self._emit_live(cid)
        self._log("you_sent", cid, "\n".join(msgs), "через Двойника")

    def dismiss(self, cid: str) -> None:
        self._live(cid).update(suggest=None, waiting=None, error=None)
        self._emit_live(cid)

    def job_action(self, job_id: str, action: str) -> None:
        job = self._jobs.get(job_id)
        if not job or job["status"] != "waiting":
            raise UserError("Этот ответ уже отправлен или отменён")
        if action == "cancel":
            self._cancel_job(job, "отменил ты")
        elif action == "now":
            job["forced"] = True
            job["go"].set()
        else:
            raise UserError("Неизвестное действие")

    def chat_config(self, cid: str, changes: dict) -> dict:
        info = self.tg.chat_info(cid)
        cfg = self.chats.set(cid, mode=changes.get("mode"), tone=changes.get("tone"), note=changes.get("note"),
                             name=info["name"])
        if cfg["mode"] != "auto":
            lv = self._live(cid)
            if lv["job"] and lv["job"]["status"] == "waiting" and not lv["job"].get("manual"):
                self._cancel_job(lv["job"], "авто выключено для этого чата")
        if cfg["mode"] == "off":
            t = self._debounce.pop(cid, None)
            if t:
                t.cancel()
        if changes.get("mode") == "auto":
            self._pause_until.pop(cid, None)
        self._emit_live(cid)
        return cfg

    def set_paused(self, paused: bool) -> None:
        self.settings.update({"paused": paused})
        if paused:
            for job in list(self._jobs.values()):
                if not job.get("manual"):  # то, что ты отправил сам с паузой, всё равно уйдёт
                    self._cancel_job(job, "авто-ответы на паузе")
        self._emit_state()

    async def chats_list(self) -> list[dict]:
        items = await self.tg.dialogs()
        if any(not src.get("peer") for src in list(self.style.sources.values())):
            self._spawn(asyncio.to_thread(self.style.backfill_peers, [it["id"] for it in items]))
        out = []
        for it in items:
            cfg = self.chats.get(it["id"])
            lv = self.live.get(it["id"]) or {}
            out.append({**it, "mode": cfg["mode"], "tone": cfg["tone"],
                        "flag": ("busy" if lv.get("busy") else "job" if lv.get("job")
                                 else "needs" if (lv.get("suggest") or {}).get("needs_you")
                                 else "suggest" if lv.get("suggest") or lv.get("waiting") else "")})
        return out

    async def chat_view(self, cid: str) -> dict:
        history = await self.tg.history(cid, 50)
        cfg = self.chats.get(cid)
        info = self.tg.chat_info(cid)
        return {"chat": {"id": cid, **info, **{k: cfg[k] for k in ("mode", "tone", "note")}},
                "messages": history, "live": self.live_public(cid)}

    async def update_settings(self, changes: dict) -> dict:
        self.settings.update(changes)
        if "paused" in changes and self.settings["paused"]:
            self.set_paused(True)
        if "llm_provider" in changes or "claude_path" in changes:
            self._spawn(self.refresh_cc())
        self._emit_state()
        return self.settings.public()

    async def ai_check(self) -> dict:
        try:
            res = await llm.check(self.settings)
        except llm.LLMError:
            if self.settings["llm_provider"] == "claude_code":
                await self.refresh_cc()
            raise
        if res.get("status"):
            self.cc = res["status"]
        self.bus.emit("usage", usage=self.usage.summary())
        self._emit_state()
        return res

    def cc_action(self, action: str) -> str:
        try:
            if action == "install":
                return claude_code.open_installer()
            if action == "login":
                return claude_code.open_login(self.settings["claude_path"])
        except claude_code.ClaudeCodeError as e:
            raise UserError(str(e))
        except OSError as e:
            raise UserError(f"Не получилось открыть окно: {e}")
        raise UserError("Неизвестное действие")

    # ------------------------------------------------------------------ собеседники

    def _person_name(self, key: str) -> tuple[str, str]:
        key = str(key)
        if key.startswith("src:"):
            src = self.style.sources.get(key[4:])
            if not src:
                raise UserError("Не нашёл такую переписку — возможно, её убрали из «Моего стиля»")
            return src.get("title", ""), src.get("kind", "private")
        info = self.tg.chat_info(key)
        if info["name"] != key:
            return info["name"], info["kind"]
        srcs = self.style.chat_sources(key)
        if srcs:
            return srcs[0].get("title", key), srcs[0].get("kind", "private")
        card = self.people.cards.get(key) or {}
        return card.get("name") or info["name"], info["kind"]

    async def _person_model(self, key: str, name: str, kind: str, fetch: bool = True) -> dict | None:
        key = str(key)
        if fetch and self.tg.ready() and self.people.needs_recent(key):
            lock = self._person_locks.setdefault(key, asyncio.Lock())
            async with lock:
                if self.people.needs_recent(key):
                    try:
                        src = await self.tg.learning_source(key, RECENT_LIMIT)
                        self.people.set_recent(key, (src or {}).get("messages") or [])
                    except Exception as e:  # без этого Двойник всё равно ответит — по общему стилю
                        log.warning("Не получилось скачать переписку с собеседником %s: %s", key, e)
        return await asyncio.to_thread(self.people.model, key, name, kind)

    async def _person_ctx(self, key: str, name: str, kind: str, history: list[dict],
                          force: bool = False, argue: bool = False, target: dict | None = None) -> dict | None:
        """Что знаем о собеседнике — для запроса к ИИ. В споре — ещё и что он писал раньше на эту тему."""
        full = force or self.settings["consider_person"] or target is not None
        if not full and not argue:
            return None
        try:
            pm = await self._person_model(key, name, kind)
        except Exception:
            log.exception("Не получилось разобрать переписку с собеседником")
            pm = None
        before = history[0]["t"] if history else None
        quotes = their_quotes(pm, query_from(history), k=6, before=before) if (pm and argue) else []
        if not full:
            return {"name": name, "kind": kind, "quotes": quotes} if quotes else None
        ctx: dict = {"name": name, "kind": kind, "card": self.people.card(key), "quotes": quotes}
        if pm:
            # Только о самом собеседнике; как ты пишешь именно ему — не учитываем
            ctx.update(their=pm["their_lines"], exclude=set(pm["sources"]))
        if kind == "group":
            ctx["members"] = self._group_members(history, target)
        elif not key.startswith("src:"):
            # Тот же человек в общих группах — что он там писал недавно
            groups = await asyncio.to_thread(self.people.group_messages, key)
            if groups:
                ctx["groups"] = groups[-GROUP_MSGS_IN_REPLY:]
        return ctx

    def _group_members(self, history: list[dict], target: dict | None = None, limit: int = 6) -> list[dict]:
        """Участники группы из последних сообщений — с их карточками и заметками из лички.

        Человек в группе тот же, что и в личке: его личный чат имеет тот же id, что и он сам.
        """
        out, seen = [], set()
        notes = self.chats.all()
        if target is not None:  # тот, кому ты решил ответить, — первым и даже без карточки
            sid = user_id(target.get("sid"))
            seen.add(sid or target.get("who", ""))
            out.append({"name": target.get("who", ""), "card": self.people.card(sid) if sid else "",
                        "note": (notes.get(sid) or {}).get("note", "") if sid else "", "target": True})
        for m in reversed(history):
            sid = user_id(m.get("sid")) if not m.get("out") else ""
            if not sid or sid in seen:
                continue
            seen.add(sid)
            card = self.people.card(sid)
            note = (notes.get(sid) or {}).get("note", "")
            if card or note:
                out.append({"name": m.get("who", ""), "card": card, "note": note,
                            "last": len(seen) == 1 and target is None})
            if len(seen) >= limit:
                break
        return out

    async def person_summary(self, key: str, fetch: bool = True) -> dict:
        key = str(key)
        name, kind = self._person_name(key)
        pm = await self._person_model(key, name, kind, fetch=fetch)
        note = "" if key.startswith("src:") else self.chats.get(key)["note"]
        out = self.people.summary(key, name, kind, pm, note)
        out["can_fetch"] = not key.startswith("src:") and self.tg.ready()
        out["learned"] = bool(self.style.chat_sources(key))
        return out

    async def person_card_save(self, key: str, text: str) -> dict:
        key = str(key)
        name, _ = self._person_name(key)
        self.people.set_card(key, text, name)
        return await self.person_summary(key, fetch=False)

    async def person_card_build(self, key: str) -> dict:
        key = str(key)
        name, kind = self._person_name(key)
        await self._person_model(key, name, kind)  # скачает свежую переписку, если чат не выучен
        msgs, _, _ = self.people.messages(key)
        groups = await asyncio.to_thread(self.people.group_messages, key) if kind == "private" else []
        if not msgs and not groups:
            raise UserError("С этим человеком пока нет переписки — подключи Telegram или выучи переписку в «Моём стиле»")
        text = await self.brain.build_card(name=name, kind=kind, msgs=msgs, group_msgs=groups)
        self.people.set_card(key, text, name, by_ai=True)
        self.bus.emit("usage", usage=self.usage.summary())
        return await self.person_summary(key, fetch=False)

    def people_list(self) -> list[dict]:
        items = self.people.listing()
        for it in items:
            it["note"] = "" if it["key"].startswith("src:") else self.chats.get(it["key"])["note"]
        return items

    # ------------------------------------------------------------------ перенос и резервная копия

    def backup(self, full: bool) -> tuple[bytes, str]:
        st = self.style.stats
        return backup.make_backup(DATA_DIR, full, settings=self.settings.data,
                                  style_info={"messages": st.get("n", 0), "chats": st.get("chats", 0)})

    async def restore(self, blob: bytes) -> dict:
        if self.learning and self.learning.get("running"):
            raise UserError("Сейчас идёт обучение — дождись, пока оно закончится")
        archive = await asyncio.to_thread(backup.read_archive, blob)
        saved = await asyncio.to_thread(backup.auto_backup, DATA_DIR)
        for job in list(self._jobs.values()):
            self._cancel_job(job, "данные загружены из файла")
        for t in list(self._debounce.values()):
            t.cancel()
        self._debounce.clear()
        files = archive["files"]
        restart_tg = archive["session"] or "settings.json" in files
        if restart_tg:
            await self.tg.stop()
        try:
            async with self._style_lock:
                await asyncio.to_thread(backup.write_files, DATA_DIR, archive)
                if archive["has_style"]:
                    await asyncio.to_thread(self.style.reload)
            if "settings.json" in files:
                self.settings.reload()
            elif isinstance(archive["style_settings"], dict):
                for k, v in archive["style_settings"].items():
                    if k in backup.NOT_PORTABLE:
                        continue
                    try:
                        self.settings.update({k: v})
                    except UserError:
                        pass
            self.tones.reload()
            if "chats.json" in files:
                self.chats.reload()
            if "journal.jsonl" in files:
                self.journal.reload()
            if "usage.json" in files:
                self.usage.reload()
            self.people.reload()
            self.brain._system_key = None
        finally:
            for lv in self.live.values():
                lv.update(suggest=None, waiting=None, error=None, job=None)
            if restart_tg:
                self._spawn(self.tg.start())
            self._spawn(self.refresh_cc())
        what = "всё, включая вход в Telegram" if archive["full"] else "стиль"
        self._log("info", "", f"Загружено из файла: {what}", f"копия прежних данных: {saved}" if saved else "")
        self._style_changed()
        st = self.style.stats
        return {"full": archive["full"], "version": archive["version"], "messages": st.get("n", 0),
                "chats": st.get("chats", 0), "backup": str(saved) if saved else "", "session": archive["session"]}

    def open_data_folder(self) -> str:
        path = str(DATA_DIR)
        try:
            if os.name == "nt":
                os.startfile(path)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            raise UserError(f"Не получилось открыть папку: {e}. Вот её адрес: {path}")
        return path

    # ------------------------------------------------------------------ стиль

    def style_summary(self) -> dict:
        return {**self.style.summary(), "learning": self.learning}

    def _style_changed(self) -> None:
        self.bus.emit("style", summary=self.style_summary())
        self._emit_state()

    async def style_upload(self, filename: str, data: bytes) -> dict:
        sources, hint = await asyncio.to_thread(exports.parse_upload, filename, data)
        await self._style_op(self.style.add_sources, sources)
        await self._style_op(self.style.guess_owner, self.tg.me if self.tg.ready() else None, hint)
        self._style_changed()
        return {"added": [{"title": s["title"], "count": len(s["messages"])} for s in sources],
                "summary": self.style_summary()}

    async def style_owner(self, key: str) -> dict:
        await self._style_op(self.style.set_owner_key, key)
        self._style_changed()
        return self.style_summary()

    async def style_remove(self, sid: str) -> dict:
        await self._style_op(self.style.remove_source, sid)
        self._style_changed()
        return self.style_summary()

    async def style_profile_save(self, text: str) -> dict:
        await self._style_op(self.style.set_profile, text)
        self._style_changed()
        return self.style_summary()

    async def style_profile_build(self) -> dict:
        await self.brain.build_profile()
        self.bus.emit("usage", usage=self.usage.summary())
        self._style_changed()
        return self.style_summary()

    def learn_start(self, chat_ids: list[str], limit: int) -> None:
        if self.learning and self.learning.get("running"):
            raise UserError("Обучение уже идёт")
        if not self.tg.ready():
            raise UserError("Сначала подключи Telegram")
        ids = [str(c) for c in chat_ids or []][:100]
        if not ids:
            raise UserError("Выбери хотя бы один чат")
        limit = int(limit or 0)
        limit = None if limit <= 0 else max(100, min(limit, LEARN_MAX))  # 0 — весь чат
        self.learning = {"running": True, "done": 0, "total": len(ids), "current": "", "added": 0, "error": "",
                         "fetched": 0}
        self._spawn(self._learn(ids, limit))

    async def _learn(self, ids: list[str], limit: int | None) -> None:
        added = []
        last_emit = [0.0]

        def progress(n: int) -> None:  # большой чат качается долго — показываем, сколько уже скачано
            self.learning["fetched"] = n
            if time.time() - last_emit[0] > 0.7:
                last_emit[0] = time.time()
                self.bus.emit("learn", learning=self.learning)

        try:
            for i, cid in enumerate(ids):
                self.learning.update(current=self.tg.chat_info(cid)["name"], done=i, fetched=0)
                self.bus.emit("learn", learning=self.learning)
                try:
                    src = await self.tg.learning_source(cid, limit, progress=progress)
                except UserError as e:
                    self.learning["error"] = str(e)
                    continue
                if src:
                    added.append(src)
                    self.learning["added"] += sum(1 for m in src["messages"] if m.get("me"))
            self.learning.update(current="Пересчитываю стиль…", done=len(ids), fetched=0)
            self.bus.emit("learn", learning=self.learning)
            await self._style_op(self.style.add_sources, added)
            n = len(added)
            word = "чат" if n % 10 == 1 and n % 100 != 11 else "чата" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "чатов"
            self._log("info", "", f"Выучено из Telegram: {n} {word}", "")
        except Exception as e:
            log.exception("Ошибка обучения")
            self.learning["error"] = f"Обучение прервалось: {e}"
        finally:
            self.learning["running"] = False
            self.learning["current"] = ""
            self.bus.emit("learn", learning=self.learning)
            self._style_changed()

    # ------------------------------------------------------------------ проверка без Telegram

    async def sandbox(self, data: dict) -> dict:
        key = str(data.get("person") or "").strip()
        name, kind = self._person_name(key) if key else ("", "private")
        who = (str(data.get("who") or "").strip() or name or "Собеседник")[:60]
        history = sandbox_history(data.get("lines", ""), who)
        if not history:
            raise UserError("Напиши, что тебе прислали")
        tone = self.tones.get(data.get("tone"))
        n = max(1, min(5, int(data.get("n") or self.settings["variants"])))
        effort = data.get("effort") if data.get("effort") in llm.EFFORTS else None  # разовая замена уровня
        person = await self._person_ctx(key, name or who, kind, history, force=True,
                                        argue=bool(tone.get("argue"))) if key else None
        res = await self.brain.generate(chat_title=name or who, chat_kind=kind, note=str(data.get("note", ""))[:500],
                                        history=history, tone=tone, hint=str(data.get("hint", ""))[:500], n=n,
                                        effort=effort, person=person)
        res["person_used"] = _person_used(person)
        res["argue"] = bool(tone.get("argue"))
        self.bus.emit("usage", usage=self.usage.summary())
        return res
