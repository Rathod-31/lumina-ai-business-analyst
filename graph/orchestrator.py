"""Workflow orchestrator (Phase 5.11-5.19).

A lightweight, LangGraph-compatible orchestrator: sequential main graph
(Planner->SQL/RAG->Analytics->Viz->Report) with conditional routing, parallel
SQL+RAG, iterative SQL self-correction, HITL pause/resume, and a pluggable
checkpointer for persistence. `to_langgraph()` builds the equivalent
StateGraph when the langgraph package is installed.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from langsmith import traceable
from graph.conditions import needs_hitl, route_after_planner, should_retry_sql
from graph.state import BusinessAnalystState, new_state


class MemoryCheckpointer:
    """Persist state per thread (PostgreSQL checkpointer equivalent, 5.18)."""
    def __init__(self) -> None:
        self._store: Dict[str, BusinessAnalystState] = {}

    def save(self, thread_id: str, state: BusinessAnalystState) -> None:
        self._store[thread_id] = dict(state)

    def load(self, thread_id: str) -> Optional[BusinessAnalystState]:
        return self._store.get(thread_id)


@dataclass
class Orchestrator:
    planner: Any
    sql_agent: Any
    rag_agent: Any
    analytics: Any
    viz: Any
    report: Any
    general_chat_agent: Any = None
    decision_agent: Any = None
    checkpointer: MemoryCheckpointer = field(default_factory=MemoryCheckpointer)
    allow_hitl: bool = True

    def _check_documents_available(self) -> bool:
        """Check if any documents are indexed in RAG store."""
        try:
            if self.rag_agent and self.rag_agent.pipeline:
                store = getattr(self.rag_agent.pipeline, 'vector_store', None) or getattr(self.rag_agent.pipeline, 'store', None)
                if store:
                    return store.count() > 0
        except Exception:
            pass
        return False

    @traceable(name="Orchestrator.run", run_type="chain")
    def run(self, question: str, thread_id: str = "default",
            resume: bool = False, parallel: bool = False, document_owner: str | None = None,
            previous=None) -> BusinessAnalystState:
        if resume and (prev := self.checkpointer.load(thread_id)):
            state = prev
            state["hitl_flag"] = False
        else:
            state = new_state(question, session_id=thread_id)
            import time
            from agents.intent import context
            state["context_time"] = time.time()
            from rag.scoped import owned, mentions
            docs = []
            if document_owner is None:
                state["has_documents"] = self._check_documents_available()
            else:
                docs = owned(document_owner)
                state["document_owner"] = document_owner
                state["has_documents"] = any(d["indexed"] for d in docs)
            state["available_files"] = docs
            pending = context(state, previous)
            state.pop("available_files")
            if not pending:
                state["named_document"] = any(mentions(state["question"], d["filename"]) for d in docs)
                state = self.planner.run(state)

        # HITL gate
        if self.allow_hitl and not resume and needs_hitl(state):
            self.checkpointer.save(thread_id, state)
            return state

        route = state.get("route", "sql_only")
        is_off_topic = state.get("off_topic", False)

        if route in ("general", "clarify"):
            state["response_metadata"] = {"route": route, "agents_used": ["Planner"]}
            self.checkpointer.save(thread_id, state)
            return state

        # If off-topic, return friendly redirect message
        if is_off_topic:
            state['analysis'] = self._generate_off_topic_response(question)
            state['answer_type'] = 'off_topic_redirect'
            state['route'] = 'off_topic'
            state['response_metadata'] = {
                'route': 'off_topic',
                'answer_type': 'off_topic_redirect',
                'agents_used': ['Planner (rejected)'],
            }
            self.checkpointer.save(thread_id, state)
            return state

        # Execute based on route (NO general)
        if route == "sql_only":
            state = self._execute_sql_pipeline(state)
        elif route == "rag_only":
            state = self._execute_rag_pipeline(state)
        elif route == "both":
            state = self._execute_hybrid_pipeline(state, parallel=parallel)
        elif route == "analytics_focus":
            state = self._execute_analytics_pipeline(state)
        else:
            state = self._execute_sql_pipeline(state)

        if state.get("route") == "clarify":
            state["response_metadata"] = {"route": "clarify", "agents_used": ["Planner", "SQL Agent"]}
            self.checkpointer.save(thread_id, state)
            return state
        state['answer_type'] = self._get_answer_type(route)
        state['response_metadata'] = {
            'route': route,
            'answer_type': state['answer_type'],
            'agents_used': self._get_agents_used(route),
        }

        self.checkpointer.save(thread_id, state)
        return state

    def _generate_off_topic_response(self, question: str) -> str:
        """When user asks a non-business question, politely redirect them to business topics."""
        return (
            "I'm Lumina, your **business data analyst**. "
            "I focus on helping you understand your business data and documents.\n\n"
            "I can help you with:\n"
            "- 📊 **Database questions**: 'What is total revenue by region?'\n"
            "- 📄 **Document questions**: 'Summarize the Q3 strategy document'\n"
            "- 🔀 **Combined analysis**: 'Compare actual sales vs strategy targets'\n"
            "- 📈 **Advanced analytics**: 'Forecast next quarter revenue'\n\n"
            "Try asking about your business data or upload documents to analyze. "
            "I'm not designed for general knowledge questions."
        )

    @traceable(name="pipeline.sql_only", run_type="chain")
    def _execute_sql_pipeline(self, state: dict) -> dict:
        state = self.sql_agent.run(state)
        if state.get("sql_error") == "No supported query":
            from agents.intent import direct
            return direct(state, "clarify", "I couldn't map that to a query. Try total revenue by region, or specify a metric and grouping.")
        state = self.analytics.run(state)
        state = self.viz.run(state)
        state = self.report.run(state)
        if self.decision_agent:
            state = self.decision_agent.run(state)
        return state

    @traceable(name="pipeline.rag_only", run_type="chain")
    def _execute_rag_pipeline(self, state: dict) -> dict:
        state = self.rag_agent.run(state)
        state['analytics_mode'] = 'narrative_only'
        state = self.analytics.run(state)
        state = self.report.run(state)
        if self.decision_agent:
            state = self.decision_agent.run(state)
        return state

    @traceable(name="pipeline.both", run_type="chain")
    def _execute_hybrid_pipeline(self, state: dict, parallel: bool = False) -> dict:
        original = state["question"]
        sql_input = dict(state, question=state.get("sql_question", original))
        rag_input = dict(state, question=state.get("document_question", original))
        if parallel:
            with ThreadPoolExecutor(max_workers=2) as ex:
                f_sql = ex.submit(self.sql_agent.run, sql_input)
                f_rag = ex.submit(self.rag_agent.run, rag_input)
                sql_state, rag_state = f_sql.result(), f_rag.result()
        else:
            sql_state = self.sql_agent.run(sql_input)
            rag_state = self.rag_agent.run(rag_input)

        # Merge results
        state.update(sql_state)
        state["question"] = original
        state['rag_answer'] = rag_state.get('analysis', '')
        state['citations'] = rag_state.get('citations', [])
        state['grounded'] = rag_state.get('grounded', False)
        state['analytics_mode'] = 'hybrid_synthesis'

        state = self.analytics.run(state)
        state = self.viz.run(state)
        state = self.report.run(state)
        if self.decision_agent:
            state = self.decision_agent.run(state)
        return state

    @traceable(name="pipeline.analytics", run_type="chain")
    def _execute_analytics_pipeline(self, state: dict) -> dict:
        state = self.sql_agent.run(state)
        state['analytics_mode'] = state.get('analytics_type', 'general')
        state = self.analytics.run(state)
        state = self.viz.run(state)
        state = self.report.run(state)
        if self.decision_agent:
            state = self.decision_agent.run(state)
        return state

    def _get_answer_type(self, route: str) -> str:
        mapping = {
            'sql_only': 'data_analysis',
            'rag_only': 'document_qa',
            'both': 'hybrid_analysis',
            'analytics_focus': 'advanced_analytics',
        }
        return mapping.get(route, 'data_analysis')

    def _get_agents_used(self, route: str) -> list:
        agents = {
            'sql_only': ['Planner', 'SQL Agent', 'Analytics Agent', 'Visualization Agent', 'Report Agent'],
            'rag_only': ['Planner', 'RAG Agent', 'Analytics Agent', 'Report Agent'],
            'both': ['Planner', 'SQL Agent', 'RAG Agent', 'Analytics Agent', 'Visualization Agent', 'Report Agent'],
            'analytics_focus': ['Planner', 'SQL Agent', 'Analytics Agent (Advanced)', 'Visualization Agent', 'Report Agent'],
        }
        return agents.get(route, [])

    def to_langgraph(self):  # pragma: no cover - needs langgraph installed
        from langgraph.graph import StateGraph, END
        g = StateGraph(dict)
        g.add_node("planner", self.planner.run)
        g.add_node("sql", self.sql_agent.run)
        g.add_node("rag", self.rag_agent.run)
        g.add_node("analytics", self.analytics.run)
        g.add_node("viz", self.viz.run)
        g.add_node("report", self.report.run)
        g.add_node("hybrid", self._execute_hybrid_pipeline)
        g.add_edge("hybrid", END)
        g.set_entry_point("planner")
        g.add_conditional_edges("planner", route_after_planner,
                                {"sql_only": "sql", "rag_only": "rag", "both": "hybrid",
                                 "analytics_focus": "sql", "general": END, "clarify": END,
                                 "off_topic": END, "hitl": END})
        g.add_edge("sql", "analytics")
        g.add_edge("rag", "analytics")
        g.add_edge("analytics", "viz")
        g.add_edge("viz", "report")
        g.add_edge("report", END)
        return g.compile()
