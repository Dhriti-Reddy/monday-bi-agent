# Skylark Drones — Monday.com BI Agent

A conversational agent that answers founder-level business questions by
querying live data from two monday.com boards (Deals and Work Orders),
handling real-world messy data gracefully.

## Architecture

```
User (Streamlit chat)
        │
        ▼
  app.py  ──────────────► DataStore (data_pipeline.py)
        │                        │
        │                        ▼
        │                 MondayClient (monday_client.py)
        │                        │
        │                        ▼
        │                 monday.com GraphQL API
        │
        ▼
  BIAgent (agent.py)
        │  (Groq LLM + tool-calling loop)
        ▼
  tools.py  ── pipeline_summary / work_order_summary /
               cross_reference_client / data_quality_report /
               leadership_update
```

**Flow of a query:**
1. User types a question in the Streamlit chat.
2. `BIAgent` sends the conversation + tool definitions to Groq's LLM.
3. The LLM decides which tool(s) to call (e.g. `pipeline_summary(sector="Energy", quarter="Q3 2026")`).
4. Tools query the in-memory cleaned dataframes (never the raw monday.com
   response directly), which are refreshed via `DataStore.refresh()`.
5. Tool results (numbers + `caveats`) are fed back to the LLM, which
   synthesizes a founder-friendly answer that includes any relevant data
   quality caveats.

### Why this structure
- **`monday_client.py`** never hardcodes column IDs — it reads the board
  schema dynamically and returns records keyed by column *title*. This
  means the agent keeps working even if columns are renamed or reordered
  in monday.com (a real risk mentioned in the assignment: "do not
  hardcode CSV data").
- **`data_pipeline.py`** is schema-flexible too: it finds date/sector/status/
  numeric columns by fuzzy keyword matching rather than exact names, and
  produces a **data quality report** (missing % per column) alongside the
  cleaned data.
- **`tools.py`** contains the actual BI logic as small, single-purpose
  functions — easier for the LLM to call reliably than one giant
  "query everything" tool, and easier to test/debug independently.
- **`agent.py`** is a minimal manual tool-calling loop against Groq
  (OpenAI-compatible function calling) — no heavy agent framework, so the
  whole thing is readable in one sitting and has almost no failure
  surface from framework internals.

## Setup: monday.com

1. Import your two CSVs as separate boards (already done for this
   submission — see Decision Log for board IDs used).
2. Ensure the Deals board has recognizable columns for: deal name,
   client/company code, deal status, close date, deal value, and
   (ideally) a sector/industry column. Ensure Work Orders has: item name,
   customer code, execution status, and relevant dates.
   > Note: the sample data provided does not include an explicit
   > "sector" column — see Decision Log for how this is handled.
3. Generate a **Personal API Token**: monday.com avatar → Admin/Developers
   → API → generate token.
4. Get each board's ID from its URL:
   `https://<workspace>.monday.com/boards/<BOARD_ID>`

## Setup: running locally

```bash
git clone <this-repo>
cd monday_bi_agent
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
# edit .streamlit/secrets.toml with your real MONDAY_API_TOKEN,
# DEALS_BOARD_ID, WORK_ORDERS_BOARD_ID, and GROQ_API_KEY
streamlit run app.py
```

## Setup: deploying (Streamlit Community Cloud)

1. Push this repo to GitHub (make sure `.streamlit/secrets.toml` is
   **not** committed — it's in `.gitignore`).
2. Go to https://share.streamlit.io → "New app" → point at your repo,
   branch `main`, file `app.py`.
3. In the app's **Settings → Secrets**, paste:
   ```toml
   MONDAY_API_TOKEN = "..."
   DEALS_BOARD_ID = "..."
   WORK_ORDERS_BOARD_ID = "..."
   GROQ_API_KEY = "..."
   ```
4. Deploy. You'll get a public `*.streamlit.app` URL to share.

## Example questions to try

- "How's our pipeline looking for the energy sector this quarter?"
- "What's the status of our work orders — how many are still in progress?"
- "Give me everything you have on COMPANY005."
- "Prepare a leadership update on pipeline and operations."
- "What data quality issues should I know about?"

## Files

| File | Purpose |
|---|---|
| `monday_client.py` | GraphQL wrapper, dynamic schema + item fetching |
| `data_pipeline.py` | Cleaning, normalization, data quality reporting |
| `tools.py` | BI query functions exposed to the LLM |
| `agent.py` | Groq tool-calling loop + system prompt |
| `app.py` | Streamlit chat interface |
| `DECISION_LOG.md` | Assumptions, trade-offs, and interpretation notes |
