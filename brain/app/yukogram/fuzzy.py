"""Нечёткие отпечатки файлов: TLSH и imphash. Без сторонних библиотек.

TLSH — «отпечаток похожести» (Trend Micro Locality Sensitive Hash, формат «T1…», как у MalwareBazaar). У пересобранного
вируса новый SHA-256, но TLSH почти тот же. Расстояние 0 — одинаковые файлы, до 30 — почти одинаковые, больше 100 —
разные. Алгоритм — по исходникам github.com/trendmicro/tlsh (лицензия Apache 2.0 или BSD), настройка по умолчанию:
128 корзин, 1 байт контрольной суммы, окно 5 байт.

imphash — хэш списка функций Windows, которые программа берёт у системы (как pefile.get_imphash): у сборок одного
вируса он часто общий.
"""
from __future__ import annotations

import hashlib
import math
import struct
from collections import Counter

TLSH_MIN = 50          # меньше — отпечатка нет
TLSH_MAX = 16 << 20    # больше — не считаем: в чистом Python это заняло бы слишком долго

# Таблица Пирсона из tlsh_impl.cpp
V_TABLE = bytes((
    1, 87, 49, 12, 176, 178, 102, 166, 121, 193, 6, 84, 249, 230, 44, 163,
    14, 197, 213, 181, 161, 85, 218, 80, 64, 239, 24, 226, 236, 142, 38, 200,
    110, 177, 104, 103, 141, 253, 255, 50, 77, 101, 81, 18, 45, 96, 31, 222,
    25, 107, 190, 70, 86, 237, 240, 34, 72, 242, 20, 214, 244, 227, 149, 235,
    97, 234, 57, 22, 60, 250, 82, 175, 208, 5, 127, 199, 111, 62, 135, 248,
    174, 169, 211, 58, 66, 154, 106, 195, 245, 171, 17, 187, 182, 179, 0, 243,
    132, 56, 148, 75, 128, 133, 158, 100, 130, 126, 91, 13, 153, 246, 216, 219,
    119, 68, 223, 78, 83, 88, 201, 99, 122, 11, 92, 32, 136, 114, 52, 10,
    138, 30, 48, 183, 156, 35, 61, 26, 143, 74, 251, 94, 129, 162, 63, 152,
    170, 7, 115, 167, 241, 206, 3, 150, 55, 59, 151, 220, 90, 53, 23, 131,
    125, 173, 15, 238, 79, 95, 89, 16, 105, 137, 225, 224, 217, 160, 37, 123,
    118, 73, 2, 157, 46, 116, 9, 145, 134, 228, 207, 212, 202, 215, 69, 229,
    27, 188, 67, 124, 168, 252, 42, 4, 29, 108, 21, 247, 19, 205, 39, 203,
    233, 40, 186, 147, 198, 192, 155, 33, 164, 191, 98, 204, 165, 180, 117, 76,
    140, 36, 210, 172, 41, 54, 159, 8, 185, 232, 113, 196, 231, 47, 146, 120,
    51, 65, 28, 144, 254, 221, 93, 189, 194, 139, 112, 43, 71, 109, 184, 209,
))

# Шесть троек окна: (соль = v_table[2, 3, 5, 7, 11, 13], сдвиг второго байта, сдвиг третьего байта).
# Первый байт тройки — текущий, сдвиг n — байт на n позиций раньше.
TRIPLETS = ((49, 1, 2), (12, 1, 3), (178, 2, 3), (166, 2, 4), (84, 1, 4), (230, 3, 4))


def _salted(salt: int) -> bytes:
    """Таблица для первого шага: x → v[salt ^ x]."""
    return bytes(V_TABLE[salt ^ x] for x in range(256))


_SALTED = {s: _salted(s) for s in (1,) + tuple(t[0] for t in TRIPLETS)}
_HIGH = bytes(range(128, 256))  # корзины 128–255 в TLSH не участвуют — выкидываем их до подсчёта


def _xor(a: bytes, b: bytes) -> bytes:
    """Побайтовый XOR двух строк одной длины — разом, через большие числа."""
    n = len(a)
    return (int.from_bytes(a, "little") ^ int.from_bytes(b, "little")).to_bytes(n, "little")


def _chain(first: bytes, salt: int, *rest: bytes) -> bytes:
    """v[v[v[salt ^ a] ^ b] ^ c] для всех позиций сразу."""
    h = first.translate(_SALTED[salt])
    for r in rest:
        h = _xor(h, r).translate(V_TABLE)
    return h


def _lvalue(n: int) -> int:
    """Длина файла в одном байте (l_capturing из TLSH)."""
    if n <= 656:
        i = int(math.floor(math.log(n) / 0.4054651))
    elif n <= 3199:
        i = int(math.floor(math.log(n) / 0.26236426 - 8.72777))
    else:
        i = int(math.floor(math.log(n) / 0.095310180 - 62.5472))
    return i & 0xFF


def _swap(x: int) -> int:
    return ((x & 0xF0) >> 4) | ((x & 0x0F) << 4)


def _encode(checksum: int, lvalue: int, q1: int, q2: int, body: bytes) -> str:
    """Строка «T1…»: контрольная сумма, длина и квартили с переставленными половинками, затем тело задом наперёд.
    body — в порядке строки (как его возвращает tlsh_parts)."""
    head = bytes((_swap(checksum), _swap(lvalue), _swap((q1 & 0xF) | ((q2 & 0xF) << 4))))
    return "T1" + (head + bytes(body)).hex().upper()


def tlsh(data: bytes) -> str:
    """TLSH файла («T1» + 70 знаков) или "" — если данных мало, они слишком однообразны или их слишком много."""
    n = len(data)
    if n < TLSH_MIN or n > TLSH_MAX:
        return ""
    cur = data[4:]
    back = {k: data[4 - k:n - k] for k in (1, 2, 3, 4)}
    counts: Counter = Counter()
    for salt, j, k in TRIPLETS:
        counts.update(_chain(cur, salt, back[j], back[k]).translate(None, _HIGH))
    buckets = [counts.get(i, 0) for i in range(128)]
    ordered = sorted(buckets)
    q1, q2, q3 = ordered[31], ordered[63], ordered[95]
    if q3 == 0 or sum(1 for b in buckets if b) <= 64:
        return ""
    checksum = 0
    for w in _chain(cur, 1, back[1]):
        checksum = V_TABLE[w ^ checksum]
    code = bytearray(32)
    for i in range(32):
        h = 0
        for j in range(4):
            k = buckets[4 * i + j]
            if k > q3:
                h += 3 << (j * 2)
            elif k > q2:
                h += 2 << (j * 2)
            elif k > q1:
                h += 1 << (j * 2)
        code[i] = h
    q1ratio = (q1 * 100 // q3) % 16
    q2ratio = (q2 * 100 // q3) % 16
    return _encode(checksum, _lvalue(n), q1ratio, q2ratio, bytes(reversed(code)))


def tlsh_parts(h: str) -> tuple[int, int, int, int, bytes] | None:
    """(контрольная сумма, длина, q1ratio, q2ratio, тело из 32 байт) или None, если строка — не TLSH."""
    s = (h or "").strip()
    if len(s) == 72 and s[:2].upper() == "T1":
        s = s[2:]
    if len(s) != 70:
        return None
    try:
        raw = bytes.fromhex(s)
    except ValueError:
        return None
    q = _swap(raw[2])
    return _swap(raw[0]), _swap(raw[1]), q & 0xF, q >> 4, raw[3:]


def _pair_cost(x: int, y: int) -> int:
    d = 0
    for shift in (0, 2, 4, 6):
        diff = abs(((x >> shift) & 3) - ((y >> shift) & 3))
        d += 6 if diff == 3 else diff
    return d


_BODY_DIFF = bytes(_pair_cost(x, y) for x in range(256) for y in range(256))


def _mod_diff(x: int, y: int, r: int) -> int:
    d = abs(x - y)
    return min(d, r - d)


def parts_diff(a: tuple, b: tuple) -> int:
    """Расстояние между двумя разобранными TLSH (с учётом длины), как totalDiff в TLSH."""
    ca, la, q1a, q2a, ba = a
    cb, lb, q1b, q2b, bb = b
    ld = _mod_diff(la, lb, 256)
    diff = ld if ld <= 1 else ld * 12
    for qa, qb in ((q1a, q1b), (q2a, q2b)):
        qd = _mod_diff(qa, qb, 16)
        diff += qd if qd <= 1 else (qd - 1) * 12
    if ca != cb:
        diff += 1
    table = _BODY_DIFF
    return diff + sum(table[(x << 8) | y] for x, y in zip(ba, bb))


def tlsh_diff(a: str, b: str) -> int:
    """Расстояние между двумя TLSH: 0 — одинаковые, ≤ 30 — почти одинаковые; 9999 — если отпечаток негоден."""
    pa, pb = tlsh_parts(a), tlsh_parts(b)
    if pa is None or pb is None:
        return 9999
    return parts_diff(pa, pb)


def similarity(dist: int) -> int:
    """Похожесть в процентах — для людей: 0 → 100 %, 120 и больше → 0 %."""
    return int(round(max(0.0, 1 - dist / 120) * 100))


# ------------------------------------------------------------------------------------------------ imphash

# Функции, которые берут по номеру (как в pefile/ordlookup): классический Winsock и самое частое из oleaut32
_WINSOCK = {
    1: "accept", 2: "bind", 3: "closesocket", 4: "connect", 5: "getpeername", 6: "getsockname", 7: "getsockopt",
    8: "htonl", 9: "htons", 10: "ioctlsocket", 11: "inet_addr", 12: "inet_ntoa", 13: "listen", 14: "ntohl",
    15: "ntohs", 16: "recv", 17: "recvfrom", 18: "select", 19: "send", 20: "sendto", 21: "setsockopt",
    22: "shutdown", 23: "socket", 51: "gethostbyaddr", 52: "gethostbyname", 53: "getprotobyname",
    54: "getprotobynumber", 55: "getservbyname", 56: "getservbyport", 57: "gethostname", 101: "WSAAsyncSelect",
    102: "WSAAsyncGetHostByAddr", 103: "WSAAsyncGetHostByName", 104: "WSAAsyncGetProtoByNumber",
    105: "WSAAsyncGetProtoByName", 106: "WSAAsyncGetServByPort", 107: "WSAAsyncGetServByName",
    108: "WSACancelAsyncRequest", 109: "WSASetBlockingHook", 110: "WSAUnhookBlockingHook", 111: "WSAGetLastError",
    112: "WSASetLastError", 113: "WSACancelBlockingCall", 114: "WSAIsBlocking", 115: "WSAStartup",
    116: "WSACleanup", 151: "__WSAFDIsSet", 500: "WEP",
}
_OLEAUT = {
    2: "SysAllocString", 3: "SysReAllocString", 4: "SysAllocStringLen", 5: "SysReAllocStringLen",
    6: "SysFreeString", 7: "SysStringLen", 8: "VariantInit", 9: "VariantClear", 10: "VariantCopy",
    11: "VariantCopyInd", 12: "VariantChangeType",
}
_ORDINALS = {"ws2_32.dll": _WINSOCK, "wsock32.dll": _WINSOCK, "oleaut32.dll": _OLEAUT}


def _cstr(data: bytes, off: int, limit: int = 256) -> str:
    if off < 0 or off >= len(data):
        return ""
    end = data.find(b"\0", off, off + limit)
    return data[off:end if end >= 0 else off + limit].decode("latin-1")


def imports(data: bytes) -> list[tuple[str, str]]:
    """Что программа берёт у Windows: [(dll, функция или «ordN»)]. Пусто — если это не программа или импортов нет."""
    try:
        if data[:2] != b"MZ":
            return []
        off = struct.unpack_from("<I", data, 0x3C)[0]
        if data[off:off + 4] != b"PE\0\0":
            return []
        nsec, opt_size = struct.unpack_from("<H", data, off + 6)[0], struct.unpack_from("<H", data, off + 20)[0]
        opt = off + 24
        pe64 = struct.unpack_from("<H", data, opt)[0] == 0x20B
        dd = opt + (112 if pe64 else 96)
        if struct.unpack_from("<I", data, dd - 4)[0] < 2:
            return []
        imp_rva, imp_size = struct.unpack_from("<II", data, dd + 8)
        sections = []
        for i in range(min(nsec, 96)):
            at = opt + opt_size + 40 * i
            vsize, va, rsize, rptr = struct.unpack_from("<IIII", data, at + 8)
            sections.append((va, max(vsize, rsize), rptr))
    except (struct.error, IndexError):
        return []
    if not imp_rva:
        return []

    def at(rva: int) -> int:
        for va, size, rptr in sections:
            if va <= rva < va + size:
                return rva - va + rptr
        return -1

    out: list[tuple[str, str]] = []
    thunk_size, flag = (8, 1 << 63) if pe64 else (4, 1 << 31)
    desc = at(imp_rva)
    for _ in range(512):
        if desc < 0 or desc + 20 > len(data):
            break
        oft, _, _, name_rva, ft = struct.unpack_from("<IIIII", data, desc)
        if not (oft or name_rva or ft):
            break
        dll = _cstr(data, at(name_rva))
        thunk = at(oft or ft)
        for _ in range(4096):
            if thunk < 0 or thunk + thunk_size > len(data):
                break
            v = struct.unpack_from("<Q" if pe64 else "<I", data, thunk)[0]
            if not v:
                break
            if v & flag:
                num = v & 0xFFFF
                func = _ORDINALS.get(dll.lower(), {}).get(num) or f"ord{num}"
            else:
                func = _cstr(data, at(v & 0x7FFFFFFF) + 2)
            if func:
                out.append((dll, func))
            thunk += thunk_size
        desc += 20
    return out


def imphash(data: bytes) -> str:
    """imphash как у pefile (md5 списка «dll.функция»), или "" — если импортов нет."""
    parts = []
    for dll, func in imports(data):
        lib = dll.lower()
        base, dot, ext = lib.rpartition(".")
        if dot and ext in ("ocx", "sys", "dll"):
            lib = base
        parts.append(f"{lib}.{func.lower()}")
    return hashlib.md5(",".join(parts).encode()).hexdigest() if parts else ""
