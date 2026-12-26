"""Resolve issuer aliases from this run's evidence before comparing companies."""

import re
import unicodedata
from collections.abc import Iterable
from functools import lru_cache

from .models import Source
from .products import _LEGAL, brand_name, canonical_product, product_pattern

# These are listing formats, never a map of companies to stock symbols.
# An arbitrary uppercase label such as "FAQ:" is not an exchange.
_EXCHANGE = (
    r"(?:NASDAQ(?:\s*(?:GS|GM|CM))?|NYSE(?:\s+(?:American|Arca))?|LSE|TSX|TSXV|ASX|"
    r"NSE|BSE|TSE|HKEX|SEHK|XETRA|FWB|Euronext|SIX|OTC(?:QB|QX)?|JSE|SGX|KRX)"
)
_SYMBOL = r"(?-i:[A-Z0-9]{1,8}(?:[.-][A-Z0-9]{1,3})?)"
_LISTING = rf"(?:{_EXCHANGE}\s*:\s*\$?{_SYMBOL}|\$?{_SYMBOL}\s*:\s*{_EXCHANGE})"
_ANNOTATION = re.compile(rf"[ \t]*[(\[]\s*{_LISTING}\s*[)\]]", re.I)
_QUOTE = re.compile(rf"^(?:stock quote\s*:\s*)?{_EXCHANGE}\s*:\s*\$?({_SYMBOL})\b", re.I)
_STOCK = r"(?:stock|shares?|ticker|quote|earnings|dividends?|market cap|investor relations)"
_QUOTE_TITLE = rf"{_STOCK}(?: (?:price|info(?:rmation)?|quote|chart|news))?"
_LABEL = r"(?:stock )?(?:ticker(?: symbol)?|symbol)"


def possible_symbol(name: str) -> bool:
    """Prioritize a name check. This signal alone cannot exclude a company."""
    return bool(re.fullmatch(r"[A-Z][A-Z0-9]{1,5}", name))


def without_listings(text: str) -> str:
    """An exchange annotation on someone else's name is never product evidence."""
    return _ANNOTATION.sub("", text.replace("**", ""))


def entity_key(name: str) -> str:
    """Compare legal and product spellings while preserving the buyer's display name."""
    plain = without_listings(name).strip()
    plain = re.sub(r"\s+\([A-Z][A-Z0-9]{2,5}\)$", "", plain)
    if quote := re.fullmatch(rf"({_SYMBOL}) (?:stock(?: price)?|shares?|ticker)", plain, re.I):
        plain = quote[1]
    return re.sub(r"\W", "", canonical_product(brand_name(plain)).casefold().removesuffix(".com"))


@lru_cache(maxsize=128)
def _patterns(company: str) -> tuple[re.Pattern[str], re.Pattern[str]]:
    issuer = rf"{product_pattern(brand_name(company)).pattern}(?:{_LEGAL})?(?!\w)"
    literal = rf"(?<!\w){re.escape(brand_name(company))}(?:{_LEGAL})?(?!\w)"
    label = rf"(?:{_EXCHANGE}\s*:|{_LABEL}(?:\s+(?:is|of))?\s*[:=]?)\s*[\"'“‘]?\$?"
    traded = (
        rf"(?:['’]s)?(?: (?:stock|shares?))?(?: (?:is |are )?(?:listed|trades?|trading)"
        rf"(?: on (?:the )?{_EXCHANGE}(?: (?:stock market|stock exchange))?)?(?: (?:under|as)(?: the)?)?)?"
    )
    # Bare short forms require an adjacent parenthesis or a stock heading.
    # Never pair a symbol with a company elsewhere in a comparison.
    aliases = re.compile(
        rf"{issuer}{traded}[\s,(|:–—\[-]*{label}({_SYMBOL})\b"
        rf"|{_LABEL} (?:for|of) {issuer}(?: is|:)\s*\$?({_SYMBOL})\b"
        rf"|{issuer}\s*[(\[]\s*\$?({_SYMBOL})\s*:\s*{_EXCHANGE}\s*[)\]]"
        rf"|{literal}(?: common stock)?\s*[(\[]\s*\$?((?-i:[A-Z][A-Z0-9]{{2,5}}))\s*[)\]]"
        rf"|^(?:{label}|\$?)({_SYMBOL})\s*[|–—-]\s*{issuer}\s+{_STOCK}\b"
        rf"|^\$?({_SYMBOL})\s*\(\s*{issuer}\s*\)",
        re.I,
    )
    heading = re.compile(rf"(?:{_QUOTE_TITLE}\s*[|–—-]\s*{issuer}|{issuer}\s*[|–—-]?\s*{_QUOTE_TITLE})", re.I)
    return aliases, heading


def issuer_aliases(company: str, pages: Iterable[Source]) -> dict[str, str]:
    """Map each issuer's observed short forms to the first supporting page."""
    aliases, heading = _patterns(company)
    found: dict[str, str] = {}
    for page in pages:
        title, excerpt = (
            " ".join(unicodedata.normalize("NFKC", field).replace("**", "").split())
            for field in (page.title, page.excerpt)
        )
        for text in (title, excerpt):
            for match in aliases.finditer(text):
                symbol = next(value for value in match.groups() if value)
                if not re.fullmatch(_EXCHANGE, symbol, re.I):
                    found.setdefault(symbol, page.id)
        if heading.fullmatch(title) and (quote := _QUOTE.match(excerpt)):
            found.setdefault(quote[1], page.id)
    return found


def target_keys(company: str, pages: Iterable[Source]) -> set[str]:
    return {entity_key(company), *(entity_key(alias) for alias in issuer_aliases(company, pages))}
