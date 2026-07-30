"""PowerPoint report generator (Feature Track).

Builds a .pptx deck from a report dict using python-pptx (lazy import). If
python-pptx is unavailable it falls back to emitting a Markdown outline so the
pipeline never breaks.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict


class PPTXGenerator:
    ext = "pptx"

    def generate(self, report: Dict[str, Any], path: str) -> str:
        try:
            return self._pptx(report, path)
        except Exception:
            # fallback: markdown outline with .pptx.md suffix
            alt = path + ".md"
            lines = [f"# {report.get('title','Report')}", "", "## Summary",
                     report.get("analysis", ""), "", f"Rows: {report.get('row_count',0)}"]
            Path(alt).write_text("\n".join(lines), encoding="utf-8")
            return alt

    def _pptx(self, report: Dict[str, Any], path: str) -> str:
        from pptx import Presentation
        from pptx.util import Inches, Pt
        from pptx.dml.color import RGBColor
        prs = Presentation()
        PRIMARY = RGBColor(0x25, 0x63, 0xEB)

        # Title slide
        s = prs.slides.add_slide(prs.slide_layouts[0])
        s.shapes.title.text = report.get("title", "Analysis Report")
        s.placeholders[1].text = "AI-Powered Business Analyst"

        # Summary slide
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = "Summary"
        s.placeholders[1].text = report.get("analysis", "") or "-"

        # Data slide (table from first chart)
        charts = report.get("charts", [])
        if charts:
            data = charts[0].get("data", charts[0])
            labels = data["labels"]; vals = data["datasets"][0]["data"]
            s = prs.slides.add_slide(prs.slide_layouts[5])
            s.shapes.title.text = "Data"
            rows, cols = len(labels) + 1, 2
            tbl = s.shapes.add_table(rows, cols, Inches(1), Inches(1.5),
                                     Inches(6), Inches(0.4 * rows)).table
            tbl.cell(0, 0).text = "Label"; tbl.cell(0, 1).text = "Value"
            for i, (lab, v) in enumerate(zip(labels, vals), start=1):
                tbl.cell(i, 0).text = str(lab); tbl.cell(i, 1).text = str(v)
        prs.save(path)
        return path
