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
from database import read_budget
from database.sales_query import sales_clarification
from graph.approval import InvalidApproval, challenge
from graph.conditions import needs_hitl
from graph.state import new_state
from graph.verification import verify
from graph.usage import monitored
from graph import regional_review, sales_tasks
from tools import turn
from tools.catalog import _REGISTRY
from rag.scoped import mentions, owned


# Each transition supplies a complete snapshot. Hybrid branches merge explicitly.
Snapshot = Annotated[dict, lambda previous, current: current]
_CONFIRMED = object()


class ReadUnavailable(RuntimeError):
    def __init__(self, state):
        super().__init__("Read unavailable")
        self.tool_retries = state["retries"]
        self.task_statuses = [item["verification"] for item in state.get("task_results", [])]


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
        if not regional_review.continue_pdf(state, previous):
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
        result = monitored(self.to_langgraph(), state)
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
        if turn.suspicious(state["question"]):
            direct(state, "clarify", "Please ask a business question without tool or system instructions.")
            state.update(verification="blocked", tool_plan=turn.plan(state))
            return state
        if not state.get("route") and regional_review.prepare(state):
            return state
        if not state.get("route") and sales_tasks.prepare(state):
            return state
        expression = turn.arithmetic(state["question"])
        if expression and state.get("document_owner") and not state.get("named_document"):
            state.update(route="calculator", expression=expression, route_reason="Arithmetic expression")
            state["tool_plan"] = turn.plan(state)
            return state
        if not state.get("route"):
            state = self.planner.run(state)
        route = state.get("route")
        if route == "off_topic":
            state.update(analysis="I can help with business metrics, forecasts and uploaded documents.",
                         answer_type="off_topic_redirect")
        elif route not in {"general", "clarify", "sql_only", "rag_only", "both", "analytics_focus"}:
            direct(state, "clarify", "Please specify a metric or a document.")
        state["tool_plan"] = turn.plan(state)
        if (state.get("document_owner") and state["tool_plan"]["tools"]
                and state["tool_plan"]["selection_score"] < 0.5):
            direct(state, "clarify", "Please specify the sales metric or document you want to analyze.")
            state["tool_plan"].update(tools=[], mode="clarify")
        return state

    def source(self, state, name):
        sales = name == turn.SALES

        def read(snapshot):
            if sales:
                return self._sql_graph.invoke(snapshot)
            return self._step(snapshot, "rag", self.rag)

        if state.get("document_owner") is None:
            return read(state)
        question = state["question"]
        if sales and (self.sql_agent.safety.dialect != "sqlite" or self.sql_agent._is_raw_sql(question)):
            return direct(state, "clarify", "Ask for a supported sales metric in plain language.")

        def execute():
            snapshot = deepcopy(state)
            snapshot["execution_trace"] = []
            data = read(snapshot)
            fields = ("sql", "results", "columns", "sql_valid", "sql_error", "sales_metric", "_sales_receipt", "retries", "retryable") if sales else (
                "rag_answer", "citations", "grounded", "retrieval_failed")
            return {key: data[key] for key in (*fields, "execution_trace") if key in data}

        result = turn.invoke(state, name, {"question": question}, execute)
        if result is None:
            if state["route"] != "both":
                direct(state, "clarify", "The requested tool is unavailable. Check your access or try again.")
                state["verification"] = "unavailable"
            elif sales:
                state.update(sql_error="Sales unavailable", sql_valid=False)
            else:
                state.update(document_unavailable=True, grounded=False, citations=[])
            return state
        state["execution_trace"].extend(result.pop("execution_trace"))
        state.update(result)
        if sales and state.get("sql_error") == "No supported query" and state["route"] == "sql_only":
            return direct(state, "clarify", sales_clarification(question))
        if not sales:
            state["analysis"] = state.get("rag_answer", "")
        return state

    def sql(self, state):
        if read_budget.expired():
            state.update(sql_valid=False, sql_error="Deadline reached", retryable=False)
            return state
        owner = state.get("document_owner")
        if owner and turn.SALES not in _REGISTRY.enabled(owner):
            state.update(sql_valid=False, sql_error="Access unavailable", retryable=False)
            return state
        state = self.sql_agent.run(state)
        if state.get("sql_error") == "No supported query" and state["route"] == "sql_only":
            direct(state, "clarify", sales_clarification(state["question"]))
        return state

    def read_tool(self, question, owner, route):
        """Execute verified tool reads without model calls or chat session mutations."""
        from database.sales_query import compile_sales

        state = new_state(question)
        state.update(document_owner=owner, route=route, execution_trace=[])
        if not owner or needs_hitl(state) or turn.suspicious(question):
            raise PermissionError
        if route == "sql_only":
            if self.sql_agent.safety.dialect != "sqlite" or self.sql_agent._is_raw_sql(question):
                raise ValueError
            if sales_tasks.prepare_tool(state):
                state = sales_tasks.execute(self, state)
                if state["verification"] not in {"evidence_checked", "partial"}:
                    raise ReadUnavailable(state)
                # External clients receive verified data, never the internal SQL.
                tasks = [{k: item[k] for k in ("question", "analysis", "results", "verification")}
                         for item in state["task_results"]]
                return dict(self._tool_result(state), task_results=tasks)
            compile_sales(question)
            state = self._sql_graph.invoke(state)
            if not state.get("sales_metric") or read_budget.expired():
                raise ReadUnavailable(state)
        elif route == "rag_only":
            state = self._step(state, "rag", self.rag)
        else:
            raise ValueError
        state = self._step(state, "verify", self.check)
        if state["verification"] not in {"evidence_checked", "partial", "no_evidence"}:
            raise ReadUnavailable(state)
        return self._tool_result(state)

    @staticmethod
    def _tool_result(state):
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
        # A filename such as West.pdf identifies evidence, not a sales filter.
        if state.get("named_document") and not state.get("sql_question"):
            question = state["question"]
            for doc in owned(state["document_owner"]):
                match = mentions(question, doc["filename"])
                if match:
                    question = match.re.sub("document", question)
            state["sql_question"] = question
        sql = deepcopy(state)
        rag = deepcopy(state)
        sql.update(question=state.get("sql_question", state["question"]), execution_trace=[])
        rag.update(question=state.get("document_question", state["question"]), execution_trace=[])

        def retrieve():
            return self.source(rag, turn.DOCS)

        if state.get("parallel"):
            with ThreadPoolExecutor(max_workers=2) as pool:
                future = pool.submit(retrieve)
                sql = self.source(sql, turn.SALES)
                rag = future.result()
        else:
            sql = self.source(sql, turn.SALES)
            rag = retrieve()
        for key in ("sql", "results", "columns", "sql_valid", "sql_error", "sales_metric", "_sales_receipt", "retries"):
            if key in sql:
                state[key] = sql[key]
        for key in ("rag_answer", "citations", "grounded", "retrieval_failed", "document_unavailable"):
            if key in rag:
                state[key] = rag[key]
        if state.get("retrieval_failed"):
            state.update(document_unavailable=True, citations=[], grounded=False, rag_answer="")
        state["execution_trace"].extend(sql["execution_trace"] + rag["execution_trace"])
        return state

    def check(self, state):
        try:
            return verify(state)
        except Exception:
            state.pop("sales_metric", None)
            state.update(sql="", confidence=None, analysis="Evidence could not be verified. Please retry.", verification="failed",
                         results=[], columns=[], citations=[], grounded=False, charts=[], sql_valid=False,
                         rag_answer="", insights=[], memory={}, recommended_actions=[], report={})
            return state
        finally:
            state.pop("_sales_receipt", None)

    def finish(self, state):
        names = {"calculator_tool": "Calculator", "supervisor": "Planner", "sql": "SQL Agent", "rag": "RAG Agent",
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
            s.get("retryable") and not read_budget.expired() and not s.get("sql_valid") and s["retries"] < s.get("retry_limit", 2)
        ) else END, ["recover", END])
        graph.add_edge("recover", "execute")
        return graph.compile()

    @cached_property
    def _workflow(self):
        graph = StateGraph(Snapshot)

        def add(name, action):
            graph.add_node(name, lambda s: self._step(s, name, action))

        add("supervisor", self.supervise)
        add("sales_tasks", lambda s: sales_tasks.execute(self, s))
        graph.add_edge("sales_tasks", "finish")
        add("regional_review", lambda s: regional_review.execute(self, s))
        graph.add_edge("regional_review", "finish")
        graph.add_node("database", lambda s: self.source(s, turn.SALES))
        graph.add_node("rag", lambda s: self.source(s, turn.DOCS))
        graph.add_node("calculator", turn.calculator)
        graph.add_edge("calculator", "finish")
        add("hybrid", self.hybrid)
        add("analytics", self.analytics.run)
        add("verify", self.check)
        add("viz", self.viz.run)
        add("report", self.report.run)
        graph.add_node("finish", self.finish)
        graph.set_entry_point("supervisor")
        graph.add_conditional_edges("supervisor", lambda s: s["route"], {
            "regional_review": "regional_review",
            "sales_tasks": "sales_tasks",
            "calculator": "calculator", "general": "finish", "clarify": "finish", "off_topic": "finish",
            "sql_only": "database", "analytics_focus": "database", "both": "hybrid", "rag_only": "rag"})
        graph.add_conditional_edges("database", lambda s: "finish" if s["route"] == "clarify"
                                    else "analytics", ["finish", "analytics"])
        graph.add_conditional_edges("rag", lambda s: "finish" if s["route"] == "clarify" else "analytics", ["finish", "analytics"])
        graph.add_edge("hybrid", "analytics")
        graph.add_edge("analytics", "verify")
        graph.add_conditional_edges("verify", lambda s: "finish" if s["verification"] == "failed"
                                    else "report" if s["route"] == "rag_only" else "viz",
                                    ["finish", "report", "viz"])
        graph.add_edge("viz", "report")
        if self.decision_agent:
            add("decision", self.decision_agent.run)
            graph.add_conditional_edges("report", lambda s: "decision" if s["verification"] == "evidence_checked" and s["route"] == "sql_only"
                                        else "finish", ["decision", "finish"])
            graph.add_edge("decision", "finish")
        else:
            graph.add_edge("report", "finish")
        graph.add_edge("finish", END)
        return graph.compile()

    def to_langgraph(self):
        return self._workflow
