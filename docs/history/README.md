# MarketLens decision history

[Read the decision history](MarketLens-decisions.md). Maintain this single Markdown file across releases.

## Record each release

Use the exact version in `pyproject.toml`, including patch releases. Append one section per released version to the Markdown. Keep the existing decision IDs and refer back to superseded decisions. Use evidence from that release, including its date, the checks that passed or failed, and what would change the decision. Keep planned changes outside completed release headings.

Update the date, version, summary, decision ID range and linked milestones. The summary can group older milestones as it grows. This example shows the required structure.

```markdown
---

## Release X.Y.Z

### Short description of the buyer or engineering problem

**DNN. Decision.** Explain the choice, alternatives, reason and trade-off.

**Verified.** Give the date, evidence, results and limits.

**Still open.** State gaps and what would prompt a new decision.

**Evidence** · [Release evidence](relative-path)
```

## Verify the entry

Run the following from the project root with Python 3.11 or later. The check uses only the standard library.

```sh
python3 docs/history/check.py
```

The check compares the latest release heading and summary with the exact package version. It also checks decision IDs, verification notes, open items and evidence links. Read the linked sources before publishing. Keep offline examples, public web scans and funded provider evaluations distinct.
