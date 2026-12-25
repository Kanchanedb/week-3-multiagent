# MarketLens V1.4.1 · Offline evaluation

Offline regression only. All activity simulated. No live accuracy or spending measured.

Both routes use the same inputs. Read each independently. Deep Agents uses scripted model responses.

| Route | Case | Source | Rivals | Correct / returned | Found / available | Withheld / absent | Capability | Searches | Model calls | Errors |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Auto | [Asana](asana.md) | Curated archive | 3/3 | 12/12 | 12/12 | 4/4 | 4/4 | 14 | 0 | 0 |
| Auto | [Shopify](shopify.md) | Synthetic fixture | 3/3 | 11/11 | 11/11 | 5/5 | 4/4 | 14 | 0 | 0 |
| Auto | [Airbnb](airbnb.md) | Synthetic fixture | 3/3 | 15/15 | 15/15 | 1/1 | 4/4 | 14 | 0 | 0 |
| Deep Agents | [Asana](asana.md) | Curated archive | 3/3 | 12/12 | 12/12 | 4/4 | 4/4 | 14 | 17 | 0 |
| Deep Agents | [Shopify](shopify.md) | Synthetic fixture | 3/3 | 11/11 | 11/11 | 5/5 | 4/4 | 14 | 17 | 0 |
| Deep Agents | [Airbnb](airbnb.md) | Synthetic fixture | 3/3 | 15/15 | 15/15 | 1/1 | 4/4 | 14 | 17 | 0 |

## Order and event checks

Asana has no independently established order. Both synthetic cases require an exact ranked shortlist. Each also presents a fourth viable rival, an adjacent service and a regional exclusion.

- Auto · Asana · ClickUp → monday.com → Wrike · Rank positions unscored · Event sentences 4/4
- Auto · Shopify · Wix → BigCommerce → WooCommerce · Rank positions 3/3 · Event sentences 2/2
- Auto · Airbnb · Vrbo → Booking.com → Agoda · Rank positions 3/3 · Event sentences 3/3
- Deep Agents · Asana · ClickUp → monday.com → Wrike · Rank positions unscored · Event sentences 4/4
- Deep Agents · Shopify · Wix → BigCommerce → WooCommerce · Rank positions 3/3 · Event sentences 2/2
- Deep Agents · Airbnb · Vrbo → Booking.com → Agoda · Rank positions 3/3 · Event sentences 3/3

## Review

All labelled development checks passed. [Independent review](human-evaluation.md) is pending. The linked comparison briefs show Auto. Both routes appear in the [claim ledger](evaluation.json).

One field per product covers pricing, feature, positioning or dated news. News requires a dated event sentence. A headline alone cannot pass. A source and a complete passage must agree with the label. Unsupported fields should stay blank.

This small development set cannot establish real-world discovery accuracy or live provider performance. See the [rubric and limitations](../docs/evaluation.md).
