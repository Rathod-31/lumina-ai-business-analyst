"""Report manager (Phase 7.7): orchestrate all generators + save history."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from reports.generators import ALL_GENERATORS


class ReportManager:
    def __init__(self, out_dir: str = "reports/output") -> None:
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)

    def generate_all(self, report: Dict[str, Any], basename: str = "report",
                     formats: Optional[List[str]] = None) -> Dict[str, str]:
        formats = formats or list(ALL_GENERATORS)
        paths: Dict[str, str] = {}
        for fmt in formats:
            gen = ALL_GENERATORS[fmt]()
            path = str(self.out_dir / f"{basename}.{gen.ext}")
            paths[fmt] = gen.generate(report, path)
        return paths

    def save_history(self, session_id: str, title: str, paths: Dict[str, str],
                     session_factory) -> None:
        from database.models import ReportHistory
        with session_factory() as s:
            s.add(ReportHistory(session_id=session_id, title=title, formats=paths))
            s.commit()
