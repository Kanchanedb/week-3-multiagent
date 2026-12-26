# Exa search verification

25 December 2026 · MarketLens 1.8.0

## What ran live

The user approved one Exa search for Asana alternatives. The [connection check](../check_connections.py) requested one result with highlights and returned a usable public link with an excerpt. The check made no model calls. It did not measure account charges, ranking quality or the completeness of a competitive analysis.

The offline configuration check selected Exa and OpenRouter with both keys present. Opening the Streamlit research panel in AppTest confirmed these defaults without sending any requests. The panel kept the existing Standard Research ceiling of 15 searches. A ceiling limits attempts and does not predict the number a run will need.

## What ran offline

| Check | Result |
|---|---|
| [Search and agent integration](../tests/test_exa.py) | Quick Scan, Auto, Standard Research and Deep Research each issued eight simulated Exa searches for the same synthetic comparison. Search requests stayed on the Exa endpoint and the delegated run used two company research assignments. |
| [Connection checks](../tests/test_connections.py) | Missing keys, rejected access, rate limits, malformed responses and unusable links produced bounded errors. No provider fallback occurred. |
| [Research panel](../tests/test_controls.py) and [briefing exports](../tests/test_app.py) | Provider changes kept search rates separate. Exa appeared in the briefing and download names. Switching providers prevented reuse of a Tavily briefing. |
| Streamlit form through the research graph | A separate simulated Quick Scan used eight searches and zero model calls. The graph verified Trello as a rival in the fixture. Repeating the same submission used the complete report and made zero new calls. |
| Project checks | All 462 offline tests passed. The six archived or synthetic benchmark runs reproduced their expected outputs. Lint, formatting, type checks and offline lockfile validation passed. |

The fixture names, offers, news, usage and costs in the offline checks are test inputs. A live Exa briefing, provider cost reconciliation and a quality comparison with Tavily remain untested.

## Reproduce without provider calls

Run from the project root with the local environment installed.

```sh
.venv/bin/python check_connections.py config
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m benchmarks.evaluate --check
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python -m mypy
uv lock --check --offline
python3 docs/history/check.py
```

The optional live check in the [setup guide](../docs/setup.md#exa-search) uses a separate request and may incur charges.
