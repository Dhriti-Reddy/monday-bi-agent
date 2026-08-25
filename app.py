import streamlit as st
from datetime import datetime

from data_pipeline import DataStore
from monday_client import MondayClient
from agent import BIAgent

st.set_page_config(
    page_title="Skylark BI Console",
    page_icon=None,
    layout="centered",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Design system — mission-console aesthetic for a drone operations business.
# JetBrains Mono for data/labels, Inter for prose. Dark instrument-panel
# palette. No emoji, no default avatars — status is communicated through
# color and typography instead.
# ---------------------------------------------------------------------------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600;700&family=Inter:wght@400;500;600&display=swap');

:root {
    --bg: #0B0F14;
    --panel: #131A21;
    --panel-2: #171F27;
    --border: #212B33;
    --text: #E6EDF3;
    --muted: #7E8B99;
    --amber: #F2A93B;
    --teal: #4FD1C5;
    --red: #E5654A;
}

html, body, [class*="css"] { font-family: 'Inter', sans-serif; }
.stApp { background: var(--bg); color: var(--text); }

/* Kill Streamlit chrome */
#MainMenu, header[data-testid="stHeader"], footer { visibility: hidden; height: 0; }
.block-container { padding-top: 1.5rem; max-width: 780px; }

/* ---- Console header ---- */
.console-header {
    border: 1px solid var(--border);
    background: var(--panel);
    border-radius: 4px;
    padding: 18px 22px;
    margin-bottom: 22px;
}
.console-eyebrow {
    font-family: 'JetBrains Mono', monospace;
    font-size: 11px;
    letter-spacing: 0.18em;
    color: var(--muted);
    text-transform: uppercase;
    margin-bottom: 6px;
}
.console-title {
    font-family: 'Inter', sans-serif;
    font-weight: 600;
    font-size: 22px;
    color: var(--text);
    margin: 0 0 4px 0;
}
.console-sub {
    font-size: 13px;
    color: var(--muted);
    margin: 0;
}

/* ---- Status strip ---- */
.status-strip {
    display: flex;
    gap: 0;
    border: 1px solid var(--border);
    border-radius: 4px;
    overflow: hidden;
    margin-bottom: 22px;
}
.status-cell {
    flex: 1;
    background: var(--panel);
    padding: 12px 16px;
    border-right: 1px solid var(--border);
}
.status-cell:last-child { border-right: none; }
.status-label {
    font-family: 'JetBrains Mono', monospace;
    font-size: 10px;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--muted);
    margin-bottom: 4px;
}
.status-value {
    font-family: 'JetBrains Mono', monospace;
    font-size: 18px;
    font-weight: 600;
    color: var(--text);
}
.status-value.live { color: var(--teal); }
.status-value.err { color: var(--red); }
.pulse-dot {
    display: inline-block;
    width: 7px; height: 7px;
    border-radius: 50%;
    background: var(--teal);
    margin-right: 7px;
    box-shadow: 0 0 0 0 rgba(79,209,197,0.6);
    animation: pulse 2s infinite;
}
@keyframes pulse {
    0% { box-shadow: 0 0 0 0 rgba(79,209,197,0.5); }
    70% { box-shadow: 0 0 0 6px rgba(79,209,197,0); }
    100% { box-shadow: 0 0 0 0 rgba(79,209,197,0); }
}

/* ---- Chat bubbles (custom, replacing st.chat_message) ---- */
.msg-row { display: flex; margin-bottom: 14px; }
.msg-row.user { justify-content: flex-end; }
.msg-row.assistant { justify-content: flex-start; }

.msg-bubble {
    max-width: 82%;
    padding: 12px 16px;
    border-radius: 4px;
    font-size: 14.5px;
    line-height: 1.55;
}
.msg-bubble.user {
    background: rgba(242,169,59,0.08);
    border: 1px solid rgba(242,169,59,0.35);
    color: var(--text);
    font-family: 'JetBrains Mono', monospace;
    font-size: 13.5px;
}
.msg-bubble.assistant {
    background: var(--panel);
    border: 1px solid var(--border);
    border-left: 2px solid var(--teal);
    color: var(--text);
}
.msg-tag {
    font-family: 'JetBrains Mono', monospace;
    font-size: 9.5px;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--muted);
    margin-bottom: 6px;
    display: block;
}

/* ---- Sidebar ---- */
section[data-testid="stSidebar"] {
    background: var(--panel-2);
    border-right: 1px solid var(--border);
}
section[data-testid="stSidebar"] .stMarkdown, section[data-testid="stSidebar"] p {
    font-family: 'JetBrains Mono', monospace;
    font-size: 12.5px;
}

/* ---- Chat input ---- */
[data-testid="stChatInput"] textarea {
    font-family: 'JetBrains Mono', monospace !important;
    background: var(--panel) !important;
    border: 1px solid var(--border) !important;
    color: var(--text) !important;
}
[data-testid="stChatInput"] {
    background: transparent !important;
}

/* buttons */
.stButton button {
    background: var(--panel);
    border: 1px solid var(--border);
    color: var(--text);
    font-family: 'JetBrains Mono', monospace;
    font-size: 12px;
    letter-spacing: 0.05em;
}
.stButton button:hover {
    border-color: var(--teal);
    color: var(--teal);
}
</style>
""", unsafe_allow_html=True)


def get_secret(key: str) -> str | None:
    if key in st.secrets:
        return st.secrets[key]
    import os
    return os.environ.get(key)


@st.cache_resource(show_spinner=False)
def load_store() -> DataStore:
    client = MondayClient(api_token=get_secret("MONDAY_API_TOKEN"))
    store = DataStore(
        deals_board_id=get_secret("DEALS_BOARD_ID"),
        work_orders_board_id=get_secret("WORK_ORDERS_BOARD_ID"),
        client=client,
    )
    store.refresh()
    return store


@st.cache_resource(show_spinner=False)
def load_agent(_store: DataStore) -> BIAgent:
    return BIAgent(store=_store, groq_api_key=get_secret("GROQ_API_KEY"))


# ---- Header ----
st.markdown("""
<div class="console-header">
    <div class="console-eyebrow">Skylark Drones · Internal</div>
    <div class="console-title">Business Intelligence Console</div>
    <p class="console-sub">Live query interface over Deals and Work Orders — monday.com source of record.</p>
</div>
""", unsafe_allow_html=True)

# ---- Connect + status strip ----
try:
    store = load_store()
    connection_ok = True
except Exception as e:
    connection_ok = False
    connection_error = str(e)

if connection_ok:
    st.markdown(f"""
    <div class="status-strip">
        <div class="status-cell">
            <div class="status-label">Link status</div>
            <div class="status-value live"><span class="pulse-dot"></span>Nominal</div>
        </div>
        <div class="status-cell">
            <div class="status-label">Deals board</div>
            <div class="status-value">{len(store.deals.df)} rows</div>
        </div>
        <div class="status-cell">
            <div class="status-label">Work orders board</div>
            <div class="status-value">{len(store.work_orders.df)} rows</div>
        </div>
        <div class="status-cell">
            <div class="status-label">Last sync</div>
            <div class="status-value">{store.last_refreshed.strftime('%H:%M:%S')} UTC</div>
        </div>
    </div>
    """, unsafe_allow_html=True)
else:
    st.markdown(f"""
    <div class="status-strip">
        <div class="status-cell">
            <div class="status-label">Link status</div>
            <div class="status-value err">Disconnected</div>
        </div>
    </div>
    """, unsafe_allow_html=True)
    st.error(f"Could not connect to monday.com: {connection_error}")
    st.stop()

# ---- Sidebar ----
with st.sidebar:
    st.markdown("**SYSTEM**")
    st.caption(f"Model: openai/gpt-oss-120b via Groq")
    st.caption(f"Boards: Deals · Work Orders")
    if st.button("↻ Force resync"):
        store.refresh()
        st.rerun()
    st.markdown("---")
    st.markdown("**DATA QUALITY LOG**")
    st.caption(store.data_quality_summary())

# ---- Conversation state ----
if "messages" not in st.session_state:
    st.session_state.messages = []

# ---- Render conversation (custom bubbles, no avatars) ----
for msg in st.session_state.messages:
    role = msg["role"]
    tag = "Operator query" if role == "user" else "Console response"
    st.markdown(f"""
    <div class="msg-row {role}">
        <div class="msg-bubble {role}">
            <span class="msg-tag">{tag}</span>
            {msg["content"]}
        </div>
    </div>
    """, unsafe_allow_html=True)

# ---- Input ----
if prompt := st.chat_input("Query the pipeline, e.g. 'pipeline health for renewables this quarter'"):
    st.session_state.messages.append({"role": "user", "content": prompt})
    st.markdown(f"""
    <div class="msg-row user">
        <div class="msg-bubble user">
            <span class="msg-tag">Operator query</span>
            {prompt}
        </div>
    </div>
    """, unsafe_allow_html=True)

    with st.spinner("Querying monday.com and reasoning over results..."):
        try:
            agent = load_agent(store)
            reply = agent.respond(st.session_state.messages)
        except Exception as e:
            reply = f"Something went wrong answering that: {e}"

    st.markdown(f"""
    <div class="msg-row assistant">
        <div class="msg-bubble assistant">
            <span class="msg-tag">Console response</span>
            {reply}
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.session_state.messages.append({"role": "assistant", "content": reply})
