"""Локальный веб-сервер: интерфейс Yukogram открывается в браузере на http://127.0.0.1:8765

Сервер слушает только этот компьютер (127.0.0.1) и пускает только вкладку со своим секретным токеном.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import mimetypes
import os
import re
import secrets
import urllib.parse
import webbrowser
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, Response, StreamingResponse
from starlette.responses import JSONResponse as _StarletteJSON
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import __version__
from .config import UserError, safe_json
from . import parent
from .engine import Engine

WEB = Path(__file__).resolve().parent / "web"
MAX_UPLOAD = 1024 * 1024 * 1024
log = logging.getLogger("yukogram")
# Секрет для команд от значка в трее (Yukogram.exe передаёт его при запуске)
CONTROL = os.environ.get("YUKOGRAM_CONTROL") or os.environ.get("DVOINIK_CONTROL", "")
# Версия команд для значка в трее (/api/control/…): state, pause, quit. Новые команды — только добавляются.
CONTROL_API = 1


class JSONResponse(_StarletteJSON):
    """Ответ окну в JSON, который всегда кодируется в UTF-8: одиночный суррогат (битый текст, странная ссылка)
    уходит как «�», а не роняет запрос."""

    def render(self, content) -> bytes:
        return safe_json(content, allow_nan=False, indent=None, separators=(",", ":")).encode("utf-8")


# Windows иногда хранит в реестре неверные типы файлов (.js как text/plain) — задаём явно
for _ext, _type in ((".js", "text/javascript"), (".css", "text/css"), (".woff", "font/woff"),
                    (".html", "text/html"), (".svg", "image/svg+xml")):
    mimetypes.add_type(_type, _ext)


class Static(StaticFiles):
    """Файлы интерфейса: окно каждый раз сверяется с сервером (по ETag — это почти бесплатно), а не берёт
    старую копию из своего кэша. Иначе после обновления окно могло взять старый app.js к новой странице."""

    def file_response(self, *args, **kwargs) -> Response:
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


def msg_ref(body: dict) -> tuple[str, int]:
    """Какое сообщение: {cid, mid} из запроса → (чат, номер). Нет чата или номер не число — понятная ошибка."""
    cid = str(body.get("cid") or "").strip()
    try:
        mid = int(body.get("mid"))
    except (TypeError, ValueError):
        mid = None
    if not cid or mid is None:
        raise UserError("Не понял, какое сообщение")
    return cid, mid


class RangeNotSatisfiable(Exception):
    """Начало куска за концом файла — ответ 416."""


_RANGE = re.compile(r"bytes=(\d*)-(\d*)", re.ASCII | re.IGNORECASE)


def byte_range(header: str | None, size: int) -> tuple[int, int] | None:
    """Range: bytes=a-b → (a, b) включительно, конец — не дальше файла. None — отдать весь файл: заголовка нет, он не
    про байты, кусков несколько или он кривой (так можно по RFC 9110). Начало за концом, bytes=-0 — 416."""
    m = _RANGE.fullmatch((header or "").strip())
    if not m or not (m[1] or m[2]):
        return None
    if not m[1]:                                     # bytes=-n: последние n байт
        n = int(m[2])
        if n == 0 or size == 0:
            raise RangeNotSatisfiable
        return max(0, size - n), size - 1
    start, end = int(m[1]), int(m[2]) if m[2] else size - 1
    if m[2] and end < start:                          # bytes=9-5 — кривой, не 416
        return None
    if start >= size:
        raise RangeNotSatisfiable
    return start, min(end, size - 1)


# вложение чужого человека не должно ни исполняться, ни «угадываться» браузером по содержимому
MEDIA_SAFE = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"}


def asset_version() -> str:
    """Метка версии файлов интерфейса для адресов app.js и style.css: новая версия — новый адрес."""
    try:
        stamp = max(int((WEB / name).stat().st_mtime) for name in ("app.js", "style.css"))
    except OSError:
        stamp = 0
    return f"{__version__}-{stamp}"


def create_app(engine: Engine, port: int) -> Starlette:
    token = secrets.token_urlsafe(24)
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    def allowed(request: Request) -> bool:
        if request.headers.get("host", "") not in hosts:
            return False
        given = request.headers.get("x-token") or request.query_params.get("token") or ""
        return secrets.compare_digest(given, token)

    def api(fn):
        async def handler(request: Request):
            if not allowed(request):
                return JSONResponse({"error": "Нет доступа. Обнови страницу."}, status_code=403)
            body: dict = {}
            if request.method == "POST" and request.headers.get("content-type", "").startswith("application/json"):
                try:
                    body = await request.json()
                except ValueError:
                    return JSONResponse({"error": "Неверный запрос"}, status_code=400)
                if not isinstance(body, dict):
                    body = {}
            try:
                result = await fn(request, body)
            except UserError as e:
                return JSONResponse({"error": str(e)}, status_code=400)
            except Exception as e:
                log.exception("Ошибка в %s", request.url.path)
                return JSONResponse({"error": f"Внутренняя ошибка: {e}"}, status_code=500)
            return JSONResponse(result if result is not None else {"ok": True})
        return handler

    def cid(request: Request) -> str:
        return request.path_params["cid"]

    def quit_app() -> None:
        stop = getattr(app.state, "stop", None)
        if stop:
            stop()

    # ---------------------------------------------------------------- страницы

    async def index(request: Request):
        if request.headers.get("host", "") not in hosts:
            return PlainTextResponse("Forbidden", status_code=403)
        html = (WEB / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", token)
        html = html.replace("__V__", urllib.parse.quote(asset_version()))
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    async def ping(request: Request):
        return PlainTextResponse(f"yukogram {__version__}")

    async def events(request: Request):
        if not allowed(request):
            return Response(status_code=403)
        queue = engine.bus.subscribe()

        async def stream():
            try:
                yield "retry: 2000\n\n"
                yield "data: " + safe_json({"type": "state", "state": engine.state()}) + "\n\n"
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=15)
                    except asyncio.TimeoutError:
                        yield ": ping\n\n"
                        continue
                    yield "data: " + safe_json(event, default=str) + "\n\n"  # в UTF-8 — всегда, без падений
            finally:
                engine.bus.unsubscribe(queue)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # ---------------------------------------------------------------- API

    async def get_state(request, body):
        return engine.state()

    async def post_settings(request, body):
        return {"settings": await engine.update_settings(body)}

    async def post_pause(request, body):
        engine.set_paused(bool(body.get("paused")))
        return engine.state()

    async def ai_check(request, body):
        return await engine.ai_check()

    async def cc_action(request, body):
        return {"message": engine.cc_action(request.path_params["action"])}

    async def cc_status(request, body):
        return {"cc": await engine.refresh_cc()}

    async def tg_start(request, body):
        await engine.tg.start()
        return engine.tg.status()

    async def tg_code(request, body):
        await engine.tg.send_code(str(body.get("phone", "")))
        return engine.tg.status()

    async def tg_signin(request, body):
        await engine.tg.sign_in(str(body.get("code", "")))
        return engine.tg.status()

    async def tg_password(request, body):
        await engine.tg.sign_in_password(str(body.get("password", "")))
        return engine.tg.status()

    async def tg_logout(request, body):
        await engine.tg.logout()
        return engine.tg.status()

    async def chats(request, body):
        return await engine.chats_page()  # пока Telegram подключается — из снимка прошлого запуска (stale)

    async def chat_view(request, body):
        return await engine.chat_view(cid(request))

    async def chat_config(request, body):
        return {"chat": engine.chat_config(cid(request), body)}

    async def chat_suggest(request, body):
        res = await engine.suggest(cid(request), tone_id=body.get("tone") or None, hint=str(body.get("hint") or ""),
                                   n=int(body["n"]) if body.get("n") else None, to=(int(body["to"]) if str(body.get("to") or "").strip().isdigit() else None))
        if res is None:
            live = engine.live_public(cid(request))
            if live.get("error"):
                raise UserError(live["error"])
        return {"live": engine.live_public(cid(request))}

    async def chat_send(request, body):
        messages = body.get("messages")
        if isinstance(messages, str):
            messages = [messages]
        await engine.send(cid(request), messages or [],
                          reply_to=(int(body["reply_to"]) if str(body.get("reply_to") or "").strip().isdigit() else None),
                          reaction=str(body.get("reaction") or ""),
                          react_to=(int(body["react_to"]) if str(body.get("react_to") or "").strip().isdigit() else None))
        return {"live": engine.live_public(cid(request))}

    def reply_to_of(body: dict) -> int | None:
        return int(body["reply_to"]) if str(body.get("reply_to") or "").strip().isdigit() else None

    async def chat_upload(request, body):
        from starlette.requests import ClientDisconnect
        name = urllib.parse.unquote(request.headers.get("x-filename", "") or "файл")
        # Тип файла — только от окна (Content-Type у загрузки всегда octet-stream); нет — угадаем по имени
        mime = request.headers.get("x-mime", "")
        try:
            length = int(request.headers.get("content-length") or 0)
        except ValueError:
            length = 0
        try:
            return await engine.upload_save(cid(request), request.stream(), name, mime, length=length)
        except ClientDisconnect:  # окно оборвало загрузку (закрыли окно отправки) — недогруженное уже стёрто
            raise UserError("Загрузку прервали")

    async def chat_upload_drop(request, body):
        ids = body.get("ids")
        return engine.upload_drop(cid(request), ids if isinstance(ids, list) else [])

    async def chat_send_files(request, body):
        items = body.get("items")
        return engine.send_files(cid(request), items if isinstance(items, list) else [],
                                 caption=str(body.get("caption") or ""), compress=body.get("compress") is not False,
                                 reply_to=reply_to_of(body))

    async def chat_send_voice(request, body):
        levels = body.get("levels")
        return await engine.send_voice(cid(request), str(body.get("id") or ""),
                                       levels if isinstance(levels, list) else [], dur=body.get("dur") or 0,
                                       reply_to=reply_to_of(body))

    async def chat_send_cancel(request, body):
        return {"ok": engine.send_cancel(cid(request))}

    async def chat_send_doc(request, body):
        return await engine.send_doc(cid(request), str(body.get("doc") or ""), reply_to=reply_to_of(body))

    async def stickers_get(request, body):
        return await engine.stickers()

    async def sticker_set_get(request, body):
        return await engine.sticker_set(request.path_params["sid"])

    async def gifs_get(request, body):
        return await engine.gifs()

    async def thumb_get(request: Request):
        if not allowed(request):
            return Response(status_code=403)
        try:
            got = await engine.thumb(request.path_params["doc"])
        except Exception:
            log.exception("Не получилось показать превью")
            return Response(status_code=404)
        if not got:
            return Response(status_code=404)
        return Response(got[1], media_type=got[0], headers={"Cache-Control": "private, max-age=86400"})

    async def voice_get(request: Request):
        if not allowed(request):
            return Response(status_code=403)
        try:
            data = await engine.media_voice(request.path_params["cid"], int(request.path_params["mid"]))
        except (ValueError, UserError):  # служебный чат Telegram, неверный номер — просто «нет»
            return Response(status_code=404)
        except Exception:
            log.exception("Не получилось достать голосовое")
            return Response(status_code=404)
        if not data:
            return Response(status_code=404)
        return Response(data, media_type="audio/ogg", headers={"Cache-Control": "private, max-age=3600"})

    async def chat_menu(request, body):
        return await engine.chat_menu(cid(request))

    async def chat_do(request, body):
        return await engine.chat_do(cid(request), str(body.get("do", "")), body.get("seconds"),
                                    body.get("both") is True)

    async def new_chat(request, body):
        members = body.get("members")
        return await engine.create_chat(str(body.get("kind", "")), str(body.get("title", "")),
                                        str(body.get("about", "")), members if isinstance(members, list) else [])

    async def contacts_get(request, body):
        return {"contacts": await engine.contacts_list()}

    async def contact_add(request, body):
        return await engine.contact_add(str(body.get("phone") or ""), str(body.get("first_name") or ""),
                                        str(body.get("last_name") or ""))

    async def contact_save(request, body):
        return await engine.contact_save(request.path_params["uid"], str(body.get("first_name") or ""),
                                         str(body.get("last_name") or ""))

    async def contact_delete(request, body):
        return await engine.contact_delete(request.path_params["uid"])

    async def me_get(request, body):
        return await engine.me_profile()

    async def me_save(request, body):
        return await engine.me_save(str(body.get("first_name") or ""), str(body.get("last_name") or ""),
                                    str(body.get("about") or ""))

    async def me_username_check(request, body):
        return await engine.me_username_check(str(body.get("username") or ""))

    async def me_username_save(request, body):
        return await engine.me_username_save(str(body.get("username") or ""))

    async def me_photo_set(request, body):
        from starlette.requests import ClientDisconnect
        name = urllib.parse.unquote(request.headers.get("x-filename", "") or "photo")
        mime = request.headers.get("x-mime", "")
        try:
            length = int(request.headers.get("content-length") or 0)
        except ValueError:
            length = 0
        try:
            return await engine.me_photo_set(request.stream(), name, mime, length=length)
        except ClientDisconnect:
            raise UserError("Загрузку прервали")

    async def me_photo_delete(request, body):
        return await engine.me_photo_delete()

    async def me_photo_get(request: Request):
        """Своё фото профиля (нет фото — 404, окно покажет буквы)."""
        if not allowed(request):
            return Response(status_code=403)
        got = await engine.me_photo()
        if not got:
            return Response(status_code=404)
        mime, data = got
        return Response(data, media_type=mime, headers={"Cache-Control": "private, no-cache"})

    async def me_privacy_get(request, body):
        return {"rules": await engine.tg_privacy()}

    async def me_privacy_set(request, body):
        return await engine.tg_privacy_set(body.get("key"), body.get("value"))

    async def msg_edit(request, body):
        return await engine.msg_edit(cid(request), body.get("mid"), str(body.get("text") or ""))

    async def msg_delete(request, body):
        return await engine.msg_delete(cid(request), body.get("ids"), body.get("revoke") is True)

    async def msg_forward(request, body):
        return await engine.msg_forward(cid(request), body.get("ids"), body.get("to"), body.get("drop_author") is True,
                                        str(body.get("comment") or ""))

    async def msg_pin(request, body):
        return await engine.msg_pin(cid(request), body.get("mid"), body.get("notify") is True,
                                    body.get("both") is not False)

    async def msg_unpin(request, body):
        if "mid" not in body:  # «открепить все» — только если окно прямо попросило: {"mid": null}
            raise UserError("Не понял, что открепить")
        return await engine.msg_unpin(cid(request), body.get("mid"))

    async def msg_react(request, body):
        return await engine.msg_react(cid(request), body.get("mid"), str(body.get("emoji") or ""))

    async def chat_pins(request, body):
        return await engine.chat_pins(cid(request))

    async def msg_download(request, body):
        return await engine.msg_download(cid(request), body.get("mid"), body.get("sure") is True,
                                         body.get("unchecked") is True)

    async def msg_download_cancel(request, body):
        return engine.msg_download_cancel(cid(request), body.get("mid"))

    async def msg_listened(request, body):
        return await engine.media_listened(cid(request), body.get("mid"))

    async def open_folder(request, body):
        return engine.open_folder(str(body.get("path") or ""))

    async def stream_get(request: Request):
        """Проигрывание вложения кусками: <audio> и <video> просят Range, перематывают и бросают ответ на полпути."""
        if not allowed(request):
            return Response(status_code=403)
        c, m = request.path_params["cid"], request.path_params["mid"]
        try:
            info = await engine.stream_open(c, m)
        except (ValueError, UserError):
            return Response(status_code=404)
        except Exception:
            log.exception("Не получилось начать проигрывание")
            return Response(status_code=500)
        if not info:
            return Response(status_code=404)
        size = info["size"]
        heads = {"Accept-Ranges": "bytes", "Cache-Control": "private, max-age=3600", **MEDIA_SAFE}
        try:
            got = byte_range(request.headers.get("range"), size)
        except RangeNotSatisfiable:
            return Response(status_code=416, headers={**heads, "Content-Range": f"bytes */{size}"})
        start, end = got or (0, size - 1)
        if got:
            heads["Content-Range"] = f"bytes {start}-{end}/{size}"
        heads["Content-Length"] = str(end - start + 1)
        code = 206 if got else 200
        if request.method == "HEAD":                 # без тела и без байтов у Telegram
            return Response(status_code=code, headers=heads, media_type=info["mime"])
        return StreamingResponse(engine.stream_body(c, m, start, end), status_code=code, headers=heads,
                                 media_type=info["mime"])

    # опросы, кнопки ботов, чаты с ботами: голос, его отмена и нажатие — по номерам (вариант; ряд, столбец и надпись)

    async def msg_vote(request, body):
        return await engine.msg_vote(cid(request), body.get("mid"), body.get("options"))

    async def msg_vote_retract(request, body):
        return await engine.msg_vote_retract(cid(request), body.get("mid"))

    async def msg_press(request, body):
        return await engine.msg_press(cid(request), body.get("mid"), body.get("row"), body.get("col"), body.get("text"))

    async def chat_poll(request, body):
        return await engine.send_poll(cid(request), body.get("question"), body.get("options"),
                                      body.get("anonymous") is not False, body.get("multiple") is True,
                                      body.get("quiz") is True, body.get("correct"), str(body.get("solution") or ""),
                                      reply_to_of(body))

    async def chat_bot(request, body):
        return await engine.bot_info(cid(request))

    async def chat_dismiss(request, body):
        engine.dismiss(cid(request))
        return {"ok": True}

    async def job_action(request, body):
        engine.job_action(request.path_params["jid"], request.path_params["action"])
        return {"ok": True}

    async def style_get(request, body):
        return engine.style_summary()  # стиль ещё читается (или не прочитался) — {"loading"} / {"error"}, сразу

    async def style_upload(request, body):
        name = urllib.parse.unquote(request.headers.get("x-filename", "") or "upload.json")
        if int(request.headers.get("content-length") or 0) > MAX_UPLOAD:
            raise UserError("Файл больше 1 ГБ — сделай экспорт без фото и видео")
        data = await request.body()
        if not data:
            raise UserError("Файл пустой")
        return await engine.style_upload(name, data)

    async def style_owner(request, body):
        return await engine.style_owner(str(body.get("key", "")))

    async def style_remove(request, body):
        return await engine.style_remove(str(body.get("id", "")))

    async def style_profile(request, body):
        return await engine.style_profile_save(str(body.get("text", "")))

    async def style_profile_build(request, body):
        return await engine.style_profile_build()

    async def style_learn(request, body):
        engine.learn_start(body.get("chats") or [], int(body.get("limit") if body.get("limit") is not None else 0),
                           only_new=bool(body.get("only_new")))
        return {"learning": engine.learning}

    async def people_list(request, body):
        pending = engine.style_pending()  # запросы окна стиль не ждут: окно перечитает по событию style
        return {"people": [], **pending} if pending else {"people": engine.people_list()}

    async def person_get(request, body):
        fetch = request.query_params.get("fetch", "1") != "0"
        return await engine.person_summary(request.path_params["key"], fetch=fetch)

    async def person_card(request, body):
        return await engine.person_card_save(request.path_params["key"], str(body.get("text", "")))

    async def person_card_build(request, body):
        return await engine.person_card_build(request.path_params["key"])

    async def person_card_undo(request, body):
        return await engine.person_card_undo(request.path_params["key"])

    async def prompt_get(request, body):
        return engine.prompt_payload(request.path_params["rid"])

    async def stt_install(request, body):
        return {"stt": await engine.stt_install()}

    async def stt_cancel(request, body):
        return {"stt": engine.stt_cancel()}

    async def media_get(request: Request):
        """Фото из сообщения — для окна чата (Yukogram показывает и сами фото, а не только «[фото]»)."""
        if not allowed(request):
            return Response(status_code=403)
        try:
            mid = int(request.path_params["mid"])
            got = await engine.media_photo(request.path_params["cid"], mid,
                                           full=request.query_params.get("full") == "1")
        except (ValueError, UserError):
            return Response(status_code=404)
        except Exception:
            log.exception("Не получилось показать фото")
            return Response(status_code=500)
        if not got:
            return Response(status_code=404)
        mime, data = got
        return Response(data, media_type=mime, headers={"Cache-Control": "private, max-age=3600", **MEDIA_SAFE})

    async def avatar_get(request: Request):
        """Фото профиля чата для списка (нет фото — 404, окно покажет буквы)."""
        if not allowed(request):
            return Response(status_code=403)
        try:
            data = await engine.avatar(request.path_params["cid"])
        except Exception:
            log.exception("Не получилось показать фото профиля")
            return Response(status_code=404)
        if not data:
            # Telegram ещё подключается: фото, которого нет на диске, найдётся через минуту — окно спросит снова
            cache = "private, max-age=3600" if engine.tg.ready() else "no-store"
            return Response(status_code=404, headers={"Cache-Control": cache})
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    async def wall_get(request: Request):
        if not allowed(request):
            return Response(status_code=403)
        got = await asyncio.to_thread(engine.wall_get)
        if not got:
            return Response(status_code=404)
        return Response(got[1], media_type=got[0], headers={"Cache-Control": "private, no-cache"})

    async def wall_post(request, body):
        import base64
        try:
            data = base64.b64decode(str(body.get("data") or ""), validate=True)
        except ValueError:
            raise UserError("Не получилось прочитать картинку")
        await asyncio.to_thread(engine.wall_save, str(body.get("mime") or ""), data)
        return {"settings": engine.settings.public()}

    async def backup_get(request: Request):
        if not allowed(request):
            return JSONResponse({"error": "Нет доступа. Обнови страницу."}, status_code=403)
        full = request.query_params.get("full") == "1"
        try:
            engine.style_check()  # копия стиля — только прочитанного (и запрос окна его не ждёт)
        except UserError as e:
            return JSONResponse({"error": str(e)}, status_code=409)
        try:
            blob, name = await asyncio.to_thread(engine.backup, full)
        except Exception as e:
            log.exception("Не получилось сохранить данные в файл")
            return JSONResponse({"error": f"Не получилось сохранить: {e}"}, status_code=500)
        log.info("Сохранено в файл: %s (%d КБ)", name, len(blob) // 1024)
        return Response(blob, media_type="application/zip", headers={
            "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})

    async def restore(request, body):
        if int(request.headers.get("content-length") or 0) > MAX_UPLOAD:
            raise UserError("Файл больше 1 ГБ — это точно файл Yukogram?")
        data = await request.body()
        if not data:
            raise UserError("Файл пустой")
        return await engine.restore(data)

    async def shortcuts_make(request, body):
        return await engine.make_shortcuts()

    async def autostart_set(request, body):
        return await engine.set_autostart(str(body.get("mode", "")))

    async def data_open(request, body):
        return {"path": engine.open_data_folder()}

    async def migrated_ack(request, body):
        engine.migrated_ack()
        return {"ok": True}

    async def tones_list(request, body):
        return {"tones": engine.tones.list()}

    async def tones_save(request, body):
        engine.tones.upsert(body)
        engine._emit_state()
        return {"tones": engine.tones.list()}

    async def tones_delete(request, body):
        engine.tones.delete(str(body.get("id", "")))
        engine._emit_state()
        return {"tones": engine.tones.list()}

    async def tones_reset(request, body):
        engine.tones.reset()
        engine._emit_state()
        return {"tones": engine.tones.list()}

    async def sandbox(request, body):
        return await engine.sandbox(body)

    async def chat_read(request, body):
        await engine.mark_read(cid(request))
        return {"ok": True}

    async def read_all(request, body):
        return {"chats": await engine.read_all()}

    async def chat_translate(request, body):
        try:
            mid = int(body.get("id"))
        except (TypeError, ValueError):
            raise UserError("Не понял, какое сообщение перевести")
        return {"text": await engine.translate(cid(request), mid)}

    async def chat_summary(request, body):
        return {"text": await engine.summary(cid(request))}

    async def tg_search(request, body):
        return {"items": await engine.search_global(request.query_params.get("q") or "")}

    async def profile_get(request, body):
        return await engine.profile(request.path_params["pid"])

    async def chat_join(request, body):
        return await engine.join(cid(request))

    async def chat_older(request, body):
        try:
            before = int(request.query_params.get("before") or 0)
        except ValueError:
            raise UserError("Неверный запрос")
        return await engine.chat_older(cid(request), before)

    async def chat_around(request, body):
        try:
            mid = int(request.query_params.get("id") or 0)
        except ValueError:
            raise UserError("Неверный запрос")
        return await engine.chat_around(cid(request), mid)

    async def chat_search(request, body):
        return await engine.chat_search(cid(request), request.query_params.get("q") or "")

    async def chat_schedule(request, body):
        try:
            at = float(body.get("at"))
        except (TypeError, ValueError):
            raise UserError("Не понял, когда отправить")
        return {"item": await engine.schedule_send(cid(request), str(body.get("text") or ""), at),
                "scheduled": await engine.scheduled(cid(request))}

    async def chat_scheduled(request, body):
        return {"scheduled": await engine.scheduled(cid(request))}

    async def chat_scheduled_cancel(request, body):
        try:
            mid = int(body.get("id"))
        except (TypeError, ValueError):
            raise UserError("Не понял, какое сообщение отменить")
        return {"scheduled": await engine.cancel_scheduled(cid(request), mid)}

    async def stats_list(request, body):
        pending = engine.style_pending()
        return {"chats": [], **pending} if pending else {"chats": engine.stats_overview()}

    async def stats_chat(request, body):
        engine.style_check()
        return await asyncio.to_thread(engine.chat_stats, request.path_params["sid"])

    async def shot_save(request, body):
        import base64
        try:
            data = base64.b64decode(str(body.get("data") or ""), validate=True)
        except ValueError:
            raise UserError("Не получилось прочитать картинку")
        return {"path": await asyncio.to_thread(engine.save_shot, data)}

    async def promises_list(request, body):
        return engine.promises_list()

    async def promise_action(request, body):
        try:
            minutes = int(body.get("minutes") or 60)
        except (TypeError, ValueError):
            minutes = 60
        engine.promise_action(request.path_params["pid"], str(body.get("action") or ""), minutes)
        return engine.promises_list()

    async def chat_remind(request, body):
        try:
            mid, minutes = int(body.get("id")), int(body.get("minutes") or 60)
        except (TypeError, ValueError):
            raise UserError("Не понял, про какое сообщение напомнить")
        return {"item": await engine.remind(cid(request), mid, minutes)}

    async def digest_get(request, body):
        return await engine.digest(request.query_params.get("day") or None)

    async def export_chats(request, body):
        return await engine.export_chats()

    async def archive_list(request, body):
        q = request.query_params
        return engine.archive_list(q.get("kind") or "all", q.get("q") or "", q.get("chat") or "")

    async def archive_search(request, body):
        q = request.query_params
        return engine.archive_search(q.get("q") or "", q.get("chat") or "")

    async def archive_forget(request, body):
        try:
            engine.archive_forget(str(body.get("chat") or ""), int(body.get("id")))
        except (TypeError, ValueError):
            raise UserError("Не понял, какое сообщение убрать")
        return {"ok": True}

    async def archive_clear(request, body):
        engine.archive_clear()
        return {"ok": True}

    async def archive_clear_chat(request, body):
        return engine.archive_clear_chat(str(body.get("chat", "")))

    async def journal(request, body):
        return {"items": engine.journal.list(400)}

    async def changelog(request, body):
        from . import __version__
        from .changelog import CHANGELOG
        return {"version": __version__, "versions": CHANGELOG}

    async def fc_check(request, body):
        try:
            return await engine.file_check(str(body.get("cid", "")), int(body.get("mid")), force=bool(body.get("force")))
        except (TypeError, ValueError):
            raise UserError("Не понял, какой файл проверить")

    async def fc_get(request, body):
        return engine.file_check_get(request.query_params.get("key", ""))

    async def fc_upload(request, body):
        name = urllib.parse.unquote(request.headers.get("x-filename", "") or "файл")
        if int(request.headers.get("content-length") or 0) > 200 * 1024 * 1024:
            raise UserError("Файл больше 200 МБ — выбери его кнопкой «Выбрать файл», так он проверится по месту")
        data = await request.body()
        if not data:
            raise UserError("Файл пустой")
        return await engine.file_check_bytes(name, data)

    async def fc_pick(request, body):
        return await engine.file_check_pick()

    async def fc_path(request, body):
        return await engine.file_check_path(str(body.get("path", "")))

    async def fc_downloads(request, body):
        return await engine.file_check_downloads()

    async def fc_history(request, body):
        return engine.file_check_history()

    async def fc_explain(request, body):
        return await engine.file_check_explain(str(body.get("key", "")))

    async def fc_mark(request, body):
        return await engine.file_check_mark(str(body.get("key", "")), str(body.get("mark", "")))

    async def protect_dismiss(request, body):
        return engine.scam_dismiss(*msg_ref(body))

    async def protect_block(request, body):
        return await engine.scam_block(*msg_ref(body))

    async def protect_link(request, body):
        return engine.link_check(str(body.get("url") or ""), str(body.get("shown") or ""))

    async def protect_get(request, body):
        return await engine.protect_overview()

    async def protect_kick(request, body):
        return await engine.device_kick(body.get("hash"))

    async def protect_kick_others(request, body):
        return await engine.device_kick_others(body.get("hashes"))  # ровно то, что ты подтвердил в окне

    async def protect_trust(request, body):
        return engine.device_trust(body.get("hash"), bool(body.get("yes")))

    async def protect_code(request, body):
        return await engine.login_code()

    async def rep_set(request, body):
        try:
            value = int(body.get("value", 0))
        except (TypeError, ValueError):
            raise UserError("Непонятная отметка")
        return await engine.rep_set(str(body.get("entity", "")), str(body.get("kind", "")), str(body.get("name", "")),
                                    value)

    async def learn_get(request, body):
        return engine.learn_summary()

    async def learn_sync(request, body):
        return await engine.learn_sync()

    async def learn_forget(request, body):
        return await engine.learn_forget(str(body.get("key", "")))

    async def learn_reset(request, body):
        return await engine.learn_reset()

    async def limits_get(request, body):
        return await engine.limits_refresh()

    async def limits_probe(request, body):
        return await engine.limits_probe()

    async def claude_usage(request, body):
        return await engine.claude_usage(bool(body.get("force")))

    async def quit_(request, body):
        log.info("Выключение по кнопке в интерфейсе")
        asyncio.get_running_loop().call_later(0.3, quit_app)
        return {"ok": True}

    async def control(request: Request):
        """Команды от значка в трее: состояние, пауза, выключение."""
        ok = bool(CONTROL) and request.headers.get("host", "") in hosts \
            and secrets.compare_digest(request.headers.get("x-control", ""), CONTROL)
        if not ok:
            return JSONResponse({"error": "forbidden"}, status_code=403)
        action = request.path_params["action"]
        if action == "state":  # api — версия договора «значок в трее ↔ программа»: меняется, только если он ломается
            return JSONResponse({"paused": engine.settings["paused"], "tg": engine.tg.state, "api": CONTROL_API,
                                 "version": __version__})
        if action == "pause" and request.method == "POST":
            try:
                body = await request.json()
            except ValueError:
                body = {}
            engine.set_paused(bool(body.get("paused")))
            return JSONResponse({"paused": engine.settings["paused"]})
        if action == "quit" and request.method == "POST":
            log.info("Выключение из трея")
            asyncio.get_running_loop().call_later(0.2, quit_app)
            return JSONResponse({"ok": True})
        return JSONResponse({"error": "unknown"}, status_code=404)

    async def demo_incoming(request, body):
        if not engine.demo:
            raise UserError("Только в демо-режиме")
        media = str(body.get("media") or "")
        await engine.tg.simulate(str(body.get("chat_id")), str(body.get("text") or ("" if media else "привет")),
                                 media=media if media in ("photo", "voice", "video", "sticker") else "")
        return {"ok": True}

    async def demo_scenario(request, body):
        return await engine.demo_scenario(str(body.get("name") or ""), str(body.get("chat_id") or ""))

    def r(path: str, fn, methods=("GET",)):
        return Route(path, api(fn), methods=list(methods))

    P = ("POST",)
    routes = [
        Route("/", index),
        Route("/ping", ping),
        Route("/api/events", events),
        r("/api/state", get_state),
        r("/api/settings", post_settings, P),
        r("/api/pause", post_pause, P),
        r("/api/ai/check", ai_check, P),
        r("/api/ai/cc/status", cc_status, P),
        r("/api/ai/cc/{action}", cc_action, P),
        r("/api/tg/start", tg_start, P),
        r("/api/tg/code", tg_code, P),
        r("/api/tg/signin", tg_signin, P),
        r("/api/tg/password", tg_password, P),
        r("/api/tg/logout", tg_logout, P),
        r("/api/chats", chats),
        r("/api/chats/{cid}", chat_view),
        r("/api/chats/{cid}/config", chat_config, P),
        r("/api/chats/{cid}/suggest", chat_suggest, P),
        r("/api/chats/{cid}/send", chat_send, P),
        r("/api/chats/{cid}/upload", chat_upload, P),
        r("/api/chats/{cid}/upload_drop", chat_upload_drop, P),
        r("/api/chats/{cid}/send_files", chat_send_files, P),
        r("/api/chats/{cid}/send_voice", chat_send_voice, P),
        r("/api/chats/{cid}/send_cancel", chat_send_cancel, P),
        r("/api/chats/{cid}/send_doc", chat_send_doc, P),
        r("/api/chats/{cid}/msgs/edit", msg_edit, P),
        r("/api/chats/{cid}/msgs/delete", msg_delete, P),
        r("/api/chats/{cid}/msgs/forward", msg_forward, P),
        r("/api/chats/{cid}/msgs/pin", msg_pin, P),
        r("/api/chats/{cid}/msgs/unpin", msg_unpin, P),
        r("/api/chats/{cid}/msgs/react", msg_react, P),
        r("/api/chats/{cid}/pins", chat_pins),
        r("/api/chats/{cid}/msgs/download", msg_download, P),
        r("/api/chats/{cid}/msgs/download_cancel", msg_download_cancel, P),
        r("/api/chats/{cid}/msgs/listened", msg_listened, P),
        r("/api/chats/{cid}/msgs/vote", msg_vote, P),
        r("/api/chats/{cid}/msgs/vote_retract", msg_vote_retract, P),
        r("/api/chats/{cid}/msgs/press", msg_press, P),
        r("/api/chats/{cid}/poll", chat_poll, P),
        r("/api/chats/{cid}/bot", chat_bot),
        r("/api/stickers", stickers_get),
        r("/api/stickers/{sid}", sticker_set_get),
        r("/api/gifs", gifs_get),
        Route("/api/thumb/{doc}", thumb_get),
        Route("/api/voice/{cid}/{mid:int}", voice_get),
        Route("/api/stream/{cid}/{mid:int}", stream_get, methods=["GET", "HEAD"]),
        r("/api/chats/{cid}/menu", chat_menu),
        r("/api/chats/{cid}/do", chat_do, P),
        r("/api/new_chat", new_chat, P),
        r("/api/contacts", contacts_get),
        r("/api/contacts/add", contact_add, P),
        r("/api/contacts/{uid}/save", contact_save, P),
        r("/api/contacts/{uid}/delete", contact_delete, P),
        r("/api/me", me_get),
        r("/api/me/save", me_save, P),
        r("/api/me/username/check", me_username_check, P),
        r("/api/me/username/save", me_username_save, P),
        Route("/api/me/photo", me_photo_get),
        r("/api/me/photo/set", me_photo_set, P),
        r("/api/me/photo/delete", me_photo_delete, P),
        r("/api/me/privacy", me_privacy_get),
        r("/api/me/privacy/set", me_privacy_set, P),
        r("/api/chats/{cid}/dismiss", chat_dismiss, P),
        r("/api/chats/{cid}/read", chat_read, P),
        r("/api/chats/{cid}/translate", chat_translate, P),
        r("/api/chats/{cid}/summary", chat_summary, P),
        r("/api/read_all", read_all, P),
        r("/api/chats/{cid}/remind", chat_remind, P),
        r("/api/promises", promises_list),
        r("/api/chats/{cid}/schedule", chat_schedule, P),
        r("/api/tg/search", tg_search),
        r("/api/profile/{pid}", profile_get),
        r("/api/chats/{cid}/join", chat_join, P),
        r("/api/chats/{cid}/older", chat_older),
        r("/api/chats/{cid}/around", chat_around),
        r("/api/chats/{cid}/search", chat_search),
        r("/api/chats/{cid}/scheduled", chat_scheduled),
        r("/api/chats/{cid}/scheduled/cancel", chat_scheduled_cancel, P),
        r("/api/stats", stats_list),
        r("/api/stats/{sid}", stats_chat),
        r("/api/shot", shot_save, P),
        r("/api/promises/{pid}", promise_action, P),
        r("/api/digest", digest_get),
        r("/api/export/chats", export_chats, P),
        r("/api/jobs/{jid}/{action}", job_action, P),
        r("/api/style", style_get),
        r("/api/style/upload", style_upload, P),
        r("/api/style/owner", style_owner, P),
        r("/api/style/remove", style_remove, P),
        r("/api/style/profile", style_profile, P),
        r("/api/style/profile/build", style_profile_build, P),
        r("/api/style/learn", style_learn, P),
        r("/api/people", people_list),
        r("/api/people/{key}", person_get),
        r("/api/people/{key}/card", person_card, P),
        r("/api/people/{key}/card/build", person_card_build, P),
        r("/api/people/{key}/card/undo", person_card_undo, P),
        r("/api/prompts/{rid}", prompt_get),
        r("/api/stt/install", stt_install, P),
        r("/api/stt/cancel", stt_cancel, P),
        Route("/api/backup", backup_get),
        Route("/api/media/{cid}/{mid}", media_get),
        Route("/api/avatar/{cid}", avatar_get),
        Route("/api/ui/wall", wall_get),
        r("/api/ui/wall/save", wall_post, P),
        r("/api/restore", restore, P),
        r("/api/data/open", data_open, P),
        r("/api/open-folder", open_folder, P),
        r("/api/autostart", autostart_set, P),
        r("/api/shortcuts", shortcuts_make, P),
        r("/api/migrated/ack", migrated_ack, P),
        r("/api/tones", tones_list),
        r("/api/tones/save", tones_save, P),
        r("/api/tones/delete", tones_delete, P),
        r("/api/tones/reset", tones_reset, P),
        r("/api/sandbox", sandbox, P),
        r("/api/journal", journal),
        r("/api/archive", archive_list),
        r("/api/archive/search", archive_search),
        r("/api/archive/forget", archive_forget, P),
        r("/api/archive/clear", archive_clear, P),
        r("/api/archive/clear_chat", archive_clear_chat, P),
        r("/api/changelog", changelog),
        r("/api/demo/incoming", demo_incoming, P),
        r("/api/demo/scenario", demo_scenario, P),
        r("/api/quit", quit_, P),
        r("/api/limits", limits_get),
        r("/api/filecheck", fc_check, P),
        r("/api/filecheck/get", fc_get),
        r("/api/filecheck/upload", fc_upload, P),
        r("/api/filecheck/pick", fc_pick, P),
        r("/api/filecheck/path", fc_path, P),
        r("/api/filecheck/downloads", fc_downloads),
        r("/api/filecheck/history", fc_history),
        r("/api/filecheck/explain", fc_explain, P),
        r("/api/filecheck/mark", fc_mark, P),
        r("/api/protect", protect_get),
        r("/api/protect/kick", protect_kick, P),
        r("/api/protect/kick-others", protect_kick_others, P),
        r("/api/protect/trust", protect_trust, P),
        r("/api/protect/code", protect_code, P),
        r("/api/protect/dismiss", protect_dismiss, P),
        r("/api/protect/block", protect_block, P),
        r("/api/protect/link", protect_link, P),
        r("/api/rep", rep_set, P),
        r("/api/learn", learn_get),
        r("/api/learn/sync", learn_sync, P),
        r("/api/learn/forget", learn_forget, P),
        r("/api/learn/reset", learn_reset, P),
        r("/api/limits/probe", limits_probe, P),
        r("/api/claude/usage", claude_usage, P),
        Route("/api/control/{action}", control, methods=["GET", "POST"]),
        Mount("/static", Static(directory=str(WEB)), name="static"),
    ]

    @contextlib.asynccontextmanager
    async def lifespan(app):
        await engine.start()
        try:
            yield
        finally:
            await engine.stop()

    app = Starlette(routes=routes, lifespan=lifespan)
    return app


async def serve(port: int, open_browser: bool = True, demo: bool = False, launcher: bool = False,
                started: float | None = None) -> None:
    """started — когда программа начала запускаться (time.monotonic): от него считается время запуска в журнале."""
    import time

    import uvicorn

    engine = Engine(demo=demo, started=started)
    app = create_app(engine, port)
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False,
                            lifespan="on", timeout_graceful_shutdown=2)
    server = uvicorn.Server(config)
    app.state.stop = lambda: setattr(server, "should_exit", True)
    url = f"http://127.0.0.1:{port}"
    from .config import DATA_DIR
    server_file = DATA_DIR / "server.json"

    async def announce() -> None:
        while not server.started:
            if server.should_exit:
                return
            await asyncio.sleep(0.1)
        try:  # адрес для значка в трее и повторного запуска
            server_file.write_text(json.dumps({"url": url, "pid": os.getpid()}), encoding="utf-8")
        except OSError:
            pass
        if started is not None:  # с этого мгновения Yukogram.exe открывает окно
            log.info("Окно можно открывать: запуск за %.1f с", time.monotonic() - started)
        if CONTROL:  # запущен из Yukogram.exe: консоли нет, это пишется в журнал
            print(f"Yukogram работает: {url}" + (" (демо-режим)" if demo else ""), flush=True)
        else:
            print()
            print(f"  Yukogram работает: {url}" + ("  (демо-режим)" if demo else ""))
            print("  Окно браузера откроется само. Не закрывай это окно — пока оно открыто, Yukogram отвечает.")
            print("  Остановить: Ctrl+C или просто закрыть окно.")
            print()
        if open_browser:
            webbrowser.open(url)

    asyncio.create_task(announce())
    if launcher:  # лаунчер пропал — выключаемся аккуратно, а не работаем дальше «без значка»
        loop = asyncio.get_running_loop()

        def gone() -> None:
            log.warning("Yukogram.exe закрылся — выключаюсь вслед за ним")
            loop.call_soon_threadsafe(app.state.stop)

        parent.watch(gone)
    try:
        await server.serve()
    finally:
        try:
            server_file.unlink()
        except OSError:
            pass
