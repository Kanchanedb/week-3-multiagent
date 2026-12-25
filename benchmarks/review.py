"""Closed, zero-provider evaluation on evidence prepared by a reviewer."""

import argparse
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from marketlens.models import Briefing, ResearchRequest, Source
from marketlens.replay import ArchivedSearch
from marketlens.workflow import run_research


class Packet(BaseModel):
    """Only scope and sources enter the pipeline. Human answers stay separate."""

    model_config = ConfigDict(extra="forbid")
    provenance: str = Field(min_length=1)
    request: ResearchRequest
    as_of: date
    sources: list[Source] = Field(min_length=2, max_length=120)

    @model_validator(mode="after")
    def check_packet(self):
        ids = {s.id for s in self.sources}
        if len(ids) != len(self.sources):
            raise ValueError("Supply unique evidence IDs")
        if sum(s.kind == "discovery" for s in self.sources) != 2:
            raise ValueError("The offline adapter requires exactly two discovery pages")
        if any(" · " not in page.title for page in self.sources if page.kind != "discovery"):
            raise ValueError("Product titles must begin with the exact product name followed by ' · '")
        if self.request.follow_up or self.request.max_depth != "tavily":
            raise ValueError("Use max_depth tavily with follow-up disabled for blind review")
        return self


def blind_packet(request: ResearchRequest, as_of: date, provenance: str, sources: list[Source]) -> Packet:
    # Never expose the benchmark's semantic IDs (such as "conflict"), ranks or labels.
    return Packet(
        request=request.model_copy(update={"follow_up": False, "max_depth": "tavily"}),
        as_of=as_of,
        provenance=provenance,
        sources=[
            source.model_copy(update={"id": f"E{i:02d}"})
            for i, source in enumerate(sorted(sources, key=lambda page: page.url), 1)
        ],
    )


def run_packet(packet: Packet) -> Briefing:
    report = run_research(packet.request, mode="auto", research=ArchivedSearch(packet), as_of=packet.as_of)
    if not report.usage or report.usage.model_calls or report.mode != "tavily":
        raise RuntimeError("Expected a closed Quick Scan")
    report.usage.simulated = True
    report.methodology = (
        f"Offline review using supplied evidence only. {packet.provenance}. " + report.methodology
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path, help="Path to one local JSON evidence packet")
    args = parser.parse_args()
    packet = Packet.model_validate_json(args.packet.read_bytes())
    print(run_packet(packet).model_dump_json(indent=2))


if __name__ == "__main__":
    main()
