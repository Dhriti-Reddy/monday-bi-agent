"""
tools.py

The actual "business intelligence" functions exposed to the LLM as callable
tools. Each function:
  - operates on the cached, cleaned DataStore (no re-fetching per call)
  - is schema-flexible: finds relevant columns by fuzzy name match instead
    of hardcoded column titles, so it survives column renames in monday.com
  - returns a dict with both the numeric answer AND explicit caveats about
    data completeness, so the agent can talk about confidence, not just
    numbers
"""

from __future__ import annotations
import re
import pandas as pd
from typing import Optional, Dict, Any, List
from datetime import datetime

from data_pipeline import DataStore


def _find_col(df: pd.DataFrame, hints: List[str]) -> Optional[str]:
    for col in df.columns:
        c = col.lower()
        if any(h in c for h in hints):
            return col
    return None


def _quarter_to_daterange(quarter_str: str, year: Optional[int] = None):
    """
    Very forgiving quarter parser: accepts 'Q1', 'this quarter', 'Q3 2026', etc.
    Falls back to the current real-world quarter if it can't parse a number.
    """
    now = datetime.utcnow()
    year = year or now.year
    m = re.search(r"Q([1-4])", quarter_str, re.IGNORECASE)
    if m:
        q = int(m.group(1))
    else:
        q = (now.month - 1) // 3 + 1  # current quarter as fallback
    start_month = (q - 1) * 3 + 1
    start = datetime(year, start_month, 1)
    end_month = start_month + 2
    if end_month == 12:
        end = datetime(year, 12, 31)
    else:
        end = datetime(year, end_month + 1, 1)
    return start, end


def pipeline_summary(store: DataStore, sector: Optional[str] = None,
                      status: Optional[str] = None,
                      quarter: Optional[str] = None) -> Dict[str, Any]:
    """Summarize deal pipeline, optionally filtered by sector / status / quarter."""
    store.ensure_loaded()
    df = store.deals.df.copy()

    sector_col = _find_col(df, ["sector", "industry", "vertical"])
    status_col = _find_col(df, ["deal status", "status"])
    value_col = _find_col(df, ["value", "amount", "revenue"])
    prob_col = _find_col(df, ["probability"])
    date_col = _find_col(df, ["close date", "tentative"]) or _find_col(df, ["date"])

    caveats = []

    if sector and sector_col:
        before = len(df)
        df = df[df[sector_col].astype(str).str.contains(sector, case=False, na=False)]
        if len(df) == 0:
            caveats.append(
                f"No deals matched sector '{sector}'. Available sector values: "
                f"{sorted(store.deals.df[sector_col].dropna().unique().tolist())[:10]}"
            )
    elif sector and not sector_col:
        caveats.append("No sector/industry column found on the Deals board — cannot filter by sector.")

    if status and status_col:
        df = df[df[status_col].astype(str).str.contains(status, case=False, na=False)]

    if quarter and date_col:
        start, end = _quarter_to_daterange(quarter)
        df = df[df[date_col].apply(lambda d: isinstance(d, (pd.Timestamp, datetime)) and start <= d <= end)]
    elif quarter and not date_col:
        caveats.append("No usable date column found — cannot filter by quarter.")

    total_deals = len(df)
    total_value = float(df[value_col].dropna().sum()) if value_col else None
    avg_prob = float(df[prob_col].dropna().mean()) if prob_col else None
    missing_value_count = int(df[value_col].isna().sum()) if value_col else None

    breakdown = {}
    if status_col:
        breakdown = df[status_col].value_counts(dropna=False).to_dict()

    if value_col and missing_value_count:
        caveats.append(
            f"{missing_value_count} of {total_deals} matching deals have no recorded deal value; "
            "totals below only reflect deals with a known value."
        )

    return {
        "total_deals": total_deals,
        "total_value": total_value,
        "avg_closure_probability": avg_prob,
        "status_breakdown": breakdown,
        "caveats": caveats,
    }


def work_order_summary(store: DataStore, status: Optional[str] = None,
                        nature_of_work: Optional[str] = None) -> Dict[str, Any]:
    """Summarize work order execution status, optionally filtered."""
    store.ensure_loaded()
    df = store.work_orders.df.copy()

    status_col = _find_col(df, ["execution status", "status"])
    nature_col = _find_col(df, ["nature of work", "nature"])

    caveats = []

    if status and status_col:
        df = df[df[status_col].astype(str).str.contains(status, case=False, na=False)]
    if nature_of_work and nature_col:
        df = df[df[nature_col].astype(str).str.contains(nature_of_work, case=False, na=False)]

    breakdown = df[status_col].value_counts(dropna=False).to_dict() if status_col else {}

    if status_col:
        missing = int(df[status_col].isna().sum())
        if missing:
            caveats.append(f"{missing} of {len(df)} matching work orders have no recorded execution status.")

    return {
        "total_work_orders": len(df),
        "status_breakdown": breakdown,
        "caveats": caveats,
    }


def cross_reference_client(store: DataStore, client_identifier: str) -> Dict[str, Any]:
    """
    Join Deals and Work Orders for a given client/company code or name.
    Useful for 'what's the full picture with COMPANY005' style questions.
    """
    store.ensure_loaded()
    deals_df = store.deals.df
    wo_df = store.work_orders.df

    deals_client_col = _find_col(deals_df, ["client code", "customer", "company"])
    wo_client_col = _find_col(wo_df, ["customer", "client", "company"])

    caveats = []
    matched_deals, matched_wo = [], []

    if deals_client_col:
        matched_deals = deals_df[
            deals_df[deals_client_col].astype(str).str.contains(client_identifier, case=False, na=False)
        ].to_dict("records")
    else:
        caveats.append("Could not find a client/company column on the Deals board.")

    if wo_client_col:
        matched_wo = wo_df[
            wo_df[wo_client_col].astype(str).str.contains(client_identifier, case=False, na=False)
        ].to_dict("records")
    else:
        caveats.append("Could not find a client/company column on the Work Orders board.")

    if not matched_deals and not matched_wo:
        caveats.append(f"No records found matching '{client_identifier}' on either board.")

    return {
        "matched_deals": matched_deals,
        "matched_work_orders": matched_wo,
        "caveats": caveats,
    }


def data_quality_report(store: DataStore) -> Dict[str, Any]:
    """Expose the raw data-quality caveats to the agent directly if asked."""
    store.ensure_loaded()
    return {
        "deals_quality": store.deals.quality_report,
        "work_orders_quality": store.work_orders.quality_report,
        "summary": store.data_quality_summary(),
    }


def leadership_update(store: DataStore) -> Dict[str, Any]:
    """
    Prepares a structured leadership-update payload: pipeline health,
    at-risk items, operational status, and flagged data gaps.
    The agent turns this into prose; we just assemble the structured facts
    here so numbers are computed once, consistently.
    """
    store.ensure_loaded()
    pipeline = pipeline_summary(store)
    ops = work_order_summary(store)
    quality = store.data_quality_summary()

    deals_df = store.deals.df
    status_col = _find_col(deals_df, ["deal status", "status"])
    prob_col = _find_col(deals_df, ["probability"])

    at_risk = []
    if status_col and prob_col:
        risky = deals_df[
            (deals_df[status_col].astype(str).str.lower().isin(["open", "in progress"]))
            & (deals_df[prob_col].fillna(100) < 30)
        ]
        at_risk = risky.get(_find_col(deals_df, ["deal name", "name"]) or "_item_name", pd.Series(dtype=str)).tolist()

    return {
        "pipeline_summary": pipeline,
        "operations_summary": ops,
        "at_risk_deals": at_risk[:10],
        "data_quality_notes": quality,
    }
