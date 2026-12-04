"""Не давать компьютеру засыпать, пока Yukogram должен отвечать.

Windows сама усыпляет компьютер, если им какое-то время не пользуются, — и тогда Yukogram молчит до утра.
Он просит систему не засыпать (так же делают видеоплееры): экран может гаснуть, а компьютер продолжает
работать. Закрытая крышка ноутбука и кнопка питания всё равно усыпляют — это твоё решение, Yukogram его
не отменяет. Просьба действует, пока Yukogram запущен: выключился — Windows снова засыпает как обычно.

Просьба привязана к потоку, который её сделал, поэтому вызывать keep_awake нужно из одного и того же
долгоживущего потока (у Yukogram это поток с asyncio).
"""
from __future__ import annotations

import logging
import os

log = logging.getLogger("yukogram")

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def keep_awake(on: bool) -> bool:
    """on=True — не засыпать, on=False — как обычно. True — просьба принята (только Windows)."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0)
        ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(flags))
        return True
    except Exception as e:  # не вышло — просто живём как раньше
        log.warning("Не получилось попросить Windows не засыпать: %s", e)
        return False
