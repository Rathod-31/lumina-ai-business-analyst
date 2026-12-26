"""Install disposable paths before settings and database modules are imported."""
from contextlib import contextmanager
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


@contextmanager
def isolated_data():
    with TemporaryDirectory(prefix="lumina-test-") as folder:
        root = Path(folder).resolve()
        url = "sqlite:///" + (root / "sales.sqlite3").as_posix()
        with patch.dict(os.environ, {
            "APP_ENV": "test", "SQLITE_URL": url, "DATABASE_URL": url,
            "LUMINA_STORAGE_DIR": str(root / "storage"),
            "GROQ_API_KEY": "", "GROQ_API_KEYS": "", "GEMINI_API_KEY": "", "GEMINI_API_KEYS": "",
            "OLLAMA_BASE_URL": "http://127.0.0.1:1", "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1", "LANGSMITH_TRACING": "false",
            "LANGSMITH_API_KEY": "", "ANONYMIZED_TELEMETRY": "False",
        }):
            yield url
