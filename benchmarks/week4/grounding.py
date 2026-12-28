"""Claim ledger for the closed Week 4 corpus. Never consult a live site."""

import re
from urllib.parse import urlsplit

from marketlens.comparison import all_claims


def norm(text):
    return " ".join(text.lower().strip().rstrip(".").split())


def key(text):
    return re.sub("[^a-z0-9]", "", norm(text).removesuffix(", inc"))


def statements(text):
    return {norm(s) for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()}


def names_subject(name, page):
    # These fixtures include first-person descriptions on the seller's domain.
    host = (urlsplit(page.url).hostname or "").removeprefix("www.").split(".")[0]
    return key(name) in {key(host), key(page.title.split(" · ")[0])} or key(name) in key(
        page.title + " " + page.excerpt
    )


def grounding(row, brief, archives):
    if not brief:
        return []
    archive = archives.get(row.get("archive"))
    corpus = (
        [(s.url, s.title, s.excerpt) for s in archive.sources]
        if archive
        else [(p["url"], p["title"], p["content"]) for rule in row["fixtures"] for p in rule["results"]]
    )
    pages = {s.id: s for s in brief.sources}
    ledger = {}
    target = brief.request.company

    def record(subject, kind, fact, refs, supports):
        # A second graph ID for the same URL is not new corroboration.
        for ref in refs or [""]:
            page = pages.get(ref)
            url = page.url if page else ""
            frozen = [
                text
                for addr, title, text in corpus
                if page
                and addr == url
                and norm(title) == norm(page.title)
                and norm(page.excerpt) in norm(text)
            ]
            reason = "Supported"
            if not page:
                reason = "Missing citation"
            elif not frozen:
                reason = "Source or excerpt differs from the supplied evidence"
            elif not names_subject(subject, page):
                reason = "Citation concerns a different company"
            elif not any(supports(page, raw) for raw in frozen):
                reason = "Claim, qualification or source context does not match"
            entry = {
                "company": subject,
                "kind": kind,
                "claim": fact,
                "id": ref,
                "url": url,
                "matched": reason == "Supported",
                "reason": reason,
            }
            k = (norm(subject), norm(fact), url or ref)
            if k not in ledger or not entry["matched"]:
                ledger[k] = entry

    for p in [brief.baseline, *brief.profiles]:
        if not p:
            continue
        c = p.candidate
        for claim in all_claims(p):
            text = norm(claim.text)

            # Require a complete sentence so a negation or plan qualifier cannot be clipped.
            def supports(page, raw, text=text, profile=p):
                if text not in statements(page.excerpt) or text not in statements(raw):
                    return False
                if profile.requirement and brief.request.capability:
                    topic = norm(brief.request.capability)
                    if topic in text:
                        opposing = {
                            bool(re.search(r"\b(not|no|never|without)\b", s))
                            for s in statements(raw)
                            if topic in s
                        }
                        if len(opposing) > 1 and profile.requirement.status != "conflicting":
                            return False
                return True

            record(c.name, "product", claim.text, claim.source_ids, supports)

        if p is not brief.baseline:
            distinct = {norm(pages[r].excerpt) for r in c.source_ids if r in pages}

            # A comparison is evidence of candidate inclusion. The strength of the
            # relationship is a separate reviewed decision, not a verbatim quote.
            def candidate(page, raw, c=c, distinct=distinct):
                if key(c.name) not in key(page.excerpt) or page.kind != "discovery":
                    return False
                if len(distinct) < len(set(c.source_ids)):
                    return False
                if c.relationship == "potential":
                    return norm(brief.inferred_category or brief.request.industry) in norm(raw)
                subject = key(target)
                if subject == "edb":
                    subject = "enterprisedb"
                return subject in key(page.title + " " + raw)

            record(
                c.name,
                "discovery",
                f"Evidence for including {c.name} in the comparison",
                c.source_ids,
                candidate,
            )
        if c.domain and c.domain_source_ids:
            record(
                c.name,
                "domain",
                c.domain,
                c.domain_source_ids,
                lambda page, raw, domain=c.domain: (
                    (urlsplit(page.url).hostname or "").removeprefix("www.") == domain
                ),
            )

    if brief.inferred_category:
        category = norm(brief.inferred_category)
        record(
            target,
            "category",
            brief.inferred_category,
            brief.category_refs,
            lambda page, raw: (
                category in norm(page.title + " " + page.excerpt) and category in norm(page.title + " " + raw)
            ),
        )
    if brief.alias_refs:
        for note in brief.discovery_notes:
            if "excluded names" in norm(note):
                alias = note.split("—")[-1].strip(" .")
                record(
                    target,
                    "alias",
                    note,
                    brief.alias_refs,
                    lambda page, raw, alias=alias: norm(alias) in norm(raw) and key(target) in key(raw),
                )
    # Include company overview statements appearing only in discovery notes.
    # A site link alone does not count as a citation for a product claim.
    for note in brief.discovery_notes:
        if not re.match(r"^(From \S+|Unconfirmed company overview) — ", note):
            continue
        fact = note.split(" — ", 1)[1]
        if any(k[:2] == (norm(target), norm(fact)) for k in ledger):
            continue
        refs = [
            r
            for r in brief.category_refs + brief.offering_refs
            if r in pages and norm(fact) in {norm(pages[r].title), *statements(pages[r].excerpt)}
        ]
        record(
            target,
            "overview",
            fact,
            refs,
            lambda page, raw, f=fact: norm(f) in {norm(page.title), *statements(raw)},
        )
    return list(ledger.values())
