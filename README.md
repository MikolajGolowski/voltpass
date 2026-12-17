# VoltPass — EU Battery Passport Validator, GS1 QR & JSON-LD CLI

Validate EU Battery Passport JSON-LD against Regulation (EU) 2023/1542 and DIN DKE SPEC 99100:2025-02. Audit Annex XIII 3-tier access leaks, verify GS1 Digital Link QR codes, and export SARIF 2.1.0 locally with zero network calls.

- **Free Web Workbench:** https://voltpass.techrelis.com/?utm_source=github&utm_campaign=exp7-gh-repo
- **PyPI Package:** https://pypi.org/project/voltpass/
- **npm Package:** https://www.npmjs.com/package/voltpass-cli
- **OpenAPI 3.1 Spec:** https://voltpass.techrelis.com/openapi.json
- **Remote MCP Server (Streamable HTTP):** `https://voltpass.techrelis.com/mcp`

## Install and Run in 10 Seconds

### Python (PyPI — pure stdlib, zero dependencies)

```bash
pip install voltpass
voltpass validate fixtures/lmt-ebike-48v.jsonld --tier public
voltpass gs1 "https://id.example.eu/01/04260999990010/21/EBIKE-001" --svg ./qr.svg
```

### Node.js (npm — zero native dependencies)

```bash
npx voltpass-cli validate fixtures/lmt-ebike-48v.jsonld --tier public --format sarif
npx voltpass-cli classify --category INDUSTRIAL --capacity-kwh 10.2
```

### Remote MCP (Claude, Cursor, VS Code, Windsurf)

Add the Streamable HTTP endpoint to your MCP client config (50 free calls/day, no account required):

```json
{
  "mcpServers": {
    "voltpass": {
      "type": "http",
      "url": "https://voltpass.techrelis.com/mcp"
    }
  }
}
```

## What VoltPass Checks

1. **DIN DKE SPEC 99100:2025-02 Coverage:** 90 attributes across all 7 battery passport clusters (general info, labels, carbon footprint, due diligence, materials, circularity, performance).
2. **Annex XIII Access-Tier Leakage:** Flags Part 2 (legitimate interest) and Parts 3–4 (authorities) fields exposed in a public payload (`LEAK-P2`, `LEAK-P3`).
3. **GS1 Digital Link & QR (Art. 13):** Parses ISO/IEC 18975 URIs, verifies GTIN-14 Mod-10 check digits, and emits ISO/IEC 18004 vector SVG QR codes.
4. **Feb 18, 2027 Scope Classifier (Art. 77):** Checks EV, LMT, Industrial (`> 2 kWh` vs `<= 2 kWh`), SLI, and Portable rules.
5. **CI Gate Output:** Emits text, JSON, or SARIF 2.1.0 with `--min-score` and `--fail-on-leak`.

## Repository Layout

- `spec/din-99100-rules.json` — Shared 90-attribute DIN DKE SPEC 99100:2025-02 rule catalog.
- `packages/pypi/` — Pure Python `voltpass` CLI (`pip install voltpass`).
- `packages/npm/` — Zero-dependency Node.js `voltpass-cli` (`npx voltpass-cli`).
- `fixtures/` — Sample LMT e-bike, Industrial BESS (`10.2 kWh`), EV (`82 kWh`), and batch CSV fixtures.
- `server.json` — Official MCP Registry descriptor (`com.techrelis.voltpass/eu-battery-passport`).

## Free Core vs Optional Pro Pack

The validator, scope classifier, Annex XIII leak auditor, GS1 QR checker, skeleton generator, and SARIF output are MIT-licensed and free forever.

Need batch production exports? An optional **$39 one-time** Ed25519 Pro License & Credit Pack adds:

- Offline `compile` (7-file Annex XIII split-tier ZIP: `public.jsonld`, `legitimate-interest.jsonld`, `authorities.jsonld`, `resolver-routes.json`, SVG QR sheet, supplier gap CSV/MD).
- Offline `batch` CSV-to-JSON-LD and printable A4 QR sheets for up to 10,000 serialized battery packs per run.
- 10,000 non-expiring hosted API and Remote MCP credits on `techrelis edge`.

Details and one-time checkout (no subscription): https://voltpass.techrelis.com/?utm_source=github&utm_campaign=exp7-gh-repo#pricing

## Legal and Technical Scope

VoltPass runs rule-based schema validation, GTIN-14 check-digit math, and JSON-LD serialization. No AI model alters validation or schema outputs (EU AI Act Art. 50). It is a technical software tool, not legal advice under § 2 of the German Legal Services Act (RDG), not an official EU Digital Product Passport Registry, and not a Notified Body conformity assessment.

Operated by **techrelis Sp. z o.o.**, ul. Wincentego Pola 10/7, 38-200 Jasło, Poland (KRS: `0001170930` · NIP: `6852359083` · REGON: `541619338`). Support & legal inquiries: `mikolaj@techrelis.com`.
