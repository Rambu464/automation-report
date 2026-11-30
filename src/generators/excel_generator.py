"""Output 1 — Cleaned Excel & Dynamic Formula Pivot Generator (FR-05.1, SAD.md Section 7D).

Key guarantees:
1. Unified `News` sheet containing BOTH `Keep` and `Takeout` rows (no separate `Takeout_Spam` sheet),
   with `Status_Takeout`, `Alasan_Spam`, AutoFilter on header, and soft-gray row highlighting for `Takeout`.
2. `Statements` sheet strictly deduplicated (0 duplicate `Report id` & normalized `Name`).
3. Dynamic `Pivot` sheet driven by per-client `config.pivot_config`, where EVERY formula (`COUNTIFS` / `SUMIFS`)
   strictly filters `News!$Status_Takeout = "Keep"` and inserts native Excel charts matching `chart_type` & `chart_target`.
4. Existing client `.xlsx` template injection via `openpyxl` when `template_path` is provided.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd
import xlsxwriter

from src.cleaning.ingestion import deduplicate_statements_df
from src.config_loader import ClientConfig
from src.pivot.engine import compute_configured_pivots

DEFAULT_NEWS_COLUMN_ORDER = [
    "ID",
    "Date",
    "Time",
    "Title",
    "Media Name",
    "Media Type",
    "Media Type Detail",
    "Media Tier",
    "Oplah/Daily Visitor",
    "Page/URL",
    "Status_Takeout",
    "Alasan_Spam",
    "Sentiment",
    "Newstrends",
    "Nama_Isu",
    "Content_Type",
    "Spokesperson",
    "Jabatan",
    "Flag_Cutoff_00",
    "Flag_Near_Dup",
    "Status_Req_Upload",
    "Content",
]


def _col_letter(col_idx: int) -> str:
    """Convert 0-based column index to Excel column letters (0->A, 25->Z, 26->AA)."""
    result = ""
    n = col_idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        result = chr(65 + rem) + result
    return result


def _resolve_news_columns(
    news_df: pd.DataFrame,
    config: ClientConfig,
    selected_columns: list[str] | None = None,
) -> list[str]:
    if selected_columns:
        cols = [c for c in selected_columns if c in news_df.columns]
        # Always retain Status_Takeout & Alasan_Spam so analysts can filter Keep vs Takeout & Pivot formulas work
        for mandatory in ("Status_Takeout", "Alasan_Spam"):
            if mandatory in news_df.columns and mandatory not in cols:
                cols.append(mandatory)
        return cols

    ordered: list[str] = []
    custom_tier_col = config.media_and_spokesperson.custom_tier.excel_column_name
    custom_col_names = [c.name for c in config.custom_columns]

    for col in DEFAULT_NEWS_COLUMN_ORDER:
        if col in news_df.columns and col not in ordered:
            ordered.append(col)
        if col == "Media Tier" and custom_tier_col in news_df.columns and custom_tier_col not in ordered:
            ordered.append(custom_tier_col)
        if col == "Jabatan":
            for cc in custom_col_names:
                if cc in news_df.columns and cc not in ordered:
                    ordered.append(cc)

    return ordered


def _write_dataframe_sheet(
    workbook: xlsxwriter.Workbook,
    sheet_name: str,
    df: pd.DataFrame,
    columns: list[str],
    header_fmt: Any,
    text_fmt: Any,
    takeout_text_fmt: Any,
    url_fmt: Any,
    takeout_url_fmt: Any,
    yellow_fmt: Any,
    green_fmt: Any,
    red_fmt: Any,
    gray_fmt: Any,
) -> dict[str, str]:
    """Write a formatted table sheet (with soft-gray row styling for Takeout rows) and return `{col: letter}`."""
    ws = workbook.add_worksheet(sheet_name)
    ws.freeze_panes(1, 0)

    col_letters: dict[str, str] = {}
    for c_idx, col_name in enumerate(columns):
        ws.write(0, c_idx, col_name, header_fmt)
        col_letters[col_name] = _col_letter(c_idx)

    max_widths = {c_idx: max(len(col_name) + 4, 12) for c_idx, col_name in enumerate(columns)}
    n_rows = len(df)

    for r_idx, (_, row) in enumerate(df.iterrows(), start=1):
        is_takeout = str(row.get("Status_Takeout", "Keep")) != "Keep"
        row_text_fmt = takeout_text_fmt if is_takeout else text_fmt
        row_url_fmt = takeout_url_fmt if is_takeout else url_fmt

        for c_idx, col_name in enumerate(columns):
            val = row.get(col_name, "")
            if pd.isna(val):
                val = ""

            if col_name == "Page/URL" and isinstance(val, str) and val.startswith(("http://", "https://")):
                ws.write_url(r_idx, c_idx, val, row_url_fmt, string=val)
                max_widths[c_idx] = min(max(max_widths[c_idx], 36), 48)
            elif col_name == "Oplah/Daily Visitor":
                try:
                    num_val = int(float(val)) if val != "" else 0
                    ws.write_number(r_idx, c_idx, num_val, row_text_fmt)
                except (ValueError, TypeError):
                    ws.write_string(r_idx, c_idx, str(val), row_text_fmt)
            else:
                s_val = str(val)
                ws.write_string(r_idx, c_idx, s_val, row_text_fmt)
                cap = 50 if col_name in {"Title", "Newstrends", "Content"} else 32
                max_widths[c_idx] = min(max(max_widths[c_idx], len(s_val) + 2), cap)

    for c_idx, width in max_widths.items():
        ws.set_column(c_idx, c_idx, width)

    if n_rows > 0 and columns:
        ws.autofilter(0, 0, n_rows, len(columns) - 1)

        if "Flag_Cutoff_00" in col_letters:
            c_idx = columns.index("Flag_Cutoff_00")
            ws.conditional_format(
                1, c_idx, n_rows, c_idx,
                {"type": "cell", "criteria": "==", "value": '"CEK_CUTOFF_00:00"', "format": yellow_fmt},
            )

        if "Sentiment" in col_letters:
            c_idx = columns.index("Sentiment")
            ws.conditional_format(
                1, c_idx, n_rows, c_idx,
                {"type": "cell", "criteria": "==", "value": '"positive"', "format": green_fmt},
            )
            ws.conditional_format(
                1, c_idx, n_rows, c_idx,
                {"type": "cell", "criteria": "==", "value": '"negative"', "format": red_fmt},
            )
            ws.conditional_format(
                1, c_idx, n_rows, c_idx,
                {"type": "cell", "criteria": "==", "value": '"neutral"', "format": gray_fmt},
            )

    return col_letters


def _add_excel_chart_for_pivot(
    workbook: xlsxwriter.Workbook,
    ws: Any,
    pivot_item: dict[str, Any],
    data_start_row: int,
    data_end_row: int,
    anchor_row: int,
) -> None:
    """Create and insert a native Excel chart on the `Pivot` sheet matching `pivot_item['chart_type']`."""
    chart_type = str(pivot_item.get("chart_type") or "none")
    chart_target = str(pivot_item.get("chart_target") or "both")
    if chart_type == "none" or chart_target not in {"excel", "both"}:
        return
    if data_end_row < data_start_row:
        return

    col_labels: list[str] = pivot_item.get("col_labels") or []
    is_crosstab = len(col_labels) > 0

    chart_spec_map: dict[str, dict[str, Any]] = {
        "bar": {"type": "column"},
        "horizontal_bar": {"type": "bar"},
        "stacked_bar": {"type": "column", "subtype": "stacked"} if is_crosstab else {"type": "column"},
        "pie": {"type": "pie"},
        "donut": {"type": "doughnut"},
        "line": {"type": "line"},
    }
    spec = chart_spec_map.get(chart_type, {"type": "column"})
    chart = workbook.add_chart(spec)

    sentiment_colors = {
        "positive": "#2E7D32",
        "neutral": "#757575",
        "negative": "#C62828",
    }

    if is_crosstab and chart_type not in {"pie", "donut"}:
        for idx, c_lbl in enumerate(col_labels, start=1):
            series_cfg: dict[str, Any] = {
                "name": ["Pivot", data_start_row - 1, idx],
                "categories": ["Pivot", data_start_row, 0, data_end_row, 0],
                "values": ["Pivot", data_start_row, idx, data_end_row, idx],
            }
            color = sentiment_colors.get(c_lbl.lower())
            if color:
                if chart_type == "line":
                    series_cfg["line"] = {"color": color, "width": 2.25}
                else:
                    series_cfg["fill"] = {"color": color}
            chart.add_series(series_cfg)
    else:
        val_col = len(col_labels) + 1 if is_crosstab else 1
        series_cfg = {
            "name": str(pivot_item.get("title", "Jumlah")),
            "categories": ["Pivot", data_start_row, 0, data_end_row, 0],
            "values": ["Pivot", data_start_row, val_col, data_end_row, val_col],
            "data_labels": {"value": True, "percentage": chart_type in {"pie", "donut"}},
        }
        if chart_type in {"pie", "donut"} and str(pivot_item.get("row_field")) == "Sentiment":
            series_cfg["points"] = [
                {"fill": {"color": "#2E7D32"}},
                {"fill": {"color": "#757575"}},
                {"fill": {"color": "#C62828"}},
            ]
        chart.add_series(series_cfg)
        if chart_type not in {"pie", "donut"}:
            chart.set_legend({"none": True})

    chart.set_title({"name": str(pivot_item.get("title", "Chart"))})
    ws.insert_chart(f"H{anchor_row + 1}", chart, {"x_scale": 1.15, "y_scale": 1.1})


def _write_dynamic_pivot_sheet(
    workbook: xlsxwriter.Workbook,
    total_news_rows: int,
    news_col_letters: dict[str, str],
    configured_pivots: list[dict[str, Any]],
    section_fmt: Any,
    header_fmt: Any,
    cell_fmt: Any,
    num_fmt: Any,
    pct_fmt: Any,
    total_fmt: Any,
    total_pct_fmt: Any,
) -> None:
    """Build `Pivot` sheet dynamically from `configured_pivots`.

    Every formula strictly filters `News!$Status_Takeout = "Keep"` via `COUNTIFS` / `SUMIFS`
    so Takeout rows present in sheet `News` NEVER contaminate Pivot counts or charts.
    """
    ws = workbook.add_worksheet("Pivot")
    ws.set_column(0, 0, 42)
    ws.set_column(1, 5, 16)

    last_row = max(2, total_news_rows + 1)

    def _rng(col_name: str | None) -> str | None:
        if not col_name:
            return None
        letter = news_col_letters.get(col_name)
        if not letter:
            return None
        return f"News!${letter}$2:${letter}${last_row}"

    status_rng = _rng("Status_Takeout")
    views_rng = _rng("Oplah/Daily Visitor")
    pr_rng = _rng("PR Value") or _rng("pr_value") or _rng("Media Value")

    def _metric_formula(
        metric: str,
        row_rng: str | None,
        row_cell_ref: str,
        col_rng: str | None = None,
        col_val: str | None = None,
    ) -> str | None:
        if not status_rng or not row_rng or total_news_rows == 0:
            return None
        criteria: list[str] = [status_rng, '"Keep"', row_rng, row_cell_ref]
        if col_rng and col_val is not None:
            criteria.extend([col_rng, f'"{col_val}"'])

        if metric == "sum_views" and views_rng:
            return f"=SUMIFS({views_rng}, {', '.join(criteria)})"
        if metric == "sum_pr_value" and pr_rng:
            return f"=SUMIFS({pr_rng}, {', '.join(criteria)})"
        return f"=COUNTIFS({', '.join(criteria)})"

    row = 0
    chart_anchor_row = 1

    for sec_idx, item in enumerate(configured_pivots, start=1):
        title = f"{sec_idx}. {item['title']}"
        ws.write(row, 0, title, section_fmt)
        row += 1

        row_col_name = item.get("resolved_row_col") or item.get("row_field")
        col_field_name = item.get("col_field")
        metric = str(item.get("metric") or "count")
        include_pct = bool(item.get("include_percentage", True))
        col_labels: list[str] = item.get("col_labels") or []
        pivot_rows: list[dict[str, Any]] = item.get("rows") or []

        row_rng = _rng(row_col_name)
        col_rng = _rng(col_field_name) if col_field_name else None

        metric_label = {
            "count": "Jumlah Berita",
            "sum_views": "Total Views",
            "sum_pr_value": "Total PR Value",
        }.get(metric, "Jumlah")

        if col_labels:
            headers = [str(row_col_name), *[c.capitalize() for c in col_labels], "Total"]
            if include_pct:
                headers.append("Persentase")
        else:
            headers = [str(row_col_name), metric_label]
            if include_pct:
                headers.append("Persentase")

        for c_i, h in enumerate(headers):
            ws.write(row, c_i, h, header_fmt)
        data_start = row + 1
        grand_total = int(item.get("grand_total") or 0)

        for p_row in pivot_rows:
            row += 1
            r_excel = row + 1
            label = str(p_row.get("label", ""))
            ws.write_string(row, 0, label, cell_fmt)

            if col_labels:
                vals: list[int] = p_row.get("values") or [0] * len(col_labels)
                for c_idx, (c_lbl, v) in enumerate(zip(col_labels, vals), start=1):
                    formula = (
                        None
                        if label == "Unassigned"
                        else _metric_formula(metric, row_rng, f"A{r_excel}", col_rng, c_lbl)
                    )
                    if formula:
                        ws.write_formula(row, c_idx, formula, num_fmt, int(v))
                    else:
                        ws.write_number(row, c_idx, int(v), num_fmt)
                total_col_idx = len(col_labels) + 1
                first_val_letter = _col_letter(1)
                last_val_letter = _col_letter(len(col_labels))
                row_tot = int(p_row.get("total", sum(vals)))
                ws.write_formula(
                    row,
                    total_col_idx,
                    f"=SUM({first_val_letter}{r_excel}:{last_val_letter}{r_excel})",
                    num_fmt,
                    row_tot,
                )
                if include_pct:
                    tot_letter = _col_letter(total_col_idx)
                    total_row_excel = data_start + len(pivot_rows) + 1
                    pct_val = (row_tot / grand_total) if grand_total > 0 else 0.0
                    ws.write_formula(
                        row,
                        total_col_idx + 1,
                        f"=IFERROR({tot_letter}{r_excel}/{tot_letter}${total_row_excel},0)",
                        pct_fmt,
                        pct_val,
                    )
            else:
                v_int = int(p_row.get("value", p_row.get("total", 0)))
                formula = (
                    None
                    if label == "Unassigned"
                    else _metric_formula(metric, row_rng, f"A{r_excel}")
                )
                if formula:
                    ws.write_formula(row, 1, formula, num_fmt, v_int)
                else:
                    ws.write_number(row, 1, v_int, num_fmt)

                if include_pct:
                    total_row_excel = data_start + len(pivot_rows) + 1
                    pct_val = (v_int / grand_total) if grand_total > 0 else 0.0
                    ws.write_formula(
                        row,
                        2,
                        f"=IFERROR(B{r_excel}/B${total_row_excel},0)",
                        pct_fmt,
                        pct_val,
                    )

        data_end = row
        if pivot_rows:
            row += 1
            ws.write_string(row, 0, "Total", total_fmt)
            if col_labels:
                for c_idx in range(1, len(col_labels) + 2):
                    ltr = _col_letter(c_idx)
                    if c_idx <= len(col_labels):
                        col_sum = sum(int((pr.get("values") or [0] * len(col_labels))[c_idx - 1]) for pr in pivot_rows)
                    else:
                        col_sum = sum(int(pr.get("total", 0)) for pr in pivot_rows)
                    ws.write_formula(
                        row,
                        c_idx,
                        f"=SUM({ltr}{data_start + 1}:{ltr}{data_end + 1})",
                        total_fmt,
                        col_sum,
                    )
                if include_pct:
                    ws.write_number(row, len(col_labels) + 2, 1.0 if grand_total > 0 else 0.0, total_pct_fmt)
            else:
                sum_shown = sum(int(pr.get("value", pr.get("total", 0))) for pr in pivot_rows)
                ws.write_formula(
                    row,
                    1,
                    f"=SUM(B{data_start + 1}:B{data_end + 1})",
                    total_fmt,
                    sum_shown,
                )
                if include_pct:
                    ws.write_number(row, 2, 1.0 if grand_total > 0 else 0.0, total_pct_fmt)

            # Insert Native Excel Chart if enabled for Excel
            if item.get("chart_type") != "none" and item.get("chart_target") in {"excel", "both"}:
                _add_excel_chart_for_pivot(
                    workbook=workbook,
                    ws=ws,
                    pivot_item=item,
                    data_start_row=data_start,
                    data_end_row=data_end,
                    anchor_row=chart_anchor_row,
                )
                chart_anchor_row += 16

        row += 2


def _inject_into_excel_template(
    template_path: Path,
    output_path: Path,
    combined_news_df: pd.DataFrame,
    news_columns: list[str],
) -> Path:
    """Inject unified `News` (Keep + Takeout) rows into an existing client `.xlsx` template via `openpyxl`."""
    wb = openpyxl.load_workbook(template_path)
    target_sheet = "News" if "News" in wb.sheetnames else ("News_Clean" if "News_Clean" in wb.sheetnames else "News")

    if target_sheet in wb.sheetnames:
        ws = wb[target_sheet]
        if ws.max_row > 1:
            ws.delete_rows(2, ws.max_row - 1)
    else:
        ws = wb.create_sheet(title=target_sheet)

    for c_idx, col_name in enumerate(news_columns, start=1):
        ws.cell(row=1, column=c_idx, value=col_name)

    for r_idx, (_, row) in enumerate(combined_news_df.iterrows(), start=2):
        for c_idx, col_name in enumerate(news_columns, start=1):
            val = row.get(col_name, "")
            ws.cell(row=r_idx, column=c_idx, value="" if pd.isna(val) else val)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)
    return output_path


def generate_cleaned_excel(
    news_df: pd.DataFrame,
    statements_df: pd.DataFrame,
    report_payload: dict[str, Any],
    config: ClientConfig,
    output_path: Path | str,
    selected_columns: list[str] | None = None,
    template_path: Path | str | None = None,
) -> Path:
    """Generate Output 1: Excel workbook (`.xlsx`) with unified `News` sheet (Keep + Takeout),
    strictly deduplicated `Statements`, and dynamic `Pivot` + Native Excel Charts (Keep only)."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    keep_df = news_df[news_df["Status_Takeout"] == "Keep"].copy()
    takeout_df = news_df[news_df["Status_Takeout"] != "Keep"].copy()
    # Unified `News` sheet: Keep rows first, Takeout rows below (soft-gray highlighted)
    combined_df = pd.concat([keep_df, takeout_df], ignore_index=True)

    news_columns = _resolve_news_columns(combined_df, config, selected_columns=selected_columns)

    tpl = Path(template_path) if template_path else (
        Path(config.output_templates.excel_template_path)
        if config.output_templates.excel_template_path
        else None
    )
    if tpl is not None and tpl.exists():
        return _inject_into_excel_template(
            template_path=tpl,
            output_path=out,
            combined_news_df=combined_df,
            news_columns=news_columns,
        )

    workbook = xlsxwriter.Workbook(str(out))
    header_fmt = workbook.add_format(
        {"bold": True, "bg_color": "#1F4E78", "font_color": "#FFFFFF", "border": 1}
    )
    section_fmt = workbook.add_format({"bold": True, "font_size": 12, "font_color": "#1F4E78"})
    text_fmt = workbook.add_format({"valign": "top", "border": 1})
    takeout_text_fmt = workbook.add_format(
        {"valign": "top", "border": 1, "bg_color": "#F2F2F2", "font_color": "#7F7F7F"}
    )
    url_fmt = workbook.add_format({"font_color": "#0563C1", "underline": 1, "border": 1})
    takeout_url_fmt = workbook.add_format(
        {"font_color": "#7F7F7F", "underline": 1, "border": 1, "bg_color": "#F2F2F2"}
    )
    num_fmt = workbook.add_format({"num_format": "#,##0", "border": 1})
    pct_fmt = workbook.add_format({"num_format": "0.0%", "border": 1})
    total_fmt = workbook.add_format({"bold": True, "bg_color": "#D9E1F2", "num_format": "#,##0", "border": 1})
    total_pct_fmt = workbook.add_format({"bold": True, "bg_color": "#D9E1F2", "num_format": "0.0%", "border": 1})
    yellow_fmt = workbook.add_format({"bg_color": "#FFF2CC", "font_color": "#7F6000", "bold": True})
    green_fmt = workbook.add_format({"bg_color": "#E2EFDA", "font_color": "#375623"})
    red_fmt = workbook.add_format({"bg_color": "#FCE4D6", "font_color": "#C00000"})
    gray_fmt = workbook.add_format({"bg_color": "#EDEDED", "font_color": "#3F3F3F"})

    # Sheet 1: Unified `News` (Keep + Takeout, AutoFilter enabled, Takeout rows soft-gray)
    news_col_letters = _write_dataframe_sheet(
        workbook,
        "News",
        combined_df,
        news_columns,
        header_fmt,
        text_fmt,
        takeout_text_fmt,
        url_fmt,
        takeout_url_fmt,
        yellow_fmt,
        green_fmt,
        red_fmt,
        gray_fmt,
    )

    # Sheet 2: Strictly deduplicated `Statements`
    deduped_stmts = deduplicate_statements_df(statements_df)
    stmt_cols = (
        list(deduped_stmts.columns)
        if not deduped_stmts.empty
        else ["Report id", "Name", "Position", "Sentiment", "Quote"]
    )
    _write_dataframe_sheet(
        workbook,
        "Statements",
        deduped_stmts,
        stmt_cols,
        header_fmt,
        text_fmt,
        takeout_text_fmt,
        url_fmt,
        takeout_url_fmt,
        yellow_fmt,
        green_fmt,
        red_fmt,
        gray_fmt,
    )

    # Sheet 3: Dynamic `Pivot` driven by `config.pivot_config` (strictly Keep rows via COUNTIFS/SUMIFS)
    configured_pivots = report_payload.get("configured_pivots")
    if configured_pivots is None:
        configured_pivots = compute_configured_pivots(keep_df, config)

    _write_dynamic_pivot_sheet(
        workbook=workbook,
        total_news_rows=len(combined_df),
        news_col_letters=news_col_letters,
        configured_pivots=configured_pivots,
        section_fmt=section_fmt,
        header_fmt=header_fmt,
        cell_fmt=text_fmt,
        num_fmt=num_fmt,
        pct_fmt=pct_fmt,
        total_fmt=total_fmt,
        total_pct_fmt=total_pct_fmt,
    )

    workbook.close()
    return out
