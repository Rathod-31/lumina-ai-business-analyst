"""Abstract base for database connectors (concrete impls in Phase 4.2)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List


class DatabaseConnector(ABC):
    """Uniform interface every DB connector (Postgres/MySQL/SQLite/...) implements."""

    def __init__(self, url: str) -> None:
        self.url = url

    @abstractmethod
    def connect(self) -> None:
        """Open the underlying connection/engine."""

    @abstractmethod
    def execute(self, sql: str, params: Dict[str, Any] | None = None) -> List[Dict[str, Any]]:
        """Run a read-only query and return rows as dicts."""

    @abstractmethod
    def list_tables(self) -> List[str]:
        """Return the table names available to this connection."""

    @abstractmethod
    def get_schema(self, table: str) -> Dict[str, Any]:
        """Return column metadata for a table."""

    @abstractmethod
    def close(self) -> None:
        """Release resources."""

    def __enter__(self) -> "DatabaseConnector":
        self.connect()
        return self

    def __exit__(self, *exc) -> None:
        self.close()
