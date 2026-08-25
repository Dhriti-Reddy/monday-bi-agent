# Decision Log

## Key assumptions

1. **The Deals board's sector column uses different labels than founders'
   natural phrasing.** A sector/industry field does exist on the Deals
   board (values like "Renewables," "Powerline," "Mining"), but the
   assignment's example question ("energy sector") doesn't match any
   value verbatim. **Assumption/behavior:** rather than silently
   guessing which sector the user means, or failing outright, the agent
   surfaces the actual available sector values and asks the user to
   confirm the closest match (e.g. "Renewables" for "energy") before
   running the query. This was chosen deliberately over fuzzy-guessing
   silently, since picking the wrong sector for a founder-level pipeline
   number is worse than one extra clarifying question.
2. **Client/company matching between boards is done via partial string
   match on company code columns** ("Client Code" on Deals, "Customer
   Name..." on Work Orders), since no formal foreign-key relationship
   exists between the two boards in monday.com.
3. **"This quarter" defaults to the current real-world calendar quarter**
   unless the user specifies a year/quarter explicitly. The agent is
   instructed to state this assumption in its answer rather than silently
   guessing.
4. **Column titles, not monday.com's internal column IDs, are the contract**
   between monday.com and the app. This was chosen so the agent keeps
   working if someone renames or reorders columns later — but it does mean
   a renamed column with very different wording could stop being detected
   by the fuzzy matchers in `data_pipeline.py` / `tools.py`.
5. **Missing values are preserved as nulls, never imputed.** E.g. a deal
   with no recorded value is excluded from value totals but still counted
   in deal counts, with an explicit caveat surfaced to the user. Silently
   filling in a guessed number felt riskier for founder-level decisions
   than showing an honest gap.

## Trade-offs

| Decision | Chosen | Alternative considered | Why |
|---|---|---|---|
| Integration method | monday.com REST/GraphQL API directly | MCP server | API is faster to stand up solo in a 6-hour window and equally satisfies the "MCP or API" requirement; MCP would add a protocol layer with no functional benefit at this scale. |
| Agent framework | Manual tool-calling loop against Groq | LangGraph | LangGraph is great for complex multi-step graphs, but for 5 flat tools a manual loop is easier to read, debug live during a demo, and has fewer moving parts to break under time pressure. |
| Data freshness | Cached in-memory per session, manual "Refresh data" button | Live query on every message | Reduces load on the monday.com API and keeps responses fast; a manual refresh button keeps the demo predictable, at the cost of not being real-time by default. |
| Column matching | Fuzzy keyword matching on column titles | Hardcoded column IDs | Directly required by the brief ("do not hardcode CSV data" / must query dynamically); fuzzy matching is the most robust way to stay schema-flexible without a manual column-mapping config step. |
| Hosting | Streamlit Community Cloud | Custom Flask/FastAPI + frontend | Free, fast to deploy, gives a testable public link with minimal frontend work — appropriate for the time budget. |

## How "leadership updates" was interpreted

Rather than generating a polished slide deck or document (out of scope
for 6 hours), the agent supports a **structured summary command**
("prepare a leadership update...") that assembles: pipeline health
(deal counts, value, status breakdown), operations status (work order
completion breakdown), a short list of at-risk open deals (low closure
probability), and a rollup of current data quality gaps. The LLM turns
this structured payload into short, scannable prose suitable for pasting
into an email or Slack update. This was chosen over a formatted
document/PDF because the underlying content — accurate, caveated numbers
pulled live from monday.com — matters more than presentation polish
within the time available, and it's directly reusable for whatever
format (doc, email, deck) a founder actually wants that week.

## What I'd do differently with more time

1. **Add a formal join key** between Deals and Work Orders (e.g. a shared
   Deal ID column) instead of relying on fuzzy company-code matching,
   which is a real source of missed or false matches.
2. **Add a canonical alias mapping for sector names** (e.g. "energy" →
   "Renewables"/"Powerline") so common founder phrasing resolves
   automatically to the board's actual sector taxonomy in the obvious
   cases, while still asking for confirmation when genuinely ambiguous —
   reducing clarifying-question friction without risking a silent wrong
   answer.
3. **Persist the data-quality report over time** (e.g. in a lightweight
   store) so the agent could answer "has our data quality improved this
   month?" instead of only a point-in-time snapshot.
4. **Add automated tests** for the fuzzy column matchers and date parser,
   since silent mis-detection of a column is the riskiest failure mode in
   a schema-flexible design like this.
5. **Support exporting a leadership update as a formatted document**
   (e.g. a one-page PDF/Doc) rather than chat-only prose, for teams that
   want something to literally forward.
6. **Rate-limit / retry tuning** for the monday.com API under heavier data
   volumes, and pagination performance testing beyond the ~350-item sample.
