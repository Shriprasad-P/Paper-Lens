"""Report how well-grounded stored Guided Walkthroughs are.

Usage:
    python -m backend.evaluation.walkthrough_report --database-url sqlite:///./paperlens.db --output-dir reports
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from backend.app.db.database import LEGACY_OWNER_ID, SQLDatabase
from backend.app.models.interactive_paper import ValidatorStatus
from backend.app.models.verification import VerificationStatus
from backend.app.models.walkthrough import ChapterStatus, Walkthrough


def build_walkthrough_report(walkthroughs: list[Walkthrough]) -> dict[str, object]:
    chapters = [chapter for walkthrough in walkthroughs for chapter in walkthrough.chapters]
    ready = [chapter for chapter in chapters if chapter.status == ChapterStatus.READY]
    passed = [chapter for chapter in ready if chapter.validator_status == ValidatorStatus.PASSED]
    total = len(chapters)
    return {
        "papers": len(walkthroughs),
        "chapters_total": total,
        "chapters_ready": len(ready),
        "chapters_passed": len(passed),
        "chapters_partial": sum(1 for chapter in ready if chapter.validator_status == ValidatorStatus.PARTIAL),
        "chapters_dropped": sum(1 for chapter in chapters if chapter.status == ChapterStatus.DROPPED),
        "chapters_failed": sum(1 for chapter in chapters if chapter.status == ChapterStatus.FAILED),
        "checked_supported": sum(1 for chapter in chapters if chapter.check and chapter.check.status == VerificationStatus.SUPPORTED),
        "checked_unverified": sum(1 for chapter in chapters if chapter.check and chapter.check.status == VerificationStatus.UNVERIFIED),
        "grounding_rate": round(len(passed) / total, 4) if total else 0.0,
        "status_counts": dict(Counter(walkthrough.status.value for walkthrough in walkthroughs)),
    }


def _markdown(report: dict[str, object]) -> str:
    rate = float(report["grounding_rate"]) * 100  # type: ignore[arg-type]
    rows = [
        ("Papers", report["papers"]),
        ("Chapters", report["chapters_total"]),
        ("Ready", report["chapters_ready"]),
        ("Passed validation with no repairs", report["chapters_passed"]),
        ("Ready after repairs", report["chapters_partial"]),
        ("Dropped (not grounded)", report["chapters_dropped"]),
        ("Failed (model error)", report["chapters_failed"]),
        ("Checked and supported", report["checked_supported"]),
        ("Checked, could not verify", report["checked_unverified"]),
    ]
    lines = ["# Guided Walkthrough grounding report", "", "| Measure | Count |", "| --- | --- |"]
    lines += [f"| {label} | {value} |" for label, value in rows]
    lines += ["", f"**Grounding rate:** {rate:.1f}% of chapters passed validation with no repairs.", ""]
    return "\n".join(lines)


def write_report(report: dict[str, object], output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "walkthrough-report.json"
    markdown_path = output_dir / "walkthrough-report.md"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    markdown_path.write_text(_markdown(report), encoding="utf-8")
    return json_path, markdown_path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default="sqlite:///./paperlens.db")
    parser.add_argument("--output-dir", type=Path, default=Path("backend/evaluation/reports"))
    parser.add_argument("--owner-id", default=LEGACY_OWNER_ID)
    args = parser.parse_args(argv)
    database = SQLDatabase(args.database_url)
    walkthroughs = [
        walkthrough
        for paper in database.list_papers(args.owner_id)
        if (walkthrough := database.get_walkthrough(paper.id, args.owner_id)) is not None
    ]
    json_path, _ = write_report(build_walkthrough_report(walkthroughs), args.output_dir)
    print(json_path)


if __name__ == "__main__":  # pragma: no cover
    main()
