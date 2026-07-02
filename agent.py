"""
Core ReAct-style agent loop, implemented as a LangGraph state machine.

Flow:
    user question -> [agent node: Claude decides] -> tool call? -> [tool node] -> back to agent
                                                    -> no tool?  -> END (final answer)

Self-correction: if a tool call errors out, the error is appended to the
conversation as a tool result, and the agent node re-plans on the next turn.
Guardrails: enforced inside tools/sql_tool.py (blocked SQL) and tools/exec_tool.py (sandboxed exec).
"""
import json
import os
import uuid
from typing import Annotated, TypedDict

from dotenv import load_dotenv
from langchain_ollama import ChatOllama
from langchain_core.messages import AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.graph import StateGraph, END
from langgraph.graph.message import add_messages

from tools.sql_tool import run_query, get_schema
from tools.exec_tool import run_code
from tracing import Tracer

load_dotenv()

MAX_ITERATIONS = 6  # hard stop to avoid infinite retry loops

# Active tracer for the current run. Set in ask(); read in tool_node.
# Kept module-level because LangGraph strips state keys not in the AgentState schema.
from contextvars import ContextVar
_active_tracer: ContextVar = ContextVar("active_tracer", default=None)


# ---------------------------------------------------------------------------
# Tool definitions exposed to the model
# ---------------------------------------------------------------------------

@tool
def run_sql(query: str) -> str:
    """
    Run a read-only SQL SELECT query against the e-commerce SQLite database
    and return the resulting rows as JSON. Only SELECT statements are allowed;
    DELETE/DROP/INSERT/UPDATE are blocked. PII columns (name, email) are masked.
    """
    result = run_query(query)
    return json.dumps(result)


@tool
def run_python(code: str) -> str:
    """
    Run Python code for statistics or math (e.g. correlation, mean, trend analysis)
    on data you already retrieved via run_sql. `pd` (pandas) and `stats` (scipy.stats)
    are pre-imported — do not use `import`. Assign your final answer to a variable
    named `result`.
    """
    result = run_code(code)
    return json.dumps(result, default=str)


TOOLS = [run_sql, run_python]
TOOLS_BY_NAME = {t.name: t for t in TOOLS}


# ---------------------------------------------------------------------------
# Graph state
# ---------------------------------------------------------------------------

class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    iterations: int


SYSTEM_PROMPT = f"""You are a data analyst agent. You answer natural language questions
about an e-commerce SQLite database by querying it and, when needed, running
statistics in Python.

Database schema:
{get_schema()}

Metric definitions (use these exactly):
- Churn rate = (customers where churned = 1) / (ALL customers) * 100.
  The denominator is every row in customers. Never filter the denominator by churn.
- When computing a rate, the numerator is a subset; the denominator is the full
  population. Compute them with separate COUNTs, e.g.
  SELECT (SELECT COUNT(*) FROM customers WHERE churned=1) * 100.0 / COUNT(*) FROM customers.

Rules:
- ALWAYS respond in English, regardless of the question.
- Always query the database with run_sql before answering with numbers.
- For trend/correlation/statistical questions, you MUST call run_python on the data
  you fetched (e.g. stats.pearsonr) to compute the actual statistic. Do not eyeball it
  or answer a different question than the one asked.
- If a tool call returns an error, read the error, fix your query/code, and retry.
- If a request is ambiguous, asks to modify data, or could expose PII, refuse or ask
  for clarification instead of calling a tool.
- To identify a specific customer, use customer_id (a non-sensitive number), NOT name
  or email — those are masked as "***" for privacy, so selecting them is useless.
- When you give your final answer, cite the specific numbers/tables you used so the
  answer is grounded in the data, not guessed.
- Be concise and direct in your final answer.
"""

_llm = ChatOllama(
    model="qwen2.5:7b",
    temperature=0,
).bind_tools(TOOLS)


# ---------------------------------------------------------------------------
# Graph nodes
# ---------------------------------------------------------------------------

def agent_node(state: AgentState) -> dict:
    messages = state["messages"]
    response = _llm.invoke(messages)
    return {"messages": [response], "iterations": state["iterations"] + 1}


def tool_node(state: AgentState) -> dict:
    last_message = state["messages"][-1]
    tracer: Tracer = _active_tracer.get()
    outputs = []

    for call in last_message.tool_calls:
        tool_fn = TOOLS_BY_NAME[call["name"]]
        try:
            raw_output = tool_fn.invoke(call["args"])
            parsed = json.loads(raw_output)
            error = parsed.get("error")
        except Exception as e:  # tool itself raised
            raw_output = json.dumps({"error": str(e)})
            error = str(e)

        if tracer:
            tracer.log_tool(call["name"], input=call["args"], output=raw_output, error=error)

        outputs.append(
            ToolMessage(content=raw_output, tool_call_id=call["id"], name=call["name"])
        )

    return {"messages": outputs}


def should_continue(state: AgentState) -> str:
    last_message = state["messages"][-1]
    if state["iterations"] >= MAX_ITERATIONS:
        return "end"
    if getattr(last_message, "tool_calls", None):
        return "tools"
    return "end"


# ---------------------------------------------------------------------------
# Build graph
# ---------------------------------------------------------------------------

def build_graph():
    graph = StateGraph(AgentState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", tool_node)
    graph.set_entry_point("agent")
    graph.add_conditional_edges("agent", should_continue, {"tools": "tools", "end": END})
    graph.add_edge("tools", "agent")
    return graph.compile()


_graph = build_graph()


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def ask(question: str, session_id: str | None = None, return_session: bool = False):
    """
    Run the agent on a single question and return the final answer text.

    If return_session=True, returns (answer, session_id) so callers (e.g. the UI)
    can fetch the trace for this run via tracing.read_session(session_id).
    """
    session_id = session_id or str(uuid.uuid4())
    tracer = Tracer(session_id=session_id, user_question=question)
    _active_tracer.set(tracer)

    state = {
        "messages": [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=question)],
        "iterations": 0,
    }

    final_state = _graph.invoke(state)
    answer = final_state["messages"][-1].content

    if isinstance(answer, list):  # Claude sometimes returns content blocks
        answer = "\n".join(block.get("text", "") for block in answer if isinstance(block, dict))

    tracer.finish(answer=answer)
    return (answer, session_id) if return_session else answer


if __name__ == "__main__":
    import sys
    q = sys.argv[1] if len(sys.argv) > 1 else "What is the overall churn rate?"
    print(ask(q))
