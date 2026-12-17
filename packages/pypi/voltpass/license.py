"""Pure-Python RFC 8032 Ed25519 signature verification and VPASS1 offline license verifier.
Zero external dependencies; runs 100% offline.
"""

import base64
import hashlib
import json
import re
from typing import Any, Dict, Optional, Tuple

DEFAULT_VOLTPASS_PUBLIC_KEY_B64 = "iqbEtT_COkkSD7vWSvxtZkNyFkapsefyr-XsBlvnLVY"

_P = (1 << 255) - 19
_L = (1 << 252) + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _recover_x(y: int, sign: int) -> Optional[int]:
    if y >= _P:
        return None
    u = (y * y - 1) % _P
    v = (_D * y * y + 1) % _P
    v3 = pow(v, 3, _P)
    v7 = (v3 * v3 * v) % _P
    x = (u * v3 * pow(u * v7 % _P, (_P - 5) // 8, _P)) % _P
    vx2 = (v * x * x) % _P
    if vx2 != u:
        if vx2 == (-u) % _P:
            x = (x * _I) % _P
        else:
            return None
    if x == 0 and sign == 1:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


_BY = (4 * pow(5, _P - 2, _P)) % _P
_BX = _recover_x(_BY, 0)
assert _BX is not None
_B: Tuple[int, int, int, int] = (_BX, _BY, 1, (_BX * _BY) % _P)
_ID: Tuple[int, int, int, int] = (0, 1, 1, 0)


def _point_add(p1: Tuple[int, int, int, int], p2: Tuple[int, int, int, int]) -> Tuple[int, int, int, int]:
    x1, y1, z1, t1 = p1
    x2, y2, z2, t2 = p2
    a = ((y1 - x1) * (y2 - x2)) % _P
    b = ((y1 + x1) * (y2 + x2)) % _P
    c = (2 * _D * t1 * t2) % _P
    d = (2 * z1 * z2) % _P
    e = (b - a) % _P
    f = (d - c) % _P
    g = (d + c) % _P
    h = (b + a) % _P
    return ((e * f) % _P, (g * h) % _P, (f * g) % _P, (e * h) % _P)


def _scalar_mul(pt: Tuple[int, int, int, int], k: int) -> Tuple[int, int, int, int]:
    res = _ID
    addend = pt
    while k > 0:
        if k & 1:
            res = _point_add(res, addend)
        addend = _point_add(addend, addend)
        k >>= 1
    return res


def _point_equal(p1: Tuple[int, int, int, int], p2: Tuple[int, int, int, int]) -> bool:
    return (p1[0] * p2[2] - p2[0] * p1[2]) % _P == 0 and (p1[1] * p2[2] - p2[1] * p1[2]) % _P == 0


def _decode_point(raw: bytes) -> Optional[Tuple[int, int, int, int]]:
    if len(raw) != 32:
        return None
    y_int = int.from_bytes(raw, "little")
    sign = y_int >> 255
    y = y_int & ((1 << 255) - 1)
    x = _recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, (x * y) % _P)


def ed25519_verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
    if len(public_key) != 32 or len(signature) != 64:
        return False
    r_bytes = signature[:32]
    s_int = int.from_bytes(signature[32:], "little")
    if s_int >= _L:
        return False
    a_pt = _decode_point(public_key)
    r_pt = _decode_point(r_bytes)
    if a_pt is None or r_pt is None:
        return False
    h = int.from_bytes(hashlib.sha512(r_bytes + public_key + message).digest(), "little") % _L
    lhs = _scalar_mul(_B, s_int)
    rhs = _point_add(r_pt, _scalar_mul(a_pt, h))
    return _point_equal(lhs, rhs)


def from_base64url(s: str) -> bytes:
    padded = s + "=" * ((4 - len(s) % 4) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


_TOKEN_RE = re.compile(r"^VPASS1\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)$")


def verify_license(token: Optional[str], public_key_b64: Optional[str] = None) -> Dict[str, Any]:
    if not token or not isinstance(token, str):
        return {"valid": False, "payload": None, "licenseHash": None, "error": "Missing VPASS1 license key."}
    trimmed = token.strip()
    m = _TOKEN_RE.match(trimmed)
    if not m:
        return {"valid": False, "payload": None, "licenseHash": None, "error": "Malformed VPASS1 license key format."}
    payload_b64, sig_b64 = m.group(1), m.group(2)
    try:
        pub_bytes = from_base64url((public_key_b64 or DEFAULT_VOLTPASS_PUBLIC_KEY_B64).strip())
        if len(pub_bytes) != 32:
            return {"valid": False, "payload": None, "licenseHash": None, "error": "Invalid Ed25519 public key length."}
        sig_bytes = from_base64url(sig_b64)
        if len(sig_bytes) != 64:
            return {"valid": False, "payload": None, "licenseHash": None, "error": "Invalid Ed25519 signature length."}
        msg = f"VPASS1.{payload_b64}".encode("utf-8")
        if not ed25519_verify(pub_bytes, msg, sig_bytes):
            return {"valid": False, "payload": None, "licenseHash": None, "error": "Invalid Ed25519 signature."}
        parsed = json.loads(from_base64url(payload_b64).decode("utf-8"))
        if (
            not isinstance(parsed, dict)
            or parsed.get("v") != 1
            or parsed.get("tier") != "pro"
            or not isinstance(parsed.get("oid"), str)
            or not parsed.get("oid")
            or not isinstance(parsed.get("iat"), str)
            or not isinstance(parsed.get("credits"), (int, float))
        ):
            return {"valid": False, "payload": None, "licenseHash": None, "error": "Invalid VPASS1 payload claims."}
        return {
            "valid": True,
            "payload": parsed,
            "licenseHash": sha256_hex(trimmed.encode("utf-8")),
        }
    except Exception:
        return {"valid": False, "payload": None, "licenseHash": None, "error": "Ed25519 verification failed."}
