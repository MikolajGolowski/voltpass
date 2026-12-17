"""VoltPass — Deterministic EU Battery Passport (Reg. 2023/1542 & DIN DKE SPEC 99100:2025-02) toolkit."""

__version__ = "1.0.0"

from .compiler import compile_batch_csv, compile_split_tier_passport
from .gs1 import build_gs1_digital_link, compute_gtin14_check_digit, validate_gs1_digital_link, validate_gtin14
from .license import DEFAULT_VOLTPASS_PUBLIC_KEY_B64, ed25519_verify, verify_license
from .qr import encode_qr_matrix, render_qr_svg
from .validator import (
    RULES_CATALOG,
    audit_annex_xiii_tiers,
    classify_battery_scope,
    format_sarif,
    generate_passport_skeleton,
    validate_battery_passport,
)

__all__ = [
    "__version__",
    "RULES_CATALOG",
    "DEFAULT_VOLTPASS_PUBLIC_KEY_B64",
    "classify_battery_scope",
    "audit_annex_xiii_tiers",
    "validate_battery_passport",
    "generate_passport_skeleton",
    "format_sarif",
    "compute_gtin14_check_digit",
    "validate_gtin14",
    "build_gs1_digital_link",
    "validate_gs1_digital_link",
    "encode_qr_matrix",
    "render_qr_svg",
    "ed25519_verify",
    "verify_license",
    "compile_split_tier_passport",
    "compile_batch_csv",
]
