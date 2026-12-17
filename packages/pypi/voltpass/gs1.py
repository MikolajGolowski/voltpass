"""ISO/IEC 18975 GS1 Digital Link parser and GTIN-14 Mod-10 check-digit validator."""

import re
from typing import Any, Dict, List, Optional
from urllib.parse import quote, unquote, urlparse

from .qr import render_qr_svg

_GTIN14_RE = re.compile(r"^\d{14}$")


def compute_gtin14_check_digit(prefix13: str) -> str:
    total = 0
    for i in range(13):
        d = ord(prefix13[i]) - 48
        total += d * 3 if i % 2 == 0 else d
    return str((10 - (total % 10)) % 10)


def validate_gtin14(gtin: str) -> Dict[str, Any]:
    if not isinstance(gtin, str) or not _GTIN14_RE.match(gtin):
        return {"valid": False, "expectedCheckDigit": None}
    expected = compute_gtin14_check_digit(gtin[:13])
    return {"valid": gtin[13] == expected, "expectedCheckDigit": expected}


def build_gs1_digital_link(resolver_base_url: str, gtin14: str, serial: str) -> str:
    base = resolver_base_url.rstrip("/")
    return f"{base}/01/{quote(gtin14, safe='')}/21/{quote(serial, safe='')}"


def validate_gs1_digital_link(uri_input: Optional[str], include_svg: bool = True) -> Dict[str, Any]:
    errors: List[str] = []
    if not uri_input or not isinstance(uri_input, str) or not uri_input.strip():
        return {
            "valid": False,
            "uri": None,
            "canonicalUri": None,
            "resolverHost": None,
            "gtin14": None,
            "mod10Valid": False,
            "expectedCheckDigit": None,
            "serial": None,
            "batchLot": None,
            "errors": ["Missing GS1 Digital Link URI (ISO/IEC 18975)."],
        }

    trimmed = uri_input.strip()
    parsed = urlparse(trimmed)
    if not parsed.scheme or not parsed.netloc:
        return {
            "valid": False,
            "uri": trimmed,
            "canonicalUri": None,
            "resolverHost": None,
            "gtin14": None,
            "mod10Valid": False,
            "expectedCheckDigit": None,
            "serial": None,
            "batchLot": None,
            "errors": [
                "Malformed URI syntax; expected HTTPS GS1 Digital Link (e.g. https://id.example.eu/01/{GTIN14}/21/{SERIAL})."
            ],
        }

    if parsed.scheme.lower() != "https":
        errors.append("GS1 Digital Link URI must use https:// scheme.")

    segs = [s for s in parsed.path.split("/") if s]
    gtin14: Optional[str] = None
    serial: Optional[str] = None
    batch_lot: Optional[str] = None

    i = 0
    while i < len(segs) - 1:
        if segs[i] == "01" and gtin14 is None:
            gtin14 = segs[i + 1]
            i += 2
        elif segs[i] == "21" and gtin14 is not None and serial is None:
            serial = unquote(segs[i + 1])
            i += 2
        elif segs[i] == "10" and gtin14 is not None and batch_lot is None:
            batch_lot = unquote(segs[i + 1])
            i += 2
        else:
            i += 1

    mod10_valid = False
    expected_cd: Optional[str] = None
    if not gtin14:
        errors.append("Missing primary key Application Identifier /01/{GTIN-14} in URI path.")
    elif not _GTIN14_RE.match(gtin14):
        errors.append(f'AI 01 GTIN must be exactly 14 digits (got "{gtin14}").')
    else:
        chk = validate_gtin14(gtin14)
        mod10_valid = bool(chk["valid"])
        expected_cd = chk["expectedCheckDigit"]
        if not mod10_valid:
            errors.append(
                f'GTIN-14 Mod-10 check digit invalid: got "{gtin14[13]}", expected "{expected_cd}".'
            )

    if not serial:
        errors.append(
            "Missing serialized battery identifier /21/{SERIAL} (Reg. (EU) 2023/1542 Art. 77 requires per-battery serial)."
        )
    elif len(serial) > 64:
        errors.append("AI 21 serial exceeds 64 characters.")

    origin = f"{parsed.scheme.lower()}://{parsed.netloc}"
    canonical_uri = f"{origin}/01/{gtin14}/21/{quote(serial, safe='')}" if gtin14 and serial else None

    res: Dict[str, Any] = {
        "valid": len(errors) == 0,
        "uri": trimmed,
        "canonicalUri": canonical_uri,
        "resolverHost": parsed.hostname,
        "gtin14": gtin14,
        "mod10Valid": mod10_valid,
        "expectedCheckDigit": expected_cd,
        "serial": serial,
        "batchLot": batch_lot,
        "errors": errors,
    }
    if include_svg and len(trimmed) <= 280:
        try:
            target = canonical_uri or trimmed
            res["svg"] = render_qr_svg(target, aria_label=f"GS1 Digital Link QR code for {target}")
        except ValueError:
            pass
    return res
