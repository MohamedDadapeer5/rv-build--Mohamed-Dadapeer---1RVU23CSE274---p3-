from __future__ import annotations

from datetime import date, datetime, time
from pathlib import Path

import pandas as pd
import streamlit as st


APP_DIR = Path(__file__).resolve().parent
SHIPMENTS_FILE = APP_DIR / "p3_shipments.csv"
HOLIDAYS_FILE = APP_DIR / "p3_holidays.txt"
REPORT_DATE = date(2026, 12, 8)
REPORT_CUTOFF = datetime.combine(REPORT_DATE, time(23, 59, 59))
SPECIAL_ON_TIME_ID = "SF4103"
REQUIRED_COLUMNS = ["shipment_id", "hub", "created_at", "promised_by", "delivered_at"]


def parse_datetimes(values: pd.Series) -> pd.Series:
    """Parse ISO timestamps and day-first timestamps such as SF4101's value."""
    cleaned = values.astype("string").str.strip().replace("", pd.NA)
    parsed = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns]")
    accepted_formats = (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%d/%m/%Y",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%d-%m-%Y",
    )
    for date_format in accepted_formats:
        missing = parsed.isna() & cleaned.notna()
        if not missing.any():
            break
        parsed.loc[missing] = pd.to_datetime(
            cleaned.loc[missing], format=date_format, errors="coerce"
        )
    return parsed


def read_holidays(path: Path) -> tuple[dict[str, set[date]], list[dict[str, str]]]:
    """Read hub/date pairs while retaining malformed lines as quality issues."""
    holidays: dict[str, set[date]] = {}
    issues: list[dict[str, str]] = []

    with path.open(encoding="utf-8-sig") as file:
        for line_number, raw_line in enumerate(file, start=1):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue

            parts = line.split()
            if len(parts) != 2:
                issues.append(
                    {
                        "Issue": "Invalid holiday entry",
                        "Shipment IDs": "—",
                        "Details": f"Line {line_number} must contain a hub ID and one date: {line}",
                    }
                )
                continue

            hub, holiday_text = parts
            parsed = parse_datetimes(pd.Series([holiday_text])).iloc[0]
            if pd.isna(parsed):
                issues.append(
                    {
                        "Issue": "Invalid holiday date",
                        "Shipment IDs": "—",
                        "Details": f"Line {line_number} has an unrecognized date: {holiday_text}",
                    }
                )
                continue
            holidays.setdefault(hub, set()).add(parsed.date())

    return holidays, issues


def adjust_deadline(deadline: pd.Timestamp, hub_holidays: set[date]) -> pd.Timestamp:
    """Move a holiday deadline forward, preserving its original time of day."""
    adjusted = deadline
    while adjusted.date() in hub_holidays:
        adjusted += pd.Timedelta(days=1)
    return adjusted


def analyze_shipments(
    shipments: pd.DataFrame, holidays: dict[str, set[date]]
) -> tuple[pd.DataFrame, pd.DataFrame, list[dict[str, str]], dict[str, int]]:
    """Validate, classify and aggregate source rows without discarding issues."""
    missing_columns = [column for column in REQUIRED_COLUMNS if column not in shipments.columns]
    if missing_columns:
        raise ValueError(f"CSV is missing required columns: {', '.join(missing_columns)}")

    data = shipments[REQUIRED_COLUMNS].copy()
    for column in REQUIRED_COLUMNS:
        data[column] = data[column].astype("string").str.strip()
    data = data.reset_index(drop=True)
    data["source_row"] = data.index + 2

    for column in ("created_at", "promised_by", "delivered_at"):
        data[f"parsed_{column}"] = parse_datetimes(data[column])

    issues: list[dict[str, str]] = []
    excluded = pd.Series(False, index=data.index)
    nonempty_invalid_date_count = 0

    missing_ids = data["shipment_id"].isna() | data["shipment_id"].eq("")
    for column in ("shipment_id", "hub", "created_at", "promised_by"):
        missing = data[column].isna() | data[column].eq("")
        if missing.any():
            ids = ", ".join(data.loc[missing, "shipment_id"].fillna("(missing ID)").tolist())
            issues.append(
                {
                    "Issue": f"Missing required value: {column}",
                    "Shipment IDs": ids,
                    "Details": "This row cannot be reliably included in the hub report.",
                }
            )
            excluded |= missing

    for column in ("created_at", "promised_by", "delivered_at"):
        invalid = data[column].ne("") & data[f"parsed_{column}"].isna()
        if invalid.any():
            nonempty_invalid_date_count += int(invalid.sum())
            for _, row in data.loc[invalid].iterrows():
                issues.append(
                    {
                        "Issue": f"Invalid date: {column}",
                        "Shipment IDs": row["shipment_id"] or "(missing ID)",
                        "Details": f"Could not parse {row[column]!r} on CSV row {row['source_row']}.",
                    }
                )
                excluded.loc[row.name] = True

    duplicate_mask = data["shipment_id"].duplicated(keep=False) & ~missing_ids
    if duplicate_mask.any():
        duplicate_ids = sorted(data.loc[duplicate_mask, "shipment_id"].dropna().unique())
        issues.append(
            {
                "Issue": "Duplicate shipment IDs",
                "Shipment IDs": ", ".join(duplicate_ids),
                "Details": "Repeated IDs are counted as separate source rows per the selected policy; totals may include duplicate shipments.",
            }
        )

    data["adjusted_deadline"] = pd.NaT
    for index, row in data.iterrows():
        if pd.notna(row["parsed_promised_by"]) and pd.notna(row["hub"]) and row["hub"] != "":
            data.at[index, "adjusted_deadline"] = adjust_deadline(
                row["parsed_promised_by"], holidays.get(row["hub"], set())
            )

    for index, row in data.iterrows():
        created = row["parsed_created_at"]
        deadline = row["adjusted_deadline"]
        if pd.notna(created) and pd.notna(deadline) and deadline < created:
            shipment_id = (
                "(missing ID)"
                if pd.isna(row["shipment_id"]) or row["shipment_id"] == ""
                else str(row["shipment_id"])
            )
            if shipment_id == SPECIAL_ON_TIME_ID:
                issues.append(
                    {
                        "Issue": "Promised deadline precedes shipment creation",
                        "Shipment IDs": shipment_id,
                        "Details": "Included in the report as on-time per the selected treatment, despite the inconsistent dates.",
                    }
                )
            else:
                issues.append(
                    {
                        "Issue": "Promised deadline precedes shipment creation",
                        "Shipment IDs": shipment_id,
                        "Details": "Excluded from metrics because the delivery timeline is inconsistent.",
                    }
                )
                excluded.loc[index] = True

    unknown_holiday_hubs = sorted(set(holidays) - set(data["hub"].dropna()))
    for hub in unknown_holiday_hubs:
        issues.append(
            {
                "Issue": "Holiday hub not found in shipments",
                "Shipment IDs": "—",
                "Details": f"Holiday entries for {hub} do not match any shipment hub.",
            }
        )

    classifications: list[str] = []
    due_flags: list[bool] = []
    on_time_flags: list[bool] = []
    breached_flags: list[bool] = []
    undelivered_flags: list[bool] = []
    effective_delivery_values: list[pd.Timestamp | pd.NaT] = []

    for index, row in data.iterrows():
        deadline = row["adjusted_deadline"]
        delivered = row["parsed_delivered_at"]
        delivered_as_of_report = pd.notna(delivered) and delivered <= REPORT_CUTOFF

        if excluded.loc[index] or pd.isna(deadline):
            classifications.append("Excluded — data-quality issue")
            due_flags.append(False)
            on_time_flags.append(False)
            breached_flags.append(False)
            undelivered_flags.append(False)
            effective_delivery_values.append(pd.NaT)
            continue

        if row["shipment_id"] == SPECIAL_ON_TIME_ID:
            classifications.append("Delivered on time — inconsistent dates")
            due_flags.append(deadline <= REPORT_CUTOFF)
            on_time_flags.append(deadline <= REPORT_CUTOFF)
            breached_flags.append(False)
            undelivered_flags.append(False)
            effective_delivery_values.append(delivered if delivered_as_of_report else pd.NaT)
            continue

        if delivered_as_of_report:
            if delivered >= deadline:
                status = "Delivered late"
                is_on_time = False
                is_breached = True
            else:
                status = "Delivered on time"
                is_on_time = deadline <= REPORT_CUTOFF
                is_breached = False
            classifications.append(status)
            due_flags.append(deadline <= REPORT_CUTOFF)
            on_time_flags.append(is_on_time)
            breached_flags.append(is_breached and deadline <= REPORT_CUTOFF)
            undelivered_flags.append(False)
            effective_delivery_values.append(delivered)
        else:
            is_due = deadline <= REPORT_CUTOFF
            classifications.append(
                "Undelivered and breached" if is_due else "Undelivered but not yet breached"
            )
            due_flags.append(is_due)
            on_time_flags.append(False)
            breached_flags.append(is_due)
            undelivered_flags.append(True)
            effective_delivery_values.append(pd.NaT)

    data["status"] = classifications
    data["is_due"] = due_flags
    data["is_on_time"] = on_time_flags
    data["is_breached"] = breached_flags
    data["is_undelivered"] = undelivered_flags
    data["delivery_as_of_report"] = effective_delivery_values

    valid_hubs = sorted(
        hub for hub in data["hub"].dropna().unique().tolist() if hub
    )
    summary_rows = []
    for hub in valid_hubs:
        hub_rows = data[(data["hub"] == hub) & ~excluded]
        due_count = int(hub_rows["is_due"].sum())
        on_time_count = int(hub_rows["is_on_time"].sum())
        breached_count = int(hub_rows["is_breached"].sum())
        summary_rows.append(
            {
                "Hub": hub,
                "Shipments due": due_count,
                "Delivered on time": on_time_count,
                "Shipments breached": breached_count,
                "Breach percentage": (breached_count / due_count * 100) if due_count else 0.0,
            }
        )

    summary = pd.DataFrame(
        summary_rows,
        columns=[
            "Hub",
            "Shipments due",
            "Delivered on time",
            "Shipments breached",
            "Breach percentage",
        ],
    )
    checks = {
        "input_records": len(data),
        "unique_shipment_ids": int(data.loc[~missing_ids, "shipment_id"].nunique()),
        "duplicate_id_rows": int(duplicate_mask.sum()),
        "missing_delivery_dates": int(data["delivered_at"].eq("").sum()),
        "invalid_nonempty_dates": nonempty_invalid_date_count,
        "invalid_or_excluded_rows": int(excluded.sum()),
        "due_shipments": int(data["is_due"].sum()),
        "on_time_shipments": int(data["is_on_time"].sum()),
        "breached_shipments": int(data["is_breached"].sum()),
    }
    return data, summary, issues, checks


def render_report() -> None:
    st.set_page_config(page_title="Shadowfax – Late Delivery Report", layout="wide")
    st.title("Shadowfax – Late Delivery Report")
    st.caption("Report date: 8 December 2026 · Data is evaluated through 23:59:59.")

    if not SHIPMENTS_FILE.exists() or not HOLIDAYS_FILE.exists():
        missing = [
            path.name for path in (SHIPMENTS_FILE, HOLIDAYS_FILE) if not path.exists()
        ]
        st.error(f"Required input file(s) not found beside app.py: {', '.join(missing)}")
        st.stop()

    try:
        source = pd.read_csv(SHIPMENTS_FILE, dtype="string", keep_default_na=False)
        holidays, holiday_issues = read_holidays(HOLIDAYS_FILE)
        data, summary, issues, checks = analyze_shipments(source, holidays)
    except (OSError, UnicodeError, pd.errors.ParserError, ValueError) as error:
        st.error(f"Could not load or process the report inputs: {error}")
        st.stop()

    issues = holiday_issues + issues
    metrics_due = checks["due_shipments"]
    metrics_on_time = checks["on_time_shipments"]
    metrics_breached = checks["breached_shipments"]
    total_percent = metrics_breached / metrics_due * 100 if metrics_due else 0.0

    columns = st.columns(4)
    columns[0].metric("Shipments due", metrics_due)
    columns[1].metric("Delivered on time", metrics_on_time)
    columns[2].metric("Shipments breached", metrics_breached)
    columns[3].metric("Breach percentage", f"{total_percent:.2f}%")
    st.caption(
        "Breach percentage = breached shipments ÷ shipments due × 100. "
        "A delivery exactly at its adjusted deadline is late."
    )

    st.subheader("Hub-wise delivery report")
    hubs = ["All hubs"] + summary["Hub"].tolist()
    selected_hub = st.selectbox("Filter by hub", hubs)
    visible_summary = (
        summary if selected_hub == "All hubs" else summary[summary["Hub"] == selected_hub]
    )
    st.dataframe(
        visible_summary.style.format({"Breach percentage": "{:.2f}%"}),
        width="stretch",
        hide_index=True,
    )

    visible_data = data if selected_hub == "All hubs" else data[data["hub"] == selected_hub]
    st.subheader("Breached shipments")
    breached = visible_data[visible_data["is_breached"]]
    if breached.empty:
        st.info("No breached shipments for the selected hub.")
    else:
        st.dataframe(
            breached[["shipment_id", "hub", "adjusted_deadline", "delivery_as_of_report", "status"]],
            width="stretch",
            hide_index=True,
        )

    st.subheader("Undelivered shipments")
    undelivered = visible_data[visible_data["is_undelivered"]]
    if undelivered.empty:
        st.info("No undelivered shipments for the selected hub.")
    else:
        st.dataframe(
            undelivered[["shipment_id", "hub", "adjusted_deadline", "status"]],
            width="stretch",
            hide_index=True,
        )

    st.subheader("Data quality")
    st.write(
        f"Source records: **{checks['input_records']}** · "
        f"Unique shipment IDs: **{checks['unique_shipment_ids']}** · "
        f"Duplicate-ID rows: **{checks['duplicate_id_rows']}** · "
        f"Blank delivery dates (treated as undelivered): **{checks['missing_delivery_dates']}** · "
        f"Invalid non-empty dates: **{checks['invalid_nonempty_dates']}**"
    )
    if issues:
        st.dataframe(pd.DataFrame(issues), width="stretch", hide_index=True)
    else:
        st.success("No data-quality issues were found.")

    st.subheader("Shipment-level status")
    status_columns = [
        "shipment_id",
        "hub",
        "created_at",
        "promised_by",
        "adjusted_deadline",
        "delivered_at",
        "delivery_as_of_report",
        "status",
    ]
    st.dataframe(
        visible_data[status_columns].sort_values(["hub", "shipment_id"]),
        width="stretch",
        hide_index=True,
    )


if __name__ == "__main__":
    render_report()
