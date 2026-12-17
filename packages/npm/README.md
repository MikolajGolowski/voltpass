# voltpass-cli

Deterministic EU Battery Passport validator, Annex XIII 3-tier leakage auditor, GS1 Digital Link (ISO/IEC 18975) QR checker, and split-tier JSON-LD compiler aligned with Regulation (EU) 2023/1542 and DIN DKE SPEC 99100:2025-02.

Zero native dependencies. Uses the exact same `din-99100-rules.json` rule catalog as the VoltPass hosted API, Remote MCP server, and Python `voltpass` package. Runs 100% locally with zero payload upload.

## Quick Start

```bash
npx voltpass-cli validate ebike-pack.json --tier public
```

Example output:

```text
VoltPass 1.0.0 — Reg. (EU) 2023/1542 & DIN DKE SPEC 99100:2025-02
Category: LMT | Tier: public | Scope: ART. 77 PASSPORT + ART. 13 QR
Readiness Score: 64/100 [PARTIAL] (37/58 mandatory attributes passed)
GS1 Digital Link: PASS | GTIN-14: 04260999990010 (Mod-10 valid) | Serial: EBIKE-2027-001

Annex XIII Leakage Audit:
  [LEAK-P2] circularity.dismantlingManualUrl -> Required tier: legitimate_interest (Annex XIII Part 2)

7-Cluster Readiness:
  1. General Battery & Manufacturer Information   12/12  PASS
  2. Labels, Symbols & Conformity Declarations     6/8   PARTIAL
  3. Carbon Footprint                              1/7   FAIL
  4. Supply Chain Due Diligence                    3/4   PARTIAL
  5. Battery Materials & Composition               5/7   PARTIAL
  6. Circularity & Resource Efficiency             4/10  FAIL
  7. Performance & Durability                      6/10  PARTIAL

Exit code: 0
```

## Free Commands (MIT License — Offline Forever)

### `voltpass-cli validate <file.json>`

Validates a JSON or JSON-LD battery passport across all 7 DIN DKE SPEC 99100:2025-02 clusters, checks Annex XIII 3-tier leakage, and verifies GS1 Digital Link syntax.

```bash
npx voltpass-cli validate pack.json --tier public --format sarif --min-score 80 --fail-on-leak
```

| Flag | Default | Description |
|---|---|---|
| `--category` | `AUTO` | `AUTO`, `EV`, `LMT`, `INDUSTRIAL_GT_2KWH`, `INDUSTRIAL_LE_2KWH`, `SLI`, `PORTABLE` |
| `--tier` | `public` | Intended tier: `public` (Part 1), `legitimate_interest` (Part 2), `authorities` (Parts 3–4) |
| `--format` | `text` | Output format: `text`, `json`, or `sarif` (SARIF 2.1.0 for GitHub Code Scanning) |
| `--min-score` | `0` | Exit with code `1` if readiness score is below threshold |
| `--fail-on-leak` | `false` | Exit with code `1` if any `LEAK-P2` or `LEAK-P3` violation is detected |

### `voltpass-cli classify`

```bash
npx voltpass-cli classify --category INDUSTRIAL --capacity-kwh 10.2
```

### `voltpass-cli gs1 <uri>`

```bash
npx voltpass-cli gs1 "https://id.example.eu/01/04260999990010/21/EBIKE-001" --svg ./qr.svg
```

### `voltpass-cli skeleton`

```bash
npx voltpass-cli skeleton --category LMT --out ./lmt-skeleton.jsonld
```

## Pro Offline Commands ($39 One-Time Key — Zero Phone-Home)

Pass your Ed25519 Pro License Key via `--license` or the `VOLTPASS_LICENSE_KEY` environment variable. Node Web Crypto verifies the Ed25519 signature locally with zero network calls and zero hosted credits spent.

### `voltpass-cli compile <file.json>`

Splits a single authoring passport into `public.jsonld`, `legitimate-interest.jsonld`, and `authorities.jsonld`, plus `resolver-routes.json`, `qr/` + `qr-labels.html`, `supplier-gap-request.csv` / `.md`, and `readiness-summary.html`:

```bash
npx voltpass-cli compile pack.json --out ./voltpass-bundle.zip --license "$VOLTPASS_KEY"
```

### `voltpass-cli batch <units.csv>`

Batch-compiles up to 10,000 serialized battery units from UTF-8 CSV into split-tier JSON-LD files, GS1 Digital Link URIs, ISO/IEC 18004 SVG QR codes, and printable A4 label sheets (`qr-labels.html`):

```bash
npx voltpass-cli batch units.csv --out ./passports --license "$VOLTPASS_KEY"
```

Required CSV columns: `gtin14`, `serial_number`, `battery_category`, `manufacturer_id`, `model_name`, `rated_capacity_kwh`.

Get a $39 one-time Pro License & 10,000 Hosted API/MCP Credit Pack (no subscription): https://voltpass.techrelis.com/?utm_source=npm&utm_campaign=exp7-npm-cli#pricing

## Hosted Web Workbench, REST API & Remote MCP

- Web workbench & sample fixtures: https://voltpass.techrelis.com/?utm_source=npm&utm_campaign=exp7-npm-cli
- OpenAPI 3.1 specification: https://voltpass.techrelis.com/openapi.json
- Streamable HTTP Remote MCP endpoint: `https://voltpass.techrelis.com/mcp`
- Source repository: https://github.com/MikolajGolowski/voltpass

## Legal & Technical Scope Notice

VoltPass executes 100% deterministic schema validation, GTIN-14 check-digit math, and JSON-LD serialization. No generative AI model produces compliance scores or regulatory outputs (EU AI Act Art. 50). VoltPass is a technical engineering utility, not legal advice under the German Legal Services Act (RDG § 2), not an official EU Digital Product Passport Registry, and not a Notified Body conformity assessment.

Operated by **techrelis Sp. z o.o.**, ul. Wincentego Pola 10/7, 38-200 Jasło, Poland (KRS: 0001170930, NIP: 6852359083, REGON: 541619338). Support & legal inquiries: mikolaj@techrelis.com.
