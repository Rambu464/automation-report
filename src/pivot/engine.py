"""Deterministic Auto-Pivot Engine (FR-04.1, SAD.md Section 6A — 0 AI tokens)."""

from __future__ import annotations

from typing import Any

import pandas as pd

from src.ai_engine.spokesperson import normalize_speaker_name, speaker_name_key
from src.cleaning.media_lookup import normalize_tier_label
from src.config_loader import ClientConfig, PivotItemConfig


def _norm_sentiment(val: object) -> str:
    s = str(val or "").strip().lower()
    if s in {"positive", "positif", "pos"}:
        return "positive"
    if s in {"negative", "negatif", "neg"}:
        return "negative"
    return "neutral"


def _resolve_metric_series(keep_df: pd.DataFrame, metric: str) -> pd.Series:
    if metric == "sum_views" and "Oplah/Daily Visitor" in keep_df.columns:
        return pd.to_numeric(keep_df["Oplah/Daily Visitor"], errors="coerce").fillna(0.0)
    if metric == "sum_pr_value":
        for cand in ("PR Value", "pr_value", "Media Value", "media_value"):
            if cand in keep_df.columns:
                return pd.to_numeric(keep_df[cand], errors="coerce").fillna(0.0)
        return pd.Series([0.0] * len(keep_df), index=keep_df.index)
    return pd.Series([1.0] * len(keep_df), index=keep_df.index)


def _resolve_field_series(
    keep_df: pd.DataFrame,
    field_name: str,
    config: ClientConfig,
) -> tuple[pd.Series, str]:
    """Return (normalized display series, actual Excel column name in News sheet)."""
    f = field_name.strip()
    custom_tier_col = config.media_and_spokesperson.custom_tier.excel_column_name
    if f in {"Media Tier", custom_tier_col}:
        actual = (
            custom_tier_col
            if config.media_and_spokesperson.custom_tier.enabled and custom_tier_col in keep_df.columns
            else "Media Tier"
        )
        if actual in keep_df.columns:
            return keep_df[actual].map(normalize_tier_label).replace("", "Unassigned"), actual
        return pd.Series(["Unassigned"] * len(keep_df), index=keep_df.index), actual

    if f == "Sentiment":
        return keep_df["Sentiment"].map(_norm_sentiment), "Sentiment"

    if f == "Media Type":
        s = (
            keep_df["Media Type"].fillna("").astype(str).str.strip().str.lower().replace("", "unknown")
            if "Media Type" in keep_df.columns
            else pd.Series(["unknown"] * len(keep_df), index=keep_df.index)
        )
        return s, "Media Type"

    if f == "Spokesperson":
        missing_val = config.media_and_spokesperson.spokesperson_missing_value
        if "Spokesperson" in keep_df.columns:
            s = keep_df["Spokesperson"].map(
                lambda v: normalize_speaker_name(v) or missing_val
            )
        else:
            s = pd.Series([missing_val] * len(keep_df), index=keep_df.index)
        return s, "Spokesperson"

    if f in keep_df.columns:
        return keep_df[f].fillna("").astype(str).str.strip().replace("", "Unassigned"), f

    return pd.Series(["Unassigned"] * len(keep_df), index=keep_df.index), f


def compute_configured_pivots(
    keep_df: pd.DataFrame,
    config: ClientConfig,
) -> list[dict[str, Any]]:
    """Compute all client-configured Pivot tables deterministically (100% Python, Keep rows only)."""
    results: list[dict[str, Any]] = []
    for item in config.pivot_config:
        if not item.enabled:
            continue

        if keep_df.empty:
            results.append(
                {
                    "id": item.id,
                    "title": item.title,
                    "row_field": item.row_field,
                    "resolved_row_col": item.row_field,
                    "col_field": item.col_field,
                    "metric": item.metric,
                    "top_n": item.top_n,
                    "include_percentage": item.include_percentage,
                    "chart_type": item.chart_type,
                    "chart_target": item.chart_target,
                    "col_labels": [],
                    "rows": [],
                    "grand_total": 0,
                }
            )
            continue

        row_series, actual_row_col = _resolve_field_series(keep_df, item.row_field, config)
        metric_series = _resolve_metric_series(keep_df, item.metric)

        work = pd.DataFrame(
            {"_row": row_series, "_val": metric_series},
            index=keep_df.index,
        )
        # Strict case-insensitive grouping for Spokesperson so no duplicate names appear
        if item.row_field.strip() == "Spokesperson":
            missing_val = config.media_and_spokesperson.spokesperson_missing_value
            work["_row_key"] = work["_row"].map(
                lambda v: missing_val if str(v).strip() == missing_val else (speaker_name_key(v) or missing_val)
            )
            canon_map: dict[str, str] = {}
            for k, v in zip(work["_row_key"], work["_row"]):
                if k not in canon_map:
                    canon_map[k] = str(v)
            work["_row"] = work["_row_key"].map(canon_map)

        col_labels: list[str] = []
        rows_out: list[dict[str, Any]] = []
        grand_total = float(work["_val"].sum())

        if item.col_field:
            col_series, actual_col_field = _resolve_field_series(keep_df, item.col_field, config)
            work["_col"] = col_series
            if item.col_field.strip() == "Sentiment":
                col_labels = ["positive", "neutral", "negative"]
            else:
                col_labels = [str(c) for c in work["_col"].value_counts().index.tolist()[:8]]

            grouped = work.groupby(["_row", "_col"], dropna=False)["_val"].sum().unstack(fill_value=0.0)
            for label, r_ser in grouped.iterrows():
                vals = [int(round(float(r_ser.get(c, 0.0)))) for c in col_labels]
                tot = int(sum(vals))
                if tot == 0 and str(label) == "Unassigned":
                    continue
                rows_out.append(
                    {
                        "label": str(label),
                        "values": vals,
                        "total": tot,
                        "pct": round(tot / grand_total, 4) if grand_total > 0 else 0.0,
                    }
                )
        else:
            actual_col_field = None
            grouped = work.groupby("_row", dropna=False)["_val"].sum()
            for label, val in grouped.items():
                v_int = int(round(float(val)))
                rows_out.append(
                    {
                        "label": str(label),
                        "value": v_int,
                        "total": v_int,
                        "pct": round(v_int / grand_total, 4) if grand_total > 0 else 0.0,
                    }
                )

        # Deterministic ordering
        if item.row_field.strip() == "Date":
            rows_out.sort(key=lambda x: x["label"])
        elif item.row_field.strip() == "Sentiment":
            order_map = {"positive": 0, "neutral": 1, "negative": 2}
            rows_out.sort(key=lambda x: order_map.get(x["label"].lower(), 99))
        elif item.row_field.strip() in {"Media Tier", config.media_and_spokesperson.custom_tier.excel_column_name}:
            tier_order = {"Tier 1": 0, "Tier 2": 1, "Tier 3": 2, "Unassigned": 99}
            rows_out.sort(key=lambda x: (tier_order.get(x["label"], 50), -x["total"]))
        else:
            rows_out.sort(key=lambda x: (-x["total"], x["label"]))

        if item.top_n is not None and item.top_n > 0:
            rows_out = rows_out[: item.top_n]

        results.append(
            {
                "id": item.id,
                "title": item.title,
                "row_field": item.row_field,
                "resolved_row_col": actual_row_col,
                "col_field": actual_col_field,
                "metric": item.metric,
                "top_n": item.top_n,
                "include_percentage": item.include_percentage,
                "chart_type": item.chart_type,
                "chart_target": item.chart_target,
                "col_labels": col_labels,
                "rows": rows_out,
                "grand_total": int(round(grand_total)),
            }
        )
    return results


def compute_pivots(news_df: pd.DataFrame, config: ClientConfig) -> dict[str, Any]:
    """Compute all deterministic pivots strictly from `Status_Takeout == 'Keep'` rows."""
    keep_df = news_df[news_df["Status_Takeout"] == "Keep"].copy()

    if keep_df.empty:
        return {
            "sentiment_summary": {"positive": 0, "neutral": 0, "negative": 0},
            "tier1_sentiment_summary": {"positive": 0, "neutral": 0, "negative": 0},
            "media_breakdown": {"by_type": {}, "by_custom_tier": {}, "by_detail": {}},
            "pivots": {
                "top_newstrends": [],
                "spokesperson_rilis": [],
                "timeline_daily": [],
                "top_media": [],
            },
            "adhoc_breakdowns": {},
            "custom_column_breakdowns": {},
            "configured_pivots": compute_configured_pivots(keep_df, config),
        }

    keep_df["_sent"] = keep_df["Sentiment"].map(_norm_sentiment)

    # 1. Sentiment summary
    sent_counts = keep_df["_sent"].value_counts().to_dict()
    sentiment_summary = {
        "positive": int(sent_counts.get("positive", 0)),
        "neutral": int(sent_counts.get("neutral", 0)),
        "negative": int(sent_counts.get("negative", 0)),
    }

    # 2. Pivot 1 — Media Breakdown (Type, Custom Tier, Media Type Detail)
    media_type_series = (
        keep_df["Media Type"].fillna("").astype(str).str.strip().str.lower().replace("", "unknown")
    )
    by_type = {str(k): int(v) for k, v in media_type_series.value_counts().items()}

    custom_tier_col = config.media_and_spokesperson.custom_tier.excel_column_name
    tier_col = (
        custom_tier_col
        if config.media_and_spokesperson.custom_tier.enabled and custom_tier_col in keep_df.columns
        else "Media Tier"
    )
    if tier_col in keep_df.columns:
        tier_series = keep_df[tier_col].map(normalize_tier_label).replace("", "Unassigned")
    else:
        tier_series = pd.Series(["Unassigned"] * len(keep_df), index=keep_df.index)
    keep_df["_tier_norm"] = tier_series
    by_custom_tier = {str(k): int(v) for k, v in tier_series.value_counts().items()}

    # Tier 1 Sentiment Summary
    t1_df = keep_df[keep_df["_tier_norm"] == "Tier 1"]
    t1_counts = t1_df["_sent"].value_counts().to_dict() if not t1_df.empty else {}
    tier1_sentiment_summary = {
        "positive": int(t1_counts.get("positive", 0)),
        "neutral": int(t1_counts.get("neutral", 0)),
        "negative": int(t1_counts.get("negative", 0)),
    }

    detail_series = (
        keep_df["Media Type Detail"].fillna("").astype(str).str.strip().replace("", "Organik")
        if "Media Type Detail" in keep_df.columns
        else pd.Series(["Organik"] * len(keep_df))
    )
    by_detail = {str(k): int(v) for k, v in detail_series.value_counts().items()}

    # 3. Pivot 2 — Newstrends & Nama_Isu vs Sentiment
    keep_df["_nt"] = keep_df.get("Newstrends", pd.Series([""] * len(keep_df))).fillna("").astype(str).str.strip()
    keep_df["_isu"] = keep_df.get("Nama_Isu", pd.Series([""] * len(keep_df))).fillna("").astype(str).str.strip()

    top_newstrends: list[dict[str, Any]] = []
    for (nt, isu), grp in keep_df.groupby(["_nt", "_isu"], dropna=False):
        if not nt and not isu:
            continue
        sc = grp["_sent"].value_counts().to_dict()
        pos = int(sc.get("positive", 0))
        neu = int(sc.get("neutral", 0))
        neg = int(sc.get("negative", 0))
        top_newstrends.append(
            {
                "newstrend": str(nt),
                "nama_isu": str(isu),
                "pos": pos,
                "neu": neu,
                "neg": neg,
                "total": pos + neu + neg,
            }
        )
    top_newstrends.sort(key=lambda x: (-x["total"], -x["neg"], x["newstrend"]))

    # 4. Pivot 3 — Spokesperson & Jabatan (ONLY Content_Type == 'Rilis', strictly deduplicated by normalized Name)
    spokesperson_rilis: list[dict[str, Any]] = []
    if "Content_Type" in keep_df.columns:
        rilis_df = keep_df[
            keep_df["Content_Type"].fillna("").astype(str).str.strip().str.lower() == "rilis"
        ].copy()
        if not rilis_df.empty:
            missing_val = config.media_and_spokesperson.spokesperson_missing_value
            rilis_df["_spk_norm"] = rilis_df.get(
                "Spokesperson", pd.Series([missing_val] * len(rilis_df))
            ).map(lambda v: normalize_speaker_name(v) or missing_val)
            rilis_df["_spk_key"] = rilis_df["_spk_norm"].map(
                lambda v: missing_val if v == missing_val else (speaker_name_key(v) or missing_val)
            )
            rilis_df["_jab"] = (
                rilis_df.get("Jabatan", pd.Series([missing_val] * len(rilis_df)))
                .fillna(missing_val)
                .astype(str)
                .str.strip()
                .replace("", missing_val)
            )
            for spk_key, grp in rilis_df.groupby("_spk_key", dropna=False):
                canonical_name = str(grp["_spk_norm"].iloc[0])
                # Pick richest non-missing Jabatan for this deduplicated speaker
                non_empty_jabs = [j for j in grp["_jab"].tolist() if j and j != missing_val]
                canonical_jab = non_empty_jabs[0] if non_empty_jabs else missing_val
                spokesperson_rilis.append(
                    {
                        "spokesperson": canonical_name,
                        "jabatan": canonical_jab,
                        "count": int(len(grp)),
                    }
                )
            spokesperson_rilis.sort(key=lambda x: (-x["count"], x["spokesperson"]))

    # 5. Timeline Daily
    timeline_daily: list[dict[str, Any]] = []
    keep_df["_date"] = keep_df["Date"].fillna("").astype(str).str.strip()
    for dt_str, grp in keep_df.groupby("_date", dropna=False):
        if not dt_str:
            continue
        sc = grp["_sent"].value_counts().to_dict()
        timeline_daily.append(
            {
                "date": str(dt_str),
                "total": int(len(grp)),
                "pos": int(sc.get("positive", 0)),
                "neu": int(sc.get("neutral", 0)),
                "neg": int(sc.get("negative", 0)),
            }
        )
    timeline_daily.sort(key=lambda x: x["date"])

    # 5b. Top Media Name Breakdown
    media_name_series = (
        keep_df["Media Name"].fillna("").astype(str).str.strip().replace("", "Unknown")
        if "Media Name" in keep_df.columns
        else pd.Series(["Unknown"] * len(keep_df))
    )
    top_media = [
        {"media_name": str(name), "count": int(cnt)}
        for name, cnt in media_name_series.value_counts().items()
    ]

    # 6. Custom column breakdowns (formerly adhoc_breakdowns)
    custom_column_breakdowns: dict[str, dict[str, int]] = {}
    for col_cfg in config.custom_columns:
        if col_cfg.name in keep_df.columns:
            vc = (
                keep_df[col_cfg.name]
                .fillna("")
                .astype(str)
                .str.strip()
                .replace("", "Unassigned")
                .value_counts()
            )
            custom_column_breakdowns[col_cfg.name] = {str(k): int(v) for k, v in vc.items()}

    configured_pivots = compute_configured_pivots(keep_df, config)

    return {
        "sentiment_summary": sentiment_summary,
        "tier1_sentiment_summary": tier1_sentiment_summary,
        "media_breakdown": {
            "by_type": by_type,
            "by_custom_tier": by_custom_tier,
            "by_detail": by_detail,
        },
        "pivots": {
            "top_newstrends": top_newstrends,
            "spokesperson_rilis": spokesperson_rilis,
            "timeline_daily": timeline_daily,
            "top_media": top_media,
        },
        "adhoc_breakdowns": custom_column_breakdowns,
        "custom_column_breakdowns": custom_column_breakdowns,
        "configured_pivots": configured_pivots,
    }
