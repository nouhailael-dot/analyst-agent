"""Code execution tool — runs sandboxed Python for stats and math on query results."""
import traceback
import math
from typing import Any

# Allowed built-ins inside sandboxed code
_SAFE_BUILTINS = {
    "abs": abs, "all": all, "any": any, "dict": dict, "enumerate": enumerate,
    "filter": filter, "float": float, "int": int, "isinstance": isinstance,
    "len": len, "list": list, "map": map, "max": max, "min": min,
    "print": print, "range": range, "round": round, "set": set,
    "sorted": sorted, "str": str, "sum": sum, "tuple": tuple, "zip": zip,
    "True": True, "False": False, "None": None,
}


def run_code(code: str, context: dict[str, Any] | None = None) -> dict:
    """
    Execute Python code in a restricted namespace.

    Available in the sandbox:
      - pandas as pd
      - scipy.stats as stats
      - math
      - Any variables passed via `context`

    Returns {"output": <last expression value or printed output>, "error": None}
    or {"output": None, "error": "<traceback>"}.
    """
    import pandas as pd
    from scipy import stats
    import io, sys

    namespace: dict[str, Any] = {
        "__builtins__": _SAFE_BUILTINS,
        "pd": pd,
        "stats": stats,
        "math": math,
    }
    if context:
        namespace.update(context)

    stdout_capture = io.StringIO()
    old_stdout = sys.stdout
    sys.stdout = stdout_capture

    result = None
    try:
        compiled = compile(code, "<sandbox>", "exec")
        exec(compiled, namespace)  # noqa: S102
        result = namespace.get("result")  # convention: assign final answer to `result`
    except Exception:
        sys.stdout = old_stdout
        return {"output": None, "error": traceback.format_exc()}
    finally:
        sys.stdout = old_stdout

    printed = stdout_capture.getvalue()
    return {"output": result if result is not None else printed.strip(), "error": None}
