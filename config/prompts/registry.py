"""Versioned prompt registry.

Prompts live under ``config/prompts/templates/<name>/v<N>.txt``. Each file is a
plain-text template using ``{placeholder}`` fields. The registry discovers all
versions, lets callers pin a version or take the latest, and renders safely.

Why versioning: prompt changes are the highest-leverage lever on quality. Pinning
a version makes evals reproducible and lets us A/B or roll back a prompt without
touching code (Phase 5 eval / feedback flywheel).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
_VERSION_RE = re.compile(r"^v(\d+)\.txt$")


class _SafeDict(dict):
    """Leaves unknown ``{placeholders}`` untouched instead of raising."""

    def __missing__(self, key: str) -> str:  # noqa: D401
        return "{" + key + "}"


@dataclass(frozen=True)
class PromptTemplate:
    name: str
    version: int
    text: str

    def render(self, **kwargs) -> str:
        """Fill placeholders; unknown placeholders are left intact."""
        return self.text.format_map(_SafeDict(**kwargs))

    @property
    def placeholders(self) -> List[str]:
        return sorted(set(re.findall(r"{(\w+)}", self.text)))


class PromptRegistry:
    """Discovers and loads versioned prompt templates from disk."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir or TEMPLATES_DIR

    def _version_files(self, name: str) -> Dict[int, Path]:
        d = self.base_dir / name
        if not d.is_dir():
            raise KeyError(f"No prompt named {name!r} under {self.base_dir}")
        out: Dict[int, Path] = {}
        for f in d.iterdir():
            m = _VERSION_RE.match(f.name)
            if m:
                out[int(m.group(1))] = f
        if not out:
            raise KeyError(f"Prompt {name!r} has no v<N>.txt versions")
        return out

    def versions(self, name: str) -> List[int]:
        return sorted(self._version_files(name))

    def latest_version(self, name: str) -> int:
        return max(self._version_files(name))

    def get(self, name: str, version: int | None = None) -> PromptTemplate:
        files = self._version_files(name)
        v = version if version is not None else max(files)
        if v not in files:
            raise KeyError(f"Prompt {name!r} has no version {v}; have {sorted(files)}")
        return PromptTemplate(name=name, version=v, text=files[v].read_text(encoding="utf-8").strip())

    def list_prompts(self) -> List[str]:
        if not self.base_dir.is_dir():
            return []
        return sorted(p.name for p in self.base_dir.iterdir() if p.is_dir())


# Module-level singleton.
registry = PromptRegistry()
