"""Original plan terms and sourced totals, attached to the comparison."""

from collections.abc import Callable
from html import escape

from .pricing import primary_price
from .report import BriefView, price_terms


def _cost_chart(view: BriefView, cites: Callable[[list[str]], str]) -> str:
    """Compare cited annual totals only when they appear in the briefing."""
    brief = view.brief
    seats = brief.request.seats
    unit = f"{seats:,} seats" if seats else "the team"
    costs = view.costs()
    base = next((cost for cost in costs if cost.name == brief.request.company), None)
    maximum = max((c.usd for c in costs), default=0)
    if not base or not maximum or any(c.name.casefold() in view.disputed for c in costs):
        return ""
    marker = base.usd / maximum * 100
    rows = []
    for cost in costs:
        diff = round(cost.usd - base.usd, 2)
        delta = ("−" if diff < 0 else "+") + f"${abs(diff):,.2f}"
        rows.append(f"""
          <div class="cost{" base" if cost is base else ""}">
            <span>{escape(cost.name)} {cites([cost.source_id])}</span>
            <div class="track" aria-hidden="true">
              <div class="bar" style="width:{cost.usd / maximum * 100:.3f}%"></div>
              <div class="mark" style="left:{marker:.3f}%"></div>
            </div>
            <span class="amount">${cost.usd:,.2f}</span>
            <span class="delta">{"Baseline" if cost is base else delta}</span>
          </div>""")
    return f"""
      <div class="ml"><figure>
        <figcaption><span class="tag">Annual cost for {unit} · USD · Derived</span>
        <span class="meta">Difference from {escape(base.name)}</span></figcaption>
        {"".join(rows)}
      </figure></div>"""


def plan_terms(view: BriefView, cites: Callable[[list[str]], str]) -> str:
    """Keep original quotes distinct from the reader's local price scenarios."""
    terms = []
    for name, profile in view.products:
        fields = price_terms(profile)
        if not profile or not profile.pricing or not fields:
            continue
        disputed = view.disputed.get(name.casefold())
        if disputed:
            # Do not repeat a disputed unit price or an implied price in promotional copy.
            detail = "Price withheld pending verification." + cites(list(disputed))
            parity = "Confirm the applicable offer with the vendor."
        elif not profile.pricing.source_ids or any(
            ref not in view.sources or not primary_price(profile.candidate, view.sources[ref])
            for ref in profile.pricing.source_ids
        ):
            continue
        else:
            detail = " · ".join(f"<b>{key}</b> {escape(value or 'Unverified')}" for key, value in fields)
            detail += cites(profile.pricing.source_ids)
            parity = escape(profile.comparability or "Confirm comparable terms.")
        terms.append(
            f'<div class="entry"><strong>{escape(name)}</strong><div class="terms">{detail}'
            f'<div class="meta">{parity}</div></div></div>'
        )
    chart = _cost_chart(view, cites)
    if not terms and not chart:
        return ""
    return f"""<details class="plan-terms"><summary>Plan terms · Original offers</summary>
        <div class="ml">{chart}{"".join(terms)}</div></details>"""
