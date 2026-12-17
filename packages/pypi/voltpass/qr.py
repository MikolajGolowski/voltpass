"""Pure-Python ISO/IEC 18004 QR Code (Byte mode, EC Level M, Versions 1-12) -> SVG.
Exact mirror of core/qr.ts for byte-for-byte cross-runtime parity.
"""

from typing import Dict, List, Optional, Tuple

VERSIONS_M = [
    (1, 16, 10, [(1, 16)], []),
    (2, 28, 16, [(1, 28)], [6, 18]),
    (3, 44, 26, [(1, 44)], [6, 22]),
    (4, 64, 18, [(2, 32)], [6, 26]),
    (5, 86, 24, [(2, 43)], [6, 30]),
    (6, 108, 16, [(4, 27)], [6, 34]),
    (7, 124, 18, [(4, 31)], [6, 22, 38]),
    (8, 154, 22, [(2, 38), (2, 39)], [6, 24, 42]),
    (9, 182, 22, [(3, 36), (2, 37)], [6, 26, 46]),
    (10, 216, 26, [(4, 43), (1, 44)], [6, 28, 50]),
    (11, 254, 30, [(1, 50), (4, 51)], [6, 30, 54]),
    (12, 290, 22, [(6, 36), (2, 37)], [6, 32, 58]),
]


def _gf_mul(a: int, b: int) -> int:
    r = 0
    x, y = a, b
    for _ in range(8):
        if y & 1:
            r ^= x
        hi = x & 0x80
        x = (x << 1) & 0xFF
        if hi:
            x ^= 0x1D
        y >>= 1
    return r


def _rs_generator(degree: int) -> List[int]:
    poly = [1]
    root = 1
    for _ in range(degree):
        nxt = [0] * (len(poly) + 1)
        for j, p in enumerate(poly):
            nxt[j] ^= p
            nxt[j + 1] ^= _gf_mul(p, root)
        poly = nxt
        root = _gf_mul(root, 2)
    return poly


def _rs_remainder(data: List[int], degree: int) -> List[int]:
    gen = _rs_generator(degree)
    rem = [0] * degree
    for b in data:
        factor = b ^ rem[0]
        rem.pop(0)
        rem.append(0)
        for i in range(degree):
            rem[i] ^= _gf_mul(gen[i + 1], factor)
    return rem


def _build_codewords(
    raw: bytes,
    version: int,
    data_cw: int,
    ec_per_blk: int,
    blocks: List[Tuple[int, int]],
) -> List[int]:
    bits: List[int] = []

    def push_bits(val: int, length: int) -> None:
        for i in range(length - 1, -1, -1):
            bits.append((val >> i) & 1)

    push_bits(0b0100, 4)
    push_bits(len(raw), 8 if version <= 9 else 16)
    for b in raw:
        push_bits(b, 8)
    cap_bits = data_cw * 8
    push_bits(0, min(4, cap_bits - len(bits)))
    while len(bits) % 8 != 0:
        bits.append(0)
    data: List[int] = []
    for i in range(0, len(bits), 8):
        v = 0
        for j in range(8):
            v = (v << 1) | bits[i + j]
        data.append(v)
    pad_idx = 0
    while len(data) < data_cw:
        data.append(0xEC if pad_idx % 2 == 0 else 0x11)
        pad_idx += 1

    data_blocks: List[List[int]] = []
    ec_blocks: List[List[int]] = []
    offset = 0
    for count, length in blocks:
        for _ in range(count):
            blk = data[offset : offset + length]
            offset += length
            data_blocks.append(blk)
            ec_blocks.append(_rs_remainder(blk, ec_per_blk))

    out: List[int] = []
    max_data = max(len(b) for b in data_blocks)
    for i in range(max_data):
        for blk in data_blocks:
            if i < len(blk):
                out.append(blk[i])
    for i in range(ec_per_blk):
        for blk in ec_blocks:
            out.append(blk[i])
    return out


def _format_bits_m(mask: int) -> int:
    data = (0b00 << 3) | mask
    rem = data << 10
    for i in range(14, 9, -1):
        if (rem >> i) & 1:
            rem ^= 0x537 << (i - 10)
    return ((data << 10) | rem) ^ 0x5412


def _version_bits(version: int) -> int:
    rem = version << 12
    for i in range(17, 11, -1):
        if (rem >> i) & 1:
            rem ^= 0x1F25 << (i - 12)
    return (version << 12) | rem


def _mask_cond(mask: int, r: int, c: int) -> bool:
    if mask == 0:
        return (r + c) % 2 == 0
    if mask == 1:
        return r % 2 == 0
    if mask == 2:
        return c % 3 == 0
    if mask == 3:
        return (r + c) % 3 == 0
    if mask == 4:
        return ((r // 2) + (c // 3)) % 2 == 0
    if mask == 5:
        return ((r * c) % 2) + ((r * c) % 3) == 0
    if mask == 6:
        return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
    return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0


def _penalty_score(grid: List[List[int]]) -> int:
    n = len(grid)
    score = 0
    for r in range(n):
        run = 1
        for c in range(1, n):
            if grid[r][c] == grid[r][c - 1]:
                run += 1
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            else:
                run = 1
    for c in range(n):
        run = 1
        for r in range(1, n):
            if grid[r][c] == grid[r - 1][c]:
                run += 1
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            else:
                run = 1
    for r in range(n - 1):
        for c in range(n - 1):
            v = grid[r][c]
            if v == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                score += 3
    dark = sum(sum(row) for row in grid)
    score += int(abs((dark * 100.0) / (n * n) - 50.0) // 5) * 10
    return score


def encode_qr_matrix(text: str) -> Dict[str, object]:
    raw = text.encode("utf-8")
    spec = None
    for s in VERSIONS_M:
        ver, data_cw = s[0], s[1]
        if len(raw) <= data_cw - (2 if ver <= 9 else 3):
            spec = s
            break
    if spec is None:
        raise ValueError(f"QR payload length {len(raw)} bytes exceeds max 287 bytes (ISO/IEC 18004 V12-M).")

    version, data_cw, ec_per_blk, blocks, align = spec
    n = 17 + 4 * version
    base = [[0] * n for _ in range(n)]
    is_fn = [[False] * n for _ in range(n)]

    def set_fn(r: int, c: int, dark: int) -> None:
        if 0 <= r < n and 0 <= c < n:
            base[r][c] = dark
            is_fn[r][c] = True

    def draw_finder(tr: int, tc: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = tr + dr, tc + dc
                if not (0 <= r < n and 0 <= c < n):
                    continue
                dist = max(abs(dr - 3), abs(dc - 3))
                set_fn(r, c, 1 if dist not in (2, 4) else 0)

    draw_finder(0, 0)
    draw_finder(0, n - 7)
    draw_finder(n - 7, 0)

    for i in range(8, n - 8):
        set_fn(6, i, 1 if i % 2 == 0 else 0)
        set_fn(i, 6, 1 if i % 2 == 0 else 0)

    for ar in align:
        for ac in align:
            if is_fn[ar][ac]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dist = max(abs(dr), abs(dc))
                    set_fn(ar + dr, ac + dc, 1 if dist != 1 else 0)

    for i in range(9):
        if not is_fn[8][i]:
            set_fn(8, i, 0)
        if not is_fn[i][8]:
            set_fn(i, 8, 0)
    for i in range(8):
        set_fn(8, n - 1 - i, 0)
        set_fn(n - 1 - i, 8, 0)
    set_fn(4 * version + 9, 8, 1)

    if version >= 7:
        vb = _version_bits(version)
        for i in range(18):
            bit = (vb >> i) & 1
            a = i // 3
            b = n - 11 + (i % 3)
            set_fn(a, b, bit)
            set_fn(b, a, bit)

    codewords = _build_codewords(raw, version, data_cw, ec_per_blk, blocks)
    bit_idx = 0
    upward = True
    right = n - 1
    while right >= 1:
        if right == 6:
            right = 5
        for step in range(n):
            r = n - 1 - step if upward else step
            for j in range(2):
                c = right - j
                if not is_fn[r][c]:
                    cw_idx = bit_idx >> 3
                    b = (codewords[cw_idx] >> (7 - (bit_idx & 7))) & 1 if cw_idx < len(codewords) else 0
                    base[r][c] = b
                    bit_idx += 1
        upward = not upward
        right -= 2

    best_score = 10**9
    best_grid = base
    for mask in range(8):
        g = [row[:] for row in base]
        for r in range(n):
            for c in range(n):
                if not is_fn[r][c] and _mask_cond(mask, r, c):
                    g[r][c] ^= 1
        fmt = _format_bits_m(mask)
        for i in range(6):
            g[8][i] = (fmt >> (14 - i)) & 1
        g[8][7] = (fmt >> 8) & 1
        g[8][8] = (fmt >> 7) & 1
        g[7][8] = (fmt >> 6) & 1
        for i in range(9, 15):
            g[14 - i][8] = (fmt >> (14 - i)) & 1
        for i in range(8):
            g[8][n - 1 - i] = (fmt >> i) & 1
        for i in range(8, 15):
            g[n - 15 + i][8] = (fmt >> i) & 1
        sc = _penalty_score(g)
        if sc < best_score:
            best_score = sc
            best_grid = g

    return {"version": version, "size": n, "matrix": best_grid}


def _escape_xml_attr(s: str) -> str:
    return s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


def render_qr_svg(text: str, quiet_zone: int = 4, aria_label: Optional[str] = None) -> str:
    res = encode_qr_matrix(text)
    size = int(res["size"])
    matrix = res["matrix"]
    dim = size + quiet_zone * 2
    parts: List[str] = []
    for r in range(size):
        row = matrix[r]  # type: ignore[index]
        for c in range(size):
            if row[c] == 1:
                parts.append(f"M{c + quiet_zone},{r + quiet_zone}h1v1h-1z")
    label = _escape_xml_attr(aria_label or f"GS1 Digital Link QR code for {text}")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{label}" '
        f'viewBox="0 0 {dim} {dim}" width="112" height="112" shape-rendering="crispEdges">'
        f'<rect width="{dim}" height="{dim}" fill="#ffffff"/>'
        f'<path fill="#000000" d="{"".join(parts)}"/></svg>'
    )
