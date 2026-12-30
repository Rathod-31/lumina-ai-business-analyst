"""A monotonic deadline shared by the SQLite reads of one MCP sales call."""
from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic

_deadline = ContextVar("sales_read_deadline", default=None)


@contextmanager
def limit(seconds):
    token = _deadline.set(monotonic() + seconds)
    try:
        yield
    finally:
        _deadline.reset(token)


def remaining():
    deadline = _deadline.get()
    return None if deadline is None else max(0.0, deadline - monotonic())


def expired():
    return remaining() == 0
