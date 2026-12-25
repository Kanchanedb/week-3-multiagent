"""Frozen inputs and hand-assigned labels for offline evaluation.

Synthetic vendor names and domains exercise routing only. None of the invented
offers, features or events describe live products. Never fetch these URLs.
"""

from dataclasses import dataclass
from datetime import date

from marketlens.models import ResearchRequest, Source
from marketlens.workflow import load_sample


@dataclass(frozen=True)
class Label:
    # IDs select original evidence. A blank field requires withholding the claim.
    price: str
    feature: str
    audience: str
    event: str
    status: str
    proof: tuple[str, ...] = ()
    caution: str = ""


@dataclass(frozen=True)
class Case:
    request: ResearchRequest
    as_of: date
    sources: list[Source]
    labels: dict[str, Label]
    provenance: str
    ordered_rivals: tuple[str, ...] = ()


def asana() -> Case:
    saved = load_sample()
    return Case(
        saved.request,
        saved.as_of,
        saved.sources,
        {
            "Asana": Label(
                "asana-price", "asana-gantt", "", "asana-release", "supported", ("asana-price:1",)
            ),
            "ClickUp": Label(
                "clickup-price", "clickup-chat", "", "clickup-release", "supported", ("clickup-price:1",)
            ),
            "Wrike": Label("wrike-price", "wrike-gantt", "", "wrike-release", "unverified"),
            "monday.com": Label("monday-price", "monday-work", "", "monday-release", "unverified"),
        },
        "Curated archive",
    )


# Domain, offer path, quote, feature-page sentences and event date.
# Include counterexamples in the source pool even when the final report should omit them.
STORES: dict[str, tuple[str, str, str, str, str | None]] = {
    "Shopify": (
        "shopify.com",
        "pricing",
        "Core CAD 49 per store per month billed monthly.",
        "Shopify supports inventory tracking across sales channels.\nShopify is designed for small merchants.",
        "2026-10-15",
    ),
    "Wix": (
        "wix.com",
        "pricing",
        "Pro USD 40 per store per month billed monthly.",
        "Wix offers inventory tracking with stock alerts.\nWix is built for independent retailers.",
        "2026-09-16",
    ),
    "BigCommerce": (
        "bigcommerce.com",
        "pricing",
        "Pro CAD 39 per store per month billed monthly.",
        "BigCommerce supports online checkout with local payments.\nBigCommerce is designed for growing businesses.\nBigCommerce does not support inventory tracking.",
        "2026-09-15",
    ),
    "WooCommerce": (
        "woocommerce.com",
        "blog/deals",
        "Sale CAD 1 per store per month billed monthly.",
        "WooCommerce connects shipping and checkout tools.",
        "2026-10-16",
    ),
}
RENTALS = {
    "Airbnb": (
        "airbnb.com",
        "help/article/1857",
        "Guest service fee 12% of the booking subtotal.",
        "Airbnb supports cancellation filters for reservations.\nAirbnb is built for families.",
        "2026-10-14",
    ),
    "Vrbo": (
        "vrbo.com",
        "pricing",
        "Family offer GBP 125 per night.",
        "Vrbo supports cancellation filters on listings.\nVrbo is designed for families.",
        "2026-10-06",
    ),
    "Booking.com": (
        "booking.com",
        "pricing",
        "Flexible GBP 95 per night.",
        "Booking.com offers messaging after reservations.\nBooking.com is designed for travelers.\nBooking.com supports cancellation filters.\nBooking.com does not support cancellation filters.",
        "2026-10-09",
    ),
    "Agoda": (
        "agoda.com",
        "pricing",
        "Saver GBP 80 per night.",
        "Agoda provides search by property type.\nAgoda is designed for travelers.",
        None,
    ),
}


def synthetic(company: str) -> Case:
    if company == "Shopify":
        req = ResearchRequest(
            company=company,
            industry="ecommerce platforms",
            region="Canada",
            audience="small merchants",
            capability="inventory tracking",
        )
        products = STORES
        labels = {
            "Shopify": Label("p0", "f0", "f0", "n0", "supported", ("f0:0",)),
            "Wix": Label("p1", "f1", "f1", "n1", "supported", ("f1:0",), "currency"),
            "BigCommerce": Label("", "f2", "f2", "", "unsupported", ("f2:2",), "conflict"),
            "WooCommerce": Label("", "f3", "", "", "unverified"),
        }
    elif company == "Airbnb":
        req = ResearchRequest(
            company=company,
            industry="vacation rental marketplace",
            region="United Kingdom",
            audience="families",
            capability="cancellation filters",
        )
        products = RENTALS
        labels = {
            "Airbnb": Label("p0", "f0", "f0", "n0", "supported", ("f0:0",)),
            "Vrbo": Label("p1", "f1", "f1", "n1", "supported", ("f1:0",), "same stay"),
            "Booking.com": Label("p2", "f2", "f2", "n2", "conflicting", ("f2:2", "f2:3"), "same stay"),
            "Agoda": Label("p3", "f3", "f3", "", "unverified", (), "same stay"),
        }
    else:
        raise ValueError("Unknown fixture")
    # Two independently phrased lists include another viable substitute, an adjacent service
    # and a geographically ineligible alternative. Product pages never decide discovery order.
    if company == "Shopify":
        expected = ("Wix", "BigCommerce", "WooCommerce")
        comparisons = (
            "Squarespace builds online stores for large agencies. WooCommerce offers online stores in Canada. "
            "BigCommerce supports storefronts for small merchants in Canada. Stripe handles checkout payments. "
            "Wix offers inventory tracking for small merchants running online stores in Canada. "
            "Ecwid supports online shops for small merchants but is unavailable in Canada.",
            "For Canadian checkouts, consider WooCommerce. Stripe handles payments for online shops. "
            "Small merchants use Wix for inventory tracking in Canada. Ecwid runs storefronts only available in Italy. "
            "Squarespace supports online sales. Small merchants in Canada use BigCommerce for checkout.",
        )
        changes = (
            "stock alerts across warehouses",
            "inventory alerts for low stock",
            "tax reports at checkout",
            "shipping cost estimates",
        )
    else:
        expected = ("Vrbo", "Booking.com", "Agoda")
        comparisons = (
            "Expedia supports vacation rentals for business travelers. Agoda lists vacation homes in the UK. "
            "Booking.com lists holiday homes for families in the UK. Google Flights compares flights to vacation homes. "
            "Vrbo supports cancellation filters for families booking vacation rentals in the UK. "
            "Plum Guide offers vacation homes but is unavailable in the UK.",
            "Families in the United Kingdom use Vrbo for vacation rentals. Expedia lists short-term homes. "
            "Google Flights compares fares. Agoda offers private stays. Plum Guide offers lodging only available in Italy. "
            "Booking.com supports home rentals for families in the United Kingdom.",
        )
        changes = (
            "booking fee breakdowns for guests",
            "refund timelines on listings",
            "messages after booking",
            "neighborhood maps for stays",
        )
    sources = [
        Source(
            id="alternatives",
            kind="discovery",
            title=f"Alternatives to {company}",
            url="https://guide.test/options",
            excerpt=comparisons[0],
        ),
        Source(
            id="comparison",
            kind="discovery",
            title=f"{company} vs competitors",
            url="https://review.test/comparison",
            excerpt=comparisons[1],
        ),
    ]
    for i, (name, (domain, path, price, feature, day)) in enumerate(products.items()):
        origin = "https://" + domain + "/"
        sources.extend(
            [
                Source(
                    id=f"p{i}", kind="pricing", title=name + " · Offers", url=origin + path, excerpt=price
                ),
                Source(
                    id=f"f{i}",
                    kind="features",
                    title=name + " · Product",
                    url=origin + "product",
                    excerpt=feature,
                ),
                Source(
                    id=f"n{i}",
                    kind="news",
                    title=name + " · Release notes",
                    url=origin + "updates/dashboards",
                    excerpt=f"{name} introduces {changes[i]}.",
                    published=date.fromisoformat(day) if day else None,
                ),
            ]
        )
    if company == "Shopify":
        sources.append(
            Source(
                id="conflict",
                kind="pricing",
                title="BigCommerce · Plan tariffs",
                url="https://bigcommerce.com/plans",
                excerpt="Pro costs CAD 59 per store per month billed monthly.",
            )
        )
    return Case(req, date(2026, 10, 15), sources, labels, "Synthetic fixture", expected)


def cases() -> list[Case]:
    return [asana(), synthetic("Shopify"), synthetic("Airbnb")]
