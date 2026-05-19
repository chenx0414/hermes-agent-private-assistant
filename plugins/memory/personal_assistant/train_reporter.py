"""TrainReporter - report generation for Train system per spec 8.9."""

from __future__ import annotations

from typing import Any

from .train_models import TrainReport


class TrainReporter:
    def generate(self, run_id: str, summary: dict[str, Any]) -> TrainReport:
        return TrainReport(run_id=run_id, summary=summary)

    def format_cli(self, report: TrainReport) -> str:
        lines: list[str] = [f"Train run: {report.run_id}", ""]
        if report.summary:
            lines.append("Summary:")
            for k, v in report.summary.items():
                lines.append(f"  - {k}: {v}")
            lines.append("")
        if report.person_decisions:
            lines.append("Person decisions:")
            for d in report.person_decisions[:10]:
                name = d.get("name", d.get("raw_reference", "?"))
                status = d.get("status", d.get("resolution_status", "?"))
                pid = d.get("person_id", d.get("resolved_person_id", 0))
                lines.append(f"  - {name} -> {status}" + (f" (id={pid})" if pid else ""))
            lines.append("")
        return "\n".join(lines)
