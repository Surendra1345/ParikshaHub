import re
import uuid
from contextvars import ContextVar

HEADER = "x-trace-id"
_SAFE = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_current: ContextVar[str] = ContextVar("trace_id", default="")


def current_trace_id() -> str:
    return _current.get()


def use_trace_id(candidate: str | None = None) -> str:
    """Adopts a caller's ID when it is well formed, otherwise makes a new one."""
    trace_id = candidate if candidate and _SAFE.match(candidate) else uuid.uuid4().hex
    _current.set(trace_id)
    return trace_id
