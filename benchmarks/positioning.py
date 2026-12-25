"""Controlled rerun of the archived Asana case with four dated audience passages."""

from datetime import date
from pathlib import Path

from pydantic import BaseModel

from benchmarks.review import Packet, run_packet
from marketlens.models import Briefing, Source

REVIEW = Path(__file__).resolve().parents[1] / "review"


class Supplement(BaseModel):
    checked: date
    sources: list[Source]


def compare() -> tuple[Briefing, Briefing]:
    archive = Packet.model_validate_json((REVIEW / "asana.json").read_bytes())
    supplement = Supplement.model_validate_json((REVIEW / "positioning-public.json").read_bytes())
    # The original remains frozen. This is a labelled mixed-date coverage check,
    # never a claim that the whole historical comparison is current.
    updated = Packet(
        request=archive.request,
        as_of=supplement.checked,
        provenance=f"Mixed dates. Archived {archive.as_of} scope plus selected vendor statements checked {supplement.checked}",
        sources=[*archive.sources, *supplement.sources],
    )
    return run_packet(archive), run_packet(updated)


if __name__ == "__main__":
    for edition, report in zip(("Original", "Supplemented"), compare(), strict=True):
        print(edition, report.as_of)
        for p in (report.baseline, *report.profiles):
            if p:
                print(p.candidate.name, p.positioning.text if p.positioning else "Unverified")
