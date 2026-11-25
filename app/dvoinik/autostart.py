"""Автозапуск вместе с Windows.

Запись «Dvoinik» в HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run — обычный способ
автозапуска программ для одного пользователя, права администратора не нужны.
Режимы: off — не запускать; tray — тихо запускаться у часов (Dvoinik.exe --tray);
window — запускаться и сразу открывать окно.

Путь к Dvoinik.exe передаёт сам Dvoinik.exe (переменная DVOINIK_EXE). Новая версия при запуске
переписывает путь на себя — поэтому после обновления автоматически запускается она, а не старая.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "Dvoinik"
MODES = ("off", "tray", "window")
IS_WINDOWS = os.name == "nt"

try:  # есть только в Windows
    import winreg  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - на Linux и macOS
    winreg = None


def exe_path() -> str:
    return os.environ.get("DVOINIK_EXE", "")


def available() -> tuple[bool, str]:
    if not IS_WINDOWS or winreg is None:
        return False, "Автозапуск есть только в Windows."
    exe = exe_path()
    if not exe or not os.path.isfile(exe):
        return False, "Автозапуск можно включить, когда Двойник запущен через Dvoinik.exe."
    return True, ""


def command(mode: str, exe: str | None = None) -> str:
    cmd = f'"{exe or exe_path()}"'
    return cmd + " --tray" if mode == "tray" else cmd


def parse(cmd: str) -> tuple[str, str]:
    """Команда из реестра → (режим, путь к exe)."""
    cmd = (cmd or "").strip()
    if not cmd:
        return "off", ""
    m = re.match(r'^"([^"]+)"(.*)$', cmd) or re.match(r"^(\S+)(.*)$", cmd)
    path, rest = (m.group(1), m.group(2)) if m else (cmd, "")
    mode = "tray" if re.search(r"(^|\s)[-/]{1,2}tray(\s|$)", rest, re.I) else "window"
    return mode, path


def _read_value() -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as k:
            value, _ = winreg.QueryValueEx(k, VALUE)
            return str(value or "")
    except OSError:
        return ""


def _write_value(cmd: str | None) -> None:
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if cmd is None:
            try:
                winreg.DeleteValue(k, VALUE)
            except FileNotFoundError:
                pass
        else:
            winreg.SetValueEx(k, VALUE, 0, winreg.REG_SZ, cmd)


def _same_path(a: str, b: str) -> bool:
    try:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
    except (TypeError, ValueError):
        return False


def state() -> dict:
    ok, reason = available()
    if not ok:
        return {"available": False, "reason": reason, "mode": "off", "other": False}
    mode, path = parse(_read_value())
    return {"available": True, "reason": "", "mode": mode,
            "other": mode != "off" and not _same_path(path, exe_path())}


def startup_folder() -> Path | None:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _remove_old_shortcuts() -> list[str]:
    """Раньше README советовал положить ярлык в папку автозагрузки — убираем его,
    чтобы Двойник не запускался дважды."""
    folder = startup_folder()
    removed: list[str] = []
    if not folder or not folder.is_dir():
        return removed
    for p in folder.glob("*.lnk"):
        if p.name.lower().startswith(("dvoinik", "двойник")):
            try:
                p.unlink()
                removed.append(p.name)
            except OSError:
                pass
    return removed


# WScript.Shell сохраняет ярлык через кодировку Windows для старых программ (часто западную, 1252), и
# кириллица в имени файла превращается в «???». Поэтому сохраняем под латинским именем и переименовываем.
SHORTCUT_PS = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    "$sh=New-Object -ComObject WScript.Shell;"
    "foreach($dir in @([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Programs'))){"
    "if(-not $dir){continue};"
    "$tmp=Join-Path $dir 'Dvoinik-new.lnk';$p=Join-Path $dir ($env:DV_NAME+'.lnk');"
    "$l=$sh.CreateShortcut($tmp);"
    "$l.TargetPath=$env:DV_EXE;$l.Arguments='';$l.WorkingDirectory=$env:DV_DIR;"
    "$l.IconLocation=$env:DV_EXE+',0';$l.Description=$env:DV_DESC;$l.Save();"
    "Move-Item -LiteralPath $tmp -Destination $p -Force;$p}"
)


def make_shortcuts() -> list[str]:
    """Ярлыки «Двойник» на рабочем столе и в меню «Пуск» — запуск как обычного приложения, с окном.
    Возвращает пути созданных ярлыков."""
    import subprocess
    ok, reason = available()
    if not ok:
        raise RuntimeError(reason)
    exe = exe_path()
    env = dict(os.environ, DV_EXE=exe, DV_DIR=os.path.dirname(exe), DV_NAME="Двойник",
               DV_DESC="Dvoinik")  # описание — латиницей: по той же причине кириллица в нём стала бы «???»
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SHORTCUT_PS],
                       capture_output=True, timeout=60, env=env, creationflags=flags)
    out = r.stdout.decode("utf-8", "replace")
    if r.returncode != 0:
        raise RuntimeError((r.stderr.decode("utf-8", "replace").strip() or out.strip())[:300] or "не получилось")
    return [line.strip() for line in out.splitlines() if line.strip().lower().endswith(".lnk")]


def set_mode(mode: str) -> dict:
    if mode not in MODES:
        raise ValueError("неизвестный режим автозапуска")
    ok, reason = available()
    if not ok:
        raise RuntimeError(reason)
    _write_value(None if mode == "off" else command(mode))
    removed = _remove_old_shortcuts() if mode != "off" else []
    return {**state(), "removed": removed}


def refresh() -> bool:
    """Автозапуск включён, но указывает на другую копию Dvoinik.exe (например, старую версию) —
    переписываем на эту. True — если что-то поменяли."""
    ok, _ = available()
    if not ok:
        return False
    mode, path = parse(_read_value())
    if mode == "off" or _same_path(path, exe_path()):
        return False
    _write_value(command(mode))
    return True
