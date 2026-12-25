# MarketLens decision history

[Read the editable history](MarketLens-decisions.md) · [Open the printable PDF](../../output/pdf/MarketLens-decisions.pdf)

## Record each release

Use the exact version in `pyproject.toml`, including patch releases. Append one section per released version to the Markdown. Keep the existing decision IDs and refer back to superseded decisions. Use evidence from that release, including its date, the checks that passed or failed, and what would change the decision. Keep planned changes outside completed release headings.

Update the date and version on line 3, the summary, decision ID range and linked milestones. The summary can group older milestones as it grows. Use a blank line on either side of the page separator. This example shows the required structure.

```markdown
---

## Release X.Y.Z

### Short description of the buyer or engineering problem

**DNN. Decision.** Explain the choice, alternatives, reason and trade-off.

**Verified.** Give the date, evidence, results and limits.

**Still open.** State gaps and what would prompt a new decision.

**Evidence** · [Release evidence](relative-path)
```

## Refresh and check

Use Python 3.11 or later. The PDF renderer uses ReportLab 4.4.9 and the macOS Arial and Georgia fonts or Linux Liberation fonts. From the project root, run the following commands with ReportLab available in the rendering environment. The check uses only the Python standard library.

```sh
python3 docs/history/render.py
python3 docs/history/check.py
```

The renderer makes one page per section, keeps the previous PDF if rendering fails and records the source digest in the PDF metadata. The check compares the last release heading with the package version and checks evidence, open items, decision IDs and the PDF digest. It cannot assess whether a claim is true. Inspect page layout, links and facts before sharing. Preserve the distinction between offline and live results.
