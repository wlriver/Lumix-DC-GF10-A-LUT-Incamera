#!/usr/bin/env python3
"""Core library for GF10 M0: High-bit .cube conversion, GF10LUTS.BIN v1 pack/unpack,
and hardware-accurate 9x9x9 YCbCr / high-bit .cube image preview engine.

100% pure PC offline. Zero camera / USB / Flash access.
Byte-for-byte compatible with GF10 v0x0138 & v0x013A verified 9x9x9 6-bit YCbCr LUT tables.
"""
from __future__ import annotations

import ctypes
import hashlib
import math
import os
import re
import shutil
import struct
import sys
import zlib
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np

# ---------------------------------------------------------------------------
# GF10 Hardware & GF10LUTS.BIN v1 Constants (mirrors include/gf10luts_format.h)
# ---------------------------------------------------------------------------
GF10LUTS_MAGIC = b"GF1L"
GF10LUTS_VERSION = 1
GF10LUTS_HEADER_SIZE = 32
GF10LUTS_ENTRY_SIZE = 2960        # 0x0B90, 16-byte aligned
GF10LUTS_MAX_ENTRIES = 64
GF10LUTS_NAME_SIZE = 24           # up to 23 printable ASCII + NUL
GF10LUTS_NAME_MAX_CHARS = 23
GF10LUTS_TABLE_BYTES = 2916       # 729 nodes x 2 x u16
GF10LUTS_YCC_BYTES = 2187         # 729 nodes x 3 bytes (0..63)

GF10LUTS_FLAG_CLIP = 1 << 0
GF10LUTS_FLAG_VLOG_LIFT = 1 << 1
GF10LUTS_FLAG_HIGH_BIT = 1 << 2

GX3_MAGIC = b"GX3L"
GX3_VERSION = 1
GX3_BYTES = 16 + GF10LUTS_YCC_BYTES

GRP_ORDER = (0, 4, 1, 2, 5, 6, 3, 7)

_HEADER_STRUCT = struct.Struct("<4sHHHHIIIII")
_ENTRY_HEAD_STRUCT = struct.Struct("<24sBBBBI")
_ENTRY_TAIL_STRUCT = struct.Struct("<III")

assert _HEADER_STRUCT.size == GF10LUTS_HEADER_SIZE
assert _ENTRY_HEAD_STRUCT.size + GF10LUTS_TABLE_BYTES + _ENTRY_TAIL_STRUCT.size == GF10LUTS_ENTRY_SIZE


class CubeError(ValueError):
    """Raised when a .cube file is invalid or unsupported."""


class PackFormatError(ValueError):
    """Raised when a GF10LUTS.BIN file fails structure or CRC validation."""


# ---------------------------------------------------------------------------
# CRC32 & Hardware Packing / Unpacking / Signature
# ---------------------------------------------------------------------------
def crc32_u32(data: bytes | bytearray | memoryview) -> int:
    """Standard IEEE 802.3 CRC-32 as unsigned 32-bit integer."""
    return zlib.crc32(data) & 0xFFFFFFFF


def sha256_hex(data: bytes | bytearray | memoryview) -> str:
    return hashlib.sha256(data).hexdigest()


def make_signature(packed: bytes) -> tuple[int, int]:
    """Compute GF10/NOVA 8-byte hardware signature from 2916-byte packed table."""
    if len(packed) != GF10LUTS_TABLE_BYTES:
        raise ValueError(f"packed table must be {GF10LUTS_TABLE_BYTES} bytes, got {len(packed)}")
    serial = int.from_bytes(hashlib.sha256(packed).digest()[:4], "little")
    sig0 = (serial & 0x00FFFFFF) | (ord("L") << 24)
    sig1 = (0x5800 | (serial >> 24)) | (0x4C33 << 16)
    return sig0, sig1


def pack_lut(ycc_bytes: bytes | Sequence[Sequence[int]]) -> bytes:
    """Pack 729 x {Y,Cb,Cr} (0..63) into GF10 2916-byte hardware 3D LUT format.

    100% identical to build_lut_hook.pack_lut and NOVA lut3d_pack.
    """
    if isinstance(ycc_bytes, (bytes, bytearray, memoryview)):
        if len(ycc_bytes) != GF10LUTS_YCC_BYTES:
            raise ValueError(f"YCbCr table must be {GF10LUTS_YCC_BYTES} bytes")
        flat = ycc_bytes
        def get_node(idx: int) -> tuple[int, int, int]:
            o = idx * 3
            return flat[o], flat[o + 1], flat[o + 2]
    else:
        if len(ycc_bytes) != 729:
            raise ValueError("LUT must have 729 nodes")
        seq = ycc_bytes
        def get_node(idx: int) -> tuple[int, int, int]:
            e = seq[idx]
            return int(e[0]), int(e[1]), int(e[2])

    out = bytearray(GF10LUTS_TABLE_BYTES)
    pos = 0
    for d in range(8):
        pb = (d >> 0) & 1
        pc = (d >> 1) & 1
        pa = (d >> 2) & 1
        for g in range(8):
            want = GRP_ORDER[g]
            for i in range(pa, 9, 2):          # a = Y (outer)
                for k in range(pc, 9, 2):      # c = Cb (middle)
                    for j in range(pb, 9, 2):  # b = Cr (inner)
                        mask = ((i == 8) << 2) | ((j == 8) << 1) | (k == 8)
                        if mask != want:
                            continue
                        y, cb, cr = get_node((i * 9 + k) * 9 + j)
                        a = y & 63
                        bc = (cr & 63) | ((cb & 63) << 6)
                        struct.pack_into("<HH", out, pos, a, bc)
                        pos += 4
    assert pos == GF10LUTS_TABLE_BYTES
    return bytes(out)


def unpack_lut(packed: bytes) -> bytes:
    """Inverse of pack_lut: 2916-byte hardware table -> 2187-byte flat 9x9x9 {Y,Cb,Cr}."""
    if len(packed) != GF10LUTS_TABLE_BYTES:
        raise ValueError(f"packed table must be {GF10LUTS_TABLE_BYTES} bytes, got {len(packed)}")
    out = bytearray(GF10LUTS_YCC_BYTES)
    pos = 0
    for d in range(8):
        pb = (d >> 0) & 1
        pc = (d >> 1) & 1
        pa = (d >> 2) & 1
        for g in range(8):
            want = GRP_ORDER[g]
            for i in range(pa, 9, 2):
                for k in range(pc, 9, 2):
                    for j in range(pb, 9, 2):
                        mask = ((i == 8) << 2) | ((j == 8) << 1) | (k == 8)
                        if mask != want:
                            continue
                        a, bc = struct.unpack_from("<HH", packed, pos)
                        pos += 4
                        y = a & 63
                        cr = bc & 63
                        cb = (bc >> 6) & 63
                        o = ((i * 9 + k) * 9 + j) * 3
                        out[o] = y
                        out[o + 1] = cb
                        out[o + 2] = cr
    assert pos == GF10LUTS_TABLE_BYTES
    return bytes(out)


def make_builtin_ycc(name: str) -> bytes:
    """Built-in diagnostic / identity 2187-byte YCbCr tables."""
    out = bytearray()
    for iy in range(9):
        for icb in range(9):
            for icr in range(9):
                y, cb, cr = min(63, 8 * iy), min(63, 8 * icb), min(63, 8 * icr)
                if name == "identity":
                    pass
                elif name == "swap-cbcr":
                    cb, cr = cr, cb
                elif name == "invert-y":
                    y = 63 - y
                elif name == "mono":
                    cb, cr = 32, 32
                else:
                    raise ValueError(f"Unknown builtin LUT: {name}")
                out.extend((y, cb, cr))
    return bytes(out)


def wrap_gx3(ycc_table: bytes, *, title: str = "") -> bytes:
    if len(ycc_table) != GF10LUTS_YCC_BYTES:
        raise CubeError(f"GX3 table must be {GF10LUTS_YCC_BYTES} bytes")
    t = title.encode("ascii", "ignore")[:7].ljust(7, b"\0")
    return GX3_MAGIC + struct.pack("<H", GX3_VERSION) + t + b"\0\0\0" + ycc_table


def read_gx3(path: Path) -> tuple[bytes, str]:
    raw = path.read_bytes()
    if len(raw) != GX3_BYTES or raw[:4] != GX3_MAGIC or raw[4:6] != b"\x01\x00":
        raise CubeError(f"Not a valid {GX3_BYTES}-byte GX3L v1 table: {path}")
    return raw[16:], raw[6:13].split(b"\0", 1)[0].decode("ascii", "replace")


# ---------------------------------------------------------------------------
# High-bit .cube Parser & Exact NOVA/GF10 Converter
# ---------------------------------------------------------------------------
def _q14_decimal(token: str) -> int:
    try:
        value = Decimal(token) * 16384
        integer = int(value.to_integral_value(rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError, OverflowError) as exc:
        raise CubeError(f"invalid cube number: {token!r}") from exc
    return max(-32768, min(32767, integer))


def _q14_fast(token: str) -> int:
    """Fast exact Q14 rounding, bit-identical to Decimal(token)*16384 ROUND_HALF_UP."""
    if "e" in token or "E" in token:
        return _q14_decimal(token)
    s = token
    neg = False
    if s[0] == "-":
        neg = True
        s = s[1:]
    elif s[0] == "+":
        s = s[1:]
    if not s:
        raise CubeError(f"invalid cube number: {token!r}")
    dot = s.find(".")
    try:
        if dot < 0:
            val = int(s) * 16384
        else:
            ip = s[:dot]
            fp = s[dot + 1:]
            if not ip and not fp:
                raise CubeError(f"invalid cube number: {token!r}")
            if not (ip.isdigit() or ip == "") or not (fp.isdigit() or fp == ""):
                return _q14_decimal(token)
            scale = 10 ** len(fp)
            num = ((int(ip) if ip else 0) * scale + (int(fp) if fp else 0)) * 16384
            # ROUND_HALF_UP (away from zero for ties); scale is 1 or even power of 10
            if scale == 1:
                val = num
            else:
                val = (num + (scale >> 1)) // scale
    except ValueError as exc:
        return _q14_decimal(token)
    if neg:
        val = -val
    if val < -32768:
        return -32768
    if val > 32767:
        return 32767
    return val


def _q16(token: str) -> int:
    try:
        value = Decimal(token) * 65536
        integer = int(value.to_integral_value(rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError, OverflowError) as exc:
        raise CubeError(f"invalid cube domain number: {token!r}") from exc
    return max(-(1 << 31), min((1 << 31) - 1, integer))


def _strip_inline_comment(line: str) -> str:
    """Strip '#' comments outside double quotes."""
    in_quote = False
    for idx, ch in enumerate(line):
        if ch == '"':
            in_quote = not in_quote
        elif ch == "#" and not in_quote:
            return line[:idx]
    return line


def sanitize_ascii_name(raw_name: str, fallback: str = "LUT") -> str:
    """Convert any filename / title into clean printable ASCII <= 23 chars for GF10 OSD."""
    cleaned = []
    for ch in raw_name.strip():
        o = ord(ch)
        if 0x20 <= o <= 0x7E:
            cleaned.append(ch)
        elif ch in ("\t", "\n", "\r"):
            cleaned.append(" ")
        else:
            cleaned.append(" ")
    s = re.sub(r"\s+", " ", "".join(cleaned))
    s = re.sub(r"_+", "_", s).strip(" _")
    if not s:
        s = fallback
    return s[:GF10LUTS_NAME_MAX_CHARS]


def parse_cube(path: Path, *, strict: bool = False, max_size: int = 129) -> dict:
    """Parse an Adobe / Resolve / LUMIX Lab / Photoshop 3D .cube LUT.

    Supports high-bit float exports (10/12/16/32-bit float precision), sizes 2..max_size
    (17, 32, 33, 64, 65, ...), DOMAIN_MIN/MAX, LUT_3D_INPUT_RANGE, TITLE, UTF-8 BOM,
    scientific notation, and optional 1D shaper preceding a 3D LUT.
    """
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        if strict:
            raise CubeError("cube is not valid UTF-8 text")
        text = raw.decode("latin-1")

    size_3d: int | None = None
    size_1d: int | None = None
    dmin = [0, 0, 0]
    dmax = [1 << 16, 1 << 16, 1 << 16]
    dmin_f = [0.0, 0.0, 0.0]
    dmax_f = [1.0, 1.0, 1.0]
    title = ""
    values_q14: list[tuple[int, int, int]] = []
    values_f32: list[tuple[float, float, float]] = []
    shaper_1d: list[tuple[float, float, float]] = []
    started = False
    seen_headers: set[str] = set()
    max_decimals = 0

    for line_no, raw_line in enumerate(text.splitlines(), 1):
        stripped = _strip_inline_comment(raw_line).strip()
        if not stripped:
            continue
        fields = stripped.split()
        key = fields[0].upper()

        if key in {
            "LUT_3D_SIZE", "LUT_1D_SIZE", "DOMAIN_MIN", "DOMAIN_MAX",
            "LUT_3D_INPUT_RANGE", "LUT_1D_INPUT_RANGE", "TITLE",
        }:
            if started:
                if strict:
                    raise CubeError(f"line {line_no}: header {key} appears after LUT data")
                continue
            if strict and key in seen_headers:
                raise CubeError(f"line {line_no}: duplicate {key} header")
            try:
                if key == "TITLE":
                    if '"' in stripped:
                        title = stripped.split('"', 1)[1].rsplit('"', 1)[0][:63]
                    else:
                        title = stripped[5:].strip()[:63]
                elif key == "LUT_1D_SIZE":
                    if strict:
                        raise CubeError("1D/shaper LUTs are not supported in strict mode; export a 3D CUBE")
                    if len(fields) != 2:
                        raise CubeError(f"line {line_no}: bad LUT_1D_SIZE")
                    size_1d = int(fields[1], 10)
                    if not 2 <= size_1d <= 65536:
                        raise CubeError("LUT_1D_SIZE out of range")
                elif key == "LUT_3D_SIZE":
                    if len(fields) != 2:
                        raise CubeError(f"line {line_no}: bad LUT_3D_SIZE")
                    size_3d = int(fields[1], 10)
                    if not 2 <= size_3d <= max_size:
                        raise CubeError(f"LUT_3D_SIZE must be between 2 and {max_size}")
                elif key in {"DOMAIN_MIN", "DOMAIN_MAX"}:
                    if len(fields) != 4:
                        raise CubeError(f"line {line_no}: bad {key}")
                    target = dmin if key == "DOMAIN_MIN" else dmax
                    target_f = dmin_f if key == "DOMAIN_MIN" else dmax_f
                    target[:] = [_q16(v) for v in fields[1:]]
                    target_f[:] = [float(v) for v in fields[1:]]
                elif key == "LUT_3D_INPUT_RANGE":
                    if len(fields) != 3:
                        raise CubeError(f"line {line_no}: bad LUT_3D_INPUT_RANGE")
                    lo, hi = (_q16(v) for v in fields[1:])
                    lo_f, hi_f = float(fields[1]), float(fields[2])
                    dmin[:] = [lo, lo, lo]
                    dmax[:] = [hi, hi, hi]
                    dmin_f[:] = [lo_f, lo_f, lo_f]
                    dmax_f[:] = [hi_f, hi_f, hi_f]
                    if strict and lo >= hi:
                        raise CubeError(f"line {line_no}: LUT_3D_INPUT_RANGE min must be below max")
                elif key == "LUT_1D_INPUT_RANGE":
                    pass  # accepted if 1D+3D shaper present
            except ValueError as exc:
                if isinstance(exc, CubeError):
                    raise
                raise CubeError(f"line {line_no}: invalid header value") from exc
            seen_headers.add(key)
            continue

        # Data row
        if len(fields) < 3:
            if strict:
                raise CubeError(f"line {line_no}: data row needs three numeric fields")
            continue
        if strict and len(fields) != 3:
            raise CubeError(f"line {line_no}: data row has extra fields")

        t0, t1, t2 = fields[0], fields[1], fields[2]
        if max_decimals < 12:
            for tk in (t0, t1, t2):
                dot = tk.find(".")
                if dot >= 0:
                    dlen = len(tk) - dot - 1
                    if dlen > max_decimals:
                        max_decimals = min(dlen, 12)

        # If a 1D shaper precedes a 3D LUT (non-strict), consume size_1d rows first
        if size_1d is not None and size_3d is not None and len(shaper_1d) < size_1d:
            try:
                f_triple = (float(t0), float(t1), float(t2))
                if not all(math.isfinite(x) for x in f_triple):
                    raise ValueError("non-finite")
            except ValueError as exc:
                raise CubeError(f"line {line_no}: invalid 1D shaper row") from exc
            started = True
            shaper_1d.append(f_triple)
            continue

        try:
            q_triple = (_q14_fast(t0), _q14_fast(t1), _q14_fast(t2))
            f_triple = (float(t0), float(t1), float(t2))
            if not all(math.isfinite(x) for x in f_triple):
                raise CubeError(f"line {line_no}: non-finite value")
        except (CubeError, ValueError) as exc:
            if strict:
                raise CubeError(f"line {line_no}: invalid cube data row: {exc}") from exc
            continue

        if not started:
            if size_3d is None:
                if size_1d is not None:
                    raise CubeError("1D-only LUTs are not supported; export a 3D .cube")
                raise CubeError("data appears before LUT_3D_SIZE")
            started = True

        if size_3d is None:
            raise CubeError("missing LUT_3D_SIZE (1D-only LUTs are not supported)")

        expected_3d = size_3d ** 3
        if len(values_q14) >= expected_3d:
            raise CubeError("cube contains more than LUT_3D_SIZE^3 data rows")
        values_q14.append(q_triple)
        values_f32.append(f_triple)

    if size_3d is None:
        if size_1d is not None:
            raise CubeError("1D-only LUTs are not supported; export a 3D .cube")
        raise CubeError("missing LUT_3D_SIZE")
    if not started:
        raise CubeError("missing cube data rows")
    expected_3d = size_3d ** 3
    if len(values_q14) != expected_3d:
        raise CubeError(
            f"expected {expected_3d} data rows for size {size_3d}, got {len(values_q14)}"
        )
    for c in range(3):
        if dmax[c] <= dmin[c]:
            raise CubeError(f"DOMAIN_MAX must exceed DOMAIN_MIN on channel {c}")

    # Build (N, N, N, 3) float32 grid indexed [b, g, r, ch] (matching R-fastest order)
    arr_f32 = np.asarray(values_f32, dtype=np.float32).reshape((size_3d, size_3d, size_3d, 3))
    shaper_arr = np.asarray(shaper_1d, dtype=np.float32) if shaper_1d else None

    return {
        "size": size_3d,
        "dmin": dmin,
        "dmax": dmax,
        "dmin_f": dmin_f,
        "dmax_f": dmax_f,
        "values": values_q14,
        "grid_f32": arr_f32,
        "shaper_1d": shaper_arr,
        "title": title,
        "max_decimals": max_decimals,
        "source_path": str(path),
    }


def _node_rgb(i: int, lift: bool) -> tuple[int, int, int]:
    """Return unclipped 8-bit-unit RGB in Q16 for YCbCr lattice node i."""
    icr = i % 9
    icb = (i // 9) % 9
    iy = i // 81
    y = min(255, iy * 32)
    cb = min(255, icb * 32) - 128
    cr = min(255, icr * 32) - 128
    if lift:
        yq = (32 << 16) + y * 57344
        cbq = cb * 57344
        crq = cr * 57344
    else:
        yq, cbq, crq = y << 16, cb << 16, cr << 16
    r = yq + ((crq * 91881) >> 16)
    g = yq - ((cbq * 22553) >> 16) - ((crq * 46802) >> 16)
    b = yq + ((cbq * 116130) >> 16)
    return r, g, b


def _clip255(v: int) -> int:
    return 0 if v < 0 else (255 << 16) if v > (255 << 16) else v


def _node_pos(c: int, ch: int, dmin: list[int], den: list[int], n: int) -> int:
    num = c - dmin[ch] * 255
    if num <= 0:
        return 0
    if num >= den[ch]:
        return (n - 1) << 16
    return ((num * (n - 1)) << 16) // den[ch]


def _lerp(a: int, b: int, f: int) -> int:
    return a + (((b - a) * f) >> 16)


def _apply_shaper_q16(val_q16: int, ch: int, shaper: np.ndarray) -> int:
    """Apply optional 1D shaper table to a clipped [0..255<<16] Q16 channel value."""
    m = shaper.shape[0]
    u = max(0.0, min(1.0, val_q16 / float(255 << 16)))
    pos = u * (m - 1)
    idx = min(int(pos), m - 2)
    frac = pos - idx
    out_u = float(shaper[idx, ch]) * (1.0 - frac) + float(shaper[idx + 1, ch]) * frac
    return int(round(max(0.0, min(1.0, out_u)) * (255 << 16)))


def convert_cube(
    cube: dict,
    *,
    clip: bool = False,
    lift: bool = False,
    strength_pct: int = 100,
) -> bytes:
    """Convert parsed .cube to 2187-byte 9x9x9 {Y,Cb,Cr} (0..63).

    When strength_pct == 100 and no 1D shaper is present, this executes the EXACT
    integer Q14/Q16 algorithm from cube_import.py (100% bit-identical to v0x0138/v0x013A).
    """
    if not 0 <= strength_pct <= 100:
        raise ValueError(f"strength_pct must be 0..100, got {strength_pct}")

    n = cube["size"]
    dmin, dmax, vals = cube["dmin"], cube["dmax"], cube["values"]
    shaper = cube.get("shaper_1d")
    den = [(dmax[c] - dmin[c]) * 255 for c in range(3)]
    out = bytearray(GF10LUTS_YCC_BYTES)
    pos_out = 0

    for i in range(729):
        rgb = _node_rgb(i, lift)
        rgbc = [_clip255(c) for c in rgb]
        if shaper is not None:
            sample_rgb = [_apply_shaper_q16(rgbc[ch], ch, shaper) for ch in range(3)]
        else:
            sample_rgb = rgbc

        i0 = [0, 0, 0]
        frac = [0, 0, 0]
        for ch in range(3):
            p = _node_pos(sample_rgb[ch], ch, dmin, den, n)
            k = p >> 16
            if k > n - 2:
                k = n - 2
            i0[ch] = k
            frac[ch] = p - (k << 16)
        r0, g0, b0 = i0
        fr, fg, fb = frac

        base0 = (b0 * n + g0) * n + r0
        base1 = ((b0 + 1) * n + g0) * n + r0
        c000 = vals[base0]
        c100 = vals[base0 + 1]
        c010 = vals[base0 + n]
        c110 = vals[base0 + n + 1]
        c001 = vals[base1]
        c101 = vals[base1 + 1]
        c011 = vals[base1 + n]
        c111 = vals[base1 + n + 1]

        o = [0, 0, 0]
        for ch in range(3):
            c00 = _lerp(c000[ch], c100[ch], fr)
            c01 = _lerp(c010[ch], c110[ch], fr)
            c10 = _lerp(c001[ch], c101[ch], fr)
            c11 = _lerp(c011[ch], c111[ch], fr)
            v = _lerp(_lerp(c00, c01, fg), _lerp(c10, c11, fg), fb)
            v8 = v * 1020  # Q14 * 255 -> Q16, relative to 0..1
            full_o = v8 if clip else rgb[ch] + (v8 - rgbc[ch])
            if strength_pct == 100:
                o[ch] = full_o
            elif strength_pct == 0:
                o[ch] = rgb[ch]
            else:
                delta = full_o - rgb[ch]
                # Symmetric rounding to nearest
                if delta >= 0:
                    o[ch] = rgb[ch] + (delta * strength_pct + 50) // 100
                else:
                    o[ch] = rgb[ch] - ((-delta) * strength_pct + 50) // 100

        rr, gg, bb = o
        y = (rr * 19595 + gg * 38470 + bb * 7471) >> 16
        cb = (128 << 16) + (((bb - y) * 36984) >> 16)
        cr = (128 << 16) + (((rr - y) * 46745) >> 16)
        for v in (y, cb, cr):
            q = (v + (2 << 16)) >> 18
            out[pos_out] = 0 if q < 0 else 63 if q > 63 else q
            pos_out += 1

    assert pos_out == GF10LUTS_YCC_BYTES
    return bytes(out)


# ---------------------------------------------------------------------------
# GF10LUTS.BIN v1 Data Model & Pack / Unpack / Verify
# ---------------------------------------------------------------------------
@dataclass
class LutEntry:
    name: str
    packed_table: bytes
    sig0: int = 0
    sig1: int = 0
    clip: bool = False
    vlog_lift: bool = False
    high_bit_source: bool = True
    strength_pct: int = 100
    src_cube_size: int = 0
    # Optional PC-only metadata (not stored in GF10LUTS.BIN)
    source_path: str = ""
    cube_data: dict | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        self.name = sanitize_ascii_name(self.name)
        if len(self.packed_table) != GF10LUTS_TABLE_BYTES:
            raise ValueError(
                f"packed_table must be {GF10LUTS_TABLE_BYTES} bytes, got {len(self.packed_table)}"
            )
        if not 0 <= self.strength_pct <= 100:
            raise ValueError(f"strength_pct must be 0..100, got {self.strength_pct}")
        calc_s0, calc_s1 = make_signature(self.packed_table)
        if self.sig0 == 0 and self.sig1 == 0:
            self.sig0, self.sig1 = calc_s0, calc_s1
        elif (self.sig0, self.sig1) != (calc_s0, calc_s1):
            raise ValueError(
                f"signature mismatch for {self.name!r}: "
                f"got (0x{self.sig0:08x}, 0x{self.sig1:08x}), expected (0x{calc_s0:08x}, 0x{calc_s1:08x})"
            )

    @property
    def flags(self) -> int:
        f = 0
        if self.clip:
            f |= GF10LUTS_FLAG_CLIP
        if self.vlog_lift:
            f |= GF10LUTS_FLAG_VLOG_LIFT
        if self.high_bit_source:
            f |= GF10LUTS_FLAG_HIGH_BIT
        return f

    @property
    def table_sha256(self) -> str:
        return sha256_hex(self.packed_table)

    def reconvert_from_cube(self) -> None:
        """Re-run hardware table conversion using current clip/vlog_lift/strength_pct."""
        if self.cube_data is None:
            return
        ycc = convert_cube(
            self.cube_data,
            clip=self.clip,
            lift=self.vlog_lift,
            strength_pct=self.strength_pct,
        )
        self.packed_table = pack_lut(ycc)
        self.sig0, self.sig1 = make_signature(self.packed_table)

    @classmethod
    def from_cube_file(
        cls,
        path: Path,
        *,
        name: str | None = None,
        clip: bool = False,
        vlog_lift: bool = False,
        strength_pct: int = 100,
        strict: bool = False,
    ) -> "LutEntry":
        cube = parse_cube(path, strict=strict)
        ycc = convert_cube(cube, clip=clip, lift=vlog_lift, strength_pct=strength_pct)
        packed = pack_lut(ycc)
        s0, s1 = make_signature(packed)
        display_name = name if name else sanitize_ascii_name(path.stem, fallback=cube.get("title") or "LUT")
        src_sz = min(255, int(cube["size"]))
        return cls(
            name=display_name,
            packed_table=packed,
            sig0=s0,
            sig1=s1,
            clip=clip,
            vlog_lift=vlog_lift,
            high_bit_source=True,
            strength_pct=strength_pct,
            src_cube_size=src_sz,
            source_path=str(path),
            cube_data=cube,
        )

    @classmethod
    def from_packed_file(cls, path: Path, *, name: str | None = None) -> "LutEntry":
        packed = path.read_bytes()
        if len(packed) != GF10LUTS_TABLE_BYTES:
            raise ValueError(f"{path} is {len(packed)} bytes, expected {GF10LUTS_TABLE_BYTES}")
        s0, s1 = make_signature(packed)
        stem = path.name
        if stem.lower().endswith(".packed.bin"):
            stem = stem[:-11]
        else:
            stem = path.stem
        return cls(
            name=name or sanitize_ascii_name(stem),
            packed_table=packed,
            sig0=s0,
            sig1=s1,
            clip=False,
            vlog_lift=False,
            high_bit_source=False,
            strength_pct=100,
            src_cube_size=0,
            source_path=str(path),
            cube_data=None,
        )

    @classmethod
    def from_gx3_file(cls, path: Path, *, name: str | None = None) -> "LutEntry":
        ycc, title = read_gx3(path)
        packed = pack_lut(ycc)
        s0, s1 = make_signature(packed)
        return cls(
            name=name or sanitize_ascii_name(path.stem or title),
            packed_table=packed,
            sig0=s0,
            sig1=s1,
            clip=False,
            vlog_lift=False,
            high_bit_source=False,
            strength_pct=100,
            src_cube_size=0,
            source_path=str(path),
            cube_data=None,
        )


def pack_gf10luts(entries: Sequence[LutEntry]) -> bytes:
    """Serialize 1..64 LutEntry objects into a verified GF10LUTS.BIN v1 binary blob."""
    count = len(entries)
    if not 1 <= count <= GF10LUTS_MAX_ENTRIES:
        raise PackFormatError(f"GF10LUTS.BIN requires 1..{GF10LUTS_MAX_ENTRIES} entries, got {count}")

    payload = bytearray(count * GF10LUTS_ENTRY_SIZE)
    for idx, entry in enumerate(entries):
        if len(entry.packed_table) != GF10LUTS_TABLE_BYTES:
            raise PackFormatError(f"Entry #{idx} packed_table length invalid")
        calc_s0, calc_s1 = make_signature(entry.packed_table)
        if (entry.sig0, entry.sig1) != (calc_s0, calc_s1):
            raise PackFormatError(f"Entry #{idx} signature mismatch")

        name_bytes = sanitize_ascii_name(entry.name).encode("ascii")
        if len(name_bytes) > GF10LUTS_NAME_MAX_CHARS:
            name_bytes = name_bytes[:GF10LUTS_NAME_MAX_CHARS]
        name_field = name_bytes.ljust(GF10LUTS_NAME_SIZE, b"\x00")
        assert name_field[-1] == 0

        hw_payload = entry.packed_table + struct.pack("<II", entry.sig0, entry.sig1)
        entry_crc = crc32_u32(hw_payload)

        off = idx * GF10LUTS_ENTRY_SIZE
        _ENTRY_HEAD_STRUCT.pack_into(
            payload,
            off,
            name_field,
            entry.flags & 0xFF,
            entry.strength_pct & 0xFF,
            entry.src_cube_size & 0xFF,
            0,
            entry_crc,
        )
        t_off = off + _ENTRY_HEAD_STRUCT.size
        payload[t_off: t_off + GF10LUTS_TABLE_BYTES] = entry.packed_table
        _ENTRY_TAIL_STRUCT.pack_into(
            payload,
            t_off + GF10LUTS_TABLE_BYTES,
            entry.sig0,
            entry.sig1,
            0,
        )

    total_size = GF10LUTS_HEADER_SIZE + len(payload)
    payload_crc = crc32_u32(payload)
    # Header bytes [0x00 .. 0x14) -> 20 bytes
    header_prefix = struct.pack(
        "<4sHHHHII",
        GF10LUTS_MAGIC,
        GF10LUTS_VERSION,
        GF10LUTS_HEADER_SIZE,
        GF10LUTS_ENTRY_SIZE,
        count,
        total_size,
        payload_crc,
    )
    header_crc = crc32_u32(header_prefix)
    header = _HEADER_STRUCT.pack(
        GF10LUTS_MAGIC,
        GF10LUTS_VERSION,
        GF10LUTS_HEADER_SIZE,
        GF10LUTS_ENTRY_SIZE,
        count,
        total_size,
        payload_crc,
        header_crc,
        0,
        0,
    )
    return header + bytes(payload)


def unpack_gf10luts(data: bytes) -> tuple[dict, list[LutEntry]]:
    """Parse and strictly validate a GF10LUTS.BIN v1 binary blob.

    Checks magic, version, sizes, header CRC32, payload CRC32, every entry's
    ASCII name termination, entry CRC32, and hardware signature words.
    """
    if len(data) < GF10LUTS_HEADER_SIZE:
        raise PackFormatError(f"File too small ({len(data)} bytes < {GF10LUTS_HEADER_SIZE})")

    (
        magic,
        version,
        header_size,
        entry_size,
        count,
        total_size,
        payload_crc,
        header_crc,
        pack_flags,
        reserved,
    ) = _HEADER_STRUCT.unpack_from(data, 0)

    if magic != GF10LUTS_MAGIC:
        raise PackFormatError(f"Bad magic: {magic!r}, expected {GF10LUTS_MAGIC!r}")
    if version != GF10LUTS_VERSION:
        raise PackFormatError(f"Unsupported version: {version}, expected {GF10LUTS_VERSION}")
    if header_size != GF10LUTS_HEADER_SIZE:
        raise PackFormatError(f"Bad header_size: {header_size}")
    if entry_size != GF10LUTS_ENTRY_SIZE:
        raise PackFormatError(f"Bad entry_size: {entry_size}")
    if not 1 <= count <= GF10LUTS_MAX_ENTRIES:
        raise PackFormatError(f"Invalid entry count: {count} (must be 1..{GF10LUTS_MAX_ENTRIES})")
    expected_total = header_size + count * entry_size
    if total_size != expected_total:
        raise PackFormatError(f"Header total_size={total_size} != expected {expected_total}")
    if len(data) != total_size:
        raise PackFormatError(f"Actual file size {len(data)} != header total_size {total_size}")

    calc_hcrc = crc32_u32(data[:20])
    if header_crc != calc_hcrc:
        raise PackFormatError(f"Header CRC32 mismatch: got 0x{header_crc:08x}, expected 0x{calc_hcrc:08x}")

    payload = memoryview(data)[header_size:]
    calc_pcrc = crc32_u32(payload)
    if payload_crc != calc_pcrc:
        raise PackFormatError(f"Payload CRC32 mismatch: got 0x{payload_crc:08x}, expected 0x{calc_pcrc:08x}")

    entries: list[LutEntry] = []
    for idx in range(count):
        off = header_size + idx * entry_size
        name_raw, flags, strength_pct, src_cube_size, res0, entry_crc = _ENTRY_HEAD_STRUCT.unpack_from(data, off)
        if name_raw[-1] != 0:
            raise PackFormatError(f"Entry #{idx} name is not NUL-terminated")
        nul_pos = name_raw.index(0)
        name_bytes = name_raw[:nul_pos]
        if any(not (0x20 <= b <= 0x7E) for b in name_bytes):
            raise PackFormatError(f"Entry #{idx} name contains non-printable ASCII")
        name_str = name_bytes.decode("ascii")
        if strength_pct > 100:
            raise PackFormatError(f"Entry #{idx} strength_pct={strength_pct} > 100")

        t_off = off + _ENTRY_HEAD_STRUCT.size
        packed_table = data[t_off: t_off + GF10LUTS_TABLE_BYTES]
        sig0, sig1, res1 = _ENTRY_TAIL_STRUCT.unpack_from(data, t_off + GF10LUTS_TABLE_BYTES)

        hw_slice = memoryview(data)[t_off: t_off + GF10LUTS_TABLE_BYTES + 8]
        calc_ecrc = crc32_u32(hw_slice)
        if entry_crc != calc_ecrc:
            raise PackFormatError(
                f"Entry #{idx} ({name_str!r}) CRC32 mismatch: got 0x{entry_crc:08x}, expected 0x{calc_ecrc:08x}"
            )
        calc_s0, calc_s1 = make_signature(packed_table)
        if (sig0, sig1) != (calc_s0, calc_s1):
            raise PackFormatError(
                f"Entry #{idx} ({name_str!r}) signature mismatch: "
                f"got (0x{sig0:08x}, 0x{sig1:08x}), expected (0x{calc_s0:08x}, 0x{calc_s1:08x})"
            )

        entries.append(
            LutEntry(
                name=name_str,
                packed_table=packed_table,
                sig0=sig0,
                sig1=sig1,
                clip=bool(flags & GF10LUTS_FLAG_CLIP),
                vlog_lift=bool(flags & GF10LUTS_FLAG_VLOG_LIFT),
                high_bit_source=bool(flags & GF10LUTS_FLAG_HIGH_BIT),
                strength_pct=strength_pct,
                src_cube_size=src_cube_size,
            )
        )

    header_info = {
        "magic": magic.decode("ascii"),
        "version": version,
        "header_size": header_size,
        "entry_size": entry_size,
        "count": count,
        "total_size": total_size,
        "payload_crc32": f"0x{payload_crc:08x}",
        "header_crc32": f"0x{header_crc:08x}",
        "flags": pack_flags,
        "reserved": reserved,
        "sha256": sha256_hex(data),
    }
    return header_info, entries


# ---------------------------------------------------------------------------
# Fast NumPy Preview Engine (Hardware 9x9x9 YCbCr + High-Bit .cube + Metrics)
# ---------------------------------------------------------------------------
def _trilinear_3d(grid: np.ndarray, c0: np.ndarray, c1: np.ndarray, c2: np.ndarray) -> np.ndarray:
    """Vectorized 3D trilinear interpolation on grid[d0, d1, d2, 3].
    c0, c1, c2 are float32 arrays in [0, N-1] of identical shape (H, W).
    """
    n0, n1, n2, _ = grid.shape
    c0 = np.clip(c0, 0.0, n0 - 1.0)
    c1 = np.clip(c1, 0.0, n1 - 1.0)
    c2 = np.clip(c2, 0.0, n2 - 1.0)

    i0 = np.minimum(c0.astype(np.int32), n0 - 2)
    i1 = np.minimum(c1.astype(np.int32), n1 - 2)
    i2 = np.minimum(c2.astype(np.int32), n2 - 2)

    f0 = (c0 - i0)[..., None]
    f1 = (c1 - i1)[..., None]
    f2 = (c2 - i2)[..., None]

    v000 = grid[i0,     i1,     i2    ]
    v001 = grid[i0,     i1,     i2 + 1]
    v010 = grid[i0,     i1 + 1, i2    ]
    v011 = grid[i0,     i1 + 1, i2 + 1]
    v100 = grid[i0 + 1, i1,     i2    ]
    v101 = grid[i0 + 1, i1,     i2 + 1]
    v110 = grid[i0 + 1, i1 + 1, i2    ]
    v111 = grid[i0 + 1, i1 + 1, i2 + 1]

    v00 = v000 + (v001 - v000) * f2
    v01 = v010 + (v011 - v010) * f2
    v10 = v100 + (v101 - v100) * f2
    v11 = v110 + (v111 - v110) * f2

    v0 = v00 + (v01 - v00) * f1
    v1 = v10 + (v11 - v10) * f1
    return v0 + (v1 - v0) * f0


def _ycc_node_pos(val_255: np.ndarray) -> np.ndarray:
    """Map [0..255] onto GF10 9-node lattice [0,32,64,96,128,160,192,224,255] -> [0..8]."""
    return np.where(val_255 <= 224.0, val_255 * (1.0 / 32.0), 7.0 + (val_255 - 224.0) * (1.0 / 31.0))


def _q6_to_255(q6: np.ndarray) -> np.ndarray:
    """Map 6-bit YCbCr node value [0..63] back to 8-bit [0..255] with exact neutral 32->128 and 63->255."""
    # Piecewise exact at 0->0, 32->128, 62->248, 63->255
    return np.where(q6 <= 62.0, q6 * 4.0, 248.0 + (q6 - 62.0) * 7.0)


def apply_hw_lut_to_rgb(rgb_u8: np.ndarray, packed_table: bytes) -> np.ndarray:
    """Simulate GF10 hardware 9x9x9 6-bit YCbCr 3D LUT on an (H, W, 3) uint8 RGB image."""
    ycc_flat = unpack_lut(packed_table)
    grid_q6 = np.frombuffer(ycc_flat, dtype=np.uint8).astype(np.float32).reshape((9, 9, 9, 3))
    # Pre-scale grid to 8-bit YCbCr so trilinear interpolation smoothly reaches 255
    grid_255 = _q6_to_255(grid_q6)

    rgb = rgb_u8.astype(np.float32)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]

    # BT.601 full-range RGB -> YCbCr (matches convert_cube Q16 coefficients)
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = 128.0 + (b - y) * (36984.0 / 65536.0)
    cr = 128.0 + (r - y) * (46745.0 / 65536.0)

    py = _ycc_node_pos(np.clip(y, 0.0, 255.0))
    pcb = _ycc_node_pos(np.clip(cb, 0.0, 255.0))
    pcr = _ycc_node_pos(np.clip(cr, 0.0, 255.0))

    out_ycc = _trilinear_3d(grid_255, py, pcb, pcr)
    oy = out_ycc[..., 0]
    ocb = out_ycc[..., 1] - 128.0
    ocr = out_ycc[..., 2] - 128.0

    # BT.601 full-range YCbCr -> RGB (matches _node_rgb Q16 coefficients)
    or_ = oy + ocr * (91881.0 / 65536.0)
    og = oy - ocb * (22553.0 / 65536.0) - ocr * (46802.0 / 65536.0)
    ob = oy + ocb * (116130.0 / 65536.0)

    out_rgb = np.stack((or_, og, ob), axis=-1)
    return np.clip(np.rint(out_rgb), 0, 255).astype(np.uint8)


def apply_cube_to_rgb(
    rgb_u8: np.ndarray,
    cube: dict,
    *,
    strength_pct: int = 100,
) -> np.ndarray:
    """Apply the original full-resolution float32 .cube directly to an (H, W, 3) uint8 RGB image."""
    grid = cube["grid_f32"]  # shape (N, N, N, 3) indexed [b, g, r, ch]
    n = cube["size"]
    dmin_f = cube["dmin_f"]
    dmax_f = cube["dmax_f"]
    shaper = cube.get("shaper_1d")

    rgb01 = rgb_u8.astype(np.float32) * (1.0 / 255.0)
    sample = rgb01
    if shaper is not None:
        m = shaper.shape[0]
        x = np.linspace(0.0, 1.0, m, dtype=np.float32)
        sample = np.stack(
            [np.interp(rgb01[..., ch], x, shaper[:, ch]).astype(np.float32) for ch in range(3)],
            axis=-1,
        )

    pr = ((sample[..., 0] - dmin_f[0]) / (dmax_f[0] - dmin_f[0])) * (n - 1)
    pg = ((sample[..., 1] - dmin_f[1]) / (dmax_f[1] - dmin_f[1])) * (n - 1)
    pb = ((sample[..., 2] - dmin_f[2]) / (dmax_f[2] - dmin_f[2])) * (n - 1)

    mapped = _trilinear_3d(grid, pb, pg, pr)
    if strength_pct < 100:
        alpha = strength_pct / 100.0
        mapped = rgb01 + (mapped - rgb01) * alpha

    return np.clip(np.rint(mapped * 255.0), 0, 255).astype(np.uint8)


def compute_preview_diff(hw_rgb: np.ndarray, cube_rgb: np.ndarray) -> dict:
    """Compute RGB fidelity metrics + 4x amplified error heatmap between HW 9x9x9 and full .cube."""
    diff = np.abs(hw_rgb.astype(np.float32) - cube_rgb.astype(np.float32))
    per_px = np.sqrt(np.mean(diff * diff, axis=-1))
    mean_err = float(np.mean(per_px))
    p95_err = float(np.percentile(per_px, 95))
    max_err = float(np.max(per_px))
    # Heatmap (amplified 6x for visual inspection)
    mag = np.clip(per_px * 6.0, 0.0, 255.0)
    hm_r = np.clip(mag * 1.5, 0, 255)
    hm_g = np.clip(255.0 - np.abs(mag - 128.0) * 2.0, 0, 255) * (mag > 4.0)
    hm_b = np.clip(80.0 - mag * 0.5, 0, 255)
    heatmap = np.stack((hm_r, hm_g, hm_b), axis=-1).astype(np.uint8)
    return {
        "mean_rgb_rmse": round(mean_err, 2),
        "p95_rgb_rmse": round(p95_err, 2),
        "max_rgb_rmse": round(max_err, 2),
        "heatmap": heatmap,
    }


def make_builtin_sample_image(width: int = 720, height: int = 480) -> np.ndarray:
    """Generate a rich built-in photography test chart (sky, skin tones, Macbeth 24, gradients)."""
    img = np.zeros((height, width, 3), dtype=np.uint8)
    y_idx = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    x_idx = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]

    # Top half: Sunset sky -> teal horizon -> warm foliage gradient
    h_top = int(height * 0.52)
    yt = np.linspace(0.0, 1.0, h_top, dtype=np.float32)[:, None]
    xt = x_idx
    sky_r = (32 + 195 * (yt ** 1.3) + 30 * np.sin(xt * math.pi))
    sky_g = (72 + 120 * yt - 25 * (yt ** 2) + 20 * (1.0 - xt))
    sky_b = (165 - 75 * yt + 50 * (1.0 - xt) * (1.0 - yt))
    # Add sun highlight glow
    sun_d = np.sqrt(((xt - 0.72) * 1.5) ** 2 + ((yt - 0.58) * 1.0) ** 2)
    glow = np.exp(-sun_d * sun_d * 18.0)
    sky_r += glow * 90.0
    sky_g += glow * 70.0
    sky_b += glow * 35.0
    img[:h_top, :, 0] = np.clip(sky_r, 0, 255)
    img[:h_top, :, 1] = np.clip(sky_g, 0, 255)
    img[:h_top, :, 2] = np.clip(sky_b, 0, 255)

    # Smooth skin-tone & shadow spheres in upper-left
    cx, cy, rad = int(width * 0.22), int(h_top * 0.52), int(h_top * 0.36)
    yy, xx = np.ogrid[:h_top, :width]
    dx = (xx - cx) / float(rad)
    dy = (yy - cy) / float(rad)
    r2 = dx * dx + dy * dy
    mask = r2 <= 1.0
    dz = np.sqrt(np.maximum(0.0, 1.0 - r2))
    shade = np.clip(0.28 + 0.78 * np.maximum(0.0, -0.35 * dx - 0.45 * dy + 0.82 * dz), 0.0, 1.15)
    skin = np.array([228.0, 178.0, 146.0], dtype=np.float32)
    for ch in range(3):
        img[:h_top, :, ch] = np.where(mask, np.clip(skin[ch] * shade, 0, 255), img[:h_top, :, ch])

    # Bottom half: dark neutral background with 24 ColorChecker patches + smooth gray ramp
    img[h_top:, :, :] = 26
    patches = [
        (115, 82, 68), (194, 150, 130), (98, 122, 157), (87, 108, 67), (133, 128, 177), (103, 189, 170),
        (214, 126, 44), (80, 91, 166), (193, 90, 99), (94, 60, 108), (157, 188, 64), (224, 163, 46),
        (56, 61, 150), (70, 148, 73), (175, 54, 60), (231, 199, 31), (187, 86, 149), (8, 133, 161),
        (243, 243, 242), (200, 200, 200), (160, 160, 160), (122, 122, 121), (85, 85, 85), (52, 52, 52),
    ]
    pad_x = int(width * 0.04)
    pad_y = h_top + 12
    grid_w = width - 2 * pad_x
    grid_h = int((height - pad_y) * 0.72)
    cell_w = grid_w // 6
    cell_h = grid_h // 4
    gap = 5
    for idx, col in enumerate(patches):
        row, c = divmod(idx, 6)
        x0 = pad_x + c * cell_w + gap
        y0 = pad_y + row * cell_h + gap
        x1 = pad_x + (c + 1) * cell_w - gap
        y1 = pad_y + (row + 1) * cell_h - gap
        img[y0:y1, x0:x1] = col

    # Continuous luminance + hue strip at very bottom
    strip_y0 = pad_y + grid_h + 10
    strip_y1 = height - 10
    if strip_y1 > strip_y0 + 6:
        mid = (strip_y0 + strip_y1) // 2
        ramp = np.linspace(0, 255, width - 2 * pad_x, dtype=np.uint8)
        img[strip_y0:mid, pad_x:pad_x + len(ramp), :] = ramp[None, :, None]
        # HSV rainbow strip
        h_ang = np.linspace(0.0, 6.0, width - 2 * pad_x, dtype=np.float32)
        c_val = 210.0
        x_val = c_val * (1.0 - np.abs((h_ang % 2.0) - 1.0))
        rr = np.select([h_ang < 1, h_ang < 2, h_ang < 3, h_ang < 4, h_ang < 5], [c_val, x_val, 0, 0, x_val], default=c_val)
        gg = np.select([h_ang < 1, h_ang < 2, h_ang < 3, h_ang < 4, h_ang < 5], [x_val, c_val, c_val, x_val, 0], default=0)
        bb = np.select([h_ang < 1, h_ang < 2, h_ang < 3, h_ang < 4, h_ang < 5], [0, 0, x_val, c_val, c_val], default=x_val)
        img[mid + 2:strip_y1, pad_x:pad_x + len(ramp), 0] = (rr + 25).astype(np.uint8)
        img[mid + 2:strip_y1, pad_x:pad_x + len(ramp), 1] = (gg + 25).astype(np.uint8)
        img[mid + 2:strip_y1, pad_x:pad_x + len(ramp), 2] = (bb + 25).astype(np.uint8)

    return img


# ---------------------------------------------------------------------------
# Zero-Dependency Image I/O on Windows (Pillow optional + GDI+ native fallback)
# ---------------------------------------------------------------------------
_GDIP_INITIALIZED = False
_GDIP_TOKEN = ctypes.c_void_p()
_GDIP_DLL = None


class _GdiplusStartupInput(ctypes.Structure):
    _fields_ = [
        ("GdiplusVersion", ctypes.c_uint32),
        ("DebugEventCallback", ctypes.c_void_p),
        ("SuppressBackgroundThread", ctypes.c_int),
        ("SuppressExternalCodecs", ctypes.c_int),
    ]


class _GpRect(ctypes.Structure):
    _fields_ = [
        ("X", ctypes.c_int32),
        ("Y", ctypes.c_int32),
        ("Width", ctypes.c_int32),
        ("Height", ctypes.c_int32),
    ]


class _BitmapData(ctypes.Structure):
    _fields_ = [
        ("Width", ctypes.c_uint32),
        ("Height", ctypes.c_uint32),
        ("Stride", ctypes.c_int32),
        ("PixelFormat", ctypes.c_int32),
        ("Scan0", ctypes.c_void_p),
        ("Reserved", ctypes.c_void_p),
    ]


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]


# Standard GDI+ Encoder CLSIDs
_CLSID_PNG = _GUID(0x557CF406, 0x1A04, 0x11D3, (ctypes.c_ubyte * 8)(0x9A, 0x73, 0x00, 0x00, 0xF8, 0x1E, 0xF3, 0x2E))
_CLSID_JPG = _GUID(0x557CF401, 0x1A04, 0x11D3, (ctypes.c_ubyte * 8)(0x9A, 0x73, 0x00, 0x00, 0xF8, 0x1E, 0xF3, 0x2E))
_CLSID_BMP = _GUID(0x557CF400, 0x1A04, 0x11D3, (ctypes.c_ubyte * 8)(0x9A, 0x73, 0x00, 0x00, 0xF8, 0x1E, 0xF3, 0x2E))

_PIXEL_FORMAT_24BPP_RGB = 0x00021808  # BGR byte order in memory
_PIXEL_FORMAT_32BPP_ARGB = 0x0026200A  # BGRA byte order in memory


def _ensure_gdip():
    global _GDIP_INITIALIZED, _GDIP_DLL
    if _GDIP_INITIALIZED:
        return _GDIP_DLL
    if sys.platform != "win32":
        raise RuntimeError("GDI+ is only available on Windows; please install Pillow")
    gdip = ctypes.windll.gdiplus
    gdip.GdiplusStartup.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(_GdiplusStartupInput), ctypes.c_void_p]
    gdip.GdiplusStartup.restype = ctypes.c_int

    gdip.GdipCreateBitmapFromFile.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p)]
    gdip.GdipCreateBitmapFromFile.restype = ctypes.c_int

    gdip.GdipCreateBitmapFromScan0.argtypes = [
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
    ]
    gdip.GdipCreateBitmapFromScan0.restype = ctypes.c_int

    gdip.GdipGetImageWidth.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    gdip.GdipGetImageWidth.restype = ctypes.c_int
    gdip.GdipGetImageHeight.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    gdip.GdipGetImageHeight.restype = ctypes.c_int

    gdip.GdipBitmapLockBits.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(_GpRect), ctypes.c_uint32, ctypes.c_int32, ctypes.POINTER(_BitmapData)
    ]
    gdip.GdipBitmapLockBits.restype = ctypes.c_int

    gdip.GdipBitmapUnlockBits.argtypes = [ctypes.c_void_p, ctypes.POINTER(_BitmapData)]
    gdip.GdipBitmapUnlockBits.restype = ctypes.c_int

    gdip.GdipSaveImageToFile.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.POINTER(_GUID), ctypes.c_void_p]
    gdip.GdipSaveImageToFile.restype = ctypes.c_int

    gdip.GdipDisposeImage.argtypes = [ctypes.c_void_p]
    gdip.GdipDisposeImage.restype = ctypes.c_int

    inp = _GdiplusStartupInput(1, None, 0, 0)
    status = gdip.GdiplusStartup(ctypes.byref(_GDIP_TOKEN), ctypes.byref(inp), None)
    if status != 0:
        raise RuntimeError(f"GdiplusStartup failed with status {status}")
    _GDIP_DLL = gdip
    _GDIP_INITIALIZED = True
    return gdip


def resize_rgb_bilinear(rgb: np.ndarray, max_dim: int) -> np.ndarray:
    """Fast pure-NumPy bilinear downscale keeping aspect ratio."""
    h, w, _ = rgb.shape
    if max(h, w) <= max_dim:
        return rgb.copy()
    scale = max_dim / float(max(h, w))
    nh = max(1, int(round(h * scale)))
    nw = max(1, int(round(w * scale)))
    # Bilinear resize
    ys = np.linspace(0.0, h - 1.0, nh, dtype=np.float32)
    xs = np.linspace(0.0, w - 1.0, nw, dtype=np.float32)
    y0 = np.minimum(ys.astype(np.int32), h - 2) if h > 1 else np.zeros(nh, dtype=np.int32)
    x0 = np.minimum(xs.astype(np.int32), w - 2) if w > 1 else np.zeros(nw, dtype=np.int32)
    y1 = np.minimum(y0 + 1, h - 1)
    x1 = np.minimum(x0 + 1, w - 1)
    wy = (ys - y0)[:, None, None]
    wx = (xs - x0)[None, :, None]

    top = rgb[y0][:, x0].astype(np.float32) * (1.0 - wx) + rgb[y0][:, x1].astype(np.float32) * wx
    bot = rgb[y1][:, x0].astype(np.float32) * (1.0 - wx) + rgb[y1][:, x1].astype(np.float32) * wx
    out = top * (1.0 - wy) + bot * wy
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def load_image_rgb(path: Path, *, max_dim: int | None = None) -> np.ndarray:
    """Load JPG/PNG/BMP/TIFF/GIF image into (H, W, 3) uint8 RGB array.

    Uses Pillow if installed; otherwise uses Windows native GDI+ (zero extra packages).
    """
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Image not found: {path}")

    try:
        from PIL import Image, ImageOps  # type: ignore
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            if max_dim is not None and max(im.size) > max_dim:
                im.thumbnail((max_dim, max_dim))
            return np.asarray(im, dtype=np.uint8)
    except ImportError:
        pass

    gdip = _ensure_gdip()
    bmp = ctypes.c_void_p()
    status = gdip.GdipCreateBitmapFromFile(str(path.resolve()), ctypes.byref(bmp))
    if status != 0 or not bmp.value:
        raise RuntimeError(f"Failed to load image via Windows GDI+ (status={status}): {path}")
    try:
        w = ctypes.c_uint32()
        h = ctypes.c_uint32()
        gdip.GdipGetImageWidth(bmp, ctypes.byref(w))
        gdip.GdipGetImageHeight(bmp, ctypes.byref(h))
        width, height = int(w.value), int(h.value)
        rect = _GpRect(0, 0, width, height)
        bdata = _BitmapData()
        # ImageLockModeRead = 1
        status = gdip.GdipBitmapLockBits(bmp, ctypes.byref(rect), 1, _PIXEL_FORMAT_32BPP_ARGB, ctypes.byref(bdata))
        if status != 0:
            raise RuntimeError(f"GdipBitmapLockBits failed (status={status})")
        try:
            stride = abs(int(bdata.Stride))
            raw = ctypes.string_at(bdata.Scan0, stride * height)
            arr = np.frombuffer(raw, dtype=np.uint8).reshape((height, stride))
            if bdata.Stride < 0:
                arr = arr[::-1]
            bgra = arr[:, :width * 4].reshape((height, width, 4))
            rgb = bgra[:, :, [2, 1, 0]].copy()
        finally:
            gdip.GdipBitmapUnlockBits(bmp, ctypes.byref(bdata))
    finally:
        gdip.GdipDisposeImage(bmp)

    if max_dim is not None:
        rgb = resize_rgb_bilinear(rgb, max_dim)
    return rgb


def save_image_rgb(rgb: np.ndarray, path: Path) -> None:
    """Save (H, W, 3) uint8 RGB image to PNG / JPG / BMP (Pillow if installed, else Windows GDI+)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rgb = np.ascontiguousarray(rgb, dtype=np.uint8)
    try:
        from PIL import Image  # type: ignore
        Image.fromarray(rgb, mode="RGB").save(path)
        return
    except ImportError:
        pass

    gdip = _ensure_gdip()
    h, w, _ = rgb.shape
    bgra = np.empty((h, w, 4), dtype=np.uint8)
    bgra[..., 0] = rgb[..., 2]
    bgra[..., 1] = rgb[..., 1]
    bgra[..., 2] = rgb[..., 0]
    bgra[..., 3] = 255
    bgra = np.ascontiguousarray(bgra)
    stride = w * 4

    bmp = ctypes.c_void_p()
    status = gdip.GdipCreateBitmapFromScan0(
        w, h, stride, _PIXEL_FORMAT_32BPP_ARGB, bgra.ctypes.data, ctypes.byref(bmp)
    )
    if status != 0 or not bmp.value:
        raise RuntimeError(f"GdipCreateBitmapFromScan0 failed (status={status})")
    try:
        ext = path.suffix.lower()
        clsid = _CLSID_PNG
        if ext in (".jpg", ".jpeg"):
            clsid = _CLSID_JPG
        elif ext == ".bmp":
            clsid = _CLSID_BMP
        status = gdip.GdipSaveImageToFile(bmp, str(path.resolve()), ctypes.byref(clsid), None)
        if status != 0:
            raise RuntimeError(f"GdipSaveImageToFile failed (status={status})")
    finally:
        gdip.GdipDisposeImage(bmp)


def rgb_to_ppm_bytes(rgb: np.ndarray) -> bytes:
    """Encode (H, W, 3) uint8 RGB array to raw PPM (P6) bytes for instant tk.PhotoImage display."""
    h, w, _ = rgb.shape
    header = f"P6 {w} {h} 255\n".encode("ascii")
    return header + np.ascontiguousarray(rgb, dtype=np.uint8).tobytes()


# ---------------------------------------------------------------------------
# ZPITT.CFG (32 B), GF10.CFG (16 B) & GF10LDR.BIN (GF1L) Binary Contracts
# Mirrors m4_src/m4_shared.h & m4_src/sdpack.c byte-for-byte
# ---------------------------------------------------------------------------
ZPITT_CFG_MAGIC_U32 = 0x3154505A      # "ZPT1" LE
ZPITT_CFG_VERSION = 1
ZPITT_CFG_SIZE = 32
_ZPITT_CFG_STRUCT = struct.Struct("<IHBBBbbbbBBBIIII")
assert _ZPITT_CFG_STRUCT.size == ZPITT_CFG_SIZE

GF10_CFG_MAGIC_U32 = 0x47463143       # M4_MAGIC_CFG1 in m4_shared.h (u32 LE!)
GF10_CFG_VERSION = 1
GF10_CFG_SIZE = 16
_GF10_CFG_STRUCT = struct.Struct("<IHHHHI")
assert _GF10_CFG_STRUCT.size == GF10_CFG_SIZE

GF10_LDR_MAGIC = b"GF1L"
GF10_LDR_HEADER_SIZE = 32
GF10_LDR_MAX_SIZE = 48 * 1024         # M4_PAYLOAD_MAX_SIZE = 48 KiB
_GF10_LDR_HDR_STRUCT = struct.Struct("<4sHHIIIIII")
assert _GF10_LDR_HDR_STRUCT.size == GF10_LDR_HEADER_SIZE

ZPITT_OPACITY_LABELS = (
    (0, "通透 Clear (45%)"),
    (1, "磨砂 Glass (60%)"),
    (2, "深色 Solid (82%)"),
)


class ConfigFormatError(ValueError):
    """Raised when ZPITT.CFG, GF10.CFG or GF10LDR.BIN fails binary / CRC validation."""


@dataclass
class ZpittConfig:
    """Exact PC representation of A:\\ZPITT.CFG (zpitt_cfg_t, 32 bytes)."""
    strength_pct: int = 100     # 0..100 (in-camera step 10)
    mix_idx: int = 0            # 0=OFF, 1..64 secondary LUT
    mix_pct: int = 0            # 0..100 (in-camera step 10)
    fade: int = 0               # 0..10 matte black lift
    sat: int = 0                # -5..+5 saturation
    temp: int = 0               # -5..+5 warmth/coolness
    tint: int = 0               # -5..+5 green/magenta tint
    ui_opacity: int = 0         # 0=Clear(45%), 1=Glass(60%), 2=Solid(82%)
    mini_mode: bool = False     # 0=Full card, 1=Mini preview bar
    fav_only: bool = False      # 0=All LUTs, 1=Favorites only
    fav_lo: int = 0             # bit (idx-1) for LUT #1..#32
    fav_hi: int = 0             # bit (idx-33) for LUT #33..#64

    def copy(self) -> "ZpittConfig":
        return ZpittConfig(
            strength_pct=self.strength_pct,
            mix_idx=self.mix_idx,
            mix_pct=self.mix_pct,
            fade=self.fade,
            sat=self.sat,
            temp=self.temp,
            tint=self.tint,
            ui_opacity=self.ui_opacity,
            mini_mode=self.mini_mode,
            fav_only=self.fav_only,
            fav_lo=self.fav_lo,
            fav_hi=self.fav_hi,
        )

    def sanitize(self, pack_count: int = GF10LUTS_MAX_ENTRIES) -> "ZpittConfig":
        self.strength_pct = max(0, min(100, int(self.strength_pct)))
        max_slot = max(0, min(GF10LUTS_MAX_ENTRIES, int(pack_count)))
        self.mix_idx = max(0, min(GF10LUTS_MAX_ENTRIES, int(self.mix_idx)))
        if self.mix_idx > max_slot:
            self.mix_idx = 0
            self.mix_pct = 0
        self.mix_pct = max(0, min(100, int(self.mix_pct)))
        if self.mix_idx == 0:
            self.mix_pct = 0
        self.fade = max(0, min(10, int(self.fade)))
        self.sat = max(-5, min(5, int(self.sat)))
        self.temp = max(-5, min(5, int(self.temp)))
        self.tint = max(-5, min(5, int(self.tint)))
        self.ui_opacity = max(0, min(2, int(self.ui_opacity)))
        self.mini_mode = bool(self.mini_mode)
        self.fav_only = bool(self.fav_only)
        self.fav_lo = int(self.fav_lo) & 0xFFFFFFFF
        self.fav_hi = int(self.fav_hi) & 0xFFFFFFFF
        return self

    def reset_recipe(self) -> None:
        """Reset strength, dual mix and film tune sliders to neutral (keeps stars & HUD prefs)."""
        self.strength_pct = 100
        self.mix_idx = 0
        self.mix_pct = 0
        self.fade = 0
        self.sat = 0
        self.temp = 0
        self.tint = 0

    def is_fav(self, idx1: int) -> bool:
        if not 1 <= idx1 <= GF10LUTS_MAX_ENTRIES:
            return False
        bit = idx1 - 1
        if bit < 32:
            return bool((self.fav_lo >> bit) & 1)
        return bool((self.fav_hi >> (bit - 32)) & 1)

    def set_fav(self, idx1: int, starred: bool) -> None:
        if not 1 <= idx1 <= GF10LUTS_MAX_ENTRIES:
            return
        bit = idx1 - 1
        if bit < 32:
            if starred:
                self.fav_lo |= (1 << bit)
            else:
                self.fav_lo &= ~(1 << bit)
            self.fav_lo &= 0xFFFFFFFF
        else:
            b = bit - 32
            if starred:
                self.fav_hi |= (1 << b)
            else:
                self.fav_hi &= ~(1 << b)
            self.fav_hi &= 0xFFFFFFFF

    def toggle_fav(self, idx1: int) -> bool:
        new_val = not self.is_fav(idx1)
        self.set_fav(idx1, new_val)
        return new_val

    def fav_indices(self, max_count: int = GF10LUTS_MAX_ENTRIES) -> list[int]:
        lim = max(0, min(GF10LUTS_MAX_ENTRIES, int(max_count)))
        return [i for i in range(1, lim + 1) if self.is_fav(i)]

    def fav_count(self, max_count: int = GF10LUTS_MAX_ENTRIES) -> int:
        return len(self.fav_indices(max_count))

    def clear_favs(self) -> None:
        self.fav_lo = 0
        self.fav_hi = 0

    def remap_slots_swap(self, idx_a0: int, idx_b0: int) -> None:
        """Keep stars & mix_idx synchronized when swapping two 0-based LUT slots."""
        a1, b1 = idx_a0 + 1, idx_b0 + 1
        fa, fb = self.is_fav(a1), self.is_fav(b1)
        self.set_fav(a1, fb)
        self.set_fav(b1, fa)
        if self.mix_idx == a1:
            self.mix_idx = b1
        elif self.mix_idx == b1:
            self.mix_idx = a1

    def remap_slots_insert(self, insert_at0: int, *, starred: bool = False) -> None:
        """Keep stars & mix_idx synchronized when inserting a slot at 0-based index."""
        ins1 = insert_at0 + 1
        old_mask = ((self.fav_hi & 0xFFFFFFFF) << 32) | (self.fav_lo & 0xFFFFFFFF)
        low_bits = old_mask & ((1 << (ins1 - 1)) - 1)
        high_bits = (old_mask >> (ins1 - 1)) << ins1
        new_bit = (1 << (ins1 - 1)) if starred else 0
        new_mask = (low_bits | new_bit | high_bits) & ((1 << 64) - 1)
        self.fav_lo = new_mask & 0xFFFFFFFF
        self.fav_hi = (new_mask >> 32) & 0xFFFFFFFF
        if self.mix_idx >= ins1:
            self.mix_idx = self.mix_idx + 1 if self.mix_idx < GF10LUTS_MAX_ENTRIES else 0
            if self.mix_idx == 0:
                self.mix_pct = 0

    def remap_slots_delete(self, del_at0: int) -> None:
        """Keep stars & mix_idx synchronized when deleting a slot at 0-based index."""
        del1 = del_at0 + 1
        old_mask = ((self.fav_hi & 0xFFFFFFFF) << 32) | (self.fav_lo & 0xFFFFFFFF)
        low_bits = old_mask & ((1 << (del1 - 1)) - 1)
        high_bits = (old_mask >> del1) << (del1 - 1)
        new_mask = (low_bits | high_bits) & ((1 << 64) - 1)
        self.fav_lo = new_mask & 0xFFFFFFFF
        self.fav_hi = (new_mask >> 32) & 0xFFFFFFFF
        if self.mix_idx == del1:
            self.mix_idx = 0
            self.mix_pct = 0
        elif self.mix_idx > del1:
            self.mix_idx -= 1

    def is_neutral(self, pack_count: int = GF10LUTS_MAX_ENTRIES) -> bool:
        """Mirrors lut_synth_is_neutral() in m4_src/lut_synth.c."""
        mix_active = (1 <= self.mix_idx <= pack_count and self.mix_pct > 0)
        return not (
            self.strength_pct != 100
            or mix_active
            or self.fade != 0
            or self.sat != 0
            or self.temp != 0
            or self.tint != 0
        )

    def recipe_key(self, secondary_sha: str = "") -> tuple:
        return (
            int(self.strength_pct),
            int(self.mix_idx),
            int(self.mix_pct),
            secondary_sha if (self.mix_idx > 0 and self.mix_pct > 0) else "",
            int(self.fade),
            int(self.sat),
            int(self.temp),
            int(self.tint),
        )

    def recipe_summary(self, entries: Sequence[LutEntry] | None = None) -> str:
        parts: list[str] = []
        if self.strength_pct != 100:
            parts.append(f"强度{self.strength_pct}%")
        if self.mix_idx > 0 and self.mix_pct > 0:
            sub = f"#{self.mix_idx:02d}"
            if entries and self.mix_idx <= len(entries):
                sub += f" {entries[self.mix_idx - 1].name[:10]}"
            parts.append(f"混色{sub} {self.mix_pct}%")
        if self.fade:
            parts.append(f"褪色+{self.fade}")
        if self.sat:
            parts.append(f"饱和{self.sat:+d}")
        if self.temp:
            parts.append(f"色温{self.temp:+d}")
        if self.tint:
            parts.append(f"色调{self.tint:+d}")
        return " · ".join(parts) if parts else "原生 100%（无微调）"

    def to_bytes(self) -> bytes:
        c = self.copy().sanitize()
        body = struct.pack(
            "<IHBBBbbbbBBBIII",
            ZPITT_CFG_MAGIC_U32,
            ZPITT_CFG_VERSION,
            c.strength_pct,
            c.mix_idx,
            c.mix_pct,
            c.fade,
            c.sat,
            c.temp,
            c.tint,
            c.ui_opacity,
            1 if c.mini_mode else 0,
            1 if c.fav_only else 0,
            c.fav_lo,
            c.fav_hi,
            0,
        )
        crc = crc32_u32(body)
        return body + struct.pack("<I", crc)

    @classmethod
    def from_bytes(cls, data: bytes) -> "ZpittConfig":
        if len(data) != ZPITT_CFG_SIZE:
            raise ConfigFormatError(f"ZPITT.CFG must be {ZPITT_CFG_SIZE} bytes, got {len(data)}")
        (
            magic, version, strength_pct, mix_idx, mix_pct,
            fade, sat, temp, tint, ui_opacity, mini_mode, fav_only,
            fav_lo, fav_hi, _reserved, crc,
        ) = _ZPITT_CFG_STRUCT.unpack(data)
        if magic != ZPITT_CFG_MAGIC_U32:
            raise ConfigFormatError(f"Bad ZPITT.CFG magic: 0x{magic:08x}, expected 0x{ZPITT_CFG_MAGIC_U32:08x}")
        if version != ZPITT_CFG_VERSION:
            raise ConfigFormatError(f"Unsupported ZPITT.CFG version: {version}")
        calc_crc = crc32_u32(data[:28])
        if crc != calc_crc:
            raise ConfigFormatError(f"ZPITT.CFG CRC32 mismatch: got 0x{crc:08x}, expected 0x{calc_crc:08x}")
        return cls(
            strength_pct=strength_pct,
            mix_idx=mix_idx,
            mix_pct=mix_pct,
            fade=fade,
            sat=sat,
            temp=temp,
            tint=tint,
            ui_opacity=ui_opacity,
            mini_mode=bool(mini_mode),
            fav_only=bool(fav_only),
            fav_lo=fav_lo,
            fav_hi=fav_hi,
        ).sanitize()


def pack_gf10_cfg(active_lut_idx: int, last_nonzero: int = 1) -> bytes:
    """Serialize 16-byte A:\\GF10.CFG (exact match to m4_src/sdpack.c cfg_save)."""
    active = max(0, min(GF10LUTS_MAX_ENTRIES, int(active_lut_idx)))
    last_nz = max(0, min(GF10LUTS_MAX_ENTRIES, int(last_nonzero)))
    if active > 0:
        last_nz = active
    body = struct.pack("<IHHHH", GF10_CFG_MAGIC_U32, GF10_CFG_VERSION, active, last_nz, 0)
    return body + struct.pack("<I", crc32_u32(body))


def unpack_gf10_cfg(data: bytes) -> tuple[int, int]:
    """Parse and CRC32-validate 16-byte A:\\GF10.CFG -> (active_lut_idx, last_nonzero)."""
    if len(data) != GF10_CFG_SIZE:
        raise ConfigFormatError(f"GF10.CFG must be {GF10_CFG_SIZE} bytes, got {len(data)}")
    magic, version, active_lut, last_nz, _flags, crc = _GF10_CFG_STRUCT.unpack(data)
    if magic != GF10_CFG_MAGIC_U32:
        raise ConfigFormatError(f"Bad GF10.CFG magic: 0x{magic:08x}, expected 0x{GF10_CFG_MAGIC_U32:08x}")
    if version != GF10_CFG_VERSION:
        raise ConfigFormatError(f"Unsupported GF10.CFG version: {version}")
    calc_crc = crc32_u32(data[:12])
    if crc != calc_crc:
        raise ConfigFormatError(f"GF10.CFG CRC32 mismatch: got 0x{crc:08x}, expected 0x{calc_crc:08x}")
    return int(active_lut), int(last_nz)


def verify_gf10ldr(data: bytes) -> dict:
    """Validate a GF10LDR.BIN (GF1L header + payload IEEE CRC32 + 48 KiB limit)."""
    if len(data) < GF10_LDR_HEADER_SIZE:
        raise ConfigFormatError(f"GF10LDR.BIN too small ({len(data)} bytes)")
    if len(data) > GF10_LDR_MAX_SIZE:
        raise ConfigFormatError(f"GF10LDR.BIN exceeds 48 KiB limit ({len(data)} bytes)")
    magic, version, hdr_sz, pay_sz, entry_off, pay_crc, flags, build_id, reserved = _GF10_LDR_HDR_STRUCT.unpack_from(data, 0)
    if magic != GF10_LDR_MAGIC:
        raise ConfigFormatError(f"Bad GF10LDR.BIN magic: {magic!r}")
    if version != 1 or hdr_sz != GF10_LDR_HEADER_SIZE:
        raise ConfigFormatError(f"Invalid GF10LDR.BIN header (v={version}, hdr={hdr_sz})")
    if pay_sz == 0 or hdr_sz + pay_sz > len(data):
        raise ConfigFormatError(f"Truncated GF10LDR.BIN payload (hdr+pay={hdr_sz + pay_sz}, actual={len(data)})")
    calc = crc32_u32(memoryview(data)[hdr_sz: hdr_sz + pay_sz])
    if calc != pay_crc:
        raise ConfigFormatError(f"GF10LDR.BIN CRC32 mismatch: got 0x{pay_crc:08x}, expected 0x{calc:08x}")
    return {
        "size": len(data),
        "payload_size": pay_sz,
        "entry_offset": entry_off,
        "payload_crc32": f"0x{pay_crc:08x}",
        "build_id": f"0x{build_id:08x}",
        "flags": flags,
        "reserved": reserved,
        "sha256": sha256_hex(data),
    }


# ---------------------------------------------------------------------------
# Bit-Exact ZPITT In-Camera Synthesis Engine (mirrors m4_src/lut_synth.c)
# ---------------------------------------------------------------------------
def _build_identity_packed_axes() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Precompute the 729-node identity (y0, cb0, cr0) in exact GF10 packed word order."""
    y0_list = np.empty(729, dtype=np.int32)
    cb0_list = np.empty(729, dtype=np.int32)
    cr0_list = np.empty(729, dtype=np.int32)
    pos = 0
    for d in range(8):
        pb = (d >> 0) & 1
        pc = (d >> 1) & 1
        pa = (d >> 2) & 1
        for g in range(8):
            want = GRP_ORDER[g]
            for i in range(pa, 9, 2):
                y0 = 63 if i == 8 else i * 8
                for k in range(pc, 9, 2):
                    cb0 = 63 if k == 8 else k * 8
                    for j in range(pb, 9, 2):
                        mask = ((i == 8) << 2) | ((j == 8) << 1) | (k == 8)
                        if mask != want:
                            continue
                        cr0 = 63 if j == 8 else j * 8
                        y0_list[pos] = y0
                        cb0_list[pos] = cb0
                        cr0_list[pos] = cr0
                        pos += 1
    assert pos == 729
    return y0_list, cb0_list, cr0_list


_ID_Y0_Q8, _ID_CB0_Q8, _ID_CR0_Q8 = (arr << 8 for arr in _build_identity_packed_axes())


def _c_div_arr(num: np.ndarray, den: int) -> np.ndarray:
    """Integer division truncating toward zero (100% identical to ARM C s32 / den)."""
    return np.where(num >= 0, num // den, -((-num) // den))


def synthesize_zpitt_lut(
    primary_packed: bytes,
    cfg: ZpittConfig,
    *,
    secondary_packed: bytes | None = None,
) -> bytes:
    """Bit-for-bit Python port of m4_src/lut_synth.c::lut_synth_update().

    Takes a 2916-byte GF10 packed table + ZpittConfig (+ optional secondary 2916-byte table)
    and returns the exact 2916-byte synthesized hardware table that ZPITT feeds to the GF10 ISP.
    """
    if len(primary_packed) != GF10LUTS_TABLE_BYTES:
        raise ValueError(f"primary_packed must be {GF10LUTS_TABLE_BYTES} bytes")

    use_mix = (secondary_packed is not None and cfg.mix_idx >= 1 and cfg.mix_pct > 0)
    if (
        cfg.strength_pct == 100
        and not use_mix
        and cfg.fade == 0
        and cfg.sat == 0
        and cfg.temp == 0
        and cfg.tint == 0
    ):
        return primary_packed

    w1 = np.frombuffer(primary_packed, dtype="<u4")
    y_q8 = (w1 & 63).astype(np.int64) << 8
    cr_q8 = ((w1 >> 16) & 63).astype(np.int64) << 8
    cb_q8 = ((w1 >> 22) & 63).astype(np.int64) << 8

    # Step 1: Dual LUT Mix
    if use_mix:
        assert secondary_packed is not None
        if len(secondary_packed) != GF10LUTS_TABLE_BYTES:
            raise ValueError(f"secondary_packed must be {GF10LUTS_TABLE_BYTES} bytes")
        w2 = np.frombuffer(secondary_packed, dtype="<u4")
        y2_q8 = (w2 & 63).astype(np.int64) << 8
        cr2_q8 = ((w2 >> 16) & 63).astype(np.int64) << 8
        cb2_q8 = ((w2 >> 22) & 63).astype(np.int64) << 8
        mix_pct = int(cfg.mix_pct)
        y_q8 = y_q8 + _c_div_arr((y2_q8 - y_q8) * mix_pct, 100)
        cb_q8 = cb_q8 + _c_div_arr((cb2_q8 - cb_q8) * mix_pct, 100)
        cr_q8 = cr_q8 + _c_div_arr((cr2_q8 - cr_q8) * mix_pct, 100)

    # Step 2: Real-Time Strength (0..100% vs Identity)
    str_pct = int(cfg.strength_pct)
    if str_pct < 100:
        y0 = _ID_Y0_Q8.astype(np.int64)
        cb0 = _ID_CB0_Q8.astype(np.int64)
        cr0 = _ID_CR0_Q8.astype(np.int64)
        y_q8 = y0 + _c_div_arr((y_q8 - y0) * str_pct, 100)
        cb_q8 = cb0 + _c_div_arr((cb_q8 - cb0) * str_pct, 100)
        cr_q8 = cr0 + _c_div_arr((cr_q8 - cr0) * str_pct, 100)

    # Step 3A: Matte Film Black Fade (0..10)
    fade = int(cfg.fade)
    if fade > 0:
        floor_q8 = fade * 282
        y_span_q8 = 16128 - floor_q8
        y_q8 = floor_q8 + _c_div_arr(y_q8 * y_span_q8, 16128)

    # Step 3B: Saturation (-5..+5 -> 25%..175%)
    sat_pct = 100 + int(cfg.sat) * 15
    if sat_pct != 100:
        cb_q8 = 8192 + _c_div_arr((cb_q8 - 8192) * sat_pct, 100)
        cr_q8 = 8192 + _c_div_arr((cr_q8 - 8192) * sat_pct, 100)

    # Step 3C: Warmth (Temp) & Green/Magenta (Tint), midtone-weighted
    temp = int(cfg.temp)
    tint = int(cfg.tint)
    if temp != 0 or tint != 0:
        dist = np.abs(y_q8 - 8192)
        lw = 256 - (dist >> 6)
        if temp != 0:
            cb_q8 = cb_q8 - ((temp * 260 * lw) >> 8)
            cr_q8 = cr_q8 + ((temp * 170 * lw) >> 8)
        if tint != 0:
            cb_q8 = cb_q8 + ((tint * 170 * lw) >> 8)
            cr_q8 = cr_q8 + ((tint * 220 * lw) >> 8)

    # Quantize to 6-bit (0..63) and pack GF10 hardware word
    yo = np.clip((y_q8 + 128) >> 8, 0, 63).astype(np.uint32)
    cbo = np.clip((cb_q8 + 128) >> 8, 0, 63).astype(np.uint32)
    cro = np.clip((cr_q8 + 128) >> 8, 0, 63).astype(np.uint32)
    out_words = yo | ((cro | (cbo << 6)) << 16)
    return out_words.astype("<u4").tobytes()


# ---------------------------------------------------------------------------
# Contact Sheet Generator (for LUT Thumbnail Wall Export)
# ---------------------------------------------------------------------------
def render_lut_contact_sheet(
    base_rgb: np.ndarray,
    tiles: Sequence[tuple[str, np.ndarray, bool]],
    *,
    cols: int = 4,
    tile_w: int = 320,
    pad: int = 12,
    header_h: int = 28,
) -> np.ndarray:
    """Compose a clean dark-studio labeled contact sheet PNG array from (label, rgb, starred) tiles."""
    if not tiles:
        return base_rgb.copy()
    cols = max(1, min(cols, len(tiles)))
    rows = (len(tiles) + cols - 1) // cols

    # Compute uniform tile height from first tile
    h0, w0, _ = tiles[0][1].shape
    tile_h = max(40, int(round(h0 * (tile_w / float(max(1, w0))))))

    cell_w = tile_w + 2
    cell_h = tile_h + header_h + 2
    out_w = pad + cols * (cell_w + pad)
    out_h = pad + rows * (cell_h + pad)
    canvas = np.full((out_h, out_w, 3), (13, 15, 20), dtype=np.uint8)

    for idx, (_label, img, starred) in enumerate(tiles):
        r, c = divmod(idx, cols)
        x0 = pad + c * (cell_w + pad)
        y0 = pad + r * (cell_h + pad)
        # Card border & footer strip
        bd_col = (246, 182, 52) if starred else (36, 42, 58)
        canvas[y0:y0 + cell_h, x0:x0 + cell_w] = bd_col
        canvas[y0 + 1:y0 + cell_h - 1, x0 + 1:x0 + cell_w - 1] = (20, 24, 33)

        resized = resize_rgb_bilinear(img, max(tile_w, tile_h))
        rh, rw, _ = resized.shape
        # Center-fit inside tile_w x tile_h
        if rw > tile_w:
            resized = resized[:, :tile_w]
            rw = tile_w
        if rh > tile_h:
            resized = resized[:tile_h, :]
            rh = tile_h
        ix = x0 + 1 + (tile_w - rw) // 2
        iy = y0 + 1 + (tile_h - rh) // 2
        canvas[iy:iy + rh, ix:ix + rw] = resized

        # Draw crisp amber accent bar on bottom-left for starred LUTs
        if starred:
            canvas[y0 + 1 + tile_h:y0 + cell_h - 1, x0 + 1:x0 + 7] = (246, 182, 52)

    return canvas


# ---------------------------------------------------------------------------
# SD Card Auto-Detection & Atomic One-Click Deployment (Windows-native ctypes)
# ---------------------------------------------------------------------------
@dataclass
class SdDriveInfo:
    root: str                    # e.g. "E:\\"
    label: str                   # volume label
    fs_type: str                 # FAT32 / exFAT / FAT / NTFS
    drive_type: str              # "removable" | "fixed" | "custom"
    total_bytes: int
    free_bytes: int
    has_ldr: bool = False
    ldr_size: int = 0
    ldr_sha256: str = ""
    ldr_valid: bool = False
    has_luts: bool = False
    luts_count: int = 0
    luts_valid: bool = False
    has_zpitt_cfg: bool = False
    zpitt_cfg_valid: bool = False
    has_gf10_cfg: bool = False
    gf10_cfg_active: int = 0
    run_fuse_state: str = ""     # "", "ready", "starting", "skipped", "other"
    has_dcim: bool = False
    has_pana: bool = False
    score: int = 0

    @property
    def display_title(self) -> str:
        lbl = self.label or "无卷标"
        gb = self.total_bytes / (1024 ** 3) if self.total_bytes else 0.0
        free_gb = self.free_bytes / (1024 ** 3) if self.free_bytes else 0.0
        tags: list[str] = []
        if self.has_ldr or self.has_luts:
            tags.append("ZPITT卡")
        elif self.has_pana:
            tags.append("LUMIX卡")
        elif self.has_dcim:
            tags.append("相机SD卡")
        if self.fs_type:
            tags.append(self.fs_type)
        tag_str = f" [{' · '.join(tags)}]" if tags else ""
        size_str = f"{gb:.1f} GB (可用 {free_gb:.1f} GB)" if self.total_bytes else "本地目录"
        return f"{self.root}  {lbl}{tag_str}  —  {size_str}"


def inspect_sd_target(target_path: Path, *, label: str = "", fs_type: str = "", drive_type: str = "custom",
                      total_bytes: int = 0, free_bytes: int = 0) -> SdDriveInfo:
    """Inspect any SD card root or local folder for ZPITT / GF10 / LUMIX artifacts."""
    root_str = str(target_path)
    if drive_type != "custom" and not root_str.endswith(os.sep):
        root_str += os.sep

    info = SdDriveInfo(
        root=root_str,
        label=label,
        fs_type=fs_type,
        drive_type=drive_type,
        total_bytes=total_bytes,
        free_bytes=free_bytes,
    )

    try:
        info.has_dcim = (target_path / "DCIM").is_dir()
        info.has_pana = (target_path / "PRIVATE" / "PANA_GRP").is_dir()
    except OSError:
        pass

    # Check GF10LDR.BIN
    ldr_p = target_path / "GF10LDR.BIN"
    try:
        if ldr_p.is_file():
            info.has_ldr = True
            raw = ldr_p.read_bytes()
            info.ldr_size = len(raw)
            v = verify_gf10ldr(raw)
            info.ldr_sha256 = v["sha256"]
            info.ldr_valid = True
    except Exception:
        info.ldr_valid = False

    # Check GF10LUTS.BIN
    luts_p = target_path / "GF10LUTS.BIN"
    try:
        if luts_p.is_file():
            info.has_luts = True
            hdr, _ = unpack_gf10luts(luts_p.read_bytes())
            info.luts_count = int(hdr["count"])
            info.luts_valid = True
    except Exception:
        info.luts_valid = False

    # Check ZPITT.CFG
    zcfg_p = target_path / "ZPITT.CFG"
    try:
        if zcfg_p.is_file():
            info.has_zpitt_cfg = True
            ZpittConfig.from_bytes(zcfg_p.read_bytes())
            info.zpitt_cfg_valid = True
    except Exception:
        info.zpitt_cfg_valid = False

    # Check GF10.CFG
    gcfg_p = target_path / "GF10.CFG"
    try:
        if gcfg_p.is_file():
            info.has_gf10_cfg = True
            act, _nz = unpack_gf10_cfg(gcfg_p.read_bytes())
            info.gf10_cfg_active = act
    except Exception:
        pass

    # Check GF10.RUN crash fuse
    run_p = target_path / "GF10.RUN"
    try:
        if run_p.is_file():
            txt = run_p.read_bytes()[:32].decode("ascii", "ignore").strip().lower()
            if txt.startswith("ready"):
                info.run_fuse_state = "ready"
            elif txt.startswith("starting"):
                info.run_fuse_state = "starting"
            elif txt.startswith("skip"):
                info.run_fuse_state = "skipped"
            else:
                info.run_fuse_state = txt or "other"
    except Exception:
        pass

    # Rank likelihood of being the user's GF10 SD card
    score = 0
    if drive_type == "removable":
        score += 100
    if info.has_ldr:
        score += 500
    if info.has_luts:
        score += 400
    if info.has_zpitt_cfg:
        score += 300
    if info.has_pana:
        score += 200
    if info.has_dcim:
        score += 120
    if fs_type.upper() in ("FAT32", "EXFAT", "FAT"):
        score += 60
    lbl_u = label.upper()
    if any(k in lbl_u for k in ("LUMIX", "GF10", "ZPITT", "SD", "CAM", "PANA")):
        score += 80
    info.score = score
    return info


def detect_sd_cards() -> list[SdDriveInfo]:
    """Auto-detect removable SD card reader drives on Windows (zero popup on empty slots)."""
    results: list[SdDriveInfo] = []
    if sys.platform != "win32":
        return results

    k32 = ctypes.windll.kernel32
    # Suppress Windows "No Disk" modal dialog on empty multi-card readers
    prev_mode = k32.SetErrorMode(0x0001)  # SEM_FAILCRITICALERRORS
    try:
        bitmask = int(k32.GetLogicalDrives())
        for i in range(26):
            if not (bitmask & (1 << i)):
                continue
            letter = chr(ord("A") + i)
            root = f"{letter}:\\"
            dtype = int(k32.GetDriveTypeW(root))
            # DRIVE_REMOVABLE = 2 (USB card readers, SD slots)
            if dtype != 2:
                continue

            vol_buf = ctypes.create_unicode_buffer(261)
            fs_buf = ctypes.create_unicode_buffer(261)
            ok = k32.GetVolumeInformationW(
                root, vol_buf, 261, None, None, None, fs_buf, 261
            )
            if not ok:
                # Empty card reader slot (no SD card inserted) -> skip cleanly
                continue

            free_b = ctypes.c_uint64(0)
            total_b = ctypes.c_uint64(0)
            k32.GetDiskFreeSpaceExW(root, None, ctypes.byref(total_b), ctypes.byref(free_b))

            info = inspect_sd_target(
                Path(root),
                label=vol_buf.value,
                fs_type=fs_buf.value,
                drive_type="removable",
                total_bytes=int(total_b.value),
                free_bytes=int(free_b.value),
            )
            results.append(info)
    finally:
        k32.SetErrorMode(prev_mode)

    results.sort(key=lambda d: (-d.score, d.root))
    return results


def _atomic_write_verified(dst: Path, payload: bytes) -> str:
    """Write payload cleanly with flush + fsync + read-back SHA-256 verification."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".zpitt.tmp")
    written_via_tmp = False
    try:
        with open(tmp, "wb") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, dst)
        written_via_tmp = True
    except OSError:
        # Fallback for restricted FAT volumes where replace fails
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        with open(dst, "wb") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
    finally:
        if not written_via_tmp and tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass

    readback = dst.read_bytes()
    if readback != payload:
        raise IOError(f"Read-back verification failed for {dst} (expected {len(payload)} B, got {len(readback)} B)")
    return sha256_hex(readback)


def deploy_to_sd_card(
    target_dir: Path,
    *,
    entries: Sequence[LutEntry] | None = None,
    zpitt_cfg: ZpittConfig | None = None,
    gf10_active_slot: int | None = None,
    ldr_source_path: Path | None = None,
    reset_run_fuse: bool = False,
) -> dict:
    """One-click verified sync of GF10LUTS.BIN, ZPITT.CFG, GF10.CFG and GF10LDR.BIN to SD root."""
    target_dir = Path(target_dir)
    if not target_dir.exists() or not target_dir.is_dir():
        raise FileNotFoundError(f"目标路径不存在或不可访问：{target_dir}")

    report: dict = {"target": str(target_dir), "files": []}

    # 1. GF10LUTS.BIN
    if entries is not None:
        blob = pack_gf10luts(entries)
        dst = target_dir / "GF10LUTS.BIN"
        sha = _atomic_write_verified(dst, blob)
        hdr, verified = unpack_gf10luts(dst.read_bytes())
        report["files"].append({
            "name": "GF10LUTS.BIN",
            "bytes": len(blob),
            "detail": f"{len(verified)} 套 LUT · Payload CRC32={hdr['payload_crc32']}",
            "sha256": sha,
        })

    # 2. ZPITT.CFG
    if zpitt_cfg is not None:
        pack_n = len(entries) if entries is not None else GF10LUTS_MAX_ENTRIES
        cfg_clean = zpitt_cfg.copy().sanitize(pack_n)
        cfg_bytes = cfg_clean.to_bytes()
        dst = target_dir / "ZPITT.CFG"
        sha = _atomic_write_verified(dst, cfg_bytes)
        ZpittConfig.from_bytes(dst.read_bytes())
        crc_val = struct.unpack_from("<I", cfg_bytes, 28)[0]
        report["files"].append({
            "name": "ZPITT.CFG",
            "bytes": len(cfg_bytes),
            "detail": f"收藏 {cfg_clean.fav_count(pack_n)} 套 · {cfg_clean.recipe_summary(entries)} · CRC32=0x{crc_val:08x}",
            "sha256": sha,
        })

    # 3. GF10.CFG (startup active slot)
    if gf10_active_slot is not None:
        pack_n = len(entries) if entries is not None else GF10LUTS_MAX_ENTRIES
        slot = max(0, min(pack_n, int(gf10_active_slot)))
        last_nz = slot if slot > 0 else (1 if pack_n >= 1 else 0)
        gcfg_bytes = pack_gf10_cfg(slot, last_nz)
        dst = target_dir / "GF10.CFG"
        sha = _atomic_write_verified(dst, gcfg_bytes)
        act_rb, _ = unpack_gf10_cfg(dst.read_bytes())
        slot_label = "OFF (原厂格调)" if act_rb == 0 else f"#{act_rb:02d}"
        report["files"].append({
            "name": "GF10.CFG",
            "bytes": len(gcfg_bytes),
            "detail": f"开机默认槽位 {slot_label}",
            "sha256": sha,
        })

    # 4. GF10LDR.BIN (ZPITT full-feature ARM loader)
    if ldr_source_path is not None:
        ldr_src = Path(ldr_source_path)
        if not ldr_src.is_file():
            raise FileNotFoundError(f"未找到 ZPITT 机内程序：{ldr_src}")
        ldr_bytes = ldr_src.read_bytes()
        v_src = verify_gf10ldr(ldr_bytes)
        dst = target_dir / "GF10LDR.BIN"
        sha = _atomic_write_verified(dst, ldr_bytes)
        verify_gf10ldr(dst.read_bytes())
        report["files"].append({
            "name": "GF10LDR.BIN",
            "bytes": len(ldr_bytes),
            "detail": f"ZPITT 机内全功能版 · CRC32={v_src['payload_crc32']}",
            "sha256": sha,
        })

    # 5. Optional GF10.RUN crash-fuse reset
    if reset_run_fuse:
        run_p = target_dir / "GF10.RUN"
        if run_p.is_file():
            run_p.unlink()
            report["files"].append({
                "name": "GF10.RUN",
                "bytes": 0,
                "detail": "已清除熔断标记（下次开机恢复正常加载）",
                "sha256": "",
            })

    return report


def read_from_sd_card(target_dir: Path) -> dict:
    """Read GF10LUTS.BIN, ZPITT.CFG and GF10.CFG from an SD card root (two-way sync)."""
    target_dir = Path(target_dir)
    out: dict = {"entries": None, "pack_header": None, "zpitt_cfg": None, "active_slot": None, "warnings": []}

    luts_p = target_dir / "GF10LUTS.BIN"
    if luts_p.is_file():
        hdr, entries = unpack_gf10luts(luts_p.read_bytes())
        out["pack_header"] = hdr
        out["entries"] = entries
    else:
        out["warnings"].append("SD 卡根目录未找到 GF10LUTS.BIN")

    zcfg_p = target_dir / "ZPITT.CFG"
    if zcfg_p.is_file():
        try:
            out["zpitt_cfg"] = ZpittConfig.from_bytes(zcfg_p.read_bytes())
        except Exception as exc:
            out["warnings"].append(f"ZPITT.CFG 校验失败（已使用默认配置）：{exc}")
    else:
        out["warnings"].append("SD 卡根目录尚未生成 ZPITT.CFG（将使用默认配置）")

    gcfg_p = target_dir / "GF10.CFG"
    if gcfg_p.is_file():
        try:
            act, _nz = unpack_gf10_cfg(gcfg_p.read_bytes())
            out["active_slot"] = act
        except Exception as exc:
            out["warnings"].append(f"GF10.CFG 校验失败：{exc}")

    return out
