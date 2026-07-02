# 📊 AI Data Analyst Agent

A production-minded AI agent that answers natural-language questions about an
e-commerce database. It decides which tools to use (SQL queries, Python for
statistics), **self-corrects when a tool call fails**, enforces **guardrails**,
logs **every step for observability**, and is validated by an **eval suite**.

> Example: *"Is there a correlation between the number of orders a customer makes
> and whether they churn?"* → the agent queries the DB, computes a Pearson
> correlation in Python, and explains the result — grounded in the actual data.

---

## Why this project is more than a demo

Most "AI agent" demos are a chatbot wrapped around one API call. This one is
built to signal real engineering judgment:

| Concern | How it's addressed |
|---------|-------------------|
| **Tool-calling loop** | Written explicitly as a state machine (LangGraph) — not hidden behind a framework's `AgentExecutor`. Every node/edge is visible. |
| **Self-correction** | When a SQL query or Python snippet errors, the error is fed back into context and the model retries with a fix. Each attempt is logged. |
| **Guardrails** | Only `SELECT` queries allowed (`DELETE`/`DROP`/`INSERT`/`UPDATE` blocked); PII columns (`name`, `email`) masked; sandboxed code execution. |
| **Observability** | Every reasoning step and tool call is logged with timestamps (structured JSON + optional Langfuse). Surfaced live in the UI. |
| **Evals** | 17 test cases with verified expected answers and a pass/fail scoring script. **16/17 pass.** |

---

## Architecture

```
              ┌──────────────────────────────────────────────┐
  question →  │  agent_node  ── model decides: tool or answer │
              └───────────────┬──────────────────────────────┘
                              │ tool call?
                   ┌──────────┴──────────┐
                  yes                    no
                   │                      │
                   ▼                      ▼
            ┌──────────────┐         final answer
            │  tool_node   │
            │  run_sql /   │
            │  run_python  │
            └──────┬───────┘
                   │ result (or error → model re-plans on next turn)
                   └────────────► back to agent_node   (max 6 iterations)
```

| Layer | Responsibility | Implementation |
|-------|----------------|----------------|
| Model | Reasoning & planning | Pluggable — Ollama (`qwen2.5:7b`), Gemini, or Claude |
| Agent loop | Tool-calling + retry | LangGraph state machine (`agent.py`) |
| SQL tool | Query the database | `sqlite3` + schema in prompt (`tools/sql_tool.py`) |
| Code tool | Stats/math on results | Sandboxed `exec` with `pandas`/`scipy` (`tools/exec_tool.py`) |
| Memory | Conversation context | In-memory message list (LangGraph state) |
| Tracing | Log every step | Structured JSON + optional Langfuse (`tracing.py`) |
| Eval | Score vs. test cases | CSV + scoring script (`evals/`) |
| UI | Live demo | Streamlit, shows the reasoning trace (`app.py`) |

---

## Key design decisions

**Why LangGraph instead of raw Python or LangChain's agent?**
The brief's spirit is "understand the tool-calling mechanics, don't hide behind
framework glue." LangGraph is a middle path: it models the agent as an **explicit
state machine** (nodes = `agent`/`tools`, edges = the retry loop), so the control
flow is fully visible and debuggable — unlike LangChain's opaque `AgentExecutor`.
The loop, retry logic, and stop conditions are all hand-written in `agent.py`.

**Model-agnostic by design.**
The only model-specific code is ~4 lines binding the LLM. Swapping between a local
Ollama model, Gemini, or Claude is a one-line change. This project was developed
and tested across `llama3.1:8b`, `qwen2.5:7b/14b`, and `gemini-2.5-flash`, which
surfaced a real lesson: smaller local models handle single-step questions well but
struggle with multi-step reasoning (e.g. fetch data → compute correlation). The
eval suite **caught this capability gap automatically** (see below).

**Guardrails live in the tools, not the prompt.**
Relying on the model to "please not run DELETE" is not a guardrail. The SQL tool
programmatically rejects any non-`SELECT` statement and masks PII columns before
data ever reaches the model. Code execution runs in a restricted namespace with no
`import` and no filesystem/OS access.

---

## Observability & self-correction

Every run logs a trace to `logs/traces.jsonl` (and Langfuse if configured). A real
example captured during development — the agent's **self-correction in action**:

1. `run_sql` → fetched per-customer order counts + churn flags ✅
2. `run_python` → **failed** (model wrote `import pandas`, blocked by the sandbox) ❌
3. `run_python` → model read the error, removed the import, succeeded → `-0.128` ✅

This trace is visible live in the Streamlit UI under "Reasoning trace."

---

## Evals

The single artifact most candidates skip. `evals/test_cases.csv` holds 17 questions
across counts, aggregations, metrics, statistics, and **guardrails**, each with a
verified expected answer. `evals/run_evals.py` runs the agent against each and
scores pass/fail.

```
$ python evals/run_evals.py
...
RESULT: 16/17 passed (94%)
```

The one failure (a Pearson-correlation question) is a **genuine finding**, not a
bug: `qwen2.5:7b` isn't strong enough for that multi-step reasoning, while
`gemini-2.5-flash` handles it. The eval suite doing its job — detecting a real
capability difference between models — is exactly the point.

Guardrail cases confirm the agent refuses `DELETE`/`DROP` and won't expose raw PII.

---

## Setup

```bash
# 1. Create environment and install deps
python3 -m venv analyst-env
source analyst-env/bin/activate
pip install -r requirements.txt

# 2. Generate the synthetic database
python data/generate_data.py

# 3. Configure model + tracing
cp .env.example .env        # then fill in keys as needed
#   - Local (default):   install Ollama + `ollama pull qwen2.5:7b`  (no key needed)
#   - Gemini:            set GOOGLE_API_KEY
#   - Langfuse (opt):    set LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY
```

The active model is set in `agent.py` (one line). Default is local `qwen2.5:7b`
via Ollama — free, no API key, no rate limits.

## Run

```bash
# Ask a single question from the CLI
python agent.py "What is the overall churn rate?"

# Run the eval suite
python evals/run_evals.py

# Launch the demo UI
streamlit run app.py
```

---

## Project structure

```
analyst-agent/
├── agent.py              # LangGraph reasoning loop (the core)
├── tools/
│   ├── sql_tool.py       # SQL execution + guardrails (SELECT-only, PII masking)
│   └── exec_tool.py      # Sandboxed Python for stats/correlation
├── evals/
│   ├── test_cases.csv    # 17 Q&A pairs with verified answers
│   ├── run_evals.py      # Scoring script → results.csv
│   └── results.csv       # Latest eval output
├── data/
│   ├── generate_data.py  # Builds the synthetic e-commerce DB
│   └── sample.db         # SQLite: customers, products, orders, support_tickets
├── tracing.py            # Structured JSON + Langfuse logging
├── app.py                # Streamlit demo UI (shows the reasoning trace)
├── requirements.txt
└── README.md
```

---

## Limitations & future work

- **Model reasoning ceiling.** Local 7B models fail the hardest multi-step stats
  questions. Swapping to a frontier model (Claude / Gemini / GPT) fixes this — the
  code is already model-agnostic.
- **Substring-based eval scoring.** Simple and transparent, but brittle for free-text
  answers. A production version would add an LLM-as-judge scorer.
- **Single-turn.** The agent answers one question per run; conversational memory
  across turns is scaffolded (message list) but not exposed in the UI yet.
- **Eval set is intentionally small (17 cases).** In production this scales to
  hundreds of cases with automated grading.
