"""Split-tier Annex XIII JSON-LD compiler, batch CSV-to-QR compiler, supplier gap kit, and ZIP writer."""

import copy
import csv
import html
import io
import json
import math
import re
import zipfile
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from .gs1 import build_gs1_digital_link, validate_gs1_digital_link, validate_gtin14
from .license import sha256_hex
from .qr import render_qr_svg
from .validator import (
    RULES_CATALOG,
    SURFACE6_BANNER,
    VOLTPASS_META,
    audit_annex_xiii_tiers,
    get_by_path,
    normalize_category,
    set_by_path,
    validate_battery_passport,
)

REQUIRED_CSV_COLS = (
    "gtin14",
    "serial_number",
    "battery_category",
    "manufacturer_id",
    "model_name",
    "rated_capacity_kwh",
)


def _sanitize_segment(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("_")
    return cleaned[:64] or "unit"


def _split_payload_by_tier(payload: Dict[str, Any], resolver_base_url: Optional[str] = None) -> Dict[str, Any]:
    context = payload.get(
        "@context",
        [
            "https://w3id.org/battery-passport/v1",
            "https://voltpass.techrelis.com/ns/din-99100-2025.jsonld",
        ],
    )
    raw_uri = payload.get("gs1DigitalLink") if isinstance(payload.get("gs1DigitalLink"), str) else payload.get("batteryIdentifier")
    gs1 = validate_gs1_digital_link(raw_uri if isinstance(raw_uri, str) else None, include_svg=False)
    gtin14 = gs1["gtin14"] or "00000000000000"
    serial = gs1["serial"] or "UNSERIALIZED"
    canonical_uri = (
        build_gs1_digital_link(resolver_base_url, gtin14, serial)
        if resolver_base_url
        else (gs1["canonicalUri"] or raw_uri or f"https://id.example.eu/01/{gtin14}/21/{quote(serial, safe='')}")
    )
    category = str(payload.get("batteryCategory", "EV"))

    def make_base(tier: str) -> Dict[str, Any]:
        return {
            "@context": context,
            "@type": "BatteryPassport",
            "voltpass:accessTier": tier,
            "batteryIdentifier": canonical_uri,
            "gs1DigitalLink": canonical_uri,
            "batteryCategory": category,
        }

    pub = make_base("public")
    legit = make_base("legitimate_interest")
    auth = make_base("authorities")

    for rule in RULES_CATALOG["attributes"]:
        path = rule["path"]
        if path in ("batteryIdentifier", "gs1DigitalLink"):
            continue
        val = get_by_path(payload, path)
        if val is None:
            continue
        if rule["tier"] == "public":
            set_by_path(pub, path, copy.deepcopy(val))
        elif rule["tier"] == "legitimate_interest":
            set_by_path(legit, path, copy.deepcopy(val))
        else:
            set_by_path(auth, path, copy.deepcopy(val))

    return {
        "publicDoc": pub,
        "legitimateInterestDoc": legit,
        "authoritiesDoc": auth,
        "gtin14": gtin14,
        "serial": serial,
        "canonicalUri": canonical_uri,
    }


def _build_supplier_gap_csv(gaps: List[Dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        ["rule_id", "cluster", "path", "label", "annex_xiii_tier", "expected_type", "unit", "reason", "citation", "supplier_value"]
    )
    for g in gaps:
        writer.writerow(
            [g["ruleId"], g["cluster"], g["path"], g["label"], g["tier"], g["expectedType"], g.get("unit") or "", g["reason"], g["citation"], ""]
        )
    return buf.getvalue()


def _build_supplier_gap_md(gaps: List[Dict[str, Any]], context_label: str) -> str:
    lines = [
        "# Upstream Supplier Data Request — EU Battery Passport (Reg. (EU) 2023/1542 & DIN DKE SPEC 99100:2025-02)",
        "",
        "> **TECHNICAL PRE-FLIGHT RECORD ONLY** — Generated deterministically by VoltPass (`techrelis Sp. z o.o.`, https://voltpass.techrelis.com, mikolaj@techrelis.com) against DIN DKE SPEC 99100:2025-02 and Reg. (EU) 2023/1542 Annex XIII. Zero generative AI (EU AI Act Art. 50). Not legal advice under German RDG § 2, not an official EU DPP Registry submission, and not a Notified Body conformity assessment.",
        "",
        f"Subject: `{context_label}`",
        "",
        "Please populate only the missing or invalid mandatory fields listed below and return the matching `supplier-gap-request.csv` file. Attributes marked `legitimate_interest` (Part 2) or `authorities` (Parts 3-4) will be compiled into restricted JSON-LD endpoints and excluded from the public passport.",
        "",
    ]
    if not gaps:
        lines.append("All mandatory DIN DKE SPEC 99100:2025-02 attributes are populated and valid. No supplier gaps detected.")
    else:
        lines.append("| Rule ID | Cluster | Attribute Path | Tier | Unit / Type | Issue | Legal Citation |")
        lines.append("|---|---|---|---|---|---|---|")
        for g in gaps:
            lines.append(
                f"| `{g['ruleId']}` | {g['cluster']} | `{g['path']}` | `{g['tier']}` | {g.get('unit') or g['expectedType']} | {g['reason']} | {g['citation']} |"
            )
    lines.extend(["", "---", SURFACE6_BANNER, ""])
    return "\n".join(lines)


def _build_qr_labels_html(items: List[Dict[str, str]]) -> str:
    cards = []
    for it in items:
        cards.append(
            f"""<div class="label-cell">
  <div class="qr-box">{it['svg']}</div>
  <div class="meta">
    <div class="row"><strong>GTIN-14:</strong> <span class="mono">{html.escape(it['gtin14'])}</span></div>
    <div class="row"><strong>Serial (AI 21):</strong> <span class="mono">{html.escape(it['serial'])}</span></div>
    <div class="row"><strong>Category:</strong> {html.escape(it['category'])} · {html.escape(it['model'])}</div>
    <div class="uri mono">{html.escape(it['uri'])}</div>
  </div>
</div>"""
        )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>VoltPass GS1 Digital Link QR Labels (ISO/IEC 18004)</title>
<style>
@page {{ size: A4; margin: 12mm; }}
body {{ font-family: "IBM Plex Sans", system-ui, sans-serif; color: #111315; background: #ffffff; margin: 12mm; }}
h1 {{ font-size: 15px; margin: 0 0 6px; }}
.banner {{ font-size: 10px; color: #4b5563; border-bottom: 1px solid #d1d5db; padding-bottom: 6px; margin-bottom: 12px; }}
.grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 6mm; }}
.label-cell {{ border: 1px solid #94a3b8; padding: 8px; break-inside: avoid; background: #ffffff; }}
.qr-box {{ background: #ffffff; padding: 8px; text-align: center; }}
.qr-box svg {{ width: 112px; height: 112px; display: inline-block; }}
.meta {{ font-size: 10px; line-height: 1.4; margin-top: 4px; }}
.mono {{ font-family: "IBM Plex Mono", ui-monospace, monospace; overflow-wrap: anywhere; }}
.uri {{ color: #374151; font-size: 8.5px; margin-top: 3px; }}
</style>
</head>
<body>
<h1>VoltPass — EU Battery Regulation Art. 13 GS1 Digital Link QR Labels</h1>
<p class="banner">{html.escape(SURFACE6_BANNER)}</p>
<div class="grid">
{chr(10).join(cards)}
</div>
</body>
</html>
"""


def _build_readiness_summary_html(
    title_context: str,
    validation: Dict[str, Any],
    public_leaks_stripped: int,
    checksums: Dict[str, str],
) -> str:
    cluster_rows = "\n".join(
        f'<tr><td>{html.escape(c["name"])}</td><td class="mono">{c["passed"]}/{c["total"]}</td>'
        f'<td class="mono">{c["status"]}</td><td>{"All mandatory attributes verified" if not c["gaps"] else f"{len(c[chr(103)+chr(97)+chr(112)+chr(115)])} gap(s)"}</td></tr>'
        for c in validation["clusters"]
    )
    checksum_rows = "\n".join(
        f'<tr><td class="mono">{html.escape(name)}</td><td class="mono">{html.escape(digest)}</td></tr>'
        for name, digest in sorted(checksums.items())
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>VoltPass Pre-Flight Readiness Summary — Reg. (EU) 2023/1542 &amp; DIN DKE SPEC 99100:2025-02</title>
<style>
@page {{ size: A4; margin: 18mm; }}
body {{ font-family: "IBM Plex Sans", system-ui, sans-serif; color: #111315; background: #ffffff; max-width: 820px; margin: 24px auto; padding: 0 16px; line-height: 1.5; font-size: 13px; }}
.banner {{ border-top: 1px solid #111315; border-bottom: 1px solid #d1d5db; padding: 8px 0; font-size: 11px; color: #374151; margin: 12px 0; }}
h1 {{ font-size: 20px; margin: 8px 0 4px; }}
h2 {{ font-size: 15px; margin: 20px 0 8px; border-bottom: 1px solid #e5e7eb; padding-bottom: 4px; }}
.mono {{ font-family: "IBM Plex Mono", ui-monospace, monospace; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }}
table {{ width: 100%; border-collapse: collapse; margin: 8px 0 16px; }}
th, td {{ border: 1px solid #d1d5db; padding: 6px 8px; text-align: left; font-size: 12px; }}
th {{ background: #f4f4f0; }}
</style>
</head>
<body>
<div class="banner">{html.escape(SURFACE6_BANNER)}</div>
<h1>VoltPass Pre-Flight Readiness Summary</h1>
<p class="mono">Subject: {html.escape(title_context)} · Category: {html.escape(validation["category"])} · Scope: {html.escape(validation["scope"])} · Full 3-Tier Readiness: {validation["readinessScore"]}/100 [{validation["status"]}] ({validation["mandatoryPassed"]}/{validation["mandatoryTotal"]}) · Part 2/3 fields isolated from public.jsonld: {public_leaks_stripped}</p>
<h2>7-Cluster DIN DKE SPEC 99100:2025-02 Readiness (All Annex XIII Tiers)</h2>
<table>
<thead><tr><th>Cluster</th><th>Completeness</th><th>Status</th><th>Notes</th></tr></thead>
<tbody>{cluster_rows}</tbody>
</table>
<h2>Compiled Bundle SHA-256 Checksums</h2>
<table>
<thead><tr><th>File</th><th>SHA-256</th></tr></thead>
<tbody>{checksum_rows}</tbody>
</table>
<div class="banner">{html.escape(SURFACE6_BANNER)}</div>
</body>
</html>
"""


def _build_zip(files: Dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_STORED) as zf:
        for name in sorted(files.keys()):
            zi = zipfile.ZipInfo(name, date_time=(2027, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_STORED
            zf.writestr(zi, files[name].encode("utf-8"))
    return buf.getvalue()


def compile_split_tier_passport(
    payload: Dict[str, Any], resolver_base_url: Optional[str] = None
) -> Dict[str, Any]:
    full_val = validate_battery_passport(payload, exposure_tier="authorities", include_svg=False)
    pub_leaks = audit_annex_xiii_tiers(payload, "public")
    split = _split_payload_by_tier(payload, resolver_base_url)
    gtin14 = split["gtin14"]
    serial = split["serial"]
    canonical_uri = split["canonicalUri"]
    safe_serial = _sanitize_segment(serial)
    svg = render_qr_svg(canonical_uri, aria_label=f"GS1 Digital Link QR code for {canonical_uri}")

    resolver_routes = {
        "schema": "voltpass-resolver-routes/v1",
        "specVersion": RULES_CATALOG["specVersion"],
        "routes": [
            {
                "gs1Path": f"/01/{gtin14}/21/{quote(serial, safe='')}",
                "canonicalUri": canonical_uri,
                "tiers": {
                    "public": {"file": "public.jsonld", "auth": "none"},
                    "legitimate_interest": {"file": "legitimate-interest.jsonld", "auth": "bearer_role_repairer_recycler"},
                    "authorities": {"file": "authorities.jsonld", "auth": "mtls_or_msa_token"},
                },
            }
        ],
        "meta": VOLTPASS_META,
    }

    files: Dict[str, str] = {
        "public.jsonld": json.dumps(split["publicDoc"], indent=2) + "\n",
        "legitimate-interest.jsonld": json.dumps(split["legitimateInterestDoc"], indent=2) + "\n",
        "authorities.jsonld": json.dumps(split["authoritiesDoc"], indent=2) + "\n",
        "resolver-routes.json": json.dumps(resolver_routes, indent=2) + "\n",
        f"qr/{safe_serial}.svg": svg + "\n",
        "qr-labels.html": _build_qr_labels_html(
            [
                {
                    "gtin14": gtin14,
                    "serial": serial,
                    "category": full_val["category"],
                    "model": str(payload.get("batteryModel", "N/A")),
                    "uri": canonical_uri,
                    "svg": svg,
                }
            ]
        ),
        "supplier-gap-request.csv": _build_supplier_gap_csv(full_val["gaps"]),
        "supplier-gap-request.md": _build_supplier_gap_md(full_val["gaps"], f"{gtin14} / {serial}"),
    }

    checksums = {name: sha256_hex(content.encode("utf-8")) for name, content in files.items()}
    files["readiness-summary.html"] = _build_readiness_summary_html(
        f"{gtin14} / {serial}", full_val, len(pub_leaks), checksums
    )
    checksums["readiness-summary.html"] = sha256_hex(files["readiness-summary.html"].encode("utf-8"))

    return {"files": files, "checksums": checksums, "zip": _build_zip(files), "validation": full_val}


def compile_batch_csv(
    csv_text: str,
    max_rows: int = 10000,
    template: Optional[Dict[str, Any]] = None,
    resolver_base_url: str = "https://id.example.eu",
) -> Dict[str, Any]:
    clean = csv_text.lstrip("\ufeff")
    reader = csv.reader(io.StringIO(clean))
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    if len(rows) < 2:
        raise ValueError("row 1: CSV must include a header row and at least one serialized battery row.")

    headers = [h.strip().lower() for h in rows[0]]
    for col in REQUIRED_CSV_COLS:
        if col not in headers:
            raise ValueError(f'row 1: Missing required CSV column "{col}".')

    data_rows = rows[1:]
    if len(data_rows) > max_rows:
        raise ValueError(f"Batch CSV has {len(data_rows)} rows, exceeding limit of {max_rows} rows.")

    files: Dict[str, str] = {}
    routes: List[Dict[str, Any]] = []
    qr_items: List[Dict[str, str]] = []
    score_sum = 0
    last_val: Optional[Dict[str, Any]] = None
    unique_gaps: Dict[str, Dict[str, Any]] = {}
    seen_serials = set()

    for idx, cols in enumerate(data_rows):
        row_num = idx + 2
        rec = {headers[c]: (cols[c].strip() if c < len(cols) else "") for c in range(len(headers))}
        gtin14 = rec["gtin14"]
        serial = rec["serial_number"]
        chk = validate_gtin14(gtin14)
        if not chk["valid"]:
            exp = f" (expected check digit {chk['expectedCheckDigit']})" if chk["expectedCheckDigit"] else ""
            raise ValueError(f'row {row_num}: Invalid 14-digit GTIN-14 "{gtin14}"{exp}.')
        if not serial:
            raise ValueError(f"row {row_num}: Missing serial_number.")
        if serial in seen_serials:
            raise ValueError(f'row {row_num}: Duplicate serial_number "{serial}".')
        seen_serials.add(serial)

        try:
            kwh = float(rec["rated_capacity_kwh"])
        except ValueError as exc:
            raise ValueError(f'row {row_num}: Invalid rated_capacity_kwh "{rec["rated_capacity_kwh"]}".') from exc
        if not math.isfinite(kwh) or kwh <= 0:
            raise ValueError(f'row {row_num}: Invalid rated_capacity_kwh "{rec["rated_capacity_kwh"]}".')

        category = normalize_category(rec["battery_category"], kwh)
        payload: Dict[str, Any] = copy.deepcopy(template) if template else {}
        canonical_uri = build_gs1_digital_link(resolver_base_url, gtin14, serial)
        payload["batteryIdentifier"] = canonical_uri
        payload["gs1DigitalLink"] = canonical_uri
        payload["batteryCategory"] = category
        payload["batteryModel"] = rec["model_name"]
        set_by_path(payload, "manufacturer.identifier", rec["manufacturer_id"])
        set_by_path(payload, "performance.ratedEnergyKwh", kwh)

        if rec.get("battery_chemistry"):
            set_by_path(payload, "materials.batteryChemistry", rec["battery_chemistry"])
        if rec.get("nominal_voltage_v"):
            set_by_path(payload, "performance.nominalVoltageV", float(rec["nominal_voltage_v"]))
        if rec.get("rated_capacity_ah"):
            set_by_path(payload, "performance.ratedCapacityAh", float(rec["rated_capacity_ah"]))
        if rec.get("manufacturing_date"):
            set_by_path(payload, "manufacturingDate", rec["manufacturing_date"])
        if rec.get("carbon_footprint_kg_co2e_per_kwh"):
            set_by_path(payload, "carbonFootprint.totalKgCo2ePerKwh", float(rec["carbon_footprint_kg_co2e_per_kwh"]))
        if rec.get("carbon_footprint_class"):
            set_by_path(payload, "carbonFootprint.performanceClass", rec["carbon_footprint_class"].upper())
        if rec.get("manufacturer_name"):
            set_by_path(payload, "manufacturer.name", rec["manufacturer_name"])
        if rec.get("manufacturer_address"):
            set_by_path(payload, "manufacturer.address", rec["manufacturer_address"])
        if rec.get("manufacturer_email"):
            set_by_path(payload, "manufacturer.email", rec["manufacturer_email"])
        if rec.get("manufacturing_place"):
            set_by_path(payload, "manufacturingPlace", rec["manufacturing_place"])

        val = validate_battery_passport(payload, exposure_tier="authorities", include_svg=False)
        score_sum += val["readinessScore"]
        last_val = val
        for g in val["gaps"]:
            unique_gaps[g["ruleId"]] = g

        split = _split_payload_by_tier(payload, resolver_base_url)
        safe_serial = _sanitize_segment(serial)
        svg = render_qr_svg(canonical_uri, aria_label=f"GS1 Digital Link QR code for {canonical_uri}")

        files[f"units/{safe_serial}/public.jsonld"] = json.dumps(split["publicDoc"], indent=2) + "\n"
        files[f"units/{safe_serial}/legitimate-interest.jsonld"] = (
            json.dumps(split["legitimateInterestDoc"], indent=2) + "\n"
        )
        files[f"units/{safe_serial}/authorities.jsonld"] = json.dumps(split["authoritiesDoc"], indent=2) + "\n"
        files[f"qr/{safe_serial}.svg"] = svg + "\n"

        routes.append(
            {
                "gs1Path": f"/01/{gtin14}/21/{quote(serial, safe='')}",
                "canonicalUri": canonical_uri,
                "tiers": {
                    "public": {"file": f"units/{safe_serial}/public.jsonld", "auth": "none"},
                    "legitimate_interest": {
                        "file": f"units/{safe_serial}/legitimate-interest.jsonld",
                        "auth": "bearer_role_repairer_recycler",
                    },
                    "authorities": {"file": f"units/{safe_serial}/authorities.jsonld", "auth": "mtls_or_msa_token"},
                },
            }
        )
        qr_items.append(
            {"gtin14": gtin14, "serial": serial, "category": category, "model": rec["model_name"], "uri": canonical_uri, "svg": svg}
        )

    gaps_list = sorted(unique_gaps.values(), key=lambda g: g["ruleId"])
    files["resolver-routes.json"] = (
        json.dumps(
            {
                "schema": "voltpass-resolver-routes/v1",
                "specVersion": RULES_CATALOG["specVersion"],
                "unitCount": len(data_rows),
                "routes": routes,
                "meta": VOLTPASS_META,
            },
            indent=2,
        )
        + "\n"
    )
    files["qr-labels.html"] = _build_qr_labels_html(qr_items)
    files["supplier-gap-request.csv"] = _build_supplier_gap_csv(gaps_list)
    files["supplier-gap-request.md"] = _build_supplier_gap_md(gaps_list, f"Batch ({len(data_rows)} serialized units)")

    checksums = {name: sha256_hex(content.encode("utf-8")) for name, content in files.items()}
    assert last_val is not None
    files["readiness-summary.html"] = _build_readiness_summary_html(
        f"Batch ({len(data_rows)} serialized units)", last_val, 0, checksums
    )
    checksums["readiness-summary.html"] = sha256_hex(files["readiness-summary.html"].encode("utf-8"))

    return {
        "unitCount": len(data_rows),
        "files": files,
        "checksums": checksums,
        "zip": _build_zip(files),
        "summary": {
            "unitCount": len(data_rows),
            "avgScore": int(score_sum / len(data_rows) + 0.5),
            "totalGaps": len(gaps_list),
            "meta": VOLTPASS_META,
        },
    }
