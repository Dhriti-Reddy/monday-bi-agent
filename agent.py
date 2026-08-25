"""
agent.py

Conversational BI agent. Uses Groq's OpenAI-compatible chat completions API
with function/tool calling. Kept deliberately simple (a manual tool-call
loop) rather than a heavier framework, so it's easy to read, debug, and
deploy within a short build window.
"""

import os
import json
from groq import Groq

from data_pipeline import DataStore
import tools as bi_tools

MODEL_NAME = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")

SYSTEM_PROMPT = """You are a business intelligence assistant for Skylark Drones' \
founders and execs. You answer questions about the sales pipeline (Deals board) \
and project execution (Work Orders board) in monday.com.

Rules you must follow:
1. Always use the provided tools to get real data — never invent numbers.
2. The underlying data is known to be messy (missing values, inconsistent \
   naming). When a tool result includes "caveats", you MUST mention the \
   relevant ones in your answer, briefly and plainly (e.g. "note: 18% of \
   deals in this segment have no recorded value").
3. If a question is ambiguous (e.g. "this quarter" with no year, or a vague \
   sector name), ask ONE short clarifying question before calling tools — \
   unless a reasonable default is obvious, in which case state the \
   assumption you're making and proceed.
4. Give founder-level answers: lead with the headline insight, then support \
   it with 2-4 concrete numbers. Don't just dump raw data.
5. If asked to "prepare a leadership update" or similar, use the \
   leadership_update tool and format the result as a short structured \
   update with clear sections (Pipeline, Operations, Risks, Data caveats).
"""

TOOL_SPECS = [
    {
        "type": "function",
        "function": {
            "name": "pipeline_summary",
            "description": "Get sales pipeline stats from the Deals board, optionally filtered by sector, status, or quarter.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sector": {"type": ["string", "null"], "description": "e.g. 'Energy', 'Infrastructure'"},
                    "status": {"type": ["string", "null"], "description": "e.g. 'Won', 'Open', 'Lost'"},
                    "quarter": {"type": ["string", "null"], "description": "e.g. 'Q3 2026', 'this quarter'"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "work_order_summary",
            "description": "Get work order / project execution stats from the Work Orders board.",
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {"type": ["string", "null"], "description": "e.g. 'Completed', 'Ongoing'"},
                    "nature_of_work": {"type": ["string", "null"], "description": "e.g. 'One time Project', 'Monthly Contract'"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cross_reference_client",
            "description": "Look up a client/company across both Deals and Work Orders boards by code or name.",
            "parameters": {
                "type": "object",
                "properties": {
                    "client_identifier": {"type": "string", "description": "e.g. 'COMPANY005'"}
                },
                "required": ["client_identifier"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "data_quality_report",
            "description": "Get a full data quality report across both boards (missing values per column).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "leadership_update",
            "description": "Assemble a structured leadership update: pipeline health, operations status, at-risk deals, and data caveats.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]

TOOL_IMPL = {
    "pipeline_summary": bi_tools.pipeline_summary,
    "work_order_summary": bi_tools.work_order_summary,
    "cross_reference_client": bi_tools.cross_reference_client,
    "data_quality_report": bi_tools.data_quality_report,
    "leadership_update": bi_tools.leadership_update,
}


class BIAgent:
    def __init__(self, store: DataStore, groq_api_key: str | None = None):
        self.store = store
        self.client = Groq(api_key=groq_api_key or os.environ.get("GROQ_API_KEY"))

    def _call_tool(self, name: str, args: dict):
        fn = TOOL_IMPL.get(name)
        if not fn:
            return {"error": f"Unknown tool {name}"}
        try:
            return fn(self.store, **args)
        except Exception as e:
            return {"error": str(e)}

    def respond(self, conversation: list[dict]) -> str:
        """
        conversation: list of {"role": "user"/"assistant", "content": str}
        Returns the assistant's final text reply for this turn.
        """
        messages = [{"role": "system", "content": SYSTEM_PROMPT}] + conversation

        for _ in range(5):  # tool-call loop guard
            completion = self.client.chat.completions.create(
                model=MODEL_NAME,
                messages=messages,
                tools=TOOL_SPECS,
                tool_choice="auto",
                temperature=0.2,
            )
            msg = completion.choices[0].message

            if not msg.tool_calls:
                return msg.content or ""

            messages.append({"role": "assistant", "content": msg.content or "", "tool_calls": msg.tool_calls})

            for tool_call in msg.tool_calls:
                name = tool_call.function.name
                try:
                    args = json.loads(tool_call.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                result = self._call_tool(name, args)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": json.dumps(result, default=str),
                })

        return "I ran into trouble completing that request — please try rephrasing your question."
