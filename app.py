"""
Streamlit demo UI for the AI Data Analyst Agent.

Run with:
    streamlit run app.py

Shows the answer AND the reasoning trace (SQL queries, code execution,
self-corrections) so the observability is visible — not just a chatbot.
"""
import json

import streamlit as st

from agent import ask
from tools.sql_tool import get_schema
from tracing import read_session

st.set_page_config(page_title="AI Data Analyst Agent", page_icon="📊", layout="wide")

EXAMPLE_QUESTIONS = [
    "What is the overall churn rate?",
    "Which product category has generated the most revenue?",
    "What is the most common support ticket reason?",
    "How many orders have been returned?",
    "Is there a correlation between the number of orders a customer makes and whether they churn? Compute the pearson correlation.",
]

# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("About")
    st.markdown(
        "Natural-language interface over a synthetic e-commerce SQLite database.\n\n"
        "The agent decides which tools to use (SQL / Python), self-corrects on "
        "errors, and grounds its answer in the data."
    )
    st.subheader("Database schema")
    st.code(get_schema(), language="text")
    st.caption("Guardrails: only SELECT queries; DELETE/DROP blocked; PII masked.")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
st.title("📊 AI Data Analyst Agent")
st.caption("Ask a question in plain English. The agent queries the database and explains its reasoning.")

# Example question buttons
st.write("**Try an example:**")
cols = st.columns(len(EXAMPLE_QUESTIONS))
clicked = None
for col, q in zip(cols, EXAMPLE_QUESTIONS):
    if col.button(q[:28] + "…" if len(q) > 28 else q, help=q, use_container_width=True):
        clicked = q

question = st.text_input("Your question:", value=clicked or "", placeholder="e.g. What is the overall churn rate?")

if st.button("Ask", type="primary") or clicked:
    q = clicked or question
    if not q.strip():
        st.warning("Please enter a question.")
    else:
        with st.spinner("Agent is reasoning..."):
            answer, session_id = ask(q, return_session=True)

        st.subheader("Answer")
        st.success(answer)

        # ---- Reasoning trace ----
        records = read_session(session_id)
        tool_calls = [r for r in records if r["type"] == "tool_call"]

        with st.expander(f"🔍 Reasoning trace ({len(tool_calls)} tool call(s))", expanded=True):
            if not tool_calls:
                st.info("The agent answered directly without calling any tools.")
            for i, r in enumerate(tool_calls, 1):
                status = "❌ error → retried" if r.get("error") else "✅ success"
                st.markdown(f"**Step {i}: `{r['tool']}`** — {status}")

                args = r["input"]
                if "query" in args:
                    st.code(args["query"], language="sql")
                elif "code" in args:
                    st.code(args["code"], language="python")
                else:
                    st.code(json.dumps(args, indent=2))

                # show truncated output
                out = r["output"]
                st.caption("Result:")
                st.code(out[:500] + ("…" if len(out) > 500 else ""), language="json")
                st.divider()
