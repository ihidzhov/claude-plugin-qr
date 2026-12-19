#!/usr/bin/env python3
"""Make a QR code as PNG or SVG. Pure Python 3.8+, no third-party packages.

Usage examples:
  python3 make_qr.py --out site.png url https://example.com
  python3 make_qr.py --out wifi.svg --format svg wifi --ssid Home --password secret
  python3 make_qr.py --out card.png vcard --name "Jane Doe" --phone +359888123456
Run with --help, or "<type> --help", for every option.
"""

import argparse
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


# ---------------------------------------------------------------- output

def _parse_color(value):
    v = value.strip().lstrip("#")
    if len(v) == 3:
        v = "".join(c * 2 for c in v)
    if len(v) != 6:
        raise argparse.ArgumentTypeError("Use a hex color such as #000000 or #fff")
    try:
        return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        raise argparse.ArgumentTypeError("Use a hex color such as #000000 or #fff")


def write_png(qr, path, scale, border, fg, bg, size=None):
    """Write a PNG. With size, the image is exactly size x size pixels: modules use the
    largest whole-pixel scale that fits and the rest is added to the quiet zone."""
    dim = qr.size + 2 * border
    n = size if size else dim * scale
    if size:
        scale = size // dim
    offset = (n - dim * scale) // 2 + border * scale
    fg_px, bg_px = bytes(fg), bytes(bg)
    blank = b"\x00" + bg_px * n
    raw = bytearray()
    for y in range(n):
        my = (y - offset) // scale if y >= offset else -1
        if not 0 <= my < qr.size:
            raw += blank
            continue
        if (y - offset) % scale == 0:
            row = bytearray(b"\x00" + bg_px * offset)
            for dark in qr.modules[my]:
                row += (fg_px if dark else bg_px) * scale
            row += bg_px * (n - offset - qr.size * scale)
            current = bytes(row)
        raw += current

    def chunk(kind, body):
        c = kind + body
        return struct.pack(">I", len(body)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 6))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return n


def write_svg(qr, path, scale, border, fg, bg, size=None):
    dim = qr.size + 2 * border
    parts = []
    for y in range(qr.size):
        for x in range(qr.size):
            if qr.modules[y][x]:
                parts.append("M%d,%dh1v1h-1z" % (x + border, y + border))
    hexc = lambda c: "#%02x%02x%02x" % c
    svg = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<svg xmlns="http://www.w3.org/2000/svg" version="1.1" viewBox="0 0 {d} {d}" '
        'width="{px}" height="{px}" shape-rendering="crispEdges">\n'
        '<rect width="100%" height="100%" fill="{bg}"/>\n'
        '<path d="{p}" fill="{fg}"/>\n'
        "</svg>\n"
    ).format(d=dim, px=size or dim * scale, bg=hexc(bg), fg=hexc(fg), p="".join(parts))
    with open(path, "w", encoding="utf-8") as f:
        f.write(svg)
    return size or dim * scale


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
    common.add_argument("--out", required=True, help="Output file path (.png or .svg)")
    common.add_argument("--format", choices=("png", "svg"), help="Output format; default from the --out extension, else png")
    common.add_argument("--ecc", choices=("L", "M", "Q", "H"), default="M", help="Error correction: L 7%%, M 15%% (default), Q 25%%, H 30%%")
    common.add_argument("--scale", type=int, default=10, help="Pixels per module (default 10); ignored when --size is given")
    common.add_argument("--size", type=int, help="Exact image width and height in pixels, e.g. 1000 for screens or 4000 for print (max 20000)")
    common.add_argument("--border", type=int, default=4, help="Quiet zone in modules (default 4, the standard minimum)")
    common.add_argument("--fg", type=_parse_color, default=(0, 0, 0), help="Dark color, hex (default #000000)")
    common.add_argument("--bg", type=_parse_color, default=(255, 255, 255), help="Light color, hex (default #ffffff)")

    p = argparse.ArgumentParser(description="Make a QR code as PNG or SVG, with no third-party packages.")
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


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.scale < 1 or args.border < 0:
        sys.exit("--scale must be at least 1 and --border at least 0")
    if args.size is not None and not 1 <= args.size <= 20000:
        sys.exit("--size must be between 1 and 20000 pixels")
    fmt = args.format or ("svg" if args.out.lower().endswith(".svg") else "png")
    payload = payload_from_args(args)
    try:
        qr = QrCode(payload, args.ecc)
    except ValueError as exc:
        sys.exit(str(exc))
    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    dim = qr.size + 2 * args.border
    if args.size and fmt == "png" and args.size < dim:
        sys.exit("--size %d is too small: this code needs at least %d pixels (1 per module); use %d or more for reliable scanning"
                 % (args.size, dim, dim * 4))
    px = (write_svg if fmt == "svg" else write_png)(qr, args.out, args.scale, args.border, args.fg, args.bg, args.size)
    print("Saved %s (%s, version %d, %dx%d modules, %dx%d px, error correction %s)" % (
        os.path.abspath(args.out), fmt.upper(), qr.version, qr.size, qr.size, px, px, args.ecc))
    print("Encoded: %r" % payload)


if __name__ == "__main__":
    main()
