"""Ресурсы Yukogram.exe — значок, манифест и сведения о версии — в файл rsrc_windows_amd64.syso для go build.

Делает то же, что пара llvm-rc + llvm-cvtres (см. app.rc), но нужен только Python 3:
    python res/mkres.py 2.0.0          (из папки launcher)
Получается объект COFF с одной секцией .rsrc; go build сам подхватывает *.syso рядом с исходниками.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

RT_ICON, RT_GROUP_ICON, RT_VERSION, RT_MANIFEST = 3, 14, 16, 24
LANG = 0x0419        # русский — как в app.rc
CODEPAGE = 1200      # UTF-16
HERE = Path(__file__).resolve().parent


def read_ico(path: Path) -> list[tuple[tuple, bytes]]:
    """Картинки из .ico: ((ширина, высота, цвета, резерв, плоскости, бит, размер), данные)."""
    data = path.read_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", data, 0)
    if reserved != 0 or kind != 1 or not count:
        raise SystemExit(f"{path}: это не .ico")
    out = []
    for i in range(count):
        w, h, colors, res, planes, bits, size, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        out.append(((w, h, colors, res, planes, bits, size), data[offset:offset + size]))
    return out


def group_icon(images: list[tuple[tuple, bytes]]) -> bytes:
    """RT_GROUP_ICON: как каталог .ico, только вместо смещения — номер ресурса RT_ICON (с 1)."""
    out = struct.pack("<HHH", 0, 1, len(images))
    for n, ((w, h, colors, res, planes, bits, size), _) in enumerate(images, start=1):
        out += struct.pack("<BBBBHHIH", w, h, colors, res, planes, bits, size, n)
    return out


def _node(key: str, value: bytes = b"", value_len: int = 0, kind: int = 1, children: tuple = ()) -> bytes:
    """Узел VS_VERSIONINFO: длина, длина значения, тип, ключ UTF-16 с нулём, выравнивание, значение, дети."""
    out = struct.pack("<HHH", 0, value_len, kind) + key.encode("utf-16-le") + b"\0\0"
    out += b"\0" * (-len(out) % 4)
    out += value
    for child in children:
        out += b"\0" * (-len(out) % 4)
        out += child
    return struct.pack("<H", len(out)) + out[2:]


def version_info(version: str, strings: dict[str, str]) -> bytes:
    nums = [int(x) for x in (version.split(".") + ["0", "0", "0"])[:4]]
    ms, ls = (nums[0] << 16) | nums[1], (nums[2] << 16) | nums[3]
    fixed = struct.pack("<13I", 0xFEEF04BD, 0x00010000, ms, ls, ms, ls, 0x3F, 0, 0x40004, 1, 0, 0, 0)
    table = tuple(_node(k, (v + "\0").encode("utf-16-le"), len(v) + 1, 1) for k, v in strings.items())
    sfi = _node("StringFileInfo", children=(_node(f"{LANG:04X}{CODEPAGE:04X}", children=table),))
    vfi = _node("VarFileInfo", children=(_node("Translation", struct.pack("<HH", LANG, CODEPAGE), 4, 0),))
    return _node("VS_VERSION_INFO", fixed, len(fixed), 0, (sfi, vfi))


def build_rsrc(res: dict[int, dict[int, bytes]]) -> tuple[bytes, list[int]]:
    """Дерево ресурсов (тип → номер → язык → данные). Возвращает секцию и места, где нужен адрес секции."""
    types = sorted(res)

    def dir_size(n: int) -> int:
        return 16 + 8 * n

    off = dir_size(len(types))
    type_dir, name_dir, entry, data_at = {}, {}, {}, {}
    for t in types:
        type_dir[t] = off
        off += dir_size(len(res[t]))
    for t in types:
        for i in sorted(res[t]):
            name_dir[t, i] = off
            off += dir_size(1)
    for t in types:
        for i in sorted(res[t]):
            entry[t, i] = off
            off += 16
    for t in types:
        for i in sorted(res[t]):
            off = (off + 7) & ~7
            data_at[t, i] = off
            off += len(res[t][i])
    buf = bytearray((off + 7) & ~7)
    relocs: list[int] = []

    def put_dir(at: int, items: list[tuple[int, int, bool]]) -> None:
        struct.pack_into("<IIHHHH", buf, at, 0, 0, 0, 0, 0, len(items))
        for k, (ident, target, is_dir) in enumerate(items):
            struct.pack_into("<II", buf, at + 16 + 8 * k, ident, target | (0x80000000 if is_dir else 0))

    put_dir(0, [(t, type_dir[t], True) for t in types])
    for t in types:
        put_dir(type_dir[t], [(i, name_dir[t, i], True) for i in sorted(res[t])])
        for i in sorted(res[t]):
            put_dir(name_dir[t, i], [(LANG, entry[t, i], False)])
            struct.pack_into("<IIII", buf, entry[t, i], data_at[t, i], len(res[t][i]), 0, 0)
            relocs.append(entry[t, i])  # OffsetToData: компоновщик прибавит адрес секции
            buf[data_at[t, i]:data_at[t, i] + len(res[t][i])] = res[t][i]
    return bytes(buf), relocs


def coff(section: bytes, relocs: list[int]) -> bytes:
    """Объектный файл COFF (x64) с одной секцией .rsrc — такой же формат, как у утилит rsrc и go-winres."""
    raw = 20 + 40
    rel_at = raw + len(section)
    sym_at = rel_at + 10 * len(relocs)
    head = struct.pack("<HHIIIHH", 0x8664, 1, 0, sym_at, 2, 0, 0)
    sect = struct.pack("<8sIIIIIIHHI", b".rsrc", 0, 0, len(section), raw, rel_at, 0, len(relocs), 0, 0x40000040)
    rel = b"".join(struct.pack("<IIH", r, 0, 3) for r in relocs)  # IMAGE_REL_AMD64_ADDR32NB к символу .rsrc
    sym = struct.pack("<8sIhHBB", b".rsrc", 0, 1, 0, 3, 1)       # символ секции, класс STATIC, одна приписка
    aux = struct.pack("<IHHIHB3x", len(section), len(relocs), 0, 0, 0, 0)
    return head + sect + section + rel + sym + aux + struct.pack("<I", 4)


def main() -> None:
    version = sys.argv[1] if len(sys.argv) > 1 else "0.0.0"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE.parent / "rsrc_windows_amd64.syso"
    images = read_ico(HERE / "yukogram.ico")
    manifest = (HERE / "app.manifest").read_bytes()
    strings = {"CompanyName": "Yukogram", "FileDescription": "Yukogram", "FileVersion": version,
               "InternalName": "Yukogram", "LegalCopyright": "Yukogram", "OriginalFilename": "Yukogram.exe",
               "ProductName": "Yukogram", "ProductVersion": version}
    res = {
        RT_ICON: {n: img for n, (_, img) in enumerate(images, start=1)},
        RT_GROUP_ICON: {1: group_icon(images)},
        RT_VERSION: {1: version_info(version, strings)},
        RT_MANIFEST: {1: manifest},
    }
    section, relocs = build_rsrc(res)
    out.write_bytes(coff(section, relocs))
    print(f"{out.name}: {len(images)} размеров значка, манифест, версия {version}")


if __name__ == "__main__":
    main()
