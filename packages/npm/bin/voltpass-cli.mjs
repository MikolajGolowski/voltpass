#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import {
  classifyBatteryScope,
  compileBatchCsv,
  compileSplitTierPassport,
  formatSarif,
  generatePassportSkeleton,
  validateBatteryPassport,
  validateGs1DigitalLink,
  verifyLicense,
} from "../dist/index.mjs";

const HELP_TEXT = `voltpass-cli 1.0.0 — EU Battery Passport (Reg. 2023/1542 & DIN DKE SPEC 99100:2025-02) CLI

Usage:
  voltpass-cli validate <file.json> [--category AUTO|EV|LMT|INDUSTRIAL_GT_2KWH|INDUSTRIAL_LE_2KWH|SLI|PORTABLE]
                             [--tier public|legitimate_interest|authorities]
                             [--format text|json|sarif] [--min-score 0-100] [--fail-on-leak]
  voltpass-cli classify --category <EV|LMT|INDUSTRIAL|SLI|PORTABLE> [--capacity-kwh <number>]
  voltpass-cli gs1 <https-gs1-digital-link-uri> [--svg <out.svg>]
  voltpass-cli skeleton --category <EV|LMT|INDUSTRIAL_GT_2KWH> [--tier all|public|legitimate_interest|authorities] [--out <file.jsonld>]
  voltpass-cli compile <file.json> --out <dir-or-zip> --license <VPASS1...> [--resolver-base <https-url>]
  voltpass-cli batch <units.csv> --out <dir-or-zip> --license <VPASS1...> [--template <base.json>] [--resolver-base <https-url>]

License:
  Free commands (validate, classify, gs1, skeleton): MIT license, unlimited local use, zero network calls.
  Pro commands (compile, batch up to 10,000 rows): offline Ed25519 verification via --license or VOLTPASS_LICENSE_KEY.
  Get a $39 one-time Pro License Key: https://voltpass.techrelis.com/#pricing

Notice:
  VoltPass runs 100% deterministic schema validation, GTIN-14 check-digit math, and JSON-LD serialization
  (zero generative AI; EU AI Act Art. 50). Outputs are a technical engineering aid only, not legal advice
  under German RDG § 2 and not an official EU DPP Registry or Notified Body conformity assessment.
  Operator: techrelis Sp. z o.o. | Support: mikolaj@techrelis.com | https://voltpass.techrelis.com`;

function parseArgs(argv) {
  const pos = [];
  const flags = {};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a.startsWith("--")) {
      const key = a.slice(2);
      const next = argv[i + 1];
      if (next && !next.startsWith("--")) {
        flags[key] = next;
        i++;
      } else {
        flags[key] = true;
      }
    } else if (a === "-h") {
      flags.help = true;
    } else {
      pos.push(a);
    }
  }
  return { pos, flags };
}

function writeBundleOutput(outPath, files, zipBytes) {
  if (outPath.toLowerCase().endsWith(".zip")) {
    fs.mkdirSync(path.dirname(path.resolve(outPath)), { recursive: true });
    fs.writeFileSync(outPath, zipBytes);
  } else {
    for (const [rel, content] of Object.entries(files)) {
      const full = path.join(outPath, rel);
      fs.mkdirSync(path.dirname(full), { recursive: true });
      fs.writeFileSync(full, content, "utf8");
    }
  }
}

function formatTextReport(res) {
  const lines = [
    "VoltPass 1.0.0 — Reg. (EU) 2023/1542 & DIN DKE SPEC 99100:2025-02",
    `Category: ${res.category} | Tier: ${res.exposureTier} | Scope: ${res.scope}`,
    `Readiness Score: ${res.readinessScore}/100 [${res.status}] (${res.mandatoryPassed}/${res.mandatoryTotal} mandatory attributes passed)`,
    `GS1 Digital Link: ${res.gs1.valid ? "PASS" : "FAIL"} | GTIN-14: ${res.gs1.gtin14 ?? "N/A"} (${res.gs1.mod10Valid ? "Mod-10 valid" : "Mod-10 invalid"}) | Serial: ${res.gs1.serial ?? "N/A"}`,
    "",
    "Annex XIII Leakage Audit:",
  ];
  if (res.leaks.length === 0) {
    lines.push(`  [PASS] 0 Annex XIII leakage flags in ${res.exposureTier} tier.`);
  } else {
    for (const l of res.leaks) {
      lines.push(`  [${l.severity}] ${l.path} -> Required tier: ${l.requiredTier} (${l.citation})`);
    }
  }
  lines.push("", "7-Cluster Readiness:");
  for (const c of res.clusters) {
    lines.push(`  ${c.name.padEnd(46)} ${`${c.passed}/${c.total}`.padStart(5)}  ${c.status}`);
  }
  return lines.join("\n");
}

async function main() {
  const { pos, flags } = parseArgs(process.argv.slice(2));
  const cmd = pos[0];
  if (!cmd || flags.help || cmd === "help") {
    console.log(HELP_TEXT);
    process.exit(0);
  }

  if (cmd === "validate") {
    const file = pos[1];
    if (!file) {
      console.error("Error: validate requires <file.json>.");
      process.exit(2);
    }
    const raw = JSON.parse(fs.readFileSync(file, "utf8"));
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
      console.error("Error: payload root must be a JSON object.");
      process.exit(2);
    }
    const fmt = String(flags.format || "text").toLowerCase();
    const res = validateBatteryPassport(raw, {
      category: flags.category ? String(flags.category) : "AUTO",
      exposureTier: flags.tier ? String(flags.tier) : "public",
      includeSvg: false,
    });
    if (fmt === "json") console.log(JSON.stringify(res, null, 2));
    else if (fmt === "sarif") console.log(JSON.stringify(formatSarif(res, path.basename(file)), null, 2));
    else console.log(formatTextReport(res));

    const minScore = Number(flags["min-score"] || 0);
    const failOnLeak = Boolean(flags["fail-on-leak"]);
    const failed = res.readinessScore < minScore || (failOnLeak && res.leaks.length > 0);
    process.exit(failed ? 1 : 0);
  }

  if (cmd === "classify") {
    const cat = String(flags.category || pos[1] || "");
    if (!cat) {
      console.error("Error: classify requires --category <EV|LMT|INDUSTRIAL|SLI|PORTABLE>.");
      process.exit(2);
    }
    const cap = flags["capacity-kwh"] !== undefined ? Number(flags["capacity-kwh"]) : null;
    console.log(JSON.stringify(classifyBatteryScope(cat, cap, true), null, 2));
    process.exit(0);
  }

  if (cmd === "gs1") {
    const uri = pos[1];
    if (!uri) {
      console.error("Error: gs1 requires <https-gs1-digital-link-uri>.");
      process.exit(2);
    }
    const res = validateGs1DigitalLink(uri, Boolean(flags.svg));
    if (flags.svg && res.svg) {
      const svgPath = String(flags.svg);
      fs.mkdirSync(path.dirname(path.resolve(svgPath)), { recursive: true });
      fs.writeFileSync(svgPath, res.svg + "\n", "utf8");
    }
    const { svg: _omit, ...printable } = res;
    console.log(JSON.stringify(printable, null, 2));
    process.exit(res.valid ? 0 : 1);
  }

  if (cmd === "skeleton") {
    const cat = String(flags.category || "LMT");
    const tier = String(flags.tier || "all");
    const doc = generatePassportSkeleton(cat, tier);
    const json = JSON.stringify(doc, null, 2) + "\n";
    if (flags.out) {
      fs.mkdirSync(path.dirname(path.resolve(String(flags.out))), { recursive: true });
      fs.writeFileSync(String(flags.out), json, "utf8");
    } else {
      process.stdout.write(json);
    }
    process.exit(0);
  }

  if (cmd === "compile" || cmd === "batch") {
    const inputPath = pos[1];
    const outPath = flags.out ? String(flags.out) : "";
    const licenseKey = String(flags.license || process.env.VOLTPASS_LICENSE_KEY || "");
    const pubKey = process.env.VOLTPASS_PUBLIC_KEY_B64 || undefined;
    if (!inputPath || !outPath) {
      console.error(`Error: ${cmd} requires <input-file> and --out <dir-or-zip>.`);
      process.exit(2);
    }
    const check = await verifyLicense(licenseKey, pubKey);
    if (!check.valid) {
      console.error(`License verification failed: ${check.error}`);
      console.error("Get a $39 one-time Pro License Key: https://voltpass.techrelis.com/#pricing");
      process.exit(1);
    }
    if (cmd === "compile") {
      const payload = JSON.parse(fs.readFileSync(inputPath, "utf8"));
      const bundle = await compileSplitTierPassport(payload, {
        resolverBaseUrl: flags["resolver-base"] ? String(flags["resolver-base"]) : undefined,
      });
      writeBundleOutput(outPath, bundle.files, bundle.zip);
      console.log(
        `Compiled ${Object.keys(bundle.files).length} files to ${outPath} (order ${check.payload.oid}, score ${bundle.validation.readinessScore}/100).`
      );
      process.exit(0);
    } else {
      const csvText = fs.readFileSync(inputPath, "utf8");
      const template = flags.template ? JSON.parse(fs.readFileSync(String(flags.template), "utf8")) : null;
      const batch = await compileBatchCsv(csvText, {
        maxRows: 10000,
        template,
        resolverBaseUrl: flags["resolver-base"] ? String(flags["resolver-base"]) : undefined,
      });
      writeBundleOutput(outPath, batch.files, batch.zip);
      console.log(
        `Batch-compiled ${batch.unitCount} serialized units (${Object.keys(batch.files).length} files) to ${outPath} (order ${check.payload.oid}).`
      );
      process.exit(0);
    }
  }

  console.error(`Unknown command: ${cmd}. Run voltpass-cli --help.`);
  process.exit(2);
}

main().catch((err) => {
  console.error(`Error: ${err instanceof Error ? err.message : String(err)}`);
  process.exit(1);
});
