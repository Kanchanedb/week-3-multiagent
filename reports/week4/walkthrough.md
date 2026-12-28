# MarketLens | Week 4 recording notes

This local walkthrough uses synthetic narration over the saved evaluation screens. You can use the same script to record a personal Loom. Open the [dashboard](index.html) and the [workbook](MarketLens-Week-4.xlsx) before recording.

## 0:00 | Overview

When should a research agent keep looking, and when should it stop? This Week Four evaluation compares two releases of Market Lens on the same thirty research cases. The newer version passed all thirty checks, up from eighteen. But one passing case hides a loss of evidence.

## 0:15 | Recovered cases

Here are the twelve cases that went from fail to pass. The complete set includes fifteen typical requests, nine edge cases, four known failures and two adversarial inputs. The agent runs locally against saved and synthetic responses. Every case has a trace for each release.

## 0:32 | Company identification

Seven failures had the same cause. The older agent tried to rank competitors before it knew what the company sold. For Windglass, the important detail only appeared on a product page. The newer version used that evidence to identify industrial heat pumps and connect the business to a relevant competitor.

## 0:49 | Retry decision

Three other cases required a second search. This example uses The Gen Academy and a fictional rival. In the earlier release, discovery stopped with an empty shortlist. In the newer one, Auto checked both the permission for Deep Research and the remaining search budget.

## 1:04 | Specialist handoff

Look at the event numbers. The supervisor delegated a second pass, and the specialist found a comparison that supported the rival. We also checked the budget boundary. With four searches left, the agent held back. With five, it retried.

## 1:19 | Responsible partial results

The final two failures involved missed evidence. In this example, the agent recovered a company description from the original identification search. Standard Research was the limit. The agent kept the supported description and left competitors and prices unverified. That partial answer was the right outcome.

## 1:37 | Coverage gap

Now look at case nineteen. Both releases kept the correct competitor, so both passed. But the newer release dropped the only product claim. A perfect match rate on the quotations we kept cannot tell us what we missed. Five of the twenty seven returned reports had no scored product claims.

## 1:53 | Scorecard

There was a trade off. Simulated searches increased from two hundred and seventeen to two hundred and fifty two. The agent also used nine additional model calls. These offline measurements tell us how much extra work the agent did. They cannot establish live response time or actual cost.

## 2:10 | Next steps

The next step is to review the expected answers in the workbook, then test on companies the agent has never seen. The first change to measure is a coverage check for missing product evidence. The aim is a briefing a product team can trust, including a clear explanation of what remains unknown.

Recorded with offline speech synthesis. The research examples are for evaluation. The human review and live measurements are outstanding.
