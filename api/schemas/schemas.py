"""Pydantic request/response schemas (Phase 6.2)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, StrictBool, Field


class AnalysisRequest(BaseModel):
    question: str
    session_id: str = "default"
    parallel: bool = False
    approval_id: Optional[str] = None
    approve: Optional[StrictBool] = None


class AnalysisResponse(BaseModel):
    question: str
    route: str
    context_used: bool = False
    context_summary: List[str] = []
    resolved_question: Optional[str] = None
    answer_type: Optional[str] = "data_analysis"
    processing_time: Optional[float] = 0.0
    agents_used: Optional[List[str]] = []
    route_reason: Optional[str] = ""

    # Common / DB
    summary: Optional[str] = ""
    sql: str = ""
    row_count: int = 0
    analysis: str = ""
    charts: List[Dict[str, Any]] = []
    citations: List[Dict[str, Any]] = []
    results: Optional[List[Dict[str, Any]]] = None
    columns: Optional[List[str]] = None
    data: Optional[Dict[str, Any]] = None
    insights: Optional[List[str]] = []
    statistics: Optional[Dict[str, Any]] = None
    confidence: Optional[float] = 0.9
    sources: Optional[List[str]] = []
    hitl_flag: bool = False
    approval_id: Optional[str] = None
    verification: str = "not_applicable"
    corrected: bool = False
    retries: int = 0
    tool_plan: Dict[str, Any] = {}
    task_results: List[Dict[str, Any]] = []
    usage: Dict[str, Any] = {}
    execution_trace: List[Dict[str, Any]] = []

    # Document QA
    answer: Optional[str] = ""
    grounded: Optional[bool] = False
    num_chunks_used: Optional[int] = 0
    sources_consulted: Optional[List[str]] = []
    key_facts_extracted: Optional[List[str]] = []

    # Hybrid
    database_result: Optional[Dict[str, Any]] = None
    document_result: Optional[Dict[str, Any]] = None
    synthesis: Optional[str] = ""

    # Advanced Analytics
    analysis_type: Optional[str] = ""
    predictions: Optional[List[Dict[str, Any]]] = []
    models_used: Optional[List[Dict[str, Any]]] = []
    anomalies_detected: Optional[List[Dict[str, Any]]] = []
    recommendations: Optional[List[str]] = []

    # Conversational / Off-topic / Decision Intelligence
    helpful_actions: Optional[List[str]] = []
    suggested_questions: Optional[List[str]] = []
    recommended_actions: Optional[List[Dict[str, Any]]] = []



class UserCredentials(BaseModel):
    username: str
    password: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class HealthResponse(BaseModel):
    status: str
    components: Dict[str, bool] = {}


class DocumentInfo(BaseModel):
    filename: str
    source_type: str
    indexed: bool = False


# ── Lumina New Features Schemas ─────────────────────────────────────────────
class DecisionAction(BaseModel):
    priority: str  # "URGENT" | "THIS WEEK" | "THIS MONTH"
    title: str
    description: str
    cta: str


class DecisionRequest(BaseModel):
    question: str
    answer: str
    data_summary: Optional[str] = None


class DecisionResponse(BaseModel):
    actions: List[DecisionAction]


class EvalRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    answer: str = Field(min_length=1, max_length=10000)
    context: Optional[str] = Field(default=None, max_length=50000)
    source_data: Optional[Any] = None
    reference: Optional[str] = Field(default=None, max_length=10000)
    retrieved_ids: Optional[List[str]] = Field(default=None, max_length=500)
    relevant_ids: Optional[List[str]] = Field(default=None, max_length=500)


class EvalResponse(BaseModel):
    method: str
    faithfulness: Optional[float]
    relevance: Optional[float]
    completeness: Optional[float]
    hallucination_detected: Optional[bool]
    unsupported_clauses: List[int]
    context_precision: Optional[float]
    context_recall: Optional[float]
    overall_score: Optional[float]


class MemorySaveRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    answer: str = Field(min_length=1, max_length=20000)
    session_id: str = Field(default="default", min_length=1, max_length=128)
    metadata: Optional[Dict[str, Any]] = None


class SimulateRequest(BaseModel):
    type: str  # "sale" | "anomaly" | "churn" | "bulk" | "reset"
