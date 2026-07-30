"""Generate sample documents used by the RAG pipeline (Phase 3) and tests.

Creates in the sample_data/ directory:
  - sample_report.pdf     : a short business report that MENTIONS the Q3 North dip
  - sample_industry.csv   : small industry benchmark table
  - sample_web_content.html : a web-article-style page

The PDF intentionally references the Q3 North dip so RAG answers can be checked
against a known ground truth.
"""
from __future__ import annotations

import csv
from pathlib import Path

from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

OUT_DIR = Path(__file__).resolve().parent


def make_pdf(path: Path) -> None:
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(path), pagesize=LETTER, title="Quarterly Business Review")
    flow = [
        Paragraph("Quarterly Business Review — FY Sample", styles["Title"]),
        Spacer(1, 12),
        Paragraph(
            "Overall revenue grew steadily across the year, led by the West and "
            "Central regions. Product categories Electronics and Software "
            "contributed the largest share of revenue.",
            styles["BodyText"],
        ),
        Spacer(1, 8),
        Paragraph("Regional Highlights", styles["Heading2"]),
        Paragraph(
            "The North region experienced a pronounced revenue decline in the "
            "third quarter (Q3, July through September). Average deal revenue in "
            "North fell to roughly one third of its typical level during this "
            "period. Management attributes the Q3 North dip to a seasonal "
            "slowdown and a delayed enterprise renewal cycle.",
            styles["BodyText"],
        ),
        Spacer(1, 8),
        Paragraph("Outlook", styles["Heading2"]),
        Paragraph(
            "North-region performance is expected to normalize in Q4. Continued "
            "strength in Software services should offset residual softness.",
            styles["BodyText"],
        ),
    ]
    doc.build(flow)


def make_csv(path: Path) -> None:
    rows = [
        ["region", "industry_benchmark_growth_pct", "market_share_pct"],
        ["North", "-8.5", "18.2"],
        ["South", "4.1", "21.0"],
        ["East", "5.6", "24.5"],
        ["West", "7.2", "20.1"],
        ["Central", "6.0", "16.2"],
    ]
    with path.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)


def make_html(path: Path) -> None:
    html = """<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>Market Commentary</title></head>
<body>
  <article>
    <h1>Market Commentary: Regional Performance</h1>
    <p>Analysts noted a notable <strong>Q3 slowdown in the North region</strong>,
       consistent with a broader seasonal pattern. Other regions remained stable
       to positive over the same period.</p>
    <h2>Key Takeaways</h2>
    <ul>
      <li>North Q3 revenue declined sharply versus the rest of the year.</li>
      <li>West and Central led full-year growth.</li>
      <li>Software and Electronics categories drove revenue mix.</li>
    </ul>
  </article>
</body>
</html>
"""
    path.write_text(html, encoding="utf-8")


def make_all(out_dir: Path | None = None) -> dict:
    out = out_dir or OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    pdf, csv_p, html = out / "sample_report.pdf", out / "sample_industry.csv", out / "sample_web_content.html"
    make_pdf(pdf)
    make_csv(csv_p)
    make_html(html)
    return {"pdf": str(pdf), "csv": str(csv_p), "html": str(html)}


if __name__ == "__main__":
    for k, v in make_all().items():
        print(f"{k}: {v}")
