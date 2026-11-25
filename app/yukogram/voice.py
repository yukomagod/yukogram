"""Голосовые из окна приложения: WebM/Opus (MediaRecorder) -> Ogg/Opus для Telegram, без перекодирования.

Пакеты Opus переупаковываются из контейнера Matroska в Ogg как есть (RFC 3533, RFC 7845).
Только стандартная библиотека; все функции чистые.
"""
from __future__ import annotations

import struct

from .config import UserError

_RATE = 48000
_PACKETS_PER_PAGE = 50
_VENDOR = b"Yukogram"

# EBML: прозрачные контейнеры (заходим внутрь, не прыгая по размеру) и нужные листья.
# Segment, Cluster, Tracks, TrackEntry, Audio, BlockGroup
_CONTAINERS = {0x18538067, 0x1F43B675, 0x1654AE6B, 0xAE, 0xE1, 0xA0}
_TRACK_ENTRY, _TRACK_NUMBER, _CODEC_ID, _CODEC_PRIVATE, _CHANNELS = 0xAE, 0xD7, 0x86, 0x63A2, 0x9F
_SIMPLE_BLOCK, _BLOCK = 0xA3, 0xA1


class VoiceError(UserError):
    """Запись нельзя отправить как голосовое; текст понятен пользователю."""


def opus_samples(packet: bytes) -> int:
    """Сколько отсчётов 48 кГц в пакете Opus (RFC 6716, 3.1)."""
    if not packet:
        raise VoiceError("запись пустая")
    toc = packet[0]
    config = toc >> 3
    if config < 12:
        frame = (480, 960, 1920, 2880)[config % 4]
    elif config < 16:
        frame = (480, 960)[config % 2]
    else:
        frame = (120, 240, 480, 960)[config % 4]
    code = toc & 3
    if code == 3:
        if len(packet) < 2:
            raise VoiceError("необычный формат записи")
        frames = packet[1] & 0x3F
    else:
        frames = 1 if code == 0 else 2
    return frames * frame


def opus_head(channels: int = 1, pre_skip: int = 312, rate: int = _RATE) -> bytes:
    """Заголовок OpusHead (19 байт): версия 1, без усиления, семейство каналов 0."""
    return b"OpusHead" + struct.pack("<BBHIhB", 1, channels, pre_skip, rate, 0, 0)


def _vint(data: bytes, pos: int, *, keep_marker: bool, limit: int) -> tuple[int, int, bool]:
    """Число переменной длины EBML: (значение, новая позиция, «все единицы» — размер неизвестен)."""
    if pos >= len(data):
        raise VoiceError("необычный формат записи")
    first = data[pos]
    length = 1
    while length <= limit and not first & (0x100 >> length):
        length += 1
    if length > limit or pos + length > len(data):
        raise VoiceError("необычный формат записи")
    value = first if keep_marker else first & (0xFF >> length)
    for b in data[pos + 1:pos + length]:
        value = value << 8 | b
    ones = (1 << (7 * length)) - 1
    return value, pos + length, (not keep_marker) and value == ones


def webm_opus(data: bytes) -> tuple[bytes, list[bytes]]:
    """(OpusHead, пакеты) из WebM: дорожка с кодеком A_OPUS."""
    entries: list[dict] = []
    blocks: list[tuple[int, bytes]] = []
    pos = 0
    while pos < len(data):
        eid, pos, _ = _vint(data, pos, keep_marker=True, limit=4)
        size, pos, unknown = _vint(data, pos, keep_marker=False, limit=8)
        if eid in _CONTAINERS:
            if eid == _TRACK_ENTRY:
                entries.append({})
            continue
        if unknown:
            raise VoiceError("необычный формат записи")
        body = data[pos:pos + size]
        pos += size
        if len(body) < size:                    # запись оборвана — берём, что есть
            break
        if eid in (_SIMPLE_BLOCK, _BLOCK):
            track, p, _ = _vint(body, 0, keep_marker=False, limit=8)
            if len(body) < p + 3 or body[p + 2] & 0x06:     # номер, время (2 байта), флаги; lacing не берём
                raise VoiceError("необычный формат записи")
            if len(body) > p + 3:
                blocks.append((track, body[p + 3:]))
        elif entries:
            if eid == _TRACK_NUMBER:
                entries[-1]["number"] = int.from_bytes(body, "big")
            elif eid == _CODEC_ID:
                entries[-1]["codec"] = body.decode("ascii", "replace")
            elif eid == _CODEC_PRIVATE:
                entries[-1]["private"] = body
            elif eid == _CHANNELS:
                entries[-1]["channels"] = int.from_bytes(body, "big")
    track = next((e for e in entries if e.get("codec") == "A_OPUS"), None)
    if track is None:
        raise VoiceError("необычный формат записи")
    packets = [pk for n, pk in blocks if n == track.get("number", 1)]
    if not packets:
        raise VoiceError("запись пустая")
    private = track.get("private", b"")
    head = private if private.startswith(b"OpusHead") else opus_head(track.get("channels", 1))
    return head, packets


def _make_crc_table() -> list[int]:
    table = []
    for i in range(256):
        r = i << 24
        for _ in range(8):
            r = (r << 1 ^ 0x04C11DB7) if r & 0x80000000 else r << 1
        table.append(r & 0xFFFFFFFF)
    return table


_CRC_TABLE = _make_crc_table()


def ogg_crc(data: bytes) -> int:
    """CRC страницы Ogg: полином 0x04C11DB7, начало 0, без отражения и финального XOR."""
    crc = 0
    for b in data:
        crc = (crc << 8 & 0xFFFFFFFF) ^ _CRC_TABLE[(crc >> 24) ^ b]
    return crc


def _lacing(packets: list[bytes]) -> bytes:
    out = bytearray()
    for pk in packets:
        out += b"\xff" * (len(pk) // 255) + bytes([len(pk) % 255])
    return bytes(out)


def _page(flags: int, granule: int, serial: int, seq: int, packets: list[bytes]) -> bytes:
    lacing = _lacing(packets)
    page = (b"OggS" + struct.pack("<BBqIII", 0, flags, granule, serial, seq, 0)
            + bytes([len(lacing)]) + lacing + b"".join(packets))
    return page[:22] + struct.pack("<I", ogg_crc(page)) + page[26:]


def ogg_opus(head: bytes, packets: list[bytes], serial: int = 0x59554B4F) -> bytes:
    """Поток Ogg/Opus: OpusHead, OpusTags, затем пакеты по 50 на страницу; последняя — конец потока."""
    pre_skip = struct.unpack_from("<H", head, 10)[0]
    tags = b"OpusTags" + struct.pack("<I", len(_VENDOR)) + _VENDOR + struct.pack("<I", 0)
    out = [_page(2, 0, serial, 0, [head]), _page(0, 0, serial, 1, [tags])]
    groups: list[list[bytes]] = []
    cur: list[bytes] = []
    segs = 0
    for pk in packets:
        need = len(pk) // 255 + 1
        if cur and (len(cur) >= _PACKETS_PER_PAGE or segs + need > 255):   # на странице не больше 255 кусков
            groups.append(cur)
            cur, segs = [], 0
        cur.append(pk)
        segs += need
    if cur:
        groups.append(cur)
    granule = pre_skip
    for i, group in enumerate(groups):
        granule += sum(opus_samples(pk) for pk in group)
        out.append(_page(4 if i == len(groups) - 1 else 0, granule, serial, 2 + i, group))
    return b"".join(out)


def ogg_duration(data: bytes) -> float:
    """Длительность в секундах: (granule последней страницы - pre-skip) / 48000."""
    if data[:4] != b"OggS" or len(data) < 27:
        raise VoiceError("необычный формат записи")
    start = 27 + data[26]
    if data[start:start + 8] != b"OpusHead" or len(data) < start + 12:
        raise VoiceError("необычный формат записи")
    pre_skip = struct.unpack_from("<H", data, start + 10)[0]
    last = data.rfind(b"OggS")
    if last + 14 > len(data):
        raise VoiceError("необычный формат записи")
    granule = struct.unpack_from("<q", data, last + 6)[0]
    return max(0, granule - pre_skip) / _RATE


def remux_voice(data: bytes) -> tuple[bytes, float]:
    """(Ogg/Opus, секунды) из записи окна. Готовый Ogg отдаётся как есть."""
    if not data:
        raise VoiceError("запись пустая")
    if data[:4] == b"OggS":
        return data, ogg_duration(data)
    head, packets = webm_opus(data)
    samples = sum(opus_samples(pk) for pk in packets)
    return ogg_opus(head, packets), samples / _RATE


def waveform(levels: list[float], n: int = 100) -> bytes:
    """Волна голосового: n байт 0-31, максимум в корзине, нормировка на общий максимум."""
    count = len(levels)
    if not count:
        return bytes(n)
    bins = []
    for i in range(n):
        lo = i * count // n
        hi = max((i + 1) * count // n, lo + 1) - 1
        bins.append(max(max(levels[lo:hi + 1]), 0))
    top = max(bins)
    if top <= 0:
        return bytes(n)
    return bytes(min(31, int(v / top * 31 + 0.5)) for v in bins)
