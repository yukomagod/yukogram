"""Распознавание голосовых на этом компьютере (Whisper) — когда Telegram сам не расшифровывает.

Claude звук не принимает, а Telegram расшифровывает голосовые бесплатно только с Premium (без него —
пару штук в неделю). Поэтому Yukogram один раз скачивает распознаватель речи faster-whisper с моделью
small (около 0,6 ГБ) в %LOCALAPPDATA%\\Yukogram\\stt — общую папку для всех версий — и дальше расшифровывает
голосовые сам: бесплатно, звук никуда не уходит.

Как ставится (без pip в программе и без прав администратора):
  1. pip.pyz — официальный pip одним файлом с bootstrap.pypa.io;
  2. им — библиотеки закреплённых версий (только готовые сборки) в stt\\lib;
  3. модель Systran/faster-whisper-small (зафиксированная ревизия) с Hugging Face — с докачкой
     и проверкой SHA-256;
  4. проверочный запуск. Пока всё не прошло, папка не считается установленной (ready.json).

Распознаёт отдельный процесс (stt_worker.py): если нативная библиотека упадёт, Yukogram останется жив.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from .paths import data_dir

log = logging.getLogger("yukogram")

ROOT = data_dir().parent / "stt"
WORKER = Path(__file__).resolve().parent / "stt_worker.py"
PIP_URL = "https://bootstrap.pypa.io/pip/pip.pyz"
WHISPER = "faster-whisper==1.2.1"
# Только то, что нужно для распознавания: без onnxruntime (фильтр тишины не используется)
PACKAGES = ["ctranslate2==4.8.4", "av>=12,<20", "tokenizers>=0.13,<1", "huggingface-hub==0.36.2",
            "numpy>=1.26,<3", "tqdm"]
MODEL_REPO = "Systran/faster-whisper-small"
MODEL_REV = "536b0662742c02347bc0e980a01041f333bce120"
MODEL_FILES = {  # файл → SHA-256 (у мелких файлов на Hugging Face его нет — их проверяет проверочный запуск)
    "config.json": "",
    "tokenizer.json": "",
    "vocabulary.txt": "",
    "model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
}
SIZE_MB = 600
NEED_FREE = 1500 * 1024 * 1024  # места на диске нужно с запасом
FORMAT = 1


class STTError(Exception):
    pass


class Cancelled(STTError):
    pass


def _no_window() -> dict:
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def _kill(p: subprocess.Popen) -> None:
    if os.name == "nt":
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, timeout=10,
                           **_no_window())
    with contextlib.suppress(OSError):
        p.kill()
    with contextlib.suppress(OSError, ValueError, subprocess.SubprocessError):
        p.communicate(timeout=5)


def _run(args: list[str], timeout: float, cancel: threading.Event | None = None,
         log_file: Path | None = None) -> tuple[int, str]:
    """Запускает процесс, ждёт с таймаутом и отменой. Возвращает (код, вывод)."""
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP")}
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        p = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             env=env, **_no_window())
    except OSError as e:
        raise STTError(f"не запускается {Path(args[0]).name}: {e}")
    deadline = time.monotonic() + timeout
    while True:
        try:
            out, _ = p.communicate(timeout=0.5)
            break
        except subprocess.TimeoutExpired:
            if cancel is not None and cancel.is_set():
                _kill(p)
                raise Cancelled("отменено")
            if time.monotonic() > deadline:
                _kill(p)
                raise STTError("слишком долго")
    text = out.decode("utf-8", "replace")
    if log_file is not None:
        with contextlib.suppress(OSError), open(log_file, "a", encoding="utf-8") as f:
            f.write(f"\n$ {' '.join(args[:3])} …\n{text}\n")
    return p.returncode, text


def _last_json(text: str) -> dict:
    for line in reversed(text.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            with contextlib.suppress(ValueError):
                data = json.loads(line)
                if isinstance(data, dict):
                    return data
    return {}


class Local:
    """Распознаватель на этом компьютере: ставится один раз, потом расшифровывает голосовые."""

    def __init__(self, root: Path | None = None, python: str | None = None) -> None:
        self.root = Path(root or ROOT)
        self.python = python or sys.executable
        self.lib = self.root / "lib"
        self.model = self.root / "model-small"
        self.ready_file = self.root / "ready.json"
        self.state: dict = {"installing": False, "stage": "", "done": 0, "total": 0, "error": "", "at": 0.0}
        self._cancel = threading.Event()
        self._slot = threading.Semaphore(1)  # одно распознавание за раз — процессор не резиновый

    # ---- состояние ----

    def ready(self) -> bool:
        try:
            info = json.loads(self.ready_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        return isinstance(info, dict) and info.get("format") == FORMAT and self.model.is_dir() and self.lib.is_dir()

    def status(self) -> dict:
        return {"installed": self.ready(), "size_mb": SIZE_MB, "folder": str(self.root), **self.state}

    def _stage(self, stage: str, done: int = 0, total: int = 0) -> None:
        self.state.update(stage=stage, done=done, total=total)

    # ---- установка ----

    def install(self) -> None:
        """Ставит распознаватель (в отдельном потоке). Бросает STTError с понятным текстом."""
        if self.ready():
            return
        self._cancel.clear()
        self.state.update(installing=True, error="", at=time.time())
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            free = shutil.disk_usage(self.root).free
            if free < NEED_FREE:
                raise STTError(f"на диске мало места: нужно около {NEED_FREE // 2**20} МБ, свободно {free // 2**20} МБ")
            log_file = self.root / "install.log"
            pip = self.root / "pip.pyz"
            if not pip.is_file():
                self._stage("Скачиваю установщик")
                self._download(PIP_URL, pip)
            if not self.lib.is_dir():
                self._stage("Скачиваю библиотеки распознавания (около 80 МБ)")
                tmp = self.root / "lib.tmp"
                shutil.rmtree(tmp, ignore_errors=True)
                boot = ("import sys, runpy; sys.path.insert(0, sys.argv.pop(1)); sys.argv[0] = 'pip'; "
                        "runpy.run_module('pip', run_name='__main__', alter_sys=True)")
                base = [self.python, "-X", "utf8", "-c", boot, str(pip), "install", "--target", str(tmp),
                        "--only-binary=:all:", "--no-input", "--disable-pip-version-check",
                        "--no-warn-script-location", "--no-compile", "--progress-bar", "off"]
                for extra in (PACKAGES, ["--no-deps", WHISPER]):
                    code, out = _run(base + extra, timeout=1800, cancel=self._cancel, log_file=log_file)
                    if code != 0:
                        tail = " ".join(out.strip().splitlines()[-3:])[-300:]
                        raise STTError(f"не установились библиотеки: {tail or f'код {code}'}")
                shutil.rmtree(self.lib, ignore_errors=True)
                os.replace(tmp, self.lib)
            if not self.model.is_dir():
                tmp = self.root / "model-small.tmp"
                tmp.mkdir(parents=True, exist_ok=True)
                for name, sha in MODEL_FILES.items():
                    url = f"https://huggingface.co/{MODEL_REPO}/resolve/{MODEL_REV}/{name}"
                    self._stage("Скачиваю модель распознавания речи (около 480 МБ)" if name == "model.bin"
                                else "Скачиваю модель распознавания речи")
                    self._download(url, tmp / name, sha256=sha)
                shutil.rmtree(self.model, ignore_errors=True)
                os.replace(tmp, self.model)
            self._stage("Проверяю, что всё работает")
            code, out = _run([self.python, "-X", "utf8", str(WORKER), "--lib", str(self.lib), "--model",
                              str(self.model), "--check"], timeout=300, cancel=self._cancel, log_file=log_file)
            res = _last_json(out)
            if not res.get("ok"):
                raise STTError(f"проверочный запуск не удался: {res.get('error') or out.strip()[-300:]}")
            tmp_ready = self.ready_file.with_name("ready.json.tmp")
            tmp_ready.write_text(json.dumps({"format": FORMAT, "whisper": WHISPER, "model": MODEL_REPO,
                                             "revision": MODEL_REV, "at": int(time.time())}), encoding="utf-8")
            os.replace(tmp_ready, self.ready_file)
            self._stage("Готово")
        except Cancelled:
            self.state["error"] = "установка отменена"
            raise
        except STTError as e:
            self.state["error"] = str(e)
            raise
        except OSError as e:
            self.state["error"] = f"ошибка диска или сети: {e}"
            raise STTError(self.state["error"])
        finally:
            self.state["installing"] = False

    def cancel(self) -> None:
        self._cancel.set()

    def _download(self, url: str, dest: Path, sha256: str = "") -> None:
        """Скачивание с докачкой: оборвалось — продолжит с того же байта. С проверкой SHA-256, если она есть."""
        from .llm import _CTX  # корни Windows + certifi
        part = dest.with_name(dest.name + ".part")
        if dest.is_file():
            if not sha256 or _sha256(dest) == sha256:
                return
            dest.unlink()
        for attempt in range(5):
            have = part.stat().st_size if part.exists() else 0
            req = urllib.request.Request(url, headers={"User-Agent": "Yukogram", **({"Range": f"bytes={have}-"} if have else {})})
            try:
                with urllib.request.urlopen(req, timeout=60, context=_CTX) as r:
                    if have and r.status != 206:  # сервер не умеет докачку — начинаем заново
                        have = 0
                    total = have + int(r.headers.get("Content-Length") or 0)
                    with open(part, "ab" if have else "wb") as f:
                        done = have
                        while True:
                            if self._cancel.is_set():
                                raise Cancelled("отменено")
                            chunk = r.read(1 << 20)
                            if not chunk:
                                break
                            f.write(chunk)
                            done += len(chunk)
                            self.state.update(done=done, total=total)
                break
            except Cancelled:
                raise
            except (OSError, ValueError) as e:
                if attempt == 4:
                    raise STTError(f"не скачался {dest.name}: {e}")
                time.sleep(2 + attempt * 3)
        if sha256 and _sha256(part) != sha256:
            part.unlink()
            raise STTError(f"файл {dest.name} скачался повреждённым — попробуй ещё раз")
        os.replace(part, dest)

    # ---- распознавание ----

    def transcribe(self, audio: Path, duration: int = 0, cancel: threading.Event | None = None) -> dict:
        """Расшифровка файла (ogg/opus, mp3, wav…) — {"text", "lang", "dur"}. Медленно: вызывать в потоке."""
        if not self.ready():
            raise STTError("распознавание речи на этом компьютере ещё не установлено")
        timeout = 90 + max(0, int(duration)) * 3
        with self._slot:
            code, out = _run([self.python, "-X", "utf8", str(WORKER), "--lib", str(self.lib), "--model",
                              str(self.model), "--audio", str(audio)], timeout=timeout, cancel=cancel)
        res = _last_json(out)
        if res.get("error") or "text" not in res:
            raise STTError(f"не получилось распознать: {res.get('error') or out.strip()[-200:] or f'код {code}'}")
        return res


    def video(self, path: Path, frames: int = 4, speech: bool = False, duration: int = 0,
              cancel: threading.Event | None = None) -> dict:
        """Видео: {"frames": [{"t", "jpeg"(base64)}], "dur", "audio", "text"} — кадры и (если просили) речь."""
        if not self.ready():
            raise STTError("распознавание на этом компьютере ещё не установлено")
        args = [self.python, "-X", "utf8", str(WORKER), "--lib", str(self.lib), "--model", str(self.model),
                "--video", str(path), "--frames", str(frames)] + (["--speech"] if speech else [])
        with self._slot:
            code, out = _run(args, timeout=120 + max(0, int(duration)) * (3 if speech else 0), cancel=cancel)
        res = _last_json(out)
        if res.get("error") or "frames" not in res:
            raise STTError(f"не получилось разобрать видео: {res.get('error') or out.strip()[-200:] or f'код {code}'}")
        return res


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
