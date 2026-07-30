"""
api/routes/reports_enhanced.py
─────────────────────────────────────────────────────────────────────────────
Phase 1 Step 12 — Enhanced Reports & Notifications routes.

Endpoints:
  GET  /api/reports/enhanced/formats    → List available report formats
  POST /api/reports/enhanced/generate   → Generate report in one or more formats
  POST /api/reports/enhanced/pptx       → Generate PowerPoint report
  POST /api/reports/enhanced/notify     → Send notification via channel fallback
  POST /api/reports/enhanced/alert      → Evaluate alert rules against metrics

Backends:
  ReportManager  — orchestrates all generators (pdf/html/json/md/email/pptx)
  PPTXGenerator  — python-pptx with markdown fallback
  NotificationManager — email → log sink fallback
  AlertEngine    — threshold rule evaluator

Auth: Bearer token (Header-based, same pattern as all previous routes)
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import base64
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from api.security import decode_token

# ─────────────────────────────────────────────────────────────────────────────
# Router
# ─────────────────────────────────────────────────────────────────────────────
router = APIRouter(tags=["Reports & Notifications"])

# ─────────────────────────────────────────────────────────────────────────────
# Output directory
# ─────────────────────────────────────────────────────────────────────────────
_OUT_DIR = Path("reports/output")
_OUT_DIR.mkdir(parents=True, exist_ok=True)

# ─────────────────────────────────────────────────────────────────────────────
# Available formats (mirrors ALL_GENERATORS keys)
# ─────────────────────────────────────────────────────────────────────────────
_FORMAT_INFO: Dict[str, Dict[str, str]] = {
    "pdf":      {"ext": "pdf",        "description": "PDF via ReportLab (requires reportlab)"},
    "html":     {"ext": "html",       "description": "Standalone HTML with embedded Chart.js data"},
    "json":     {"ext": "json",       "description": "Raw JSON report dump"},
    "markdown": {"ext": "md",         "description": "Markdown outline"},
    "email":    {"ext": "email.html", "description": "Email-safe HTML fragment"},
    "pptx":     {"ext": "pptx",       "description": "PowerPoint deck (requires python-pptx; falls back to .md)"},
}


# ─────────────────────────────────────────────────────────────────────────────
# Auth dependency (identical pattern to all previous routes)
# ─────────────────────────────────────────────────────────────────────────────
def _require_auth(authorization: Optional[str] = Header(default=None)) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=401,
            detail="missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization.split(" ", 1)[1]
    username = decode_token(token)
    if not username:
        raise HTTPException(
            status_code=401,
            detail="invalid or expired token",
        )
    return username


# ─────────────────────────────────────────────────────────────────────────────
# Helper — build a sample report dict from minimal inputs
# ─────────────────────────────────────────────────────────────────────────────
def _build_report_dict(
    title: str,
    analysis: str,
    sql: str,
    labels: List[str],
    values: List[float],
    row_count: int,
    citations: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Build the standard report dict structure consumed by all generators.
    Charts use Lumina Navy/Blue colour scheme.
    """
    return {
        "title":     title,
        "analysis":  analysis,
        "sql":       sql,
        "row_count": row_count,
        "citations": citations or [],
        "charts": [
            {
                "type": "bar",
                "data": {
                    "labels": labels,
                    "datasets": [{
                        "label": title,
                        "data":  values,
                        "backgroundColor": "#8AB4D6",
                        "borderColor":     "#0E2038",
                        "borderWidth": 1,
                    }],
                },
                "options": {
                    "responsive": True,
                    "plugins": {
                        "title": {
                            "display": True,
                            "text": title,
                            "color": "#A8B8C8",
                            "font": {"family": "Inter", "size": 14, "weight": "600"},
                        }
                    },
                },
            }
        ],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic models — Requests
# ─────────────────────────────────────────────────────────────────────────────
class ReportDataPoint(BaseModel):
    label: str
    value: float


class GenerateRequest(BaseModel):
    title: str = Field(
        default="Business Analysis Report",
        description="Report title (appears on all slides/pages).",
        examples=["Q2 Revenue Analysis"],
    )
    analysis: str = Field(
        default="",
        description="Natural language analysis / summary text.",
        examples=["Revenue grew 12% QoQ driven by the East region."],
    )
    sql: str = Field(
        default="",
        description="SQL query used to generate the data (shown in report).",
        examples=["SELECT region, SUM(revenue) FROM sales GROUP BY region"],
    )
    data: List[ReportDataPoint] = Field(
        default_factory=list,
        description="Data points to visualise (label + value pairs).",
        examples=[[
            {"label": "East",  "value": 520000},
            {"label": "West",  "value": 480000},
            {"label": "North", "value": 310000},
        ]],
    )
    formats: List[str] = Field(
        default=["json", "markdown", "html"],
        description=(
            "Formats to generate. Available: pdf, html, json, markdown, email, pptx. "
            "pdf requires reportlab. pptx requires python-pptx (falls back to .md)."
        ),
    )
    basename: str = Field(
        default="report",
        description="Base filename (without extension) for generated files.",
        examples=["q2_revenue_analysis"],
    )
    return_content: bool = Field(
        default=True,
        description=(
            "If True, include file content in the response "
            "(base64 for binary formats, plain text for text formats). "
            "Set False to return file paths only."
        ),
    )


class PPTXRequest(BaseModel):
    title: str = Field(
        default="Business Analysis Report",
        examples=["Q2 Revenue Analysis"],
    )
    analysis: str = Field(
        default="",
        examples=["Revenue grew 12% QoQ."],
    )
    sql: str = Field(default="")
    data: List[ReportDataPoint] = Field(
        default_factory=list,
        examples=[[
            {"label": "East", "value": 520000},
            {"label": "West", "value": 480000},
        ]],
    )
    basename: str = Field(default="presentation")
    return_base64: bool = Field(
        default=True,
        description="Include base64-encoded PPTX in response.",
    )


class NotifyRequest(BaseModel):
    subject: str = Field(
        description="Notification subject line.",
        min_length=1,
        max_length=200,
        examples=["Revenue Alert: Q2 target exceeded"],
    )
    body: str = Field(
        description="Notification body text.",
        min_length=1,
        max_length=5000,
        examples=["East region revenue exceeded $500K threshold."],
    )


class AlertRuleInput(BaseModel):
    name: str = Field(description="Rule name.", examples=["high_churn"])
    metric: str = Field(description="Metric key to evaluate.", examples=["churn_rate"])
    op: Literal["gt", "lt", "eq"] = Field(
        description="Comparison operator: gt (>), lt (<), eq (==).",
    )
    threshold: float = Field(description="Threshold value.", examples=[0.2])


class AlertRequest(BaseModel):
    metrics: Dict[str, float] = Field(
        description="Current metric values to evaluate rules against.",
        examples=[{"churn_rate": 0.35, "revenue": 520000.0}],
    )
    rules: List[AlertRuleInput] = Field(
        description="Alert rules to evaluate.",
        examples=[[
            {"name": "high_churn",       "metric": "churn_rate", "op": "gt", "threshold": 0.2},
            {"name": "revenue_milestone","metric": "revenue",    "op": "gt", "threshold": 500000},
        ]],
    )


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic models — Responses
# ─────────────────────────────────────────────────────────────────────────────
class FormatInfo(BaseModel):
    format: str
    ext: str
    description: str


class FormatsResponse(BaseModel):
    total_formats: int
    formats: List[FormatInfo]


class GeneratedFile(BaseModel):
    format: str
    path: str
    ext: str
    size_bytes: Optional[int] = None
    content_text: Optional[str] = Field(
        default=None,
        description="Plain text content (for text formats when return_content=True)",
    )
    content_base64: Optional[str] = Field(
        default=None,
        description="Base64 content (for binary formats when return_content=True)",
    )
    fallback: bool = Field(
        default=False,
        description="True when a fallback format was used (e.g. pptx → md)",
    )


class GenerateResponse(BaseModel):
    title: str
    basename: str
    formats_requested: List[str]
    formats_generated: int
    files: List[GeneratedFile]
    generated_at: str


class PPTXResponse(BaseModel):
    title: str
    path: str
    size_bytes: Optional[int]
    fallback_to_md: bool
    content_base64: Optional[str] = None
    generated_at: str


class NotifyResponse(BaseModel):
    channel_used: str
    subject: str
    delivery: Dict[str, Any]
    fallback_used: bool


class AlertFired(BaseModel):
    rule: str
    metric: str
    value: float
    threshold: float
    op: str
    channel_used: str


class AlertResponse(BaseModel):
    total_rules: int
    fired_count: int
    fired: List[AlertFired]
    not_fired: List[str]


# ─────────────────────────────────────────────────────────────────────────────
# Helpers — read generated file content
# ─────────────────────────────────────────────────────────────────────────────
_TEXT_EXTS = {".md", ".html", ".json", ".txt", ".email.html"}
_BINARY_EXTS = {".pdf", ".pptx"}


def _read_file(path: str, return_content: bool) -> tuple[Optional[str], Optional[str], Optional[int]]:
    """Returns (content_text, content_base64, size_bytes)."""
    if not return_content:
        return None, None, None
    p = Path(path)
    if not p.exists():
        return None, None, None
    size = p.stat().st_size
    suffix = "".join(p.suffixes).lower()
    # Text formats
    if any(suffix.endswith(e) for e in [".md", ".html", ".json", ".txt"]):
        try:
            return p.read_text(encoding="utf-8", errors="ignore")[:50_000], None, size
        except Exception:
            return None, None, size
    # Binary formats
    try:
        return None, base64.b64encode(p.read_bytes()).decode("utf-8"), size
    except Exception:
        return None, None, size


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.get(
    "/formats",
    response_model=FormatsResponse,
    summary="List Report Formats",
    description=(
        "List all available report generation formats.\n\n"
        "- **json/markdown/html/email** — always available (pure Python)\n"
        "- **pdf** — requires `reportlab` (`pip install reportlab`)\n"
        "- **pptx** — requires `python-pptx` (`pip install python-pptx`); "
        "falls back to Markdown outline if unavailable"
    ),
)
def list_formats(
    _user: str = Depends(_require_auth),
) -> FormatsResponse:
    formats = [
        FormatInfo(
            format=fmt,
            ext=info["ext"],
            description=info["description"],
        )
        for fmt, info in _FORMAT_INFO.items()
    ]
    return FormatsResponse(
        total_formats=len(formats),
        formats=formats,
    )


@router.post(
    "/generate",
    response_model=GenerateResponse,
    summary="Generate Report (Multi-Format)",
    description=(
        "Generate a business analysis report in one or more formats simultaneously.\n\n"
        "Provide a title, analysis text, SQL query, and data points. "
        "The report is written to `reports/output/` and optionally returned "
        "as text or base64 in the response.\n\n"
        "**Always-available formats:** json, markdown, html, email.\n\n"
        "**Optional:** pdf (reportlab), pptx (python-pptx)."
    ),
)
def generate_report(
    body: GenerateRequest,
    _user: str = Depends(_require_auth),
) -> GenerateResponse:
    try:
        from reports.manager import ReportManager
        from reports.generators import ALL_GENERATORS
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Report generators unavailable: {exc}",
        )

    # Validate formats
    unknown = [f for f in body.formats if f not in ALL_GENERATORS]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown formats: {unknown}. Available: {list(ALL_GENERATORS.keys())}",
        )

    # Build report dict
    labels = [dp.label for dp in body.data]
    values = [dp.value for dp in body.data]
    report_dict = _build_report_dict(
        title=body.title,
        analysis=body.analysis,
        sql=body.sql,
        labels=labels,
        values=values,
        row_count=len(body.data),
    )

    # Generate
    manager = ReportManager(out_dir=str(_OUT_DIR))
    try:
        paths = manager.generate_all(
            report=report_dict,
            basename=body.basename,
            formats=body.formats,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Report generation failed: {exc}",
        )

    # Build response
    files: List[GeneratedFile] = []
    for fmt, path in paths.items():
        p = Path(path)
        fallback = not path.endswith(f".{ALL_GENERATORS[fmt]().ext}") if callable(ALL_GENERATORS.get(fmt)) else False
        content_text, content_b64, size = _read_file(path, body.return_content)
        files.append(GeneratedFile(
            format=fmt,
            path=path,
            ext=p.suffix.lstrip("."),
            size_bytes=size,
            content_text=content_text,
            content_base64=content_b64,
            fallback=p.name.endswith(".md") and fmt == "pptx",
        ))

    return GenerateResponse(
        title=body.title,
        basename=body.basename,
        formats_requested=body.formats,
        formats_generated=len(files),
        files=files,
        generated_at=datetime.now(timezone.utc).isoformat(),
    )


@router.post(
    "/pptx",
    response_model=PPTXResponse,
    summary="Generate PowerPoint Report",
    description=(
        "Generate a PowerPoint (.pptx) report with title slide, summary slide, "
        "and data table slide.\n\n"
        "**Requires** `python-pptx`: `pip install python-pptx`.\n\n"
        "If python-pptx is not installed, gracefully falls back to a "
        "Markdown outline saved as `<basename>.pptx.md`.\n\n"
        "Returns base64-encoded file content when `return_base64=True`."
    ),
)
def generate_pptx(
    body: PPTXRequest,
    _user: str = Depends(_require_auth),
) -> PPTXResponse:
    try:
        from reports.pptx_generator import PPTXGenerator
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"PPTXGenerator unavailable: {exc}",
        )

    labels = [dp.label for dp in body.data]
    values = [dp.value for dp in body.data]
    report_dict = _build_report_dict(
        title=body.title,
        analysis=body.analysis,
        sql=body.sql,
        labels=labels,
        values=values,
        row_count=len(body.data),
    )

    out_path = str(_OUT_DIR / f"{body.basename}.pptx")

    try:
        generator = PPTXGenerator()
        actual_path = generator.generate(report_dict, out_path)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"PPTX generation failed: {exc}",
        )

    p = Path(actual_path)
    fallback = actual_path.endswith(".md")
    size = p.stat().st_size if p.exists() else None

    # Encode content
    content_b64: Optional[str] = None
    if body.return_base64 and p.exists():
        try:
            if fallback:
                # Markdown fallback — return as base64 of text
                content_b64 = base64.b64encode(
                    p.read_text(encoding="utf-8").encode()
                ).decode("utf-8")
            else:
                content_b64 = base64.b64encode(p.read_bytes()).decode("utf-8")
        except Exception:
            pass

    return PPTXResponse(
        title=body.title,
        path=actual_path,
        size_bytes=size,
        fallback_to_md=fallback,
        content_base64=content_b64,
        generated_at=datetime.now(timezone.utc).isoformat(),
    )


@router.post(
    "/notify",
    response_model=NotifyResponse,
    summary="Send Notification",
    description=(
        "Send a notification via the channel fallback chain.\n\n"
        "**Fallback order:** Email → Log sink.\n\n"
        "Email requires a configured sender backend (not wired by default). "
        "Falls back to the in-memory log sink — notification is never lost.\n\n"
        "The log sink always succeeds and records the message in memory."
    ),
)
def send_notification(
    body: NotifyRequest,
    _user: str = Depends(_require_auth),
) -> NotifyResponse:
    try:
        from integrations.notifications import NotificationManager
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"NotificationManager unavailable: {exc}",
        )

    try:
        # No email backend wired — will fall through to log sink
        manager = NotificationManager(channels=[])
        delivery = manager.notify(subject=body.subject, body=body.body)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Notification failed: {exc}",
        )

    channel_used = delivery.get("channel", "log")
    fallback_used = channel_used == "log"

    return NotifyResponse(
        channel_used=channel_used,
        subject=body.subject,
        delivery=delivery,
        fallback_used=fallback_used,
    )


@router.post(
    "/alert",
    response_model=AlertResponse,
    summary="Evaluate Alert Rules",
    description=(
        "Evaluate a set of threshold alert rules against provided metric values.\n\n"
        "**Operators:** `gt` (>), `lt` (<), `eq` (==).\n\n"
        "Fired alerts are automatically sent via the notification channel "
        "(falls back to log sink if no email backend configured).\n\n"
        "Returns which rules fired and which did not."
    ),
)
def evaluate_alerts(
    body: AlertRequest,
    _user: str = Depends(_require_auth),
) -> AlertResponse:
    try:
        from integrations.notifications import (
            AlertEngine, AlertRule, NotificationManager,
        )
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"AlertEngine unavailable: {exc}",
        )

    try:
        manager = NotificationManager(channels=[])
        rules = [
            AlertRule(
                name=r.name,
                metric=r.metric,
                op=r.op,
                threshold=r.threshold,
            )
            for r in body.rules
        ]
        engine = AlertEngine(notifier=manager, rules=rules)
        fired_raw = engine.evaluate(body.metrics)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Alert evaluation failed: {exc}",
        )

    fired_names = {f["rule"] for f in fired_raw}
    not_fired   = [r.name for r in body.rules if r.name not in fired_names]

    fired: List[AlertFired] = []
    for f in fired_raw:
        rule_name = f["rule"]
        rule_obj  = next((r for r in body.rules if r.name == rule_name), None)
        delivery  = f.get("delivery", {})
        fired.append(AlertFired(
            rule=rule_name,
            metric=rule_obj.metric if rule_obj else "",
            value=body.metrics.get(rule_obj.metric, 0.0) if rule_obj else 0.0,
            threshold=rule_obj.threshold if rule_obj else 0.0,
            op=rule_obj.op if rule_obj else "",
            channel_used=delivery.get("channel", "log"),
        ))

    return AlertResponse(
        total_rules=len(body.rules),
        fired_count=len(fired),
        fired=fired,
        not_fired=not_fired,
    )


