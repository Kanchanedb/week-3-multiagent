# MarketLens · Public web validation

**25 December 2026 · Decision support only.** Two live public research passes per market went through the graph. The second pass filled seven of nine competitor slots. The Asana shortlist changed completely, so it would be premature to describe the output as the definitive top three.

[Visual results](public-web.html) · [Queries, timings and field counts](public-web.json) · [Review form for two new cases](reviewer.html)

## Method and cost

The first attempt on the [free Tavily endpoint](https://docs.tavily.com/documentation/keyless) stopped at the provider limit after two attempted discovery searches in about 0.10 seconds. No search receipts arrived. The run stopped without switching accounts.

For the six completed runs, a temporary connector sent the graph’s queries to Codex public web search. MarketLens performed its normal ranking, parallel research, extraction, verification, comparisons and briefing compilation. Each run used Quick Scan with no follow-up. Both passes used fresh results. The second also included the market in the comparison query and a dated news search. Ranking and evidence checks changed during the review. This design cannot isolate the causes of differences between passes.

| Market and task | First pass | Second pass | Shortlist on second pass |
|---|---:|---:|---|
| Asana · US · 10 seats · Gantt charts | 12 searches / 7.058 s | 14 searches / 9.290 s | Trello, Jira, Notion |
| Shopify · Canada · small merchants · inventory tracking | 8 / 4.584 s | 11 / 5.453 s | Wix, WooCommerce |
| Airbnb · UK · families · cancellation filters | 11 / 6.125 s | 11 / 6.642 s | Vrbo, Booking.com |

The six runs used **67 public search queries**. This count excludes separate source checks and the blocked Tavily attempt. Run times include waiting for web results and local graph execution, excluding setup and subsequent review. Parallel requests overlap. The [measurement file](public-web.json) records the observed time for each query and the number of parsed results. There is no claim of repeatable production speed.

**MarketLens account activity was $0, zero account searches and zero input or output tokens from the OpenAI API.** The graph used no account or model client. The assistant session and its web tools have separate metering that was unavailable to MarketLens. There was no billable provider run, invoice reconciliation or test of funded OpenAI reasoning. The public Tavily command in the README uses the official keyless SDK mode. The Codex search connector was specific to this review and is not a deployed provider.

## What survived verification

The following counts come from rechecking the saved second-pass passages locally after the final corrections. Counts include the baseline. A field counts once per product. No additional lookup contributed to these figures. The independent source checks below are separate.

| Market | Price excerpts | Feature | Positioning | Accepted news |
|---|---:|---:|---:|---:|
| Asana | 3/4 | 4/4 | 3/4 | 0/4 |
| Shopify | 0/3 | 3/3 | 0/3 | 0/3 |
| Airbnb | 0/3 | 2/3 | 0/3 | 0/3 |

A price excerpt does not prove that two offers are comparable. The raw graph found two apparent news items for Asana. A generic update roundup and a forum index failed the revised checks. A result’s date can refer to other content on its page. Direct inspection recovered the three dated examples below within the 26 November–25 December window. This remains a gap in automated news retrieval.

## Asana · US project teams

**Who competes?** The first run surfaced [GanttPRO](https://help.ganttpro.com/hc/en-us/articles/360019585457-What-is-GanttPRO), [GanttProject](https://ganttproject.net/) and Microsoft Project, each weakly corroborated. A shared scheduling feature alone gave these products too much weight. Microsoft’s [Project Online retirement notice](https://learn.microsoft.com/en-us/planner/prepare-for-project-online-retirement) also makes the edition important. The second run favored better corroborated work management products. The archived example has a different comparison set and remains dated.

| Source checked | Finding and limit |
|---|---|
| [Asana plans](https://asana.com/pricing) and [views](https://asana.com/features/project-management/project-views) | Starter displays $10.99 per user per month on annual billing. The plan lists Gantt. Confirm the actual 10-seat quote. |
| [Trello plans](https://trello.com/en/pricing) and [automation](https://trello.com/en/use-cases/project-management) | Standard displays USD 5 per user per month annually or USD 6 monthly. The initial AI upgrade banner was inadequate price proof. The product supports automation. A timeline or an add-on does not establish native Gantt on Standard. |
| [Jira plans](https://www.atlassian.com/en/software/jira/pricing) and [features](https://www.atlassian.com/software/jira/features) | Standard displayed $8.48 per user per month. Configurable workflows and integrations are documented. The pricing excerpt lacked enough context for a matched annual quote. The feature page supplies stronger support for integrations than the pricing snippet. |
| [Notion plans](https://www.notion.com/en-us/pricing) and [team workflows](https://www.notion.com/en-us/teams) | Business displayed $20 per seat per month. Custom Gantt setups are described. Exact plan entitlement, dependency changes and annual terms still need proof. A marketplace template cannot establish the buyer segment. |

**Why switch?** Trello might reduce the effort of automating handoffs. Its appearance first in the list does not settle the Gantt requirement. Keep Asana as the working baseline. Ask each rival to reschedule one project with dependencies on the quoted tier. Reconsider only if the task works and the renewal terms are comparable.

**What changed?** Asana’s [17 December update](https://forum.asana.com/t/find-and-reference-ai-meeting-recaps-more-easily/1164396) describes finding meeting recaps through search. This may help teams recover decisions. It does not establish a new Gantt capability.

### Separate check of the four archived positioning gaps

The original archive still has **0/4** direct positioning statements. The same workflow accepted **4/4** when supplied with four selected first-party passages. These are vendor descriptions, separate from analyst assessments. This demonstrates evidence extraction with selected inputs. It does not establish automatic discovery coverage.

| Product | What the vendor communicates |
|---|---|
| [Asana](https://asana.com/pricing) | Starter targets small teams tracking progress and deadlines. |
| [ClickUp](https://clickup.com/faqs) | It describes lighter task management for small teams and broader operations for enterprises. |
| [monday.com](https://monday.com/w/use-cases/ai-project-management-software) | The platform emphasizes collaboration between teams and AI agents. No particular seat count is implied. |
| [Wrike](https://help.wrike.com/hc/en-us/articles/9957874703767-Team) | Team targets smaller groups. The support article describes a 2–15 user range. |

The [selected passages](../review/positioning-public.json) can be checked locally with the positioning benchmark. Only the audience finding is evaluated. Historical prices and news were not refreshed by this replay.

## Shopify · Canadian merchants

**Who competes?** Wix and WooCommerce appeared on the second pass. The [Hostinger comparison](https://www.hostinger.com/ca/tutorials/shopify-alternatives/) is commercial evidence. One Rough Works comparison could not be reopened, so ranking confidence needs further independent review. The third slot remains open.

| Source checked | Finding and limit |
|---|---|
| [Shopify Canada](https://www.shopify.com/ca/pricing) and [inventory](https://www.shopify.com/ca/inventory-management) | Basic shows $37 and $49 monthly equivalents in the yearly and monthly display. Confirm checkout currency and renewal before calculating. The CAD 1 introductory period is excluded. Shopify documents stock tracking and transfers. |
| [Wix Stores](https://support.wix.com/en/article/wix-stores-about-inventory-management) and [Canadian POS](https://www.wix.com/en-ca/pos) | Wix documents quantity tracking and manual inventory states. The graph retrieved POS material without confirming the required plan. Canadian subscription price remains unverified. |
| [WooCommerce costs](https://woocommerce.com/pricing/) and [stock controls](https://woocommerce.com/document/configuring-woocommerce-settings/products/) | Stock management is configurable. The platform, hosting, processing and extensions have different charges. A hosting range cannot be compared with an all-in subscription. |

**Why switch?** Test Wix for combined in-store and online stock changes. Test WooCommerce if the merchant can support its hosting and extensions. Simulate two orders for the last unit and a return. Keep a change conditional on accurate stock, operational effort and a like-for-like annual quote.

**What changed?** On [21 December](https://www.shopify.com/news/introducing-shell), Shopify Labs announced Shell for creating custom business software. Assess whether it reduces integration work. Do not infer inclusion in Basic.

## Airbnb · UK families

**Who competes?** Vrbo and Booking.com appeared on both runs. The third slot remains open. [NerdWallet’s alternatives review](https://www.nerdwallet.com/travel/learn/alternatives-to-airbnb) helps identify possible alternatives but cannot establish UK listing terms.

| Source checked | Finding and limit |
|---|---|
| [Airbnb guest fees](https://www.airbnb.com/help/article/1857) and [filters](https://www.airbnb.com/help/article/479) | The split-fee example gives a guest range of 14.1–16.5% of booking subtotal, subject to conditions. A fee for service reservations and a host-only deduction are both inappropriate guest prices. The official filter guide lists free cancellation as a booking option. |
| [Vrbo England family rentals](https://www.vrbo.com/en-gb/holiday-rentals/family-and-child-friendly/united-kingdom/england) | The public search excerpt describes a free-cancellation filter. The dynamic page did not fully render on reopening. Check the precise refund deadline for the selected property. |
| [Booking.com accommodation terms](https://www.booking.com/content/how_we_work.en-gb.html) | The available passages did not establish filter availability. An insurance policy, support instructions and incomplete PDF text were excluded. No equivalent trip price was verified. |

**Why switch?** Test Vrbo alongside Airbnb. Both surface cancellation options, so the filter alone cannot justify switching. Use the same property where possible, dates, occupancy, taxes and cutoff time. Choose only after comparing the final guest total and refund conditions.

**What changed?** On [15 December](https://news.airbnb.com/airbnb-and-lufthansa-group-miles-more-announce-global-partnership-more-than-39-million-members-can-now-earn-miles-on-airbnb-worldwide), Airbnb disclosed a Miles & More partnership. Rewards may influence some buyers but do not alter refund rights.

## Release limits

This is an assistant-led review of decision-critical sources. It includes corrections and unresolved items. It is not an independent human accuracy score. Some comparisons were based on indexed excerpts, prices can be localized, and a live checkout was not performed. The automatically retrieved results changed across passes, with the same first-party capabilities sometimes missed.

Use the [blind review form](reviewer.html) for Calendly and Typeform before generating reports for either case. Download the original judgments. Then compare each named substitute, price, capability, citation and decision against a fresh run. Record mismatches separately and retain the original answers. No human review has been submitted. The existing [three-case workbook](../review/MarketLens-review.xlsx) is a separate exercise on previously seen cases.
