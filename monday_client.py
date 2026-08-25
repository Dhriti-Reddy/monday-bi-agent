"""
monday_client.py

Thin wrapper around monday.com's GraphQL API (v2).
Design goal: NEVER hardcode column IDs or CSV data. Everything is pulled
dynamically from the board's live schema + items, so the agent always
reflects whatever is currently in monday.com.
"""

import os
import time
import requests
from typing import Any, Dict, List

MONDAY_API_URL = "https://api.monday.com/v2"


class MondayClientError(Exception):
    pass


class MondayClient:
    def __init__(self, api_token: str | None = None):
        self.api_token = api_token or os.environ.get("MONDAY_API_TOKEN")
        if not self.api_token:
            raise MondayClientError(
                "MONDAY_API_TOKEN is not set. Add it as an environment variable "
                "or Streamlit secret."
            )
        self.headers = {
            "Authorization": self.api_token,
            "Content-Type": "application/json",
            "API-Version": "2024-10",
        }

    def _post(self, query: str, variables: Dict[str, Any] | None = None) -> Dict[str, Any]:
        payload = {"query": query, "variables": variables or {}}
        for attempt in range(3):
            try:
                resp = requests.post(
                    MONDAY_API_URL, json=payload, headers=self.headers, timeout=30
                )
            except requests.RequestException as e:
                if attempt == 2:
                    raise MondayClientError(f"Network error calling monday.com API: {e}")
                time.sleep(1.5 * (attempt + 1))
                continue

            if resp.status_code == 429:
                # rate limited - backoff and retry
                time.sleep(2 * (attempt + 1))
                continue

            data = resp.json()
            if "errors" in data:
                raise MondayClientError(f"monday.com API error: {data['errors']}")
            return data["data"]

        raise MondayClientError("monday.com API rate-limited after 3 retries.")

    def get_board_columns(self, board_id: str) -> List[Dict[str, str]]:
        """Return [{id, title, type}] for every column on the board."""
        query = """
        query ($boardId: [ID!]) {
          boards(ids: $boardId) {
            columns { id title type }
          }
        }
        """
        data = self._post(query, {"boardId": [board_id]})
        boards = data.get("boards") or []
        if not boards:
            raise MondayClientError(f"Board {board_id} not found or not accessible.")
        return boards[0]["columns"]

    def get_board_items(self, board_id: str, page_size: int = 100) -> List[Dict[str, Any]]:
        """
        Fetch ALL items on a board, paginating with cursor.
        Returns a list of dicts: {id, name, column_values: [{id, title, text, value}]}
        """
        items: List[Dict[str, Any]] = []
        cursor = None

        query = """
        query ($boardId: [ID!], $limit: Int!, $cursor: String) {
          boards(ids: $boardId) {
            items_page(limit: $limit, cursor: $cursor) {
              cursor
              items {
                id
                name
                column_values {
                  id
                  text
                  value
                  column { title type }
                }
              }
            }
          }
        }
        """

        while True:
            variables = {"boardId": [board_id], "limit": page_size, "cursor": cursor}
            data = self._post(query, variables)
            boards = data.get("boards") or []
            if not boards:
                break
            items_page = boards[0]["items_page"]
            items.extend(items_page["items"])
            cursor = items_page.get("cursor")
            if not cursor:
                break

        return items

    def get_board_as_records(self, board_id: str) -> List[Dict[str, Any]]:
        """
        Convenience method: returns a list of flat dicts keyed by column TITLE
        (human-readable, e.g. "Deal Status", "Close Date (A)") rather than
        monday's internal column ids. This is what the rest of the app consumes.
        """
        raw_items = self.get_board_items(board_id)
        records = []
        for item in raw_items:
            record = {"_item_id": item["id"], "_item_name": item["name"]}
            for cv in item["column_values"]:
                title = cv["column"]["title"]
                # 'text' is monday's human-readable rendering of the value
                # (dates, statuses, numbers all come through here as plain text)
                record[title] = cv["text"] if cv["text"] not in (None, "") else None
            records.append(record)
        return records
