"""Pure-Python ISO/IEC 18004 QR Code SVG generator & pickup key lifecycle helpers.

Supports Byte mode across QR Versions 1–4 (Error Correction Level M) with zero
external dependencies. Every packed/ready order receives a random 6-character
uppercase alphanumeric key (`^[A-Z0-9]{6}$`) stored in `pickup_qr_keys`.
The QR encodes ONLY the 6-character code — no order ID or order details.
The only uniqueness rule is that a newly generated key must not currently be active
in `pickup_qr_keys`. Once an order is delivered or cancelled, its row is deleted
(deactivated), allowing the system to reuse that code on future random generations.
"""

from __future__ import annotations

import re
import secrets
import sqlite3
import string
from typing import Any

from fastapi import HTTPException, status

QR_ALPHABET = string.ascii_uppercase + string.digits
QR_KEY_LENGTH = 6
_QR_KEY_PATTERN = re.compile(r"^[A-Z0-9]{6}$")

# Version specifications for Error Correction Level M (single RS block for V1-V2, 1 or 2 for V3-V4)
# (version, size, total_data_cw, ecc_cw_per_block, num_blocks, alignment_centers)
_VERSION_SPECS_M: list[tuple[int, int, int, int, int, tuple[int, ...]]] = [
    (1, 21, 16, 10, 1, ()),
    (2, 25, 28, 16, 1, (6, 18)),
    (3, 29, 44, 26, 1, (6, 22)),
    (4, 33, 64, 18, 2, (6, 26)),
]


def _init_gf256() -> tuple[list[int], list[int]]:
    exp = [0] * 512
    log = [0] * 256
    x = 1
    for i in range(255):
        exp[i] = x
        log[x] = i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    return exp, log


_GF_EXP, _GF_LOG = _init_gf256()


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator_poly(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        root = _GF_EXP[i]
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, root)
        poly = nxt
    return poly


def _rs_remainder(data: list[int], ecc_len: int) -> list[int]:
    gen = _rs_generator_poly(ecc_len)
    rem = list(data) + [0] * ecc_len
    for i in range(len(data)):
        factor = rem[i]
        if factor != 0:
            for j in range(1, len(gen)):
                rem[i + j] ^= _gf_mul(gen[j], factor)
    return rem[len(data) :]


def _select_version_m(byte_len: int) -> tuple[int, int, int, int, int, tuple[int, ...]]:
    for spec in _VERSION_SPECS_M:
        _, _, data_cw, _, _, _ = spec
        # 4-bit mode + 8-bit length (for V1-V9 byte mode) = 12 bits -> max bytes = data_cw - 2
        if byte_len <= data_cw - 2:
            return spec
    raise ValueError(f"QR payload too long ({byte_len} bytes; max 62 bytes).")


def _encode_data_codewords(payload_bytes: bytes, total_data_cw: int) -> list[int]:
    bits: list[int] = []

    def _append_bits(val: int, width: int) -> None:
        for shift in range(width - 1, -1, -1):
            bits.append((val >> shift) & 1)

    _append_bits(0b0100, 4)  # Byte mode
    _append_bits(len(payload_bytes), 8)
    for b in payload_bytes:
        _append_bits(b, 8)

    max_bits = total_data_cw * 8
    terminator_len = min(4, max_bits - len(bits))
    bits.extend([0] * terminator_len)
    while len(bits) % 8 != 0:
        bits.append(0)

    codewords = [
        int("".join(str(b) for b in bits[i : i + 8]), 2)
        for i in range(0, len(bits), 8)
    ]
    pad_bytes = (0xEC, 0x11)
    pad_idx = 0
    while len(codewords) < total_data_cw:
        codewords.append(pad_bytes[pad_idx % 2])
        pad_idx += 1
    return codewords


def _interleave_with_ecc(
    data_cw: list[int], ecc_len: int, num_blocks: int
) -> list[int]:
    block_size = len(data_cw) // num_blocks
    data_blocks = [
        data_cw[i * block_size : (i + 1) * block_size] for i in range(num_blocks)
    ]
    ecc_blocks = [_rs_remainder(b, ecc_len) for b in data_blocks]

    result: list[int] = []
    for col in range(block_size):
        for blk in data_blocks:
            result.append(blk[col])
    for col in range(ecc_len):
        for blk in ecc_blocks:
            result.append(blk[col])
    return result


def _format_bits(ec_level_bits: int, mask_id: int) -> int:
    data = (ec_level_bits << 3) | mask_id
    rem = data << 10
    gen = 0x537
    for i in range(14, 9, -1):
        if rem & (1 << i):
            rem ^= gen << (i - 10)
    return ((data << 10) | rem) ^ 0x5412


def _build_base_matrix(
    size: int, alignment_centers: tuple[int, ...]
) -> tuple[list[list[bool]], list[list[bool]]]:
    modules = [[False] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    def set_fn(r: int, c: int, val: bool) -> None:
        if 0 <= r < size and 0 <= c < size:
            modules[r][c] = val
            reserved[r][c] = True

    def place_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                in_pattern = 0 <= dr <= 6 and 0 <= dc <= 6
                if not in_pattern:
                    set_fn(r, c, False)
                else:
                    dark = (
                        dr in (0, 6)
                        or dc in (0, 6)
                        or (2 <= dr <= 4 and 2 <= dc <= 4)
                    )
                    set_fn(r, c, dark)

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    # Alignment patterns (skip corners overlapping finder patterns)
    for r_c in alignment_centers:
        for c_c in alignment_centers:
            if (r_c <= 8 and c_c <= 8) or (r_c <= 8 and c_c >= size - 9) or (r_c >= size - 9 and c_c <= 8):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = max(abs(dr), abs(dc)) in (0, 2)
                    set_fn(r_c + dr, c_c + dc, dark)

    # Timing patterns
    for i in range(8, size - 8):
        set_fn(6, i, i % 2 == 0)
        set_fn(i, 6, i % 2 == 0)

    # Dark module
    set_fn(size - 8, 8, True)

    # Reserve format info areas
    for i in range(9):
        reserved[8][i] = True
        reserved[i][8] = True
    for i in range(8):
        reserved[8][size - 1 - i] = True
        reserved[size - 1 - i][8] = True

    return modules, reserved


def _apply_format_info(modules: list[list[bool]], size: int, mask_id: int) -> None:
    # ECC Level M -> indicator bits 00
    fmt = _format_bits(0b00, mask_id)
    bits = [(fmt >> i) & 1 == 1 for i in range(15)]

    # Top-left around finder
    coords_a = [
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    ]
    for i, (r, c) in enumerate(coords_a):
        modules[r][c] = bits[14 - i]

    # Bottom-left & top-right
    for i in range(7):
        modules[size - 1 - i][8] = bits[i]
    for i in range(8):
        modules[8][size - 8 + i] = bits[7 + i]


def _penalty_score(modules: list[list[bool]], size: int) -> int:
    score = 0
    for r in range(size):
        run = 1
        for c in range(1, size):
            if modules[r][c] == modules[r][c - 1]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)
    for c in range(size):
        run = 1
        for r in range(1, size):
            if modules[r][c] == modules[r - 1][c]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)
    for r in range(size - 1):
        for c in range(size - 1):
            v = modules[r][c]
            if v == modules[r][c + 1] == modules[r + 1][c] == modules[r + 1][c + 1]:
                score += 3
    dark = sum(1 for row in modules for cell in row if cell)
    pct = (dark * 100) / (size * size)
    score += int(abs(pct - 50) // 5) * 10
    return score


def _mask_bit(mask_id: int, r: int, c: int) -> bool:
    if mask_id == 0:
        return (r + c) % 2 == 0
    if mask_id == 1:
        return r % 2 == 0
    if mask_id == 2:
        return c % 3 == 0
    if mask_id == 3:
        return (r + c) % 3 == 0
    if mask_id == 4:
        return (r // 2 + c // 3) % 2 == 0
    if mask_id == 5:
        return ((r * c) % 2 + (r * c) % 3) == 0
    if mask_id == 6:
        return ((r * c) % 2 + (r * c) % 3) % 2 == 0
    return ((r + c) % 2 + (r * c) % 3) % 2 == 0


def generate_qr_svg(data: str, module_px: int = 6, border_modules: int = 3) -> str:
    payload_bytes = data.encode("utf-8")
    _, size, total_data_cw, ecc_len, num_blocks, alignment = _select_version_m(
        len(payload_bytes)
    )
    data_cw = _encode_data_codewords(payload_bytes, total_data_cw)
    all_cw = _interleave_with_ecc(data_cw, ecc_len, num_blocks)
    bit_stream = [(cw >> shift) & 1 == 1 for cw in all_cw for shift in range(7, -1, -1)]

    base_modules, reserved = _build_base_matrix(size, alignment)

    # Place data bits in standard 2-column upward/downward serpentine
    bit_idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not reserved[r][c]:
                    if bit_idx < len(bit_stream):
                        base_modules[r][c] = bit_stream[bit_idx]
                        bit_idx += 1
        upward = not upward
        col -= 2

    best_mask = 0
    best_score = 10**9
    best_matrix: list[list[bool]] = base_modules
    for mask_id in range(8):
        cand = [row[:] for row in base_modules]
        for r in range(size):
            for c in range(size):
                if not reserved[r][c] and _mask_bit(mask_id, r, c):
                    cand[r][c] = not cand[r][c]
        _apply_format_info(cand, size, mask_id)
        sc = _penalty_score(cand, size)
        if sc < best_score:
            best_score = sc
            best_mask = mask_id
            best_matrix = cand

    _ = best_mask
    vb = (size + border_modules * 2) * module_px
    rects: list[str] = []
    for r in range(size):
        for c in range(size):
            if best_matrix[r][c]:
                x = (c + border_modules) * module_px
                y = (r + border_modules) * module_px
                rects.append(f'<rect x="{x}" y="{y}" width="{module_px}" height="{module_px}"/>')

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vb} {vb}" '
        f'width="{vb}" height="{vb}" shape-rendering="crispEdges" role="img" '
        f'aria-label="Order pickup QR code">'
        f'<rect width="100%" height="100%" fill="#FFFFFF"/>'
        f'<g fill="#191815">{"".join(rects)}</g>'
        f"</svg>"
    )


def build_qr_payload(qr_key: str) -> str:
    """The QR code encodes ONLY the 6-character alphanumeric pickup key."""
    return qr_key.strip().upper()


def _generate_unique_qr_key(conn: sqlite3.Connection) -> str:
    """Generate a random 6-char key guaranteed not to collide with any active key."""
    for _ in range(100):
        candidate = "".join(secrets.choice(QR_ALPHABET) for _ in range(QR_KEY_LENGTH))
        active = conn.execute(
            "SELECT 1 FROM pickup_qr_keys WHERE qr_key = ?", (candidate,)
        ).fetchone()
        if active is None:
            return candidate
    raise RuntimeError("Failed to allocate unique 6-character QR key.")


def allocate_qr_for_order(
    conn: sqlite3.Connection,
    *,
    order_id: str,
    restaurant_id: str,
    user_id: str,
    now_iso: str,
) -> dict[str, Any]:
    """Return the active 6-char QR key & SVG for an order, or generate a fresh random one."""
    existing = conn.execute(
        """
        SELECT qr_key, qr_payload, qr_svg, label_pasted, generated_at
        FROM pickup_qr_keys
        WHERE order_id = ?
        """,
        (order_id,),
    ).fetchone()

    if existing is not None:
        return dict(existing)

    qr_key = _generate_unique_qr_key(conn)
    payload = build_qr_payload(qr_key)
    svg = generate_qr_svg(payload)

    conn.execute(
        """
        INSERT INTO pickup_qr_keys (
            qr_key, order_id, restaurant_id, qr_payload, qr_svg,
            label_pasted, generated_by_user_id, generated_at
        ) VALUES (?, ?, ?, ?, ?, 0, ?, ?)
        """,
        (qr_key, order_id, restaurant_id, payload, svg, user_id, now_iso),
    )

    return {
        "qr_key": qr_key,
        "qr_payload": payload,
        "qr_svg": svg,
        "label_pasted": 0,
        "generated_at": now_iso,
    }


def release_order_qr_key(
    conn: sqlite3.Connection, order_id: str, reason: str, now_iso: str
) -> str | None:
    """Deactivate an order's active QR key by removing it from `pickup_qr_keys`.

    Once deactivated, the 6-character code is naturally eligible for random reuse
    by the system when future orders are packed.
    """
    _ = (reason, now_iso)
    row = conn.execute(
        "SELECT qr_key FROM pickup_qr_keys WHERE order_id = ?", (order_id,)
    ).fetchone()
    if row is None:
        return None
    qr_key = str(row["qr_key"])
    conn.execute("DELETE FROM pickup_qr_keys WHERE order_id = ?", (order_id,))
    return qr_key


def _normalize_scanned_key(scanned_code: str) -> str:
    code = scanned_code.strip().upper()
    if not _QR_KEY_PATTERN.fullmatch(code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please enter or scan a valid 6-character alphanumeric code.",
        )
    return code


def lookup_order_by_qr_key(
    conn: sqlite3.Connection,
    scanned_code: str,
    restaurant_id: str | None = None,
) -> Any:
    """Match a scanned 6-character code against active keys to fetch order details from DB."""
    qr_key = _normalize_scanned_key(scanned_code)
    if restaurant_id is not None:
        row = conn.execute(
            """
            SELECT pq.qr_key, o.*, r.name AS restaurant_name, r.locality AS pickup_locality,
                   u.full_name AS customer_full_name
            FROM pickup_qr_keys pq
            JOIN orders o ON o.id = pq.order_id
            JOIN restaurants r ON r.id = o.restaurant_id
            JOIN users u ON u.id = o.user_id
            WHERE pq.qr_key = ? AND pq.restaurant_id = ?
            """,
            (qr_key, restaurant_id),
        ).fetchone()
    else:
        row = conn.execute(
            """
            SELECT pq.qr_key, o.*, r.name AS restaurant_name, r.locality AS pickup_locality,
                   u.full_name AS customer_full_name
            FROM pickup_qr_keys pq
            JOIN orders o ON o.id = pq.order_id
            JOIN restaurants r ON r.id = o.restaurant_id
            JOIN users u ON u.id = o.user_id
            WHERE pq.qr_key = ?
            """,
            (qr_key,),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active order matches that 6-character code.",
        )
    return row


def verify_pickup_qr_scan(
    conn: sqlite3.Connection, order_id: str, restaurant_id: str, scanned_value: str
) -> str:
    """Validate a scanned 6-character alphanumeric key for an order pickup."""
    scanned_key = _normalize_scanned_key(scanned_value)

    row = conn.execute(
        """
        SELECT qr_key
        FROM pickup_qr_keys
        WHERE order_id = ? AND restaurant_id = ?
        """,
        (order_id, restaurant_id),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active pickup code exists for this order.",
        )

    expected_key = str(row["qr_key"]).upper()
    if scanned_key != expected_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Scanned 6-character code does not match this order.",
        )
    return expected_key
