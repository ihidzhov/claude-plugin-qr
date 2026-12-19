#!/usr/bin/env python3
"""Make a QR code as PNG or SVG. Pure Python 3.8+, no third-party packages.

Usage examples:
  python3 make_qr.py --out site.png url https://example.com
  python3 make_qr.py --out wifi.svg --format svg wifi --ssid Home --password secret
  python3 make_qr.py --out card.png vcard --name "Jane Doe" --phone +359888123456
Run with --help, or "<type> --help", for every option.
"""

import argparse
import base64
import math
import os
import struct
import sys
import urllib.parse
import zlib

# ---------------------------------------------------------------- QR encoder

ECC_LEVELS = {"L": 0, "M": 1, "Q": 2, "H": 3}
FORMAT_BITS = {"L": 1, "M": 0, "Q": 3, "H": 2}

ECC_CODEWORDS_PER_BLOCK = (
    (-1, 7, 10, 15, 20, 26, 18, 20, 24, 30, 18, 20, 24, 26, 30, 22, 24, 28, 30, 28, 28, 28, 28, 30, 30, 26, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30),
    (-1, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28),
    (-1, 13, 22, 18, 26, 18, 24, 18, 22, 20, 24, 28, 26, 24, 20, 30, 24, 28, 28, 26, 30, 28, 30, 30, 30, 30, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30),
    (-1, 17, 28, 22, 16, 22, 28, 26, 26, 24, 28, 24, 28, 22, 24, 24, 30, 28, 28, 26, 28, 30, 24, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30),
)
NUM_ERROR_CORRECTION_BLOCKS = (
    (-1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 4, 4, 4, 4, 4, 6, 6, 6, 6, 7, 8, 8, 9, 9, 10, 12, 12, 12, 13, 14, 15, 16, 17, 18, 19, 19, 20, 21, 22, 24, 25),
    (-1, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21, 23, 25, 26, 28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49),
    (-1, 1, 1, 2, 2, 4, 4, 6, 6, 8, 8, 8, 10, 12, 16, 12, 17, 16, 18, 21, 20, 23, 23, 25, 27, 29, 34, 34, 35, 38, 40, 43, 45, 48, 51, 53, 56, 59, 62, 65, 68),
    (-1, 1, 1, 2, 4, 4, 4, 5, 6, 8, 8, 11, 11, 16, 16, 18, 16, 19, 21, 25, 25, 25, 34, 30, 32, 35, 37, 40, 42, 45, 48, 51, 54, 57, 60, 63, 66, 70, 74, 77, 81),
)


def _raw_data_modules(ver):
    result = (16 * ver + 128) * ver + 64
    if ver >= 2:
        numalign = ver // 7 + 2
        result -= (25 * numalign - 10) * numalign - 55
        if ver >= 7:
            result -= 36
    return result


def _data_codewords(ver, ecl):
    e = ECC_LEVELS[ecl]
    return _raw_data_modules(ver) // 8 - ECC_CODEWORDS_PER_BLOCK[e][ver] * NUM_ERROR_CORRECTION_BLOCKS[e][ver]


def _gf_mul(x, y):
    z = 0
    for i in reversed(range(8)):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _rs_divisor(degree):
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            result[j] = _gf_mul(result[j], root)
            if j + 1 < degree:
                result[j] ^= result[j + 1]
        root = _gf_mul(root, 0x02)
    return result


def _rs_remainder(data, divisor):
    result = [0] * len(divisor)
    for b in data:
        factor = b ^ result.pop(0)
        result.append(0)
        for i, coef in enumerate(divisor):
            result[i] ^= _gf_mul(coef, factor)
    return result


class QrCode:
    def __init__(self, payload, ecl="M"):
        data = payload.encode("utf-8")
        self.ecl = ecl
        for ver in range(1, 41):
            count_bits = 8 if ver <= 9 else 16
            if 4 + count_bits + 8 * len(data) <= _data_codewords(ver, ecl) * 8:
                break
        else:
            raise ValueError("Data too long for a QR code at error correction level %s (%d bytes)" % (ecl, len(data)))
        self.version = ver
        self.size = ver * 4 + 17

        bits = []

        def put(value, length):
            bits.extend((value >> i) & 1 for i in reversed(range(length)))

        put(0b0100, 4)  # byte mode
        put(len(data), count_bits)
        for b in data:
            put(b, 8)
        capacity = _data_codewords(ver, ecl) * 8
        put(0, min(4, capacity - len(bits)))
        put(0, (8 - len(bits) % 8) % 8)
        pad = 0xEC
        while len(bits) < capacity:
            put(pad, 8)
            pad ^= 0xEC ^ 0x11
        codewords = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]

        self.modules = [[False] * self.size for _ in range(self.size)]
        self.is_function = [[False] * self.size for _ in range(self.size)]
        self._draw_function_patterns()
        self._draw_codewords(self._add_ecc_and_interleave(codewords))

        best_mask, best_penalty = 0, None
        for mask in range(8):
            self._apply_mask(mask)
            self._draw_format_bits(mask)
            penalty = self._penalty()
            if best_penalty is None or penalty < best_penalty:
                best_mask, best_penalty = mask, penalty
            self._apply_mask(mask)  # undo
        self._apply_mask(best_mask)
        self._draw_format_bits(best_mask)
        self.mask = best_mask

    def _set_function(self, x, y, dark):
        self.modules[y][x] = dark
        self.is_function[y][x] = True

    def _alignment_positions(self):
        if self.version == 1:
            return []
        numalign = self.version // 7 + 2
        step = (self.version * 8 + numalign * 3 + 5) // (numalign * 4 - 4) * 2
        result = [self.size - 7 - i * step for i in range(numalign - 1)] + [6]
        return list(reversed(result))

    def _draw_function_patterns(self):
        size = self.size
        for i in range(size):
            self._set_function(6, i, i % 2 == 0)
            self._set_function(i, 6, i % 2 == 0)
        for (cx, cy) in ((3, 3), (size - 4, 3), (3, size - 4)):
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < size and 0 <= y < size:
                        self._set_function(x, y, max(abs(dx), abs(dy)) not in (2, 4))
        positions = self._alignment_positions()
        n = len(positions)
        for i in range(n):
            for j in range(n):
                if (i == 0 and j == 0) or (i == 0 and j == n - 1) or (i == n - 1 and j == 0):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self._set_function(positions[i] + dx, positions[j] + dy, max(abs(dx), abs(dy)) != 1)
        self._draw_format_bits(0)  # reserve the area; redrawn after masking
        if self.version >= 7:
            rem = self.version
            for _ in range(12):
                rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
            vbits = self.version << 12 | rem
            for i in range(18):
                dark = (vbits >> i) & 1 == 1
                a, b = size - 11 + i % 3, i // 3
                self._set_function(a, b, dark)
                self._set_function(b, a, dark)

    def _draw_format_bits(self, mask):
        data = FORMAT_BITS[self.ecl] << 3 | mask
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        fbits = (data << 10 | rem) ^ 0x5412
        size = self.size

        def bit(i):
            return (fbits >> i) & 1 == 1

        for i in range(0, 6):
            self._set_function(8, i, bit(i))
        self._set_function(8, 7, bit(6))
        self._set_function(8, 8, bit(7))
        self._set_function(7, 8, bit(8))
        for i in range(9, 15):
            self._set_function(14 - i, 8, bit(i))
        for i in range(0, 8):
            self._set_function(size - 1 - i, 8, bit(i))
        for i in range(8, 15):
            self._set_function(8, size - 15 + i, bit(i))
        self._set_function(8, size - 8, True)  # always-dark module

    def _add_ecc_and_interleave(self, data):
        e = ECC_LEVELS[self.ecl]
        numblocks = NUM_ERROR_CORRECTION_BLOCKS[e][self.version]
        blockecclen = ECC_CODEWORDS_PER_BLOCK[e][self.version]
        rawcodewords = _raw_data_modules(self.version) // 8
        numshortblocks = numblocks - rawcodewords % numblocks
        shortblocklen = rawcodewords // numblocks
        divisor = _rs_divisor(blockecclen)
        blocks, k = [], 0
        for i in range(numblocks):
            length = shortblocklen - blockecclen + (0 if i < numshortblocks else 1)
            dat = data[k:k + length]
            k += length
            ecc = _rs_remainder(dat, divisor)
            if i < numshortblocks:
                dat = dat + [0]
            blocks.append(dat + ecc)
        result = []
        for i in range(len(blocks[0])):
            for j, blk in enumerate(blocks):
                if i != shortblocklen - blockecclen or j >= numshortblocks:
                    result.append(blk[i])
        return result

    def _draw_codewords(self, data):
        size, i, total = self.size, 0, len(data) * 8
        right = size - 1
        while right >= 1:
            if right == 6:
                right = 5
            for vert in range(size):
                for j in range(2):
                    x = right - j
                    upward = ((right + 1) & 2) == 0
                    y = size - 1 - vert if upward else vert
                    if not self.is_function[y][x] and i < total:
                        self.modules[y][x] = (data[i >> 3] >> (7 - (i & 7))) & 1 == 1
                        i += 1
            right -= 2

    def _apply_mask(self, mask):
        tests = (
            lambda x, y: (x + y) % 2 == 0,
            lambda x, y: y % 2 == 0,
            lambda x, y: x % 3 == 0,
            lambda x, y: (x + y) % 3 == 0,
            lambda x, y: (x // 3 + y // 2) % 2 == 0,
            lambda x, y: x * y % 2 + x * y % 3 == 0,
            lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
            lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
        )
        test = tests[mask]
        for y in range(self.size):
            row, func = self.modules[y], self.is_function[y]
            for x in range(self.size):
                if not func[x] and test(x, y):
                    row[x] = not row[x]

    def _penalty(self):
        size, m = self.size, self.modules
        lines = [m[y] for y in range(size)] + [[m[y][x] for y in range(size)] for x in range(size)]
        penalty = 0
        pattern_a = [True, False, True, True, True, False, True, False, False, False, False]
        pattern_b = pattern_a[::-1]
        for line in lines:
            run, prev = 0, None
            for v in line:
                if v == prev:
                    run += 1
                else:
                    if run >= 5:
                        penalty += 3 + run - 5
                    run, prev = 1, v
            if run >= 5:
                penalty += 3 + run - 5
            for i in range(size - 10):
                seg = line[i:i + 11]
                if seg == pattern_a or seg == pattern_b:
                    penalty += 40
        for y in range(size - 1):
            for x in range(size - 1):
                c = m[y][x]
                if c == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                    penalty += 3
        dark = sum(sum(row) for row in m)
        total = size * size
        penalty += 10 * (abs(dark * 100 // total - 50) // 5)
        return penalty


# ---------------------------------------------------------------- design

THEMES = {
    "classic": {"fg": "#000000", "bg": "#ffffff"},
    "midnight": {"fg": "#1b2a49", "eye": "#c0392b", "bg": "#ffffff"},
    "ocean": {"fg": "linear:#0f4c81,#1a8fa6,45", "eye": "#0b3460", "bg": "#ffffff"},
    "sunset": {"fg": "linear:#c0392b,#8e44ad,45", "eye": "#6c2a8a", "bg": "#ffffff"},
    "forest": {"fg": "linear:#14532d,#2f7d32,90", "eye": "#0f3d21", "bg": "#ffffff"},
    "gold": {"fg": "radial:#5c4515,#8d7441", "eye": "#3d2e0e", "bg": "#fbf8f0"},
    "berry": {"fg": "linear:#7b1e5a,#b5179e,135", "eye": "#4a0d36", "bg": "#ffffff"},
    "graphite": {"fg": "linear:#111111,#4a4a4a,90", "eye": "#111111", "bg": "#f4f4f4"},
}
MODULE_STYLES = ("square", "rounded", "dots", "diamond", "liquid", "vbars", "hbars")
EYE_STYLES = ("square", "rounded", "circle", "leaf")
EYE_INNER_STYLES = ("square", "rounded", "circle", "leaf", "diamond")

# 5x7 dot-matrix font: Latin, digits, punctuation and Bulgarian Cyrillic (upper case).
_F = {
    "A": ".###.|#...#|#...#|#####|#...#|#...#|#...#", "B": "####.|#...#|#...#|####.|#...#|#...#|####.",
    "C": ".###.|#...#|#....|#....|#....|#...#|.###.", "D": "####.|#...#|#...#|#...#|#...#|#...#|####.",
    "E": "#####|#....|#....|####.|#....|#....|#####", "F": "#####|#....|#....|####.|#....|#....|#....",
    "G": ".###.|#...#|#....|#.###|#...#|#...#|.####", "H": "#...#|#...#|#...#|#####|#...#|#...#|#...#",
    "I": ".###.|..#..|..#..|..#..|..#..|..#..|.###.", "J": "..###|...#.|...#.|...#.|...#.|#..#.|.##..",
    "K": "#...#|#..#.|#.#..|##...|#.#..|#..#.|#...#", "L": "#....|#....|#....|#....|#....|#....|#####",
    "M": "#...#|##.##|#.#.#|#.#.#|#...#|#...#|#...#", "N": "#...#|#...#|##..#|#.#.#|#..##|#...#|#...#",
    "O": ".###.|#...#|#...#|#...#|#...#|#...#|.###.", "P": "####.|#...#|#...#|####.|#....|#....|#....",
    "Q": ".###.|#...#|#...#|#...#|#.#.#|#..#.|.##.#", "R": "####.|#...#|#...#|####.|#.#..|#..#.|#...#",
    "S": ".####|#....|#....|.###.|....#|....#|####.", "T": "#####|..#..|..#..|..#..|..#..|..#..|..#..",
    "U": "#...#|#...#|#...#|#...#|#...#|#...#|.###.", "V": "#...#|#...#|#...#|#...#|#...#|.#.#.|..#..",
    "W": "#...#|#...#|#...#|#.#.#|#.#.#|#.#.#|.#.#.", "X": "#...#|#...#|.#.#.|..#..|.#.#.|#...#|#...#",
    "Y": "#...#|#...#|.#.#.|..#..|..#..|..#..|..#..", "Z": "#####|....#|...#.|..#..|.#...|#....|#####",
    "0": ".###.|#...#|#..##|#.#.#|##..#|#...#|.###.", "1": "..#..|.##..|..#..|..#..|..#..|..#..|.###.",
    "2": ".###.|#...#|....#|...#.|..#..|.#...|#####", "3": "#####|...#.|..#..|...#.|....#|#...#|.###.",
    "4": "...#.|..##.|.#.#.|#..#.|#####|...#.|...#.", "5": "#####|#....|####.|....#|....#|#...#|.###.",
    "6": "..##.|.#...|#....|####.|#...#|#...#|.###.", "7": "#####|....#|...#.|..#..|.#...|.#...|.#...",
    "8": ".###.|#...#|#...#|.###.|#...#|#...#|.###.", "9": ".###.|#...#|#...#|.####|....#|...#.|.##..",
    ".": ".....|.....|.....|.....|.....|.##..|.##..", ",": ".....|.....|.....|.....|.##..|..#..|.#...",
    "!": "..#..|..#..|..#..|..#..|..#..|.....|..#..", "?": ".###.|#...#|....#|...#.|..#..|.....|..#..",
    "-": ".....|.....|.....|#####|.....|.....|.....", ":": ".....|.##..|.##..|.....|.##..|.##..|.....",
    "/": ".....|....#|...#.|..#..|.#...|#....|.....", "&": ".##..|#..#.|#.#..|.#...|#.#.#|#..#.|.##.#",
    "@": ".###.|#...#|#.###|#.#.#|#.###|#....|.###.", "+": ".....|..#..|..#..|#####|..#..|..#..|.....",
    "#": ".#.#.|.#.#.|#####|.#.#.|#####|.#.#.|.#.#.", "'": "..#..|..#..|.#...|.....|.....|.....|.....",
    '"': ".#.#.|.#.#.|.....|.....|.....|.....|.....", "(": "...#.|..#..|.#...|.#...|.#...|..#..|...#.",
    ")": ".#...|..#..|...#.|...#.|...#.|..#..|.#...", "=": ".....|.....|#####|.....|#####|.....|.....",
    "Б": "#####|#....|#....|####.|#...#|#...#|####.", "Г": "#####|#....|#....|#....|#....|#....|#....",
    "Д": "..##.|.#.#.|.#.#.|.#.#.|.#.#.|#####|#...#", "Ж": "#.#.#|#.#.#|.###.|..#..|.###.|#.#.#|#.#.#",
    "З": ".###.|#...#|....#|..##.|....#|#...#|.###.", "И": "#...#|#...#|#..##|#.#.#|##..#|#...#|#...#",
    "Й": ".#.#.|..#..|#...#|#..##|#.#.#|##..#|#...#", "Л": "..###|.#..#|.#..#|.#..#|.#..#|.#..#|#...#",
    "П": "#####|#...#|#...#|#...#|#...#|#...#|#...#", "У": "#...#|#...#|#...#|.####|....#|#...#|.###.",
    "Ф": "..#..|.###.|#.#.#|#.#.#|#.#.#|.###.|..#..", "Ц": "#..#.|#..#.|#..#.|#..#.|#..#.|#####|....#",
    "Ч": "#...#|#...#|#...#|.####|....#|....#|....#", "Ш": "#.#.#|#.#.#|#.#.#|#.#.#|#.#.#|#.#.#|#####",
    "Щ": "#.#.#|#.#.#|#.#.#|#.#.#|#.#.#|#####|....#", "Ъ": "##...|.#...|.#...|.###.|.#..#|.#..#|.###.",
    "Ь": "#....|#....|#....|####.|#...#|#...#|####.", "Ю": "#..#.|#.#.#|#.#.#|###.#|#.#.#|#.#.#|#..#.",
    "Я": ".####|#...#|#...#|.####|..#.#|.#..#|#...#",
}
for _lat, _cyr in zip("ABEKMHOPCTX", "АВЕКМНОРСТХ"):
    _F[_cyr] = _F[_lat]
FONT = {k: [row for row in v.split("|")] for k, v in _F.items()}


def _hex(value):
    v = value.strip().lstrip("#")
    if len(v) == 3:
        v = "".join(c * 2 for c in v)
    if len(v) != 6:
        raise ValueError("Use a hex color such as #1b2a49 or #fff, not %r" % value)
    return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))


def parse_paint(value):
    """'#hex', 'linear:#a,#b[,angle]' or 'radial:#a,#b'."""
    v = value.strip()
    if v.lower().startswith("linear:"):
        parts = [p.strip() for p in v[7:].split(",")]
        angle = float(parts[2]) if len(parts) > 2 else 45.0
        return ("linear", _hex(parts[0]), _hex(parts[1]), angle)
    if v.lower().startswith("radial:"):
        parts = [p.strip() for p in v[7:].split(",")]
        return ("radial", _hex(parts[0]), _hex(parts[1]))
    return ("solid", _hex(v))


def paint_colors(paint):
    return [paint[1]] if paint[0] == "solid" else [paint[1], paint[2]]


def _lerp(c1, c2, t):
    return tuple(int(round(a + (b - a) * t)) for a, b in zip(c1, c2))


class Gradient:
    """Evaluates a paint over a box given in drawing units."""

    def __init__(self, paint, box):
        self.paint, self.box = paint, box
        x0, y0, x1, y1 = box
        self.cx, self.cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        if paint[0] == "linear":
            a = math.radians(paint[3])
            self.dx, self.dy = math.cos(a), math.sin(a)
            proj = [(x - self.cx) * self.dx + (y - self.cy) * self.dy for x in (x0, x1) for y in (y0, y1)]
            self.half = max(proj) or 1.0
        elif paint[0] == "radial":
            self.radius = math.hypot(x1 - x0, y1 - y0) / 2.0 or 1.0

    def t(self, x, y):
        if self.paint[0] == "linear":
            t = ((x - self.cx) * self.dx + (y - self.cy) * self.dy + self.half) / (2 * self.half)
        else:
            t = math.hypot(x - self.cx, y - self.cy) / self.radius
        return min(1.0, max(0.0, t))

    def color(self, x, y):
        if self.paint[0] == "solid":
            return self.paint[1]
        return _lerp(self.paint[1], self.paint[2], self.t(x, y))


# Shapes, in drawing units:
#   ("rr", x0, y0, x1, y1, tl, tr, br, bl)  rounded rectangle with per-corner radii
#   ("ci", cx, cy, r)                         circle
#   ("di", cx, cy, h)                         diamond with half-diagonal h
#   ("ring", outer_shape, hole_shape)

def _sdf(s, x, y):
    k = s[0]
    if k == "rr":
        x0, y0, x1, y1, tl, tr, br, bl = s[1:]
        cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        hw, hh = (x1 - x0) * 0.5, (y1 - y0) * 0.5
        dx, dy = x - cx, y - cy
        r = (tl if dx < 0 else tr) if dy < 0 else (bl if dx < 0 else br)
        r = min(r, hw, hh)
        qx, qy = abs(dx) - hw + r, abs(dy) - hh + r
        return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - r
    if k == "ci":
        return math.hypot(x - s[1], y - s[2]) - s[3]
    if k == "di":
        return (abs(x - s[1]) + abs(y - s[2]) - s[3]) * 0.70710678
    if k == "ring":
        return max(_sdf(s[1], x, y), -_sdf(s[2], x, y))
    raise ValueError(k)


def _bbox(s):
    k = s[0]
    if k == "rr":
        return s[1:5]
    if k == "ci" or k == "di":
        return (s[1] - s[3], s[2] - s[3], s[1] + s[3], s[2] + s[3])
    return _bbox(s[1])


def _span(s, y):
    """Horizontal extent (x_left, x_right) of a rounded rectangle or circle at height y, or None."""
    if s[0] == "ci":
        dy = y - s[2]
        if abs(dy) > s[3]:
            return None
        w = math.sqrt(s[3] * s[3] - dy * dy)
        return (s[1] - w, s[1] + w)
    if s[0] != "rr":
        return None
    x0, y0, x1, y1, tl, tr, br, bl = s[1:]
    if y < y0 or y > y1:
        return None
    lim = min(x1 - x0, y1 - y0) / 2.0
    tl, tr, br, bl = (min(r, lim) for r in (tl, tr, br, bl))

    def side(r_top, r_bottom):
        if r_top and y < y0 + r_top:
            dy = y0 + r_top - y
            return r_top - math.sqrt(max(0.0, r_top * r_top - dy * dy))
        if r_bottom and y > y1 - r_bottom:
            dy = y - (y1 - r_bottom)
            return r_bottom - math.sqrt(max(0.0, r_bottom * r_bottom - dy * dy))
        return 0.0

    return (x0 + side(tl, bl), x1 - side(tr, br))


def _transform(s, scale, tx, ty):
    k = s[0]
    if k == "rr":
        x0, y0, x1, y1 = s[1:5]
        return ("rr", tx + x0 * scale, ty + y0 * scale, tx + x1 * scale, ty + y1 * scale) + tuple(r * scale for r in s[5:])
    if k in ("ci", "di"):
        return (k, tx + s[1] * scale, ty + s[2] * scale, s[3] * scale)
    return ("ring", _transform(s[1], scale, tx, ty), _transform(s[2], scale, tx, ty))


def _num(v):
    s = ("%.3f" % v).rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _svg_path(s):
    k = s[0]
    n = _num
    if k == "rr":
        x0, y0, x1, y1, tl, tr, br, bl = s[1:]
        lim = min(x1 - x0, y1 - y0) / 2.0
        tl, tr, br, bl = (min(r, lim) for r in (tl, tr, br, bl))
        p = "M%s,%sH%s" % (n(x0 + tl), n(y0), n(x1 - tr))
        if tr:
            p += "A%s,%s 0 0 1 %s,%s" % (n(tr), n(tr), n(x1), n(y0 + tr))
        p += "V%s" % n(y1 - br)
        if br:
            p += "A%s,%s 0 0 1 %s,%s" % (n(br), n(br), n(x1 - br), n(y1))
        p += "H%s" % n(x0 + bl)
        if bl:
            p += "A%s,%s 0 0 1 %s,%s" % (n(bl), n(bl), n(x0), n(y1 - bl))
        p += "V%s" % n(y0 + tl)
        if tl:
            p += "A%s,%s 0 0 1 %s,%s" % (n(tl), n(tl), n(x0 + tl), n(y0))
        return p + "Z"
    if k == "ci":
        cx, cy, r = s[1:]
        return "M%s,%sa%s,%s 0 1 0 %s,0a%s,%s 0 1 0 %s,0Z" % (n(cx - r), n(cy), n(r), n(r), n(2 * r), n(r), n(r), n(-2 * r))
    if k == "di":
        cx, cy, h = s[1:]
        return "M%s,%sL%s,%sL%s,%sL%s,%sZ" % (n(cx), n(cy - h), n(cx + h), n(cy), n(cx), n(cy + h), n(cx - h), n(cy))
    return _svg_path(s[1]) + _svg_path(s[2])


def cell_shapes(style, nb):
    """Shapes for one dark cell in local 0..1 coordinates. nb(dx, dy) tells whether a neighbour is dark."""
    if style == "square":
        return [("rr", 0, 0, 1, 1, 0, 0, 0, 0)]
    if style == "rounded":
        return [("rr", 0.06, 0.06, 0.94, 0.94, 0.3, 0.3, 0.3, 0.3)]
    if style == "dots":
        return [("ci", 0.5, 0.5, 0.45)]
    if style == "diamond":
        return [("di", 0.5, 0.5, 0.5)]
    if style == "liquid":
        up, dn, lf, rt = nb(0, -1), nb(0, 1), nb(-1, 0), nb(1, 0)
        r = 0.5
        return [("rr", 0, 0, 1, 1,
                 0 if (up or lf) else r, 0 if (up or rt) else r, 0 if (dn or rt) else r, 0 if (dn or lf) else r)]
    if style == "vbars":
        up, dn = nb(0, -1), nb(0, 1)
        r = 0.38
        return [("rr", 0.12, 0, 0.88, 1, 0 if up else r, 0 if up else r, 0 if dn else r, 0 if dn else r)]
    if style == "hbars":
        lf, rt = nb(-1, 0), nb(1, 0)
        r = 0.38
        return [("rr", 0, 0.12, 1, 0.88, 0 if lf else r, 0 if rt else r, 0 if rt else r, 0 if lf else r)]
    raise ValueError(style)


def _corner_radii(r, square_corner):
    radii = {"tl": r, "tr": r, "br": r, "bl": r}
    if square_corner:
        radii[square_corner] = 0
    return radii["tl"], radii["tr"], radii["br"], radii["bl"]


def eye_shapes(style, inner_style, ex, ey, facing):
    """Outer ring and inner block of one finder pattern whose top-left module is (ex, ey)."""
    def box(inset, r, sq):
        return ("rr", ex + inset, ey + inset, ex + 7 - inset, ey + 7 - inset) + _corner_radii(r, sq)

    if style == "circle":
        ring = ("ring", ("ci", ex + 3.5, ey + 3.5, 3.5), ("ci", ex + 3.5, ey + 3.5, 2.5))
    elif style == "rounded":
        ring = ("ring", box(0, 2.2, None), box(1, 1.4, None))
    elif style == "leaf":
        ring = ("ring", box(0, 3.0, facing), box(1, 2.0, facing))
    else:
        ring = ("ring", box(0, 0, None), box(1, 0, None))
    if inner_style == "circle":
        inner = ("ci", ex + 3.5, ey + 3.5, 1.5)
    elif inner_style == "rounded":
        inner = box(2, 0.9, None)
    elif inner_style == "leaf":
        inner = box(2, 1.4, facing)
    elif inner_style == "diamond":
        inner = ("di", ex + 3.5, ey + 3.5, 1.85)
    else:
        inner = box(2, 0, None)
    return ring, inner


def text_grid(text):
    """Return (rows of booleans, unsupported characters) for a caption in the dot font."""
    cols = []
    missing = []
    for i, ch in enumerate(text.upper()):
        if ch == " ":
            glyph = ["..."] * 7
        else:
            glyph = FONT.get(ch)
            if glyph is None:
                missing.append(ch)
                glyph = FONT["?"]
        if i:
            cols.append([False] * 7)
        for c in range(len(glyph[0])):
            cols.append([glyph[r][c] == "#" for r in range(7)])
    rows = [[col[r] for col in cols] for r in range(7)]
    return rows, missing


# ---------------------------------------------------------------- scene

class Scene:
    """Everything to draw, in drawing units (1 unit = 1 QR module)."""

    def __init__(self, qr, opts):
        self.qr = qr
        self.o = opts
        frame = opts.frame
        b = opts.border
        dim = qr.size + 2 * b
        self.margin, self.stroke = (1.0, 1.0) if frame else (0.0, 0.0)
        m, s = self.margin, self.stroke
        self.qx, self.qy = m + s + b, m + s + b  # top-left of module (0, 0)
        self.width = dim + 2 * (m + s)

        self.caption_rows, self.missing_chars = text_grid(opts.caption) if opts.caption else ([], [])
        ncols = len(self.caption_rows[0]) if self.caption_rows else 0
        if ncols:
            avail = (dim if not frame else dim - 2) * 0.8
            self.dot = min(avail / ncols, 0.75)
            text_h = 7 * self.dot
        else:
            self.dot, text_h = 0.0, 0.0
        if frame:
            self.band = text_h + 2.4 if ncols else 0.0
            self.height = dim + 2 * (m + s) + self.band
        else:
            self.band = 0.0
            self.height = dim + text_h
        self.qr_box = (self.qx, self.qy, self.qx + qr.size, self.qy + qr.size)
        self.quiet_box = (m + s, m + s, m + s + dim, m + s + dim)

        # cells hidden behind a logo
        self.cleared = set()
        if opts.logo:
            n = qr.size
            side = max(3, int(math.ceil(n * opts.logo_size)))
            if side % 2 != n % 2:
                side += 1
            lo = (n - side) / 2.0
            self.logo_cells = (lo, lo, lo + side, lo + side)
            for y in range(n):
                for x in range(n):
                    if lo - 0.5 <= x + 0.5 <= lo + side + 0.5 and lo - 0.5 <= y + 0.5 <= lo + side + 0.5:
                        self.cleared.add((x, y))

        self.layers = []  # (name, paint, list of shapes, cell_aligned)
        bg = opts.bg
        if frame:
            W, H = self.width, self.height
            outer = ("rr", m, m, W - m, H - m, 2.0, 2.0, 2.0, 2.0)
            hole = ("rr", m + s, m + s, W - m - s, m + s + dim, 1.0, 1.0, 1.0, 1.0)
            self.layers.append(("frame", opts.frame_paint, [("ring", outer, hole)], False, None))

        def in_finder(x, y):
            n = qr.size
            return (x < 8 and y < 8) or (x >= n - 8 and y < 8) or (x < 8 and y >= n - 8)

        def dark(x, y):
            return (0 <= x < qr.size and 0 <= y < qr.size and qr.modules[y][x]
                    and not in_finder(x, y) and (x, y) not in self.cleared)

        shapes = []
        for y in range(qr.size):
            for x in range(qr.size):
                if dark(x, y):
                    nb = lambda dx, dy, x=x, y=y: dark(x + dx, y + dy)
                    for sh in cell_shapes(opts.style, nb):
                        shapes.append(((x, y), sh))
        self.layers.append(("modules", opts.fg_paint, shapes, True, None))

        rings, inners = [], []
        n = qr.size
        for (ex, ey, facing) in ((0, 0, "br"), (n - 7, 0, "bl"), (0, n - 7, "tr")):
            ring, inner = eye_shapes(opts.eye, opts.eye_inner, self.qx + ex, self.qy + ey, facing)
            rings.append(ring)
            inners.append(inner)
        self.layers.append(("eyes", opts.eye_paint, rings, False, None))
        self.layers.append(("eye-centers", opts.eye_inner_paint, inners, False, None))

        if ncols:
            rows = self.caption_rows
            tw = ncols * self.dot
            tx = (self.width - tw) / 2.0
            if frame:
                band_top = m + s + dim
                ty = band_top + (self.height - m - band_top - 7 * self.dot) / 2.0 - s * 0.25
            else:
                ty = dim - b * 0.5
            tshapes = []

            def tdark(c, r):
                return 0 <= r < 7 and 0 <= c < ncols and rows[r][c]

            for r in range(7):
                for c in range(ncols):
                    if rows[r][c]:
                        nb = lambda dx, dy, c=c, r=r: tdark(c + dx, r + dy)
                        for sh in cell_shapes(opts.style, nb):
                            tshapes.append(_transform(sh, self.dot, tx + c * self.dot, ty + r * self.dot))
            self.text_box = (tx, ty, tx + tw, ty + 7 * self.dot)
            self.layers.append(("caption", opts.caption_paint, tshapes, False, self.text_box))

        if opts.logo:
            lx0, ly0, lx1, ly1 = self.logo_cells
            pad = 0.6
            self.logo_box = (self.qx + lx0 + pad, self.qy + ly0 + pad, self.qx + lx1 - pad, self.qy + ly1 - pad)


# ---------------------------------------------------------------- PNG

def read_png(path):
    """Decode a non-interlaced PNG into (width, height, RGBA bytearray)."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("%s is not a PNG file" % path)
    pos, idat, palette, trns = 8, bytearray(), None, None
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", body)
        elif kind == b"PLTE":
            palette = [tuple(body[i:i + 3]) for i in range(0, len(body), 3)]
        elif kind == b"tRNS":
            trns = body
        elif kind == b"IDAT":
            idat += body
        elif kind == b"IEND":
            break
    if interlace:
        raise ValueError("Interlaced PNG logos are not supported; save the logo again without interlacing")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ctype]
    bits = depth * channels
    stride = (w * bits + 7) // 8
    bpp = max(1, bits // 8)
    raw = zlib.decompress(bytes(idat))
    out_rows, prev = [], bytearray(stride)
    p = 0
    for _ in range(h):
        ftype = raw[p]
        line = bytearray(raw[p + 1:p + 1 + stride])
        p += 1 + stride
        if ftype == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif ftype == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif ftype == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 255
        elif ftype == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pred = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pred) & 255
        out_rows.append(line)
        prev = line
    rgba = bytearray(w * h * 4)
    o = 0
    maxv = (1 << depth) - 1
    for line in out_rows:
        for x in range(w):
            if depth < 8:
                bitpos = x * depth
                v = (line[bitpos // 8] >> (8 - depth - bitpos % 8)) & maxv
                samples = [v]
            elif depth == 8:
                samples = line[x * channels:(x + 1) * channels]
            else:
                samples = [line[(x * channels + i) * 2] for i in range(channels)]
            if ctype == 3:
                r, g, b = palette[samples[0]]
                a = trns[samples[0]] if trns and samples[0] < len(trns) else 255
            elif ctype == 0:
                v = samples[0] * 255 // maxv if depth < 8 else samples[0]
                r = g = b = v
                a = 255
            elif ctype == 4:
                r = g = b = samples[0]
                a = samples[1]
            elif ctype == 2:
                r, g, b = samples[0], samples[1], samples[2]
                a = 255
            else:
                r, g, b, a = samples[0], samples[1], samples[2], samples[3]
            rgba[o:o + 4] = bytes((r, g, b, a))
            o += 4
    return w, h, rgba


def _png_bytes(width, height, buf, channels):
    stride = width * channels
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        raw += buf[y * stride:(y + 1) * stride]

    def chunk(kind, body):
        c = kind + body
        return struct.pack(">I", len(body)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    ctype = 6 if channels == 4 else 2
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, ctype, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))


def render_png(scene, path, ppu, size=None):
    o = scene.o
    Wu, Hu = scene.width, scene.height
    if size:
        ppu = max(1, int(size // Wu))
        W = size
        extra = size - int(Wu * ppu)
    else:
        W = int(round(Wu * ppu))
        extra = 0
    H = int(round(Hu * ppu)) + extra
    ox = oy = extra // 2
    transparent = o.bg is None
    channels = 4 if transparent else 3
    bg = o.bg or (255, 255, 255)
    planes = [bytearray(bytes((bg[i],)) * (W * H)) for i in range(3)]
    alpha = bytearray(W * H) if transparent else None
    cov = bytearray(W * H)

    def px_box(box):
        x0, y0, x1, y1 = box
        return (max(0, int(math.floor(ox + x0 * ppu)) - 1), max(0, int(math.floor(oy + y0 * ppu)) - 1),
                min(W, int(math.ceil(ox + x1 * ppu)) + 1), min(H, int(math.ceil(oy + y1 * ppu)) + 1))

    def draw_direct(shape):
        outer = shape[1] if shape[0] == "ring" else shape
        hole = shape[2] if shape[0] == "ring" else None
        if outer[0] in ("rr", "ci") and (hole is None or hole[0] in ("rr", "ci")) and ppu >= 6:
            return draw_fast(shape, outer, hole)
        X0, Y0, X1, Y1 = px_box(_bbox(shape))
        inv = 1.0 / ppu
        for py in range(Y0, Y1):
            uy = (py + 0.5 - oy) * inv
            row = py * W
            for px in range(X0, X1):
                d = _sdf(shape, (px + 0.5 - ox) * inv, uy)
                a = 0.5 - d * ppu
                if a > 0:
                    v = cov[row + px] + (255 if a >= 1 else int(a * 255 + 0.5))
                    cov[row + px] = 255 if v > 255 else v

    def draw_fast(shape, outer, hole):
        """Fill the inside of each pixel row in one go and compute anti-aliasing only at the edges."""
        X0, Y0, X1, Y1 = px_box(_bbox(shape))
        inv = 1.0 / ppu
        full = b"\xff"
        for py in range(Y0, Y1):
            ya, ym, yb = (py - oy) * inv, (py + 0.5 - oy) * inv, (py + 1 - oy) * inv
            spans = [sp for sp in (_span(outer, ya), _span(outer, ym), _span(outer, yb)) if sp]
            if not spans:
                continue
            ext_l = min(sp[0] for sp in spans)
            ext_r = max(sp[1] for sp in spans)
            solid, empty = [], []
            sa, sb = _span(outer, ya), _span(outer, yb)
            if sa and sb:
                solid = [(max(sa[0], sb[0]), min(sa[1], sb[1]))]
            if hole is not None:
                hs = [sp for sp in (_span(hole, ya), _span(hole, ym), _span(hole, yb)) if sp]
                if hs and solid:
                    hl, hr = min(sp[0] for sp in hs), max(sp[1] for sp in hs)
                    a, b = solid[0]
                    solid = [iv for iv in ((a, min(b, hl)), (max(a, hr), b)) if iv[1] > iv[0]]
                ha, hb = _span(hole, ya), _span(hole, yb)
                if ha and hb:
                    empty = [(max(ha[0], hb[0]), min(ha[1], hb[1]))]
            row = py * W
            solid_px = []
            for a, b in solid:
                sx = max(X0, int(math.ceil(ox + a * ppu)))
                ex = min(X1, int(math.floor(ox + b * ppu)))
                if ex > sx:
                    cov[row + sx:row + ex] = full * (ex - sx)
                    solid_px.append((sx, ex))
            for a, b in empty:
                sx = max(X0, int(math.ceil(ox + a * ppu)))
                ex = min(X1, int(math.floor(ox + b * ppu)))
                if ex > sx:
                    solid_px.append((sx, ex))
            solid_px.sort()
            lx = max(X0, int(math.floor(ox + ext_l * ppu)) - 1)
            rx = min(X1, int(math.ceil(ox + ext_r * ppu)) + 1)
            px = lx
            k = 0
            while px < rx:
                if k < len(solid_px) and px >= solid_px[k][0]:
                    px = solid_px[k][1]
                    k += 1
                    continue
                d = _sdf(shape, (px + 0.5 - ox) * inv, ym)
                a = 0.5 - d * ppu
                if a > 0:
                    v = cov[row + px] + (255 if a >= 1 else int(a * 255 + 0.5))
                    cov[row + px] = 255 if v > 255 else v
                px += 1

    tiles = {}

    def draw_cell(cx, cy, local):
        key = local
        tile = tiles.get(key)
        if tile is None:
            inv = 1.0 / ppu
            rows = []
            for j in range(ppu):
                r = bytearray(ppu)
                for i in range(ppu):
                    a = 0.5 - _sdf(local, (i + 0.5) * inv, (j + 0.5) * inv) * ppu
                    if a > 0:
                        r[i] = 255 if a >= 1 else int(a * 255 + 0.5)
                rows.append(bytes(r))
            tile = tiles[key] = rows
        X = ox + int(round((scene.qx + cx) * ppu))
        Y = oy + int(round((scene.qy + cy) * ppu))
        for j, r in enumerate(tile):
            start = (Y + j) * W + X
            cov[start:start + ppu] = r

    table_cache = {}

    def tables(color, dst):
        key = (color, dst)
        t = table_cache.get(key)
        if t is None:
            if dst is None:
                t = tuple(bytes((color[i],)) * 256 for i in range(3))
            else:
                t = tuple(bytes(dst[i] + ((color[i] - dst[i]) * a + 127) // 255 for a in range(256)) for i in range(3))
            table_cache[key] = t
        return t

    def blend(box_px, paint, gbox):
        X0, Y0, X1, Y1 = box_px
        grad = Gradient(paint, gbox)
        inv = 1.0 / ppu
        for py in range(Y0, Y1):
            row = py * W
            uy = (py + 0.5 - oy) * inv
            for px in range(X0, X1):
                a = cov[row + px]
                if a:
                    c = grad.color((px + 0.5 - ox) * inv, uy)
                    i = row + px
                    for ch in range(3):
                        d = planes[ch][i]
                        planes[ch][i] = d + ((c[ch] - d) * a + 127) // 255
                    if alpha is not None:
                        alpha[i] = a + alpha[i] * (255 - a) // 255
            cov[row + X0:row + X1] = bytes(X1 - X0)

    def composite(box_px, paint, gbox, dst):
        X0, Y0, X1, Y1 = box_px
        grad = Gradient(paint, gbox)
        solid = paint[0] == "solid"
        span = X1 - X0
        nchunks = 1 if solid else max(1, min(256, span // 2))
        edges = [X0 + span * k // nchunks for k in range(nchunks + 1)]
        inv = 1.0 / ppu
        for py in range(Y0, Y1):
            row = py * W
            uy = (py + 0.5 - oy) * inv
            for k in range(nchunks):
                xs, xe = edges[k], edges[k + 1]
                if xs >= xe:
                    continue
                color = grad.color(((xs + xe) * 0.5 - ox) * inv, uy)
                tr, tg, tb = tables(color, dst)
                seg = cov[row + xs:row + xe]
                planes[0][row + xs:row + xe] = seg.translate(tr)
                planes[1][row + xs:row + xe] = seg.translate(tg)
                planes[2][row + xs:row + xe] = seg.translate(tb)
                if alpha is not None and dst is None:
                    alpha[row + xs:row + xe] = seg
            cov[row + X0:row + X1] = bytes(span)

    dst = None if transparent else bg
    for name, paint, shapes, aligned, gbox in scene.layers:
        if not shapes:
            continue
        gb = (0, 0, scene.width, scene.height) if name == "frame" else (gbox or scene.qr_box)
        if name == "modules":
            for (cx, cy), local in shapes:
                draw_cell(cx, cy, local)
            composite(px_box(scene.quiet_box), paint, gb, dst)
        elif name in ("eyes", "eye-centers"):
            for sh in shapes:  # one at a time: each box holds only background besides the shape
                draw_direct(sh)
                composite(px_box(_bbox(sh)), paint, gb, dst)
        else:
            xs = [_bbox(sh) for sh in shapes]
            box = (min(b[0] for b in xs), min(b[1] for b in xs), max(b[2] for b in xs), max(b[3] for b in xs))
            for sh in shapes:
                draw_direct(sh)
            if name == "caption" and o.frame:
                blend(px_box(box), paint, gb)
            else:
                composite(px_box(box), paint, gb, dst)

    if o.logo:
        lw, lh, rgba = read_png(o.logo)
        x0, y0, x1, y1 = scene.logo_box
        bw, bh = (x1 - x0) * ppu, (y1 - y0) * ppu
        s = min(bw / lw, bh / lh)
        tw, th = max(1, int(lw * s)), max(1, int(lh * s))
        X0 = ox + int(x0 * ppu + (bw - tw) / 2)
        Y0 = oy + int(y0 * ppu + (bh - th) / 2)
        for j in range(th):
            sy = min(lh - 1, int((j + 0.5) / s))
            for i in range(tw):
                sx = min(lw - 1, int((i + 0.5) / s))
                p = (sy * lw + sx) * 4
                a = rgba[p + 3]
                if not a:
                    continue
                idx = (Y0 + j) * W + X0 + i
                for c in range(3):
                    planes[c][idx] = (rgba[p + c] * a + planes[c][idx] * (255 - a) + 127) // 255
                if alpha is not None:
                    alpha[idx] = a + alpha[idx] * (255 - a) // 255

    buf = bytearray(W * H * channels)
    for c in range(3):
        buf[c::channels] = planes[c]
    if alpha is not None:
        buf[3::channels] = alpha
    with open(path, "wb") as f:
        f.write(_png_bytes(W, H, buf, channels))
    return W, H


# ---------------------------------------------------------------- SVG

def render_svg(scene, path, ppu, size=None):
    o = scene.o
    Wu, Hu = scene.width, scene.height
    W = size or int(round(Wu * ppu))
    H = int(round(W * Hu / Wu))
    hexc = lambda c: "#%02x%02x%02x" % c
    defs, body = [], []
    if o.bg is not None:
        body.append('<rect width="%s" height="%s" fill="%s"/>' % (_num(Wu), _num(Hu), hexc(o.bg)))
    gid = [0]

    def fill(paint, gbox):
        if paint[0] == "solid":
            return hexc(paint[1])
        gid[0] += 1
        name = "g%d" % gid[0]
        g = Gradient(paint, gbox)
        stops = '<stop offset="0" stop-color="%s"/><stop offset="1" stop-color="%s"/>' % (hexc(paint[1]), hexc(paint[2]))
        if paint[0] == "linear":
            defs.append('<linearGradient id="%s" gradientUnits="userSpaceOnUse" x1="%s" y1="%s" x2="%s" y2="%s">%s</linearGradient>' % (
                name, _num(g.cx - g.dx * g.half), _num(g.cy - g.dy * g.half), _num(g.cx + g.dx * g.half), _num(g.cy + g.dy * g.half), stops))
        else:
            defs.append('<radialGradient id="%s" gradientUnits="userSpaceOnUse" cx="%s" cy="%s" r="%s">%s</radialGradient>' % (
                name, _num(g.cx), _num(g.cy), _num(g.radius), stops))
        return "url(#%s)" % name

    for name, paint, shapes, aligned, gbox in scene.layers:
        if not shapes:
            continue
        if aligned:
            d = "".join(_svg_path(_transform(local, 1, scene.qx + cx, scene.qy + cy)) for (cx, cy), local in shapes)
        else:
            d = "".join(_svg_path(s) for s in shapes)
        if name == "frame":
            gb = (0, 0, scene.width, scene.height)
        else:
            gb = gbox or scene.qr_box
        body.append('<path fill-rule="evenodd" fill="%s" d="%s"/>' % (fill(paint, gb), d))

    if o.logo:
        ext = os.path.splitext(o.logo)[1].lower()
        mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml",
                ".webp": "image/webp", ".gif": "image/gif"}.get(ext)
        if not mime:
            raise ValueError("Logo must be PNG, JPEG, SVG, WebP or GIF for SVG output")
        with open(o.logo, "rb") as f:
            data = base64.b64encode(f.read()).decode("ascii")
        x0, y0, x1, y1 = scene.logo_box
        body.append('<image x="%s" y="%s" width="%s" height="%s" preserveAspectRatio="xMidYMid meet" href="data:%s;base64,%s"/>' % (
            _num(x0), _num(y0), _num(x1 - x0), _num(y1 - y0), mime, data))

    svg = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<svg xmlns="http://www.w3.org/2000/svg" version="1.1" width="%d" height="%d" viewBox="0 0 %s %s">\n'
           '%s%s\n</svg>\n') % (W, H, _num(Wu), _num(Hu),
                                ("<defs>%s</defs>\n" % "".join(defs)) if defs else "", "\n".join(body))
    with open(path, "w", encoding="utf-8") as f:
        f.write(svg)
    return W, H


def _luminance(c):
    def ch(v):
        v /= 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_warnings(opts):
    bg = opts.bg or (255, 255, 255)
    lb = _luminance(bg)
    notes = []
    for label, paint in (("dots", opts.fg_paint), ("eyes", opts.eye_paint), ("eye centers", opts.eye_inner_paint)):
        for c in paint_colors(paint):
            lc = _luminance(c)
            if lc >= lb:
                notes.append("%s color #%02x%02x%02x is lighter than the background: many scanners cannot read light-on-dark codes" % ((label,) + c))
            elif (lb + 0.05) / (lc + 0.05) < 3.0:
                notes.append("%s color #%02x%02x%02x has low contrast with the background (%.1f:1, aim for 4:1 or more)" % ((label,) + c + ((lb + 0.05) / (lc + 0.05),)))
    if opts.bg is None:
        notes.append("transparent background: place the code on a light, plain surface")
    return notes


# ---------------------------------------------------------------- payloads

def _esc(value, chars):
    out = value.replace("\\", "\\\\")
    for c in chars:
        out = out.replace(c, "\\" + c)
    return out


def payload_from_args(a):
    t = a.type
    if t in ("text", "url"):
        return a.value
    if t == "wifi":
        security = "nopass" if not a.password else a.security
        p = "WIFI:T:%s;S:%s;" % (security, _esc(a.ssid, ';,:"'))
        if a.password:
            p += "P:%s;" % _esc(a.password, ';,:"')
        if a.hidden:
            p += "H:true;"
        return p + ";"
    if t == "email":
        query = {}
        if a.subject:
            query["subject"] = a.subject
        if a.body:
            query["body"] = a.body
        q = urllib.parse.urlencode(query, quote_via=urllib.parse.quote)
        return "mailto:%s%s" % (a.address, "?" + q if q else "")
    if t == "phone":
        return "tel:%s" % a.number.replace(" ", "")
    if t == "sms":
        return "SMSTO:%s:%s" % (a.number.replace(" ", ""), a.message or "")
    if t == "geo":
        return "geo:%s,%s" % (a.lat, a.lon)
    if t == "vcard":
        e = lambda v: _esc(v, ",;").replace("\n", "\\n")
        parts = a.name.strip().split()
        last = parts[-1] if len(parts) > 1 else ""
        first = " ".join(parts[:-1]) if len(parts) > 1 else a.name.strip()
        lines = ["BEGIN:VCARD", "VERSION:3.0", "N:%s;%s;;;" % (e(last), e(first)), "FN:%s" % e(a.name.strip())]
        if a.org:
            lines.append("ORG:%s" % e(a.org))
        if a.title:
            lines.append("TITLE:%s" % e(a.title))
        for ph in a.phone or []:
            lines.append("TEL:%s" % e(ph))
        for em in a.email or []:
            lines.append("EMAIL:%s" % e(em))
        if a.url:
            lines.append("URL:%s" % e(a.url))
        if a.address:
            lines.append("ADR:;;%s;;;;" % e(a.address))
        lines.append("END:VCARD")
        return "\r\n".join(lines)
    raise ValueError("Unknown type " + t)


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    g = common.add_argument_group("output")
    g.add_argument("--out", required=True, help="Output file path (.png or .svg)")
    g.add_argument("--format", choices=("png", "svg"), help="Output format; default from the --out extension, else png")
    g.add_argument("--size", type=int, help="Exact image width in pixels, e.g. 1000 for screens or 4000 for print (max 20000)")
    g.add_argument("--scale", type=int, default=10, help="Pixels per module when --size is not given (default 10)")
    g.add_argument("--ecc", choices=("L", "M", "Q", "H"), help="Error correction: L 7%%, M 15%% (default), Q 25%%, H 30%% (default with --logo)")
    g.add_argument("--border", type=int, help="Quiet zone in modules (default 4, or 2 inside a --frame)")
    d = common.add_argument_group("design")
    d.add_argument("--style", choices=MODULE_STYLES, default="square", help="Shape of the dots (default square)")
    d.add_argument("--eye", choices=EYE_STYLES, default="square", help="Shape of the three corner eyes (default square)")
    d.add_argument("--eye-inner", choices=EYE_INNER_STYLES, help="Shape of the eye centers (default: same as --eye)")
    d.add_argument("--theme", choices=sorted(THEMES), help="Ready-made color theme: " + ", ".join(sorted(THEMES)))
    d.add_argument("--fg", help="Dot color: #hex, linear:#a,#b[,angle] or radial:#a,#b (overrides the theme)")
    d.add_argument("--bg", help="Background: #hex or transparent (overrides the theme)")
    d.add_argument("--eye-color", help="Eye color, same formats as --fg (default: theme eye color, else --fg)")
    d.add_argument("--eye-inner-color", help="Eye center color (default: --eye-color)")
    d.add_argument("--logo", help="Image placed in the center: PNG for PNG output; PNG, JPEG, SVG, WebP or GIF for SVG output")
    d.add_argument("--logo-size", type=float, default=0.22, help="Logo width as a share of the code, 0.10 to 0.30 (default 0.22)")
    d.add_argument("--frame", action="store_true", help="Draw a rounded frame around the code (holds the caption)")
    d.add_argument("--frame-color", help="Frame color, same formats as --fg (default: the eye color)")
    d.add_argument("--caption", help="Text under the code, e.g. 'SCAN ME' (dot font: A-Z, 0-9, Bulgarian Cyrillic, basic punctuation)")
    d.add_argument("--caption-color", help="Caption color (default: background color on a frame, else the dot color)")

    p = argparse.ArgumentParser(description="Make a designed QR code as PNG or SVG, with no third-party packages.")
    sub = p.add_subparsers(dest="type", required=True)
    s = sub.add_parser("url", parents=[common], help="A web link")
    s.add_argument("value")
    s = sub.add_parser("text", parents=[common], help="Plain text")
    s.add_argument("value")
    s = sub.add_parser("wifi", parents=[common], help="Wi-Fi network login")
    s.add_argument("--ssid", required=True)
    s.add_argument("--password", default="")
    s.add_argument("--security", choices=("WPA", "WEP"), default="WPA", help="WPA covers WPA2/WPA3 (default)")
    s.add_argument("--hidden", action="store_true", help="The network does not broadcast its name")
    s = sub.add_parser("email", parents=[common], help="Email with optional subject and body")
    s.add_argument("address")
    s.add_argument("--subject")
    s.add_argument("--body")
    s = sub.add_parser("phone", parents=[common], help="Phone number to call")
    s.add_argument("number")
    s = sub.add_parser("sms", parents=[common], help="Text message")
    s.add_argument("number")
    s.add_argument("--message")
    s = sub.add_parser("geo", parents=[common], help="Map location")
    s.add_argument("lat", type=float)
    s.add_argument("lon", type=float)
    s = sub.add_parser("vcard", parents=[common], help="Contact card")
    s.add_argument("--name", required=True, help="Full name, e.g. 'Jane Doe'")
    s.add_argument("--org")
    s.add_argument("--title")
    s.add_argument("--phone", action="append", help="Repeat for several numbers")
    s.add_argument("--email", action="append", help="Repeat for several addresses")
    s.add_argument("--url")
    s.add_argument("--address", help="Street address on one line")
    return p


def resolve_design(args):
    """Turn command-line design options into the option object the Scene reads."""
    theme = THEMES[args.theme or "classic"]
    o = argparse.Namespace()
    o.style, o.eye = args.style, args.eye
    o.eye_inner = args.eye_inner or (args.eye if args.eye in EYE_INNER_STYLES else "square")
    fg_text = args.fg or theme["fg"]
    o.fg_paint = parse_paint(fg_text)
    bg_text = args.bg or theme["bg"]
    o.bg = None if bg_text.strip().lower() == "transparent" else _hex(bg_text)
    o.eye_paint = parse_paint(args.eye_color or theme.get("eye") or fg_text)
    o.eye_inner_paint = parse_paint(args.eye_inner_color) if args.eye_inner_color else o.eye_paint
    o.frame = args.frame
    o.frame_paint = parse_paint(args.frame_color) if args.frame_color else ("solid", paint_colors(o.eye_paint)[0])
    o.caption = (args.caption or "").strip()
    if args.caption_color:
        o.caption_paint = parse_paint(args.caption_color)
    elif o.frame:
        o.caption_paint = ("solid", o.bg or (255, 255, 255))
    else:
        o.caption_paint = o.fg_paint
    o.logo = args.logo
    o.logo_size = args.logo_size
    o.border = args.border if args.border is not None else (2 if args.frame else 4)
    return o


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.scale < 1 or (args.border is not None and args.border < 0):
        sys.exit("--scale must be at least 1 and --border at least 0")
    if args.size is not None and not 50 <= args.size <= 20000:
        sys.exit("--size must be between 50 and 20000 pixels")
    if not 0.10 <= args.logo_size <= 0.30:
        sys.exit("--logo-size must be between 0.10 and 0.30")
    fmt = args.format or ("svg" if args.out.lower().endswith(".svg") else "png")
    notes = []
    if args.logo:
        if not os.path.isfile(args.logo):
            sys.exit("Logo file not found: %s" % args.logo)
        if fmt == "png" and not args.logo.lower().endswith(".png"):
            sys.exit("For PNG output the logo must be a PNG file; use a PNG logo or --format svg")
        if args.ecc and args.ecc != "H":
            notes.append("error correction raised from %s to H because a logo covers part of the code" % args.ecc)
        ecc = "H"
    else:
        ecc = args.ecc or "M"
    try:
        opts = resolve_design(args)
    except (ValueError, IndexError) as exc:
        sys.exit("Color error: %s" % exc)
    payload = payload_from_args(args)
    try:
        qr = QrCode(payload, ecc)
    except ValueError as exc:
        sys.exit(str(exc))
    scene = Scene(qr, opts)
    if scene.missing_chars:
        notes.append("the caption font has no %s; shown as ?" % ", ".join(sorted(set(scene.missing_chars))))
    notes += contrast_warnings(opts)
    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    try:
        w, h = (render_svg if fmt == "svg" else render_png)(scene, args.out, args.scale, args.size)
    except ValueError as exc:
        sys.exit(str(exc))
    print("Saved %s (%s, %dx%d px, QR version %d, error correction %s)" % (
        os.path.abspath(args.out), fmt.upper(), w, h, qr.version, ecc))
    print("Design: style %s, eyes %s/%s, theme %s%s%s" % (
        opts.style, opts.eye, opts.eye_inner, args.theme or "classic",
        ", logo" if args.logo else "", ", frame" if args.frame else ""))
    print("Encoded: %r" % payload)
    for n in notes:
        print("Note: " + n)


if __name__ == "__main__":
    main()
