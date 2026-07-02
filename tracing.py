"""Langfuse tracing wrapper with JSON fallback."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()

_LANGFUSE_ENABLED = bool(
    os.getenv("LANGFUSE_PUBLIC_KEY") and
    os.getenv("LANGFUSE_SECRET_KEY") and
    not os.getenv("LANGFUSE_PUBLIC_KEY", "").startswith("your_")
)

_LOG_PATH = Path("logs/traces.jsonl")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json(record: dict) -> None:
    _LOG_PATH.parent.mkdir(exist_ok=True)
    with _LOG_PATH.open("a") as f:
        f.write(json.dumps(record) + "\n")


def read_session(session_id: str) -> list[dict]:
    """Return all trace records for one session, in order. Used by the UI."""
    if not _LOG_PATH.exists():
        return []
    records = []
    with _LOG_PATH.open() as f:
        for line in f:
            rec = json.loads(line)
            if rec.get("session_id") == session_id:
                records.append(rec)
    return records


if _LANGFUSE_ENABLED:
    from langfuse import Langfuse
    _lf = Langfuse(
        public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
        secret_key=os.getenv("LANGFUSE_SECRET_KEY"),
        host=os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com"),
    )
else:
    _lf = None


class Tracer:
    """
    Wraps a single agent run. Usage:

        tracer = Tracer(session_id="abc", user_question="...")
        tracer.log_tool("sql_tool", input={...}, output={...})
        tracer.log_step("reasoning", content="...")
        tracer.finish(answer="...")
    """

    def __init__(self, session_id: str, user_question: str) -> None:
        self.session_id = session_id
        self.user_question = user_question
        self._trace = None

        if _lf:
            self._trace = _lf.trace(
                id=session_id,
                name="analyst-agent",
                input={"question": user_question},
            )
        _write_json({
            "type": "trace_start",
            "session_id": session_id,
            "question": user_question,
            "timestamp": _now(),
        })

    def log_tool(self, tool_name: str, input: Any, output: Any, error: str | None = None) -> None:
        record = {
            "type": "tool_call",
            "session_id": self.session_id,
            "tool": tool_name,
            "input": input,
            "output": output,
            "error": error,
            "timestamp": _now(),
        }
        _write_json(record)

        if self._trace:
            span = self._trace.span(name=tool_name, input=input)
            span.end(output=output, level="ERROR" if error else "DEFAULT")

    def log_step(self, step: str, content: Any) -> None:
        record = {
            "type": "reasoning_step",
            "session_id": self.session_id,
            "step": step,
            "content": content,
            "timestamp": _now(),
        }
        _write_json(record)

        if self._trace:
            self._trace.span(name=step, input=content)

    def finish(self, answer: str, success: bool = True) -> None:
        record = {
            "type": "trace_end",
            "session_id": self.session_id,
            "answer": answer,
            "success": success,
            "timestamp": _now(),
        }
        _write_json(record)

        if self._trace:
            self._trace.update(output={"answer": answer, "success": success})
            _lf.flush()
