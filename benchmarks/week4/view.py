"""Build a standalone, offline reader without loading local trace files from browser JS."""

import json
from pathlib import Path


def render(directory: Path) -> None:
    report = json.loads((directory / "results.json").read_bytes())
    report["summary"] = json.loads((directory / "summary.json").read_bytes())
    for row in report["cases"]:
        for label in ("baseline", "improved"):
            entry = row[label]
            trace = json.loads((directory / "traces" / Path(entry["trace"]).name).read_bytes())
            if trace["evaluation"] != entry or trace["dataset_sha256"] != report["dataset_sha256"]:
                raise ValueError("Mismatched trace or dataset")
            entry["timeline"] = [
                [event[k] for k in ("id", "kind", "name", "subject", "status")] for event in trace["events"]
            ]
            entry["quotes"] = trace["claim_checks"]
            entry["reason"] = trace["error"]
    template = Path(__file__).with_name("reader.html").read_text(encoding="utf8")
    if not (directory / "MarketLens-Week-4.xlsx").is_file():
        template = template.replace('<a href="MarketLens-Week-4.xlsx">Review workbook ↗</a>', "")
    payload = json.dumps(report, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c")
    (directory / "index.html").write_text(template.replace("{{DATA}}", payload), encoding="utf8")
