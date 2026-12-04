"""Yukogram — запуск программы.

Windows: двойной клик по Yukogram.exe (он сам скачает Python и запустит этот файл).
Вручную:  python main.py            — обычный запуск
          python main.py --demo     — посмотреть интерфейс без Telegram и ключа ИИ
Данные (стиль, настройки, вход в Telegram) хранятся в общей папке пользователя — см. yukogram/paths.py.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import logging.handlers
import os
import socket
import sys
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def running_version(port: int) -> str | None:
    """Версия Yukogram, который уже работает на этом порту ("" — старая, без номера), или None."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=1.5) as r:
            text = r.read().decode("utf-8", "replace").strip()
    except Exception:
        return None
    for name in ("yukogram", "dvoinik"):  # «dvoinik» — так отвечал на /ping Yukogram, пока звался «Двойник»
        if text.startswith(name):
            return text[len(name):].strip()
    return None


def stop_running(port: int, wait: float = 25.0) -> bool:
    """Просит Yukogram на этом порту выключиться (как кнопка «Выключить») и ждёт, пока порт освободится."""
    import json
    import re
    import time
    base = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(base + "/", timeout=3) as r:
            html = r.read().decode("utf-8", "replace")
        m = re.search(r'DV_TOKEN = "([^"]+)"', html)
        if not m:
            return False
        req = urllib.request.Request(base + "/api/quit", data=json.dumps({}).encode(), method="POST",
                                     headers={"X-Token": m.group(1), "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=5).read()
    except Exception:
        return False
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if port_free(port):
            time.sleep(1.5)  # пусть он допишет файлы и отпустит вход в Telegram
            return True
        time.sleep(0.5)
    return False


def main() -> None:
    import time
    started = time.monotonic()  # от этого мгновения журнал считает «окно можно открывать», «Telegram подключился»
    if sys.stdout is None or sys.stderr is None:  # запуск без консоли (pythonw)
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    if sys.version_info < (3, 10):
        print("Нужен Python 3.10 или новее: https://www.python.org/downloads/")
        sys.exit(1)
    ap = argparse.ArgumentParser(description="Yukogram — отвечает в Telegram так, как пишешь ты")
    ap.add_argument("--port", type=int, default=8765, help="порт локального сервера (по умолчанию 8765)")
    ap.add_argument("--no-browser", action="store_true", help="не открывать браузер автоматически")
    ap.add_argument("--demo", action="store_true", help="демо-режим без Telegram и ключа ИИ")
    ap.add_argument("--launcher", action="store_true", help=argparse.SUPPRESS)  # запуск из Yukogram.exe
    args = ap.parse_args()

    sys.path.insert(0, str(ROOT))
    lib = ROOT / "lib"  # библиотеки, которые идут вместе с программой
    if lib.is_dir():
        sys.path.insert(1, str(lib))
    from yukogram import __version__, paths

    if args.demo:  # демо хранит свои выдуманные данные отдельно
        os.environ["YUKOGRAM_DATA"] = str(paths.data_dir().parent / "data-demo")

    import importlib.util
    needed = ["starlette", "uvicorn", "bs4"] + ([] if args.demo else ["telethon"])
    for mod in needed:
        try:
            if mod == "telethon":  # только ищем: загружается он пару секунд — уже в работе, пока окно показывает чаты
                found = importlib.util.find_spec(mod) is not None
            else:
                __import__(mod)
                found = True
        except (ImportError, ValueError):
            found = False
        if not found:
            print(f"Не хватает библиотеки «{mod}». Запусти Yukogram.exe или выполни: pip install -r requirements.txt")
            sys.exit(1)

    from yukogram.config import DATA_DIR

    port = args.port
    if not port_free(port):
        ver = running_version(port)
        if ver is not None:
            if args.launcher:
                # Окно показывает Yukogram.exe; браузер тут не к месту. Сюда попадаем, только если старая копия
                # осталась работать без лаунчера — просим её выключиться и занимаем её место.
                if stop_running(port):
                    print("Предыдущая копия Yukogram работала без значка у часов — выключил её.")
                else:
                    print("Yukogram уже запущен отдельно и не выключается. Закрой его (или перезагрузи компьютер) "
                          "и запусти Yukogram снова.")
                    sys.exit(3)
            elif ver == __version__:
                print("Yukogram уже запущен — открываю его в браузере.")
                webbrowser.open(f"http://127.0.0.1:{port}")
            else:
                print(f"Уже работает другая версия Yukogram{(' (' + ver + ')') if ver else ''}. "
                      f"Выключи её (значок у часов → «Выключить») и запусти версию {__version__} снова.")
                sys.exit(3)
            if not args.launcher:
                return
        if not port_free(port):
            port = next((p for p in range(port + 1, port + 40) if port_free(p)), port)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    moved = None
    if not args.demo:
        try:  # первый запуск новой версии: забираем стиль и настройки из папки data старой версии
            from yukogram import migrate
            moved = migrate.run(DATA_DIR, ROOT)
        except Exception as e:  # перенос не должен мешать запуску
            print(f"Не получилось перенести данные из старой версии: {e}")
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    try:
        handlers.append(logging.handlers.RotatingFileHandler(DATA_DIR / "log.txt", maxBytes=1_000_000,
                                                             backupCount=1, encoding="utf-8"))
    except OSError:
        pass
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S", handlers=handlers)
    logging.getLogger("telethon").setLevel(logging.WARNING)
    log = logging.getLogger("yukogram")
    log.info("Yukogram %s, данные: %s", __version__, DATA_DIR)
    if moved:
        log.info("Перенёс данные из %s: файлов %d%s", moved["from"], moved["files"],
                 f", не удалось скопировать {len(moved['skipped'])}" if moved["skipped"] else "")

    from yukogram.server import serve
    try:
        asyncio.run(serve(port, open_browser=not args.no_browser, demo=args.demo, launcher=args.launcher,
                          started=started))
    except KeyboardInterrupt:
        pass
    print("Yukogram остановлен.")


if __name__ == "__main__":
    main()
