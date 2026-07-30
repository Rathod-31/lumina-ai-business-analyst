"""LangSmith + OpenTelemetry tracing setup for Lumina Analyst."""

import os
import time
import logging
import functools
from contextlib import contextmanager
from typing import Dict, Any, Optional, Iterator, Callable

logger = logging.getLogger(__name__)

# Global state
_langsmith_client = None
_langsmith_enabled = False
_otel_enabled = False
_configured = False


def setup_tracing():
    """Initialize LangSmith tracing if API key is available."""
    global _langsmith_client, _langsmith_enabled, _otel_enabled, _configured
    
    if _configured:
        return status()
        
    _configured = True
    
    # Try LangSmith first
    api_key = os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY")
    tracing_enabled = (
        os.getenv("LANGSMITH_TRACING", "").lower() == "true" or
        os.getenv("LANGCHAIN_TRACING_V2", "").lower() == "true"
    )
    
    if api_key and tracing_enabled:
        try:
            from langsmith import Client
            
            project = os.getenv("LANGSMITH_PROJECT") or os.getenv("LANGCHAIN_PROJECT", "lumina-analyst")
            endpoint = os.getenv("LANGSMITH_ENDPOINT") or os.getenv("LANGCHAIN_ENDPOINT", "https://api.smith.langchain.com")
            
            _langsmith_client = Client(
                api_key=api_key,
                api_url=endpoint
            )
            
            # CRITICAL: Force ALL environment variables to be set
            # This ensures @traceable decorators work everywhere
            os.environ["LANGCHAIN_TRACING_V2"] = "true"
            os.environ["LANGCHAIN_API_KEY"] = api_key
            os.environ["LANGCHAIN_PROJECT"] = project
            os.environ["LANGCHAIN_ENDPOINT"] = endpoint
            
            # Also set new format
            os.environ["LANGSMITH_TRACING"] = "true"
            os.environ["LANGSMITH_API_KEY"] = api_key
            os.environ["LANGSMITH_PROJECT"] = project
            os.environ["LANGSMITH_ENDPOINT"] = endpoint
            
            _langsmith_enabled = True
            
            logger.info(f"[tracing] [OK] LangSmith fully configured -> project: {project}")
            print(f"[tracing] [OK] LangSmith fully configured")
            print(f"[tracing] Project: {project}")
            print(f"[tracing] Endpoint: {endpoint}")
            print(f"[tracing] Env vars set: LANGCHAIN_TRACING_V2, LANGCHAIN_API_KEY, LANGCHAIN_PROJECT")
            
        except ImportError:
            logger.warning("[tracing] langsmith package not installed. Run: pip install langsmith")
            print("[tracing] WARNING: langsmith package not installed")
        except Exception as e:
            logger.error(f"[tracing] LangSmith setup failed: {e}")
            print(f"[tracing] LangSmith setup FAILED: {e}")
    else:
        if not api_key:
            print("[tracing] LangSmith disabled (no API key)")
        elif not tracing_enabled:
            print("[tracing] LangSmith disabled (LANGSMITH_TRACING not 'true')")
    
    # Try OpenTelemetry (optional)
    try:
        otel_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
        if otel_endpoint:
            _otel_enabled = True
            print(f"[tracing] OpenTelemetry enabled → {otel_endpoint}")
    except Exception as e:
        logger.debug(f"[tracing] OpenTelemetry setup skipped: {e}")

    return status()


def status() -> Dict[str, Any]:
    """Return tracing status for health check."""
    return {
        "langsmith_enabled": _langsmith_enabled,
        "otel_enabled": _otel_enabled,
        "langsmith_project": os.getenv("LANGSMITH_PROJECT", "lumina-analyst"),
    }


def get_client():
    """Get LangSmith client if available."""
    return _langsmith_client


def get_tracer():
    """Get tracer instance if setup."""
    if not _configured:
        setup_tracing()
    return None


@contextmanager
def trace(name: str, **attributes: Any) -> Iterator[Dict[str, Any]]:
    """Span context manager yields local span info dictionary."""
    if not _configured:
        setup_tracing()
    span_info: Dict[str, Any] = {"name": name, "attributes": dict(attributes)}
    start = time.perf_counter()
    try:
        yield span_info
    finally:
        span_info["duration_ms"] = round((time.perf_counter() - start) * 1000, 2)


def traced(name: Optional[str] = None) -> Callable:
    """Decorator that wraps a function call in a trace span."""
    def deco(fn: Callable) -> Callable:
        span_name = name or fn.__name__

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            with trace(span_name):
                return fn(*args, **kwargs)
        return wrapper
    return deco
