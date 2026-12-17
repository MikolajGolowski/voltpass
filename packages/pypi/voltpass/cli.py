"""Command-line interface for voltpass (PyPI)."""

import json
import os
import pathlib
import sys
from typing import Dict, List, Optional, Tuple

from .compiler import compile_batch_csv, compile_split_tier_passport
from .gs1 import validate_gs1_digital_link
from .license import verify_license
from .validator import (
    classify_battery_scope,
    format_sarif,
    generate_passport_skeleton,
    validate_battery_passport,
)

HELP_TEXT = """voltpass 1.0.0 — EU Battery Passport (Reg. 2023/1542 & DIN DKE SPEC 99100:2025-02) CLI

Usage:
  voltpass validate <file.json> [--category AUTO|EV|LMT|INDUSTRIAL_GT_2KWH|INDUSTRIAL_LE_2KWH|SLI|PORTABLE]
                             [--tier public|legitimate_interest|authorities]
                             [--format text|json|sarif] [--min-score 0-100] [--fail-on-leak]
  voltpass classify --category <EV|LMT|INDUSTRIAL|SLI|PORTABLE> [--capacity-kwh <number>]
  voltpass gs1 <https-gs1-digital-link-uri> [--svg <out.svg>]
  voltpass skeleton --category <EV|LMT|INDUSTRIAL_GT_2KWH> [--tier all|public|legitimate_interest|authorities] [--out <file.jsonld>]
  voltpass compile <file.json> --out <dir-or-zip> --license <VPASS1...> [--resolver-base <https-url>]
  voltpass batch <units.csv> --out <dir-or-zip> --license <VPASS1...> [--template <base.json>] [--resolver-base <https-url>]

License:
  Free commands (validate, classify, gs1, skeleton): MIT license, unlimited local use, zero network calls.
  Pro commands (compile, batch up to 10,000 rows): offline Ed25519 verification via --license or VOLTPASS_LICENSE_KEY.
  Get a $39 one-time Pro License Key: https://voltpass.techrelis.com/#pricing

Notice:
  VoltPass runs 100% deterministic schema validation, GTIN-14 check-digit math, and JSON-LD serialization
  (zero generative AI; EU AI Act Art. 50). Outputs are a technical engineering aid only, not legal advice
  under German RDG § 2 and not an official EU DPP Registry or Notified Body conformity assessment.
  Operator: techrelis Sp. z o.o. | Support: mikolaj@techrelis.com | https://voltpass.techrelis.com"""


def _parse_args(argv: List[str]) -> Tuple[List[str], Dict[str, object]]:
    pos: List[str] = []
    flags: Dict[str, object] = {}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a.startswith("--"):
            key = a[2:]
            if i + 1 < len(argv) and not argv[i + 1].startswith("--"):
                flags[key] = argv[i + 1]
                i += 2
            else:
                flags[key] = True
                i += 1
        elif a == "-h":
            flags["help"] = True
            i += 1
        else:
            pos.append(a)
            i += 1
    return pos, flags


def _write_bundle(out_path: str, files: Dict[str, str], zip_bytes: bytes) -> None:
    p = pathlib.Path(out_path)
    if out_path.lower().endswith(".zip"):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(zip_bytes)
    else:
        for rel, content in files.items():
            full = p / rel
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(content, encoding="utf-8")


def _format_text(res: Dict[str, object]) -> str:
    gs1 = res["gs1"]  # type: ignore[index]
    leaks = res["leaks"]  # type: ignore[index]
    clusters = res["clusters"]  # type: ignore[index]
    lines = [
        "VoltPass 1.0.0 — Reg. (EU) 2023/1542 & DIN DKE SPEC 99100:2025-02",
        f"Category: {res['category']} | Tier: {res['exposureTier']} | Scope: {res['scope']}",
        f"Readiness Score: {res['readinessScore']}/100 [{res['status']}] ({res['mandatoryPassed']}/{res['mandatoryTotal']} mandatory attributes passed)",
        f"GS1 Digital Link: {'PASS' if gs1['valid'] else 'FAIL'} | GTIN-14: {gs1['gtin14'] or 'N/A'} ({'Mod-10 valid' if gs1['mod10Valid'] else 'Mod-10 invalid'}) | Serial: {gs1['serial'] or 'N/A'}",
        "",
        "Annex XIII Leakage Audit:",
    ]
    if not leaks:
        lines.append(f"  [PASS] 0 Annex XIII leakage flags in {res['exposureTier']} tier.")
    else:
        for l in leaks:
            lines.append(f"  [{l['severity']}] {l['path']} -> Required tier: {l['requiredTier']} ({l['citation']})")
    lines.extend(["", "7-Cluster Readiness:"])
    for c in clusters:
        ratio = f"{c['passed']}/{c['total']}"
        lines.append(f"  {c['name']:<46} {ratio:>5}  {c['status']}")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    pos, flags = _parse_args(sys.argv[1:] if argv is None else argv)
    cmd = pos[0] if pos else ""
    if not cmd or flags.get("help") or cmd == "help":
        print(HELP_TEXT)
        return 0

    if cmd == "validate":
        if len(pos) < 2:
            print("Error: validate requires <file.json>.", file=sys.stderr)
            return 2
        raw = json.loads(pathlib.Path(pos[1]).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            print("Error: payload root must be a JSON object.", file=sys.stderr)
            return 2
        fmt = str(flags.get("format", "text")).lower()
        res = validate_battery_passport(
            raw,
            category=str(flags.get("category", "AUTO")),
            exposure_tier=str(flags.get("tier", "public")),
            include_svg=False,
        )
        if fmt == "json":
            print(json.dumps(res, indent=2))
        elif fmt == "sarif":
            print(json.dumps(format_sarif(res, pathlib.Path(pos[1]).name), indent=2))
        else:
            print(_format_text(res))
        min_score = int(str(flags.get("min-score", "0")))
        fail_on_leak = bool(flags.get("fail-on-leak"))
        failed = res["readinessScore"] < min_score or (fail_on_leak and len(res["leaks"]) > 0)
        return 1 if failed else 0

    if cmd == "classify":
        cat = str(flags.get("category") or (pos[1] if len(pos) > 1 else ""))
        if not cat:
            print("Error: classify requires --category <EV|LMT|INDUSTRIAL|SLI|PORTABLE>.", file=sys.stderr)
            return 2
        cap = float(str(flags["capacity-kwh"])) if "capacity-kwh" in flags else None
        print(json.dumps(classify_battery_scope(cat, cap, True), indent=2))
        return 0

    if cmd == "gs1":
        if len(pos) < 2:
            print("Error: gs1 requires <https-gs1-digital-link-uri>.", file=sys.stderr)
            return 2
        want_svg = "svg" in flags
        res = validate_gs1_digital_link(pos[1], include_svg=want_svg)
        if want_svg and res.get("svg"):
            sp = pathlib.Path(str(flags["svg"]))
            sp.parent.mkdir(parents=True, exist_ok=True)
            sp.write_text(str(res["svg"]) + "\n", encoding="utf-8")
        printable = {k: v for k, v in res.items() if k != "svg"}
        print(json.dumps(printable, indent=2))
        return 0 if res["valid"] else 1

    if cmd == "skeleton":
        cat = str(flags.get("category", "LMT"))
        tier = str(flags.get("tier", "all"))
        out_json = json.dumps(generate_passport_skeleton(cat, tier), indent=2) + "\n"
        if "out" in flags:
            op = pathlib.Path(str(flags["out"]))
            op.parent.mkdir(parents=True, exist_ok=True)
            op.write_text(out_json, encoding="utf-8")
        else:
            sys.stdout.write(out_json)
        return 0

    if cmd in ("compile", "batch"):
        if len(pos) < 2 or "out" not in flags:
            print(f"Error: {cmd} requires <input-file> and --out <dir-or-zip>.", file=sys.stderr)
            return 2
        license_key = str(flags.get("license") or os.environ.get("VOLTPASS_LICENSE_KEY") or "")
        pub_key = os.environ.get("VOLTPASS_PUBLIC_KEY_B64") or None
        chk = verify_license(license_key, pub_key)
        if not chk["valid"]:
            print(f"License verification failed: {chk.get('error')}", file=sys.stderr)
            print("Get a $39 one-time Pro License Key: https://voltpass.techrelis.com/#pricing", file=sys.stderr)
            return 1
        out_path = str(flags["out"])
        resolver_base = str(flags["resolver-base"]) if "resolver-base" in flags else None
        if cmd == "compile":
            payload = json.loads(pathlib.Path(pos[1]).read_text(encoding="utf-8"))
            bundle = compile_split_tier_passport(payload, resolver_base_url=resolver_base)
            _write_bundle(out_path, bundle["files"], bundle["zip"])
            print(
                f"Compiled {len(bundle['files'])} files to {out_path} (order {chk['payload']['oid']}, score {bundle['validation']['readinessScore']}/100)."
            )
            return 0
        csv_text = pathlib.Path(pos[1]).read_text(encoding="utf-8")
        template = (
            json.loads(pathlib.Path(str(flags["template"])).read_text(encoding="utf-8"))
            if "template" in flags
            else None
        )
        batch = compile_batch_csv(
            csv_text,
            max_rows=10000,
            template=template,
            resolver_base_url=resolver_base or "https://id.example.eu",
        )
        _write_bundle(out_path, batch["files"], batch["zip"])
        print(
            f"Batch-compiled {batch['unitCount']} serialized units ({len(batch['files'])} files) to {out_path} (order {chk['payload']['oid']})."
        )
        return 0

    print(f"Unknown command: {cmd}. Run voltpass --help.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
