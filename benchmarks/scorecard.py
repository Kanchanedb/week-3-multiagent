"""Generate portable offline deliverables entirely from the scored replays."""

import json
from html import escape

NAMES = {"auto": "Auto", "deepagents": "Deep Agents"}
FIELDS = {"pricing": "Offer", "features": "Feature", "positioning": "Positioning", "news": "Dated news"}
SECTORS = {"Asana": "Work management", "Shopify": "E-commerce", "Airbnb": "Travel"}
NOTICE = "Synthetic test only. All offers, capabilities and events in this case are invented."
ARCHIVE = "Curated archive. These excerpts have not been checked against current vendor pages."


def briefing(run: dict, sources: dict) -> str:
    def cite(claim: dict) -> str:
        ids = " ".join(f"`{i}`" for i in claim["sources"])
        return f"{claim['text']} {ids}".strip()

    note = ARCHIVE if run["provenance"] == "Curated archive" else NOTICE
    lines = [
        f"# {run['company']} · Offline comparison",
        f"**{note}**",
        f"Auto replay · {run['as_of']} · Required capability · {run['capability']}",
        "## Who are we really competing against?",
        ", ".join(run["rivals"]),
        cite(run["decision"]["summary"]),
        "## Why would customers choose them over us?",
    ]
    for row in run["products"]:
        lines.extend([f"### {row['company']}", f"**{run['capability']} · {row['status']}**"])
        lines.extend(cite(e) for e in row["evidence"])
        for key, title in FIELDS.items():
            claims = row["fields"][key]["returned"]
            parts = []
            for c in claims:
                day = sources.get(next(iter(c["sources"]), None), {}).get("published")
                parts.append((day + " · " if day else "") + cite(c))
            lines.append(f"**{title}**  \n" + ("  \n".join(parts) or "Unverified"))
        lines.append(row["comparison"])
    lines.extend(
        [
            "## What is changing, and what should we do about it?",
            "### Strongest counterargument",
            cite(run["decision"]["counterpoint"]),
            "### Next action",
            cite(run["decision"]["action"]),
            "### What would change the decision",
            cite(run["decision"]["change_trigger"]),
            "## Evidence register",
            note
            + " The register includes rejected inputs for audit. Match each citation to its workbook ID within this case.",
        ]
    )
    for ref, s in sources.items():
        day = " · " + s["published"] if s["published"] else ""
        lines.append(
            f"**{s['review_id']}** · `{ref}` · {s['title']}{day}  \n" + s["excerpt"].replace("\n", " ")
        )
    return "\n\n".join(lines) + "\n"


def ratio(d: dict, a: str, b: str) -> str:
    return f"{d[a]}/{d[b]}"


def summary(result: dict) -> str:
    lines = [
        "# MarketLens V1.4.1 · Offline evaluation",
        "",
        result["scope"],
        "",
        "Both routes use the same inputs. Read each independently. Deep Agents uses scripted model responses.",
        "",
        "| Route | Case | Source | Rivals | Correct / returned | Found / available | Withheld / absent | Capability | Searches | Model calls | Errors |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for run in result["runs"]:
        company = run["company"]
        d = run["counts"]
        lines.append(
            f"| {NAMES[run['requested']]} | [{company}]({company.lower()}.md) | {run['provenance']} | "
            f"{ratio(d, 'rivals_found', 'rivals_expected')} | {ratio(d, 'correct', 'returned')} | {ratio(d, 'recovered', 'available')} | "
            f"{ratio(d, 'withheld', 'absent')} | {ratio(d, 'capability', 'products')} | {run['searches']} | {run['model_calls']} | {len(run['issues'])} |"
        )
    lines += [
        "",
        "## Order and event checks",
        "",
        "Asana has no independently established order. Both synthetic cases require an exact ranked shortlist. Each also presents a fourth viable rival, an adjacent service and a regional exclusion.",
        "",
    ]
    for run in result["runs"]:
        c = run["counts"]
        order = ratio(c, "ranks_correct", "ranks_scored") if c["ranks_scored"] else "unscored"
        lines.append(
            f"- {NAMES[run['requested']]} · {run['company']} · {' → '.join(run['rivals'])} · Rank positions {order} · Event sentences {ratio(c, 'events_found', 'events_expected')}"
        )
    lines += ["", "## Review", ""]
    issues = [
        f"- {r['company']} · {NAMES[r['requested']]} · {issue}"
        for r in result["runs"]
        for issue in r["issues"]
    ]
    lines += issues or [
        "All labelled development checks passed. [Independent review](human-evaluation.md) is pending. The linked comparison briefs show Auto. Both routes appear in the [claim ledger](evaluation.json)."
    ]
    lines += [
        "",
        "One field per product covers pricing, feature, positioning or dated news. News requires a dated event sentence. A headline alone cannot pass. A source and a complete passage must agree with the label. Unsupported fields should stay blank.",
        "",
        "This small development set cannot establish real-world discovery accuracy or live provider performance. See the [rubric and limitations](../docs/evaluation.md).",
    ]
    return "\n".join(lines) + "\n"


STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f4f7f4;color:#163d36;font:17px/1.5 -apple-system,BlinkMacSystemFont,Arial,sans-serif}
main{max-width:1190px;margin:0 auto;padding:0 34px 56px}
header,footer{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}
header{padding:25px 0;border-bottom:1px solid #cedbd4}
header strong{font-size:24px;letter-spacing:-1px}
small,th{font-size:12px;font-weight:650;letter-spacing:1.2px;text-transform:uppercase}
small{background:#d6f4e8;color:#125948;border-radius:5px;padding:6px 12px}
h1{font:normal clamp(36px,4.5vw,60px)/1.03 Georgia,serif;margin:34px 0 12px;letter-spacing:-1.4px}
h2{font-size:21px;letter-spacing:-.4px;margin:30px 0 10px}
p{margin:6px 0 20px;color:#45625b}
section{overflow-x:auto;border:1px solid #cfddd5;border-radius:12px;background:white}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
td,th{text-align:right;padding:16px 20px;white-space:nowrap}
th{color:#47645d;background:#e7f0eb}
th:first-child,td:first-child{text-align:left}
td{border-top:1px solid #dce6df;font-size:18px}
b{font-weight:620}
aside{border-radius:12px;background:#103e38;color:white;padding:22px 26px;margin:18px 0;display:grid;grid-template-columns:repeat(3,1fr);gap:20px}
aside strong{display:block;font:40px Georgia,serif;letter-spacing:-1px;color:#abf1d8}
span{font-size:15px;color:#536a62;display:block}
aside span{color:#ebfbf4;margin-top:4px}
a{color:#006754;text-underline-offset:4px}
footer{font-size:15px;margin-top:22px}footer nav{display:flex;gap:18px}
@media(max-width:700px){main{padding:0 16px 28px}aside{grid-template-columns:1fr}td,th{padding:10px}}
"""


def html(result: dict) -> str:
    totals = result["totals"]
    d = totals["auto"]
    table = ""
    for name, n in NAMES.items():
        t = totals[name]
        table += f"""<tr><td><b>{n}</b></td><td>{ratio(t, "rivals_found", "rivals_expected")}</td>
        <td>{ratio(t, "correct", "returned")}</td><td>{ratio(t, "recovered", "available")}</td>
        <td>{ratio(t, "withheld", "absent")}</td><td>{t["searches"]}</td><td>{t["model_calls"]}</td></tr>"""
    sectors = ""
    for run in result["runs"]:
        if run["requested"] != "auto":
            continue
        name = run["company"]
        c = run["counts"]
        sectors += f"""<tr><td><a href="{name.lower()}.md"><b>{name}</b></a> · {SECTORS[name]}</td>
            <td>{escape(run["provenance"])}</td><td>{ratio(c, "recovered", "available")}</td>
            <td>{ratio(c, "withheld", "absent")}</td><td>{ratio(c, "capability", "products")}</td></tr>"""
    errors = sum(t["errors"] for t in totals.values())
    verdict = f"{errors} checks failed" if errors else "All fixture checks passed"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>MarketLens · Offline evaluation</title><style>{STYLE}</style></head>
<body><main>
<header><strong>MarketLens</strong><small>V1.4.1 · Offline evaluation</small></header>
<h1>What the evidence supports</h1>
<p>{verdict}. One archive and two synthetic cases. Independent review and live accuracy remain open.</p>
<aside aria-label="Auto results">
<div><strong>{ratio(d, "recovered", "available")}</strong><span>Supported fields found by Auto</span></div>
<div><strong>{ratio(d, "withheld", "absent")}</strong><span>Unsupported fields left blank</span></div>
<div><strong>{ratio(d, "capability", "products")}</strong><span>Capability verdicts with correct evidence</span></div>
</aside>
<h2>Two routes on the same evidence</h2>
<section><table aria-label="Results by route"><thead><tr><th>Research mode</th><th>Rivals</th><th>Precision</th><th>Recall</th><th>Withheld</th><th>Searches</th><th>Model calls</th></tr></thead>
<tbody>{table}</tbody></table></section>
<span>Both routes use simulated searches. Deep Agents uses scripted replies. No live charges.</span>
<h2>Review the three Auto briefings</h2>
<section><table aria-label="Case results"><thead><tr><th>Case</th><th>Evidence</th><th>Found</th><th>Withheld</th><th>Capability</th></tr></thead>
<tbody>{sectors}</tbody></table></section>
<footer><span>Auto · Synthetic rank positions {ratio(d, "ranks_correct", "ranks_scored")} · Dated event sentences {ratio(d, "events_found", "events_expected")}</span>
<nav><a href="human-evaluation.md">Human review</a><a href="evaluation.json">Claim ledger</a><a href="../docs/evaluation.md">Method</a></nav></footer>
</main></body></html>
"""


def documents(result: dict) -> dict[str, str]:
    outputs = {
        "evaluation.json": json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        "evaluation.md": summary(result),
        "index.html": html(result),
    }
    for run in result["runs"]:
        if run["requested"] == "auto":
            name = run["company"]
            outputs[name.lower() + ".md"] = briefing(run, result["inputs"][name])
    return outputs
