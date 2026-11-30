"""3-Tier Spokesperson & Jabatan Resolver (FR-03.3, SAD.md Section 3B).

Tier 1: Sheet `Statements` (already attached during Sprint 1 ingestion; never overwritten)
Tier 2: LLM extraction from `Content` (populated by Pass 1 when `Has_Statement == False`)
Tier 3: Mandatory default `"0"` (never blank/null) when neither Tier 1 nor Tier 2 has a speaker.
"""

from __future__ import annotations

import re

import pandas as pd

EMPTY_SPEAKER_MARKERS = frozenset(
    {"", "0", "-", "--", "none", "null", "n/a", "na", "tidak ada", "tidak ditemukan", "kosong"}
)

_PRESERVE_UPPER_TOKENS = frozenset(
    {"CEO", "CFO", "COO", "CTO", "CIO", "CMO", "VP", "EVP", "SVP", "SE", "SH", "MM", "MBA", "MH", "MT", "ST", "M.SI", "S.E.", "S.H.", "M.M.", "RI", "OJK", "BI", "BNI", "BRI", "BCA", "BTN", "BUMN", "DPR", "KPK"}
)


def _format_name_token(token: str) -> str:
    clean = token.strip()
    if not clean:
        return ""
    upper = clean.upper()
    if upper in _PRESERVE_UPPER_TOKENS or (len(clean) <= 3 and clean.isupper() and clean.isalpha()):
        return upper
    if "." in clean:
        # Handle titles/initials like Dr., Ir., H., Hj., Prof., M.Si.
        parts = clean.split(".")
        return ".".join(p[:1].upper() + p[1:].lower() if p else "" for p in parts)
    return clean[:1].upper() + clean[1:].lower()


def normalize_speaker_name(val: object) -> str:
    """Normalize a spokesperson name: trim, collapse whitespace, smart title-case."""
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    text = re.sub(r"\s+", " ", str(val)).strip(" ,;/|")
    if not text or text.lower() in EMPTY_SPEAKER_MARKERS:
        return ""
    # Normalize each whitespace token while preserving common acronyms & honorifics
    tokens = [_format_name_token(tok) for tok in text.split(" ") if tok.strip()]
    return " ".join(tokens)


def speaker_name_key(val: object) -> str:
    """Canonical case-insensitive lookup key for anti-duplicate Spokesperson grouping."""
    norm = normalize_speaker_name(val)
    if not norm:
        return ""
    # Remove punctuation differences (e.g. periods/commas) for strict identity matching
    return re.sub(r"[^\w\s]", "", norm).strip().lower()


def dedupe_speaker_names(val: object) -> str:
    """Deduplicate repeated names within a single cell (e.g. 'Budi Santoso, BUDI SANTOSO')."""
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    raw = str(val).strip()
    if not raw or raw.lower() in EMPTY_SPEAKER_MARKERS:
        return ""
    # Only split on ';' or '/' or '|' or ', ' when clearly separating multiple names (not academic titles like ', S.E.')
    parts = re.split(r"\s*[;/|]\s*", raw)
    if len(parts) == 1 and "," in raw:
        comma_parts = [p.strip() for p in raw.split(",") if p.strip()]
        # If every comma-part looks like a full name (>= 2 words) or duplicates an earlier name, split & dedupe
        keys = [speaker_name_key(p) for p in comma_parts]
        if len(keys) > len(set(k for k in keys if k)) or all(len(p.split()) >= 2 for p in comma_parts):
            parts = comma_parts

    seen: set[str] = set()
    deduped: list[str] = []
    for part in parts:
        norm = normalize_speaker_name(part)
        key = speaker_name_key(norm)
        if not norm or not key or key in seen:
            continue
        seen.add(key)
        deduped.append(norm)
    return ", ".join(deduped)


def _clean_speaker_value(val: object) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    text = re.sub(r"\s+", " ", str(val)).strip()
    if text.lower() in EMPTY_SPEAKER_MARKERS:
        return ""
    return text


def apply_three_tier_spokesperson_fallback(
    news_df: pd.DataFrame,
    missing_value: str = "0",
) -> pd.DataFrame:
    """Guarantee 0 blank cells for `Spokesperson` and `Jabatan` across all kept rows."""
    df = news_df.copy()

    if "Spokesperson" not in df.columns:
        df["Spokesperson"] = ""
    if "Jabatan" not in df.columns:
        df["Jabatan"] = ""
    if "Has_Statement" not in df.columns:
        df["Has_Statement"] = False

    spokespersons = df["Spokesperson"].tolist()
    jabatans = df["Jabatan"].tolist()
    ai_spokespersons = (
        df["AI_Spokesperson"].tolist() if "AI_Spokesperson" in df.columns else [""] * len(df)
    )
    ai_jabatans = (
        df["AI_Jabatan"].tolist() if "AI_Jabatan" in df.columns else [""] * len(df)
    )
    has_stmt_list = df["Has_Statement"].tolist()
    statuses = df["Status_Takeout"].tolist()

    final_spokespersons: list[str] = []
    final_jabatans: list[str] = []

    for idx in range(len(df)):
        t1_name = dedupe_speaker_names(spokespersons[idx])
        t1_pos = _clean_speaker_value(jabatans[idx])

        # Tier 1: Statements (authoritative, 0 AI tokens)
        if bool(has_stmt_list[idx]) and t1_name:
            final_spokespersons.append(t1_name)
            final_jabatans.append(t1_pos if t1_pos else missing_value)
            continue

        # Tier 2: AI extraction from Content
        t2_name = dedupe_speaker_names(ai_spokespersons[idx]) or t1_name
        t2_pos = _clean_speaker_value(ai_jabatans[idx]) or t1_pos

        if t2_name:
            final_spokespersons.append(t2_name)
            final_jabatans.append(t2_pos if t2_pos else missing_value)
        elif statuses[idx] == "Keep":
            # Tier 3: Mandatory default "0" for Keep rows
            final_spokespersons.append(missing_value)
            final_jabatans.append(missing_value)
        else:
            final_spokespersons.append(missing_value)
            final_jabatans.append(missing_value)

    df["Spokesperson"] = final_spokespersons
    df["Jabatan"] = final_jabatans
    return df
