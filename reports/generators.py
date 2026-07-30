"""Report generators (Phase 7.2-7.6): PDF, HTML, JSON, Markdown, Email."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict


def _rows_table_md(report: Dict[str, Any]) -> str:
    charts = report.get("charts", [])
    if not charts:
        return ""
    ds = charts[0]["data"]["datasets"][0] if "data" in charts[0] else charts[0]["datasets"][0]
    labels = charts[0]["data"]["labels"] if "data" in charts[0] else charts[0]["labels"]
    lines = ["| Label | Value |", "|---|---|"]
    for lab, val in zip(labels, ds["data"]):
        lines.append(f"| {lab} | {val} |")
    return "\n".join(lines)


class MarkdownGenerator:
    ext = "md"
    def generate(self, report: Dict[str, Any], path: str) -> str:
        md = [f"# {report.get('title','Analysis Report')}", "",
              "## Summary", report.get("analysis", ""), "",
              "## Query", f"```sql\n{report.get('sql','')}\n```", "",
              "## Data", _rows_table_md(report), ""]
        if report.get("citations"):
            md += ["## Citations"] + [f"- [{c.get('n')}] {c.get('source','')}" for c in report["citations"]]
        Path(path).write_text("\n".join(md), encoding="utf-8")
        return path


class JSONGenerator:
    ext = "json"
    def generate(self, report: Dict[str, Any], path: str) -> str:
        Path(path).write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
        return path


class HTMLGenerator:
    ext = "html"
    def generate(self, report: Dict[str, Any], path: str) -> str:
        chart_json = json.dumps(report.get("charts", []))
        html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>{report.get('title','Report')}</title>
<style>body{{font-family:Inter,Arial,sans-serif;margin:2rem;color:#111}}
h1{{color:#2563EB}} table{{border-collapse:collapse}} td,th{{border:1px solid #ddd;padding:6px}}
@media print{{.noprint{{display:none}}}}</style></head><body>
<h1>{report.get('title','Analysis Report')}</h1>
<h2>Summary</h2><p>{report.get('analysis','')}</p>
<h2>Query</h2><pre>{report.get('sql','')}</pre>
<h2>Data</h2>{_rows_table_md(report).replace('|',' ')}
<script>const charts={chart_json};/* render with Chart.js/Plotly */</script>
</body></html>"""
        Path(path).write_text(html, encoding="utf-8")
        return path


class EmailGenerator:
    ext = "email.html"
    def generate(self, report: Dict[str, Any], path: str) -> str:
        html = f"""<div style="font-family:Arial">
<h2 style="color:#2563EB">{report.get('title','Analysis')}</h2>
<p>{report.get('analysis','')}</p>
<p><b>Rows:</b> {report.get('row_count',0)}</p></div>"""
        Path(path).write_text(html, encoding="utf-8")
        return path


class PDFGenerator:
    ext = "pdf"
    def generate(self, report: Dict[str, Any], path: str) -> str:
        from reportlab.lib.pagesizes import LETTER
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table
        styles = getSampleStyleSheet()
        doc = SimpleDocTemplate(path, pagesize=LETTER, title=report.get("title", "Report"))
        flow = [Paragraph(report.get("title", "Analysis Report"), styles["Title"]), Spacer(1, 12),
                Paragraph("Summary", styles["Heading2"]),
                Paragraph(report.get("analysis", "") or "-", styles["BodyText"]), Spacer(1, 8),
                Paragraph("Query", styles["Heading2"]),
                Paragraph(f"<font face='Courier'>{report.get('sql','') or '-'}</font>", styles["BodyText"])]
        charts = report.get("charts", [])
        if charts:
            data = charts[0].get("data", charts[0])
            labels = data["labels"]; vals = data["datasets"][0]["data"]
            table = [["Label", "Value"]] + [[str(l), str(v)] for l, v in zip(labels, vals)]
            flow += [Spacer(1, 8), Paragraph("Data", styles["Heading2"]), Table(table)]
        doc.build(flow)
        return path


def _pptx_generator():
    from reports.pptx_generator import PPTXGenerator
    return PPTXGenerator


ALL_GENERATORS = {
    "pdf": PDFGenerator, "html": HTMLGenerator, "json": JSONGenerator,
    "markdown": MarkdownGenerator, "email": EmailGenerator,
    "pptx": lambda: _pptx_generator()(),
}
