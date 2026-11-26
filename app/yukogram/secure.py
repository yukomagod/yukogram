"""Шифрование секретов (ключи ИИ, api_hash Telegram) средствами Windows — DPAPI. Так же шифруется снимок списка
чатов для быстрого запуска (snapshot.py): в нём имена и последние сообщения.

Зашифрованное значение привязано к учётной записи Windows: скопированный на другой компьютер
(или в облако, в архив, в письмо) settings.json ключей не выдаст. Пароль не нужен.

От программ, запущенных под тем же пользователем, DPAPI не защищает — это защита копий файла.
На других системах (и если задана переменная YUKOGRAM_NO_DPAPI) значения хранятся как раньше.
"""
from __future__ import annotations

import base64
import os

PREFIX = "dpapi:"
_ENTROPY = b"Dvoinik settings v1"  # не менять: с ней зашифрованы уже сохранённые ключи (так звался Yukogram раньше)
_api = None


class SecureError(Exception):
    pass


def _load():
    global _api
    if _api is not None:
        return _api or None
    _api = False
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class Blob(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        sig = [ctypes.POINTER(Blob), wintypes.LPCWSTR, ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
               wintypes.DWORD, ctypes.POINTER(Blob)]
        crypt32.CryptProtectData.argtypes = sig
        crypt32.CryptProtectData.restype = wintypes.BOOL
        crypt32.CryptUnprotectData.argtypes = [ctypes.POINTER(Blob), ctypes.POINTER(wintypes.LPWSTR)] + sig[2:]
        crypt32.CryptUnprotectData.restype = wintypes.BOOL
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p
        _api = (ctypes, Blob, crypt32, kernel32)
    except (OSError, AttributeError, ImportError):
        _api = False
    return _api or None


def available() -> bool:
    return not (os.environ.get("YUKOGRAM_NO_DPAPI") or os.environ.get("DVOINIK_NO_DPAPI")) and _load() is not None


def is_protected(value) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


def _call(protect: bool, data: bytes, entropy: bytes = _ENTROPY) -> bytes:
    api = _load()
    if api is None:
        raise SecureError("DPAPI недоступен")
    ctypes, Blob, crypt32, kernel32 = api
    buf = ctypes.create_string_buffer(data, len(data))
    ent = ctypes.create_string_buffer(entropy, len(entropy))
    blob_in = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_ent = Blob(len(entropy), ctypes.cast(ent, ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    flags = 0x01  # CRYPTPROTECT_UI_FORBIDDEN — никаких окон
    if protect:
        ok = crypt32.CryptProtectData(ctypes.byref(blob_in), "Yukogram", ctypes.byref(blob_ent), None, None, flags,
                                      ctypes.byref(out))
    else:
        ok = crypt32.CryptUnprotectData(ctypes.byref(blob_in), None, ctypes.byref(blob_ent), None, None, flags,
                                        ctypes.byref(out))
    if not ok:
        raise SecureError(f"DPAPI: ошибка {ctypes.get_last_error()}")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))


def protect(text: str) -> str:
    """Шифрует строку. Пустую и уже зашифрованную возвращает как есть."""
    if not text or is_protected(text):
        return text
    return PREFIX + base64.b64encode(_call(True, text.encode("utf-8"))).decode("ascii")


def unprotect(value: str) -> str:
    """Расшифровывает значение. Незашифрованное возвращает как есть."""
    if not is_protected(value):
        return value or ""
    try:
        raw = base64.b64decode(value[len(PREFIX):].encode("ascii"), validate=True)
    except (ValueError, UnicodeEncodeError):
        raise SecureError("повреждённое значение")
    return _call(False, raw).decode("utf-8")


def protect_bytes(data: bytes, entropy: bytes) -> bytes:
    """Шифрует данные целиком (например, снимок списка чатов). entropy — своя «соль» у каждого файла:
    расшифровать его как другой файл не выйдет. Нет DPAPI — SecureError (решает вызывающий, писать ли как есть)."""
    return _call(True, bytes(data), entropy)


def unprotect_bytes(blob: bytes, entropy: bytes) -> bytes:
    """Расшифровывает данные из protect_bytes. Чужие (другой пользователь Windows, другой компьютер), испорченные
    или с другой солью — SecureError."""
    if not blob:
        raise SecureError("пустые данные")
    return _call(False, bytes(blob), entropy)
