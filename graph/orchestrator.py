"""Shared LangGraph execution path for API, streaming and offline evaluation."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
from functools import cached_property
from typing import Any, Annotated

from langgraph.graph import StateGraph, END

from agents.intent import context, direct
from graph.approval import InvalidApproval, challenge
from graph.conditions import needs_hitl
from graph.state import new_state
from graph.verification import verify
from rag.scoped import mentions, owned


# Each transition supplies a complete snapshot. Hybrid branches merge explicitly.
Snapshot = Annotated[dict, lambda previous, current: current]
_CONFIRMED = object()


class ReadUnavailable(RuntimeError):
    def __init__(self, state):
        super().__init__("Read unavailable")
        self.tool_retries = state["retries"]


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
    checkpointer: Any = None
    allow_hitl: bool = True

    def run(self, question, thread_id="default", resume=False, parallel=False,
            document_owner=None, previous=None, approval_id=None, approve=None):
        if resume:
            raise InvalidApproval("Use one-time approval")
        state = new_state(question, session_id=thread_id)
        state.update(context_time=time.time(), parallel=parallel, execution_trace=[])
        docs = []
        if document_owner is not None:
            docs = owned(document_owner)
            state["document_owner"] = document_owner
            state["has_documents"] = any(d["indexed"] for d in docs)
        else:
            store = getattr(getattr(self.rag_agent, "pipeline", None), "store", None)
            state["has_documents"] = bool(store and store.count())
        state["available_files"] = docs
        context(state, previous)
        state.pop("available_files")
        state["named_document"] = any(mentions(state["question"], d["filename"]) for d in docs)

        # Pause before any model call. Never send the nonce to a graph or tracer.
        if self.allow_hitl and needs_hitl(state):
            decision = challenge(document_owner, thread_id, state["question"], approval_id, approve)
            if decision is not True:
                pending = decision is not False
                state.update(route="approval", answer_type="approval", hitl_flag=pending,
                             approval_id=decision if pending else None,
                             verification="pending" if pending else "cancelled",
                             analysis=("This question may involve sensitive information. "
                                       "Confirm before processing." if pending else "Request cancelled."),
                             execution_trace=[{"step": "approval", "status": "paused" if pending else "cancelled"}])
                return state
            state.update(hitl_flag=False, hitl_reason=None, _confirmed=_CONFIRMED)
            state["execution_trace"].append({"step": "approval", "status": "confirmed"})
        elif approval_id is not None or approve is not None:
            raise InvalidApproval
        result = self.to_langgraph().invoke(state)
        if self.checkpointer:
            self.checkpointer.save(thread_id, deepcopy(result))
        return result

    @staticmethod
    def _step(state, name, action):
        if name == "supervisor":
            state = {**new_state(state["question"]), **state}
            state.setdefault("execution_trace", [])
        start = time.perf_counter()
        result = action(state)
        status = "done"
        if name == "verify":
            status = result["verification"]
        elif name == "sql" and result.get("sql_error"):
            status = "failed"
        elif name == "rag" and result.get("retrieval_failed"):
            status = "failed"
        result["execution_trace"].append(dict(step=name, status=status,
            duration_ms=round((time.perf_counter() - start) * 1000, 2)))
        return result

    def supervise(self, state):
        confirmed = state.pop("_confirmed", None) is _CONFIRMED
        if self.allow_hitl and not confirmed and needs_hitl(state):
            raise InvalidApproval("Use run() to request confirmation")
        if not state.get("route"):
            state = self.planner.run(state)
        route = state.get("route")
        if route == "off_topic":
            state.update(analysis="I can help with business metrics, forecasts and uploaded documents.",
                         answer_type="off_topic_redirect")
        elif route not in {"general", "clarify", "sql_only", "rag_only", "both", "analytics_focus"}:
            direct(state, "clarify", "Please specify a metric or a document.")
        return state

    def sql(self, state):
        state = self.sql_agent.run(state)
        if state.get("sql_error") == "No supported query" and state["route"] == "sql_only":
            direct(state, "clarify", "I couldn't map that to a query. Try total revenue by region, or specify a metric and grouping.")
        return state

    def read_tool(self, question, owner, route):
        """Execute one authorized read without planning, model calls or session mutations."""
        from database.sales_query import compile_sales

        state = new_state(question)
        state.update(document_owner=owner, route=route, execution_trace=[])
        if not owner or needs_hitl(state):
            raise PermissionError
        if route == "sql_only":
            if self.sql_agent.safety.dialect != "sqlite" or self.sql_agent._is_raw_sql(question):
                raise ValueError
            compile_sales(question)
            state = self._sql_graph.invoke(state)
            if not state.get("sales_metric"):
                raise ReadUnavailable(state)
        elif route == "rag_only":
            state = self._step(state, "rag", self.rag)
        else:
            raise ValueError
        state = self._step(state, "verify", self.check)
        if state["verification"] not in {"evidence_checked", "partial", "no_evidence"}:
            raise ReadUnavailable(state)
        return {key: state[key] for key in (
            "analysis", "results", "citations", "verification", "retries", "execution_trace")}

    def retry(self, state):
        state["retries"] += 1
        state.pop("retryable", None)
        time.sleep(.05 * state["retries"])
        return state

    def rag(self, state):
        try:
            result = self.rag_agent.run(state)
        except Exception:
            result = dict(state, citations=[], grounded=False, analysis="Document search unavailable.",
                          retrieval_failed=True)
        result["rag_answer"] = result.get("analysis", "")
        return result

    def hybrid(self, state):
        sql = deepcopy(state)
        rag = deepcopy(state)
        sql.update(question=state.get("sql_question", state["question"]), execution_trace=[])
        rag.update(question=state.get("document_question", state["question"]), execution_trace=[])

        def retrieve():
            return self._step(rag, "rag", self.rag)

        if state.get("parallel"):
            with ThreadPoolExecutor(max_workers=2) as pool:
                future = pool.submit(retrieve)
                sql = self._sql_graph.invoke(sql)
                rag = future.result()
        else:
            sql = self._sql_graph.invoke(sql)
            rag = retrieve()
        for key in ("sql", "results", "columns", "sql_valid", "sql_error", "sales_metric", "retries"):
            if key in sql:
                state[key] = sql[key]
        for key in ("rag_answer", "citations", "grounded", "retrieval_failed"):
            if key in rag:
                state[key] = rag[key]
        state["execution_trace"].extend(sql["execution_trace"] + rag["execution_trace"])
        return state

    def check(self, state):
        try:
            return verify(state)
        except Exception:
            state.update(analysis="Evidence could not be verified. Please retry.", verification="failed",
                         results=[], columns=[], citations=[], grounded=False, charts=[], sql_valid=False,
                         rag_answer="", insights=[], memory={}, recommended_actions=[], report={})
            return state

    def finish(self, state):
        names = {"supervisor": "Planner", "sql": "SQL Agent", "rag": "RAG Agent",
                 "analytics": "Analytics Agent", "verify": "Verifier", "viz": "Visualization Agent",
                 "report": "Report Agent", "decision": "Decision Agent"}
        agents = [names[t["step"]] for t in state["execution_trace"] if t["step"] in names]
        state["response_metadata"] = dict(route=state["route"], agents_used=list(dict.fromkeys(agents)))
        state.setdefault("verification", "not_applicable")
        state.setdefault("answer_type", {"sql_only": "data_analysis", "rag_only": "document_qa",
                         "both": "hybrid_analysis", "analytics_focus": "advanced_analytics"}.get(state["route"]))
        return state

    @cached_property
    def _sql_graph(self):
        graph = StateGraph(Snapshot)
        graph.add_node("execute", lambda s: self._step(s, "sql", self.sql))
        graph.add_node("recover", lambda s: self._step(s, "retry", self.retry))
        graph.set_entry_point("execute")
        graph.add_conditional_edges("execute", lambda s: "recover" if (
            s.get("retryable") and not s.get("sql_valid") and s["retries"] < 2
        ) else END, ["recover", END])
        graph.add_edge("recover", "execute")
        return graph.compile()

    @cached_property
    def _workflow(self):
        graph = StateGraph(Snapshot)

        def add(name, action):
            graph.add_node(name, lambda s: self._step(s, name, action))

        add("supervisor", self.supervise)
        graph.add_node("database", self._sql_graph)
        add("rag", self.rag)
        add("hybrid", self.hybrid)
        add("analytics", self.analytics.run)
        add("verify", self.check)
        add("viz", self.viz.run)
        add("report", self.report.run)
        graph.add_node("finish", self.finish)
        graph.set_entry_point("supervisor")
        graph.add_conditional_edges("supervisor", lambda s: s["route"], {
            "general": "finish", "clarify": "finish", "off_topic": "finish",
            "sql_only": "database", "analytics_focus": "database", "both": "hybrid", "rag_only": "rag"})
        graph.add_conditional_edges("database", lambda s: "finish" if s["route"] == "clarify"
                                    else "analytics", ["finish", "analytics"])
        graph.add_edge("rag", "analytics")
        graph.add_edge("hybrid", "analytics")
        graph.add_edge("analytics", "verify")
        graph.add_conditional_edges("verify", lambda s: "finish" if s["verification"] == "failed"
                                    else "report" if s["route"] == "rag_only" else "viz",
                                    ["finish", "report", "viz"])
        graph.add_edge("viz", "report")
        if self.decision_agent:
            add("decision", self.decision_agent.run)
            graph.add_conditional_edges("report", lambda s: "decision" if s["verification"] == "evidence_checked"
                                        else "finish", ["decision", "finish"])
            graph.add_edge("decision", "finish")
        else:
            graph.add_edge("report", "finish")
        graph.add_edge("finish", END)
        return graph.compile()

    def to_langgraph(self):
        return self._workflow
