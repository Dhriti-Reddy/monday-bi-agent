"""
data_pipeline.py

Handles the messy-real-world-data problem:
  - normalizes dates into a single format
  - normalizes free-text categorical fields (sector, status, etc.) via
    simple canonicalization (lowercase, strip, common alias mapping)
  - tracks data quality issues per column so the agent can surface caveats
  - caches cleaned dataframes in memory with a manual refresh() hook

This module is intentionally schema-flexible: it does NOT assume exact
column names, since monday.com column titles can be edited by the user.
It looks for columns by fuzzy keyword match (e.g. anything containing
"date" is treated as a date column) so the pipeline keeps working even
if columns get renamed.
"""

from __future__ import annotations
import re
import pandas as pd
from datetime import datetime
from typing import Dict, Any, List, Tuple

from monday_client import MondayClient

# ---- simple canonicalization maps -----------------------------------------
# Extend these as you discover more real-world variants in your data.
SECTOR_ALIASES = {
    "energy": "Energy",
    "energy sector": "Energy",
    "power": "Energy",
    "oil & gas": "Energy",
    "oil and gas": "Energy",
    "infra": "Infrastructure",
    "infrastructure": "Infrastructure",
    "mining": "Mining",
    "agri": "Agriculture",
    "agriculture": "Agriculture",
    "construction": "Construction",
    "telecom": "Telecom",
    "telecommunications": "Telecom",
}

STATUS_ALIASES = {
    "won": "Won",
    "closed won": "Won",
    "lost": "Lost",
    "closed lost": "Lost",
    "in progress": "In Progress",
    "ongoing": "In Progress",
    "open": "Open",
    "pending": "Open",
    "not started": "Not Started",
    "completed": "Completed",
    "done": "Completed",
}

DATE_COL_HINTS = ["date", "close date", "tentative", "due", "delivery"]
SECTOR_COL_HINTS = ["sector", "industry", "vertical"]
STATUS_COL_HINTS = ["status"]
NUMERIC_COL_HINTS = ["value", "amount", "budget", "probability", "revenue", "cost"]


def _looks_like(col_name: str, hints: List[str]) -> bool:
    c = col_name.lower()
    return any(h in c for h in hints)


def _parse_date_safe(value: Any):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, str):
        for fmt in (
            "%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%b %d, %Y",
            "%B %d, %Y", "%d-%b-%Y", "%d-%m-%Y", "%m-%d-%Y",
        ):
            try:
                return datetime.strptime(value.strip(), fmt)
            except ValueError:
                continue
        # fall back to pandas' flexible parser
        try:
            return pd.to_datetime(value, errors="coerce")
        except Exception:
            return None
    return value


def _clean_numeric(value: Any):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    s = re.sub(r"[^\d.\-]", "", str(value))
    if s in ("", "-", "."):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _canonicalize(value: Any, alias_map: Dict[str, str]) -> Any:
    if value is None:
        return None
    key = str(value).strip().lower()
    return alias_map.get(key, str(value).strip())


class CleanedBoard:
    """Holds a cleaned dataframe + a data-quality report for one board."""

    def __init__(self, name: str, df: pd.DataFrame, quality_report: Dict[str, Any]):
        self.name = name
        self.df = df
        self.quality_report = quality_report


def clean_records(board_name: str, records: List[Dict[str, Any]]) -> CleanedBoard:
    df = pd.DataFrame(records)
    quality_report: Dict[str, Any] = {"row_count": len(df), "columns": {}}

    for col in df.columns:
        if col.startswith("_"):
            continue

        null_count_before = df[col].isna().sum() + (df[col] == "").sum()

        if _looks_like(col, DATE_COL_HINTS):
            df[col] = df[col].apply(_parse_date_safe)
        elif _looks_like(col, SECTOR_COL_HINTS):
            df[col] = df[col].apply(lambda v: _canonicalize(v, SECTOR_ALIASES))
        elif _looks_like(col, STATUS_COL_HINTS):
            df[col] = df[col].apply(lambda v: _canonicalize(v, STATUS_ALIASES))
        elif _looks_like(col, NUMERIC_COL_HINTS):
            df[col] = df[col].apply(_clean_numeric)
        else:
            # generic text cleanup: strip whitespace, unify casing of blanks
            df[col] = df[col].apply(lambda v: v.strip() if isinstance(v, str) else v)

        null_count_after = df[col].isna().sum()
        pct_missing = round(100 * null_count_after / max(len(df), 1), 1)
        quality_report["columns"][col] = {
            "missing_count": int(null_count_after),
            "missing_pct": pct_missing,
        }

    return CleanedBoard(board_name, df, quality_report)


class DataStore:
    """
    In-memory cache of cleaned Deals + Work Orders boards.
    Call refresh() to re-pull from monday.com; everything else reads
    from the cached dataframes so the agent isn't hitting the API on
    every single question.
    """

    def __init__(self, deals_board_id: str, work_orders_board_id: str, client: MondayClient | None = None):
        self.deals_board_id = deals_board_id
        self.work_orders_board_id = work_orders_board_id
        self.client = client or MondayClient()
        self.deals: CleanedBoard | None = None
        self.work_orders: CleanedBoard | None = None
        self.last_refreshed: datetime | None = None

    def refresh(self):
        deals_records = self.client.get_board_as_records(self.deals_board_id)
        wo_records = self.client.get_board_as_records(self.work_orders_board_id)
        self.deals = clean_records("Deals", deals_records)
        self.work_orders = clean_records("Work Orders", wo_records)
        self.last_refreshed = datetime.utcnow()

    def ensure_loaded(self):
        if self.deals is None or self.work_orders is None:
            self.refresh()

    def data_quality_summary(self) -> str:
        """Human-readable caveats for the agent to weave into answers."""
        self.ensure_loaded()
        lines = []
        for board in (self.deals, self.work_orders):
            for col, stats in board.quality_report["columns"].items():
                if stats["missing_pct"] >= 15:
                    lines.append(
                        f"- {board.name} / '{col}': {stats['missing_pct']}% missing "
                        f"({stats['missing_count']} of {board.quality_report['row_count']} rows)"
                    )
        if not lines:
            return "No major data quality issues detected (all key fields >85% populated)."
        return "Notable data gaps:\n" + "\n".join(lines)
