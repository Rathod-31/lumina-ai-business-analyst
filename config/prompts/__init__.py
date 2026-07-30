"""Prompt template package with versioning.

Public API:
    from config.prompts import registry
    tmpl = registry.get("planner")            # latest version
    tmpl = registry.get("planner", version=1) # pinned version
    text = tmpl.render(question="...")
"""
from config.prompts.registry import PromptRegistry, PromptTemplate, registry

__all__ = ["PromptRegistry", "PromptTemplate", "registry"]
