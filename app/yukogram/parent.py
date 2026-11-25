"""Python работает, пока жив лаунчер Yukogram.exe, который его запустил.

Если лаунчер пропал (упал, его завершили в диспетчере задач), Python тоже выключается: иначе он отвечал бы
в Telegram дальше, но без окна и значка у часов, и следующий запуск натыкался бы на «уже работает».
"""
from __future__ import annotations

import os
import threading
import time
from typing import Callable

SYNCHRONIZE = 0x00100000
INFINITE = 0xFFFFFFFF


def watch(on_gone: Callable[[], None], pid: int | None = None) -> bool:
    """Следит за процессом-родителем (по умолчанию — тем, кто запустил Python). True — слежка началась."""
    pid = pid or os.getppid()
    if pid <= 1:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.WaitForSingleObject.restype = wintypes.DWORD
        k32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        # Держим открытый дескриптор: пока он у нас, номер процесса не достанется другой программе
        handle = k32.OpenProcess(SYNCHRONIZE, False, pid)
        if not handle:
            return False

        def wait() -> None:
            k32.WaitForSingleObject(handle, INFINITE)
            on_gone()

        threading.Thread(target=wait, name="launcher-watch", daemon=True).start()
        return True

    def poll() -> None:
        while os.getppid() == pid:
            time.sleep(2)
        on_gone()

    threading.Thread(target=poll, name="launcher-watch", daemon=True).start()
    return True
