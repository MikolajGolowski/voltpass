"""DIN DKE SPEC 99100:2025-02 validator, scope classifier, Annex XIII auditor, and SARIF exporter."""

import copy
import json
import math
import pathlib
import re
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from .gs1 import validate_gs1_digital_link

_RULES_PATH = pathlib.Path(__file__).resolve().parent / "din-99100-rules.json"
with _RULES_PATH.open("r", encoding="utf-8") as _f:
    RULES_CATALOG: Dict[str, Any] = json.load(_f)

TIER_RANK = {"public": 1, "legitimate_interest": 2, "authorities": 3}

VOLTPASS_META: Dict[str, Any] = {
    "specVersion": "DIN DKE SPEC 99100:2025-02",
    "deterministic": True,
    "aiDisclosure": "100% deterministic rule check (zero generative AI; EU AI Act Art. 50).",
    "disclaimer": (
        "Technical engineering validator aligned with Reg. (EU) 2023/1542 Annex XIII and "
        "DIN DKE SPEC 99100:2025-02. Not legal advice (German RDG § 2), not an official EU DPP "
        "Registry, and not a Notified Body conformity assessment."
    ),
    "operator": "techrelis Sp. z o.o. (mikolaj@techrelis.com)",
}

SURFACE6_BANNER = (
    "TECHNICAL PRE-FLIGHT RECORD ONLY — Generated deterministically by VoltPass "
    "(techrelis Sp. z o.o., https://voltpass.techrelis.com, mikolaj@techrelis.com) against "
    "DIN DKE SPEC 99100:2025-02 and Reg. (EU) 2023/1542 Annex XIII. Zero generative AI "
    "(EU AI Act Art. 50). Not legal advice under German RDG § 2, not an official EU DPP "
    "Registry submission, and not a Notified Body conformity assessment."
)

_DATE_RE = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")


def _round_half_up(num: int, den: int) -> int:
    return int((num * 100.0) / den + 0.5)


def normalize_exposure_tier(raw: Optional[str]) -> str:
    s = (raw or "public").strip().lower().replace("-", "_")
    if s in ("legitimate_interest", "part2", "part_2"):
        return "legitimate_interest"
    if s in ("authorities", "part3", "part_3", "parts_3_4"):
        return "authorities"
    return "public"


def normalize_category(raw: Optional[str], capacity_kwh: Optional[float] = None) -> str:
    s = re.sub(r"[\s-]+", "_", (raw or "").strip().upper())
    if s in ("EV", "ELECTRIC_VEHICLE"):
        return "EV"
    if s in ("LMT", "EBIKE", "LIGHT_MEANS_OF_TRANSPORT"):
        return "LMT"
    if s in ("INDUSTRIAL_GT_2KWH", "INDUSTRIAL_>_2_KWH", "BESS"):
        return "INDUSTRIAL_GT_2KWH"
    if s in ("INDUSTRIAL_LE_2KWH", "INDUSTRIAL_<=_2_KWH"):
        return "INDUSTRIAL_LE_2KWH"
    if s == "INDUSTRIAL":
        if capacity_kwh is not None and math.isfinite(capacity_kwh) and capacity_kwh <= 2:
            return "INDUSTRIAL_LE_2KWH"
        return "INDUSTRIAL_GT_2KWH"
    if s == "SLI":
        return "SLI"
    if s == "PORTABLE":
        return "PORTABLE"
    return "EV"


def classify_battery_scope(
    category_input: str,
    capacity_kwh: Optional[float] = None,
    placed_on_eu_market: bool = True,
) -> Dict[str, Any]:
    cap = float(capacity_kwh) if capacity_kwh is not None and math.isfinite(capacity_kwh) else None
    category = normalize_category(category_input, cap)
    if not placed_on_eu_market:
        return {
            "category": category,
            "capacityKwh": cap,
            "placedOnEuMarket": False,
            "scope": "OUT OF ART. 77 SCOPE",
            "passportRequired": False,
            "qrRequired": False,
            "deadline": RULES_CATALOG["deadline"],
            "citation": "Reg. (EU) 2023/1542 Art. 1(3) — applies only to batteries placed on or put into service in the EU market.",
        }
    needs_passport = category in ("EV", "LMT", "INDUSTRIAL_GT_2KWH")
    scope = "ART. 77 PASSPORT + ART. 13 QR" if needs_passport else "ART. 13 QR ONLY"
    citation = (
        "Reg. (EU) 2023/1542 Art. 77(1) (Digital Battery Passport) & Art. 13(6) (permanent QR code), mandatory from 18 February 2027."
        if needs_passport
        else "Reg. (EU) 2023/1542 Art. 13(6) (permanent QR code) from 18 February 2027; exempt from Art. 77 Digital Battery Passport."
    )
    return {
        "category": category,
        "capacityKwh": cap,
        "placedOnEuMarket": True,
        "scope": scope,
        "passportRequired": needs_passport,
        "qrRequired": True,
        "deadline": RULES_CATALOG["deadline"],
        "citation": citation,
    }


def get_by_path(obj: Any, path: str) -> Any:
    if not isinstance(obj, dict):
        return None
    cur: Any = obj
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def set_by_path(target: Dict[str, Any], path: str, value: Any) -> None:
    parts = path.split(".")
    cur = target
    for key in parts[:-1]:
        if key not in cur or not isinstance(cur[key], dict):
            cur[key] = {}
        cur = cur[key]
    cur[parts[-1]] = value


def _is_present(val: Any) -> bool:
    if val is None:
        return False
    if isinstance(val, str):
        return len(val.strip()) > 0
    if isinstance(val, list):
        return len(val) > 0
    return True


def _check_attribute_value(rule: Dict[str, Any], val: Any) -> Optional[str]:
    if not _is_present(val):
        return "Missing required attribute."
    rtype = rule["type"]
    if rtype == "string":
        return None if isinstance(val, str) and val.strip() else "Expected non-empty string."
    if rtype == "boolean":
        return None if isinstance(val, bool) else "Expected boolean (true/false)."
    if rtype == "number":
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
            return "Expected finite number."
        if "min" in rule and val < rule["min"]:
            return f"Value {val} below minimum {rule['min']}."
        if "max" in rule and val > rule["max"]:
            return f"Value {val} exceeds maximum {rule['max']}."
        return None
    if rtype == "enum":
        allowed = rule.get("enum", [])
        if not isinstance(val, str):
            return f"Expected one of: {', '.join(allowed)}."
        if val.strip().upper() not in [x.upper() for x in allowed]:
            return f'Value "{val}" not in allowed set [{", ".join(allowed)}].'
        return None
    if rtype == "date":
        return None if isinstance(val, str) and _DATE_RE.match(val.strip()) else "Expected ISO date YYYY-MM or YYYY-MM-DD."
    if rtype == "url":
        if not isinstance(val, str):
            return "Expected HTTPS URL string."
        p = urlparse(val.strip())
        return None if p.scheme in ("https", "http") and p.netloc else "Expected http(s) URL."
    if rtype == "gs1_uri":
        if not isinstance(val, str):
            return "Expected GS1 Digital Link URI string."
        gs1 = validate_gs1_digital_link(val, include_svg=False)
        return None if gs1["valid"] else (gs1["errors"][0] if gs1["errors"] else "Invalid GS1 Digital Link URI.")
    if rtype == "array":
        return None if isinstance(val, list) and len(val) > 0 else "Expected non-empty array."
    if rtype == "object":
        return None if isinstance(val, dict) else "Expected JSON object."
    return None


def audit_annex_xiii_tiers(payload: Dict[str, Any], exposure_tier: str = "public") -> List[Dict[str, Any]]:
    max_rank = TIER_RANK[normalize_exposure_tier(exposure_tier)]
    leaks: List[Dict[str, Any]] = []
    for rule in RULES_CATALOG["attributes"]:
        if TIER_RANK[rule["tier"]] > max_rank:
            val = get_by_path(payload, rule["path"])
            if _is_present(val):
                leaks.append(
                    {
                        "severity": "LEAK-P3" if rule["tier"] == "authorities" else "LEAK-P2",
                        "ruleId": rule["id"],
                        "cluster": rule["cluster"],
                        "path": rule["path"],
                        "label": rule["label"],
                        "requiredTier": rule["tier"],
                        "citation": rule["citation"],
                    }
                )
    leaks.sort(key=lambda x: (0 if x["severity"] == "LEAK-P3" else 1, x["ruleId"]))
    return leaks


def validate_battery_passport(
    payload: Dict[str, Any],
    category: Optional[str] = "AUTO",
    exposure_tier: Optional[str] = "public",
    include_svg: bool = True,
) -> Dict[str, Any]:
    raw_energy = get_by_path(payload, "performance.ratedEnergyKwh")
    cap_kwh = (
        float(raw_energy)
        if not isinstance(raw_energy, bool) and isinstance(raw_energy, (int, float)) and math.isfinite(raw_energy)
        else None
    )
    cat_opt = (category or "AUTO").strip().upper()
    detected_raw = str(get_by_path(payload, "batteryCategory") or "EV") if cat_opt in ("", "AUTO") else cat_opt
    scope_info = classify_battery_scope(detected_raw, cap_kwh, True)
    norm_cat = scope_info["category"]
    norm_tier = normalize_exposure_tier(exposure_tier)
    max_rank = TIER_RANK[norm_tier]

    leaks = audit_annex_xiii_tiers(payload, norm_tier)

    gs1_raw = get_by_path(payload, "gs1DigitalLink")
    if not isinstance(gs1_raw, str):
        bid = get_by_path(payload, "batteryIdentifier")
        gs1_raw = bid if isinstance(bid, str) else None
    gs1 = validate_gs1_digital_link(gs1_raw, include_svg=include_svg)

    clusters: List[Dict[str, Any]] = []
    all_gaps: List[Dict[str, Any]] = []
    mandatory_passed = 0
    mandatory_total = 0

    for cluster in RULES_CATALOG["clusters"]:
        c_rules = [
            r
            for r in RULES_CATALOG["attributes"]
            if r["cluster"] == cluster["id"]
            and TIER_RANK[r["tier"]] <= max_rank
            and norm_cat in r["mandatoryFor"]
        ]
        passed = 0
        gaps: List[Dict[str, Any]] = []
        for rule in c_rules:
            err = _check_attribute_value(rule, get_by_path(payload, rule["path"]))
            if err is None:
                passed += 1
            else:
                gap = {
                    "ruleId": rule["id"],
                    "cluster": cluster["id"],
                    "path": rule["path"],
                    "label": rule["label"],
                    "tier": rule["tier"],
                    "expectedType": rule["type"],
                    "unit": rule.get("unit"),
                    "reason": err,
                    "citation": rule["citation"],
                }
                gaps.append(gap)
                all_gaps.append(gap)
        total = len(c_rules)
        mandatory_passed += passed
        mandatory_total += total
        if total == 0 or passed == total:
            c_status = "PASS"
        elif passed == 0 or passed * 2 < total:
            c_status = "FAIL"
        else:
            c_status = "PARTIAL"
        clusters.append(
            {
                "id": cluster["id"],
                "key": cluster["key"],
                "name": cluster["name"],
                "passed": passed,
                "total": total,
                "status": c_status,
                "gaps": gaps,
            }
        )

    score = 100 if mandatory_total == 0 else _round_half_up(mandatory_passed, mandatory_total)
    has_p3 = any(l["severity"] == "LEAK-P3" for l in leaks)
    if score == 100 and len(leaks) == 0 and gs1["valid"]:
        status = "PASS"
    elif score < 50 or has_p3:
        status = "FAIL"
    else:
        status = "PARTIAL"

    return {
        "readinessScore": score,
        "status": status,
        "category": norm_cat,
        "exposureTier": norm_tier,
        "scope": scope_info["scope"],
        "deadline": RULES_CATALOG["deadline"],
        "mandatoryPassed": mandatory_passed,
        "mandatoryTotal": mandatory_total,
        "leaks": leaks,
        "clusters": clusters,
        "gaps": all_gaps,
        "gs1": gs1,
        "meta": VOLTPASS_META,
    }


def generate_passport_skeleton(category_input: str, tier_input: str = "all") -> Dict[str, Any]:
    category = normalize_category(category_input)
    t = tier_input.strip().lower()
    out: Dict[str, Any] = {
        "@context": [
            "https://w3id.org/battery-passport/v1",
            "https://voltpass.techrelis.com/ns/din-99100-2025.jsonld",
        ],
        "@type": "BatteryPassport",
    }
    for rule in RULES_CATALOG["attributes"]:
        if category not in rule["mandatoryFor"]:
            continue
        if t != "all" and rule["tier"] != normalize_exposure_tier(t):
            continue
        val = category if rule["path"] == "batteryCategory" else copy.deepcopy(rule["example"])
        set_by_path(out, rule["path"], val)
    return out


def format_sarif(result: Dict[str, Any], artifact_uri: str = "passport.json") -> Dict[str, Any]:
    rules_map: Dict[str, Dict[str, Any]] = {}
    results: List[Dict[str, Any]] = []

    for leak in result["leaks"]:
        rules_map[leak["severity"]] = {
            "id": leak["severity"],
            "name": f"AnnexXiiiLeak_{leak['severity']}",
            "shortDescription": {
                "text": f"Annex XIII {leak['requiredTier']} attribute exposed in {result['exposureTier']} payload."
            },
        }
        results.append(
            {
                "ruleId": leak["severity"],
                "level": "error",
                "message": {
                    "text": f"[{leak['severity']}] {leak['path']} requires tier \"{leak['requiredTier']}\" ({leak['citation']})."
                },
                "locations": [{"physicalLocation": {"artifactLocation": {"uri": artifact_uri}}}],
            }
        )

    for gap in result["gaps"]:
        rules_map[gap["ruleId"]] = {
            "id": gap["ruleId"],
            "name": gap["path"],
            "shortDescription": {"text": f"{gap['label']} ({gap['citation']})"},
        }
        results.append(
            {
                "ruleId": gap["ruleId"],
                "level": "warning",
                "message": {"text": f"{gap['path']}: {gap['reason']} ({gap['citation']})"},
                "locations": [{"physicalLocation": {"artifactLocation": {"uri": artifact_uri}}}],
            }
        )

    if not result["gs1"]["valid"]:
        rules_map["GS1-18975"] = {
            "id": "GS1-18975",
            "name": "Gs1DigitalLinkValidation",
            "shortDescription": {"text": "ISO/IEC 18975 GS1 Digital Link & GTIN-14 Mod-10 validation"},
        }
        for err in result["gs1"]["errors"]:
            results.append(
                {
                    "ruleId": "GS1-18975",
                    "level": "error",
                    "message": {"text": f"GS1 Digital Link error: {err}"},
                    "locations": [{"physicalLocation": {"artifactLocation": {"uri": artifact_uri}}}],
                }
            )

    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "VoltPass",
                        "version": "1.0.0",
                        "informationUri": "https://voltpass.techrelis.com",
                        "rules": list(rules_map.values()),
                    }
                },
                "results": results,
            }
        ],
    }
