# MarketLens decision history

Maintain [the decision history](docs/history/MarketLens-decisions.md) in Markdown only. Update it with every MarketLens version, including patch releases.

- Read the exact version from `pyproject.toml`. Append a dated release section using [the release instructions](docs/history/README.md). Preserve earlier decisions and give each new one the next ID. Update the summary and explain what changed, why and how it was verified.
- Ground the record in the release’s code, reports, tests and approvals. Label synthetic or archived examples and keep proposals, offline results, independent reviews and live measurements distinct.
- Run `python3 docs/history/check.py` from the project root and verify the evidence links before publishing the Markdown. Flag missing evidence or a failed check explicitly.
