"""Conservative English evidence rules shared by discovery and verification."""

import re
from collections.abc import Iterator
from functools import lru_cache
from typing import Literal

Polarity = Literal["supported", "unsupported"]

# Keep lists intact ("includes forms, boards and Gantt charts"). A contrast
# or a new predicate starts another assertion with its own polarity.
_CLAUSE = re.compile(
    r"\s*(?:;|\b(?:but|however|whereas|although)\b|"
    r"\band\s+(?=(?:has|includes?|excludes?|offers?|lacks?|supports?|does|doesn['’]t)\b))\s*",
    re.I,
)
_UNCERTAIN = re.compile(
    r"\b(?:planned|soon|roadmap|may|might|beta|could|preview|coming|will|would|"
    r"proposed|considering|requested|future|expected|intends? to|plans? to)\b",
    re.I,
)
_DENIAL_BEFORE = re.compile(
    r"\b(?:without|no|not|never|lacks?|missing|excludes?|excluding|except|"
    r"(?:cannot|not|never|[a-z]+n['’]t|no longer) (?:yet |currently |natively |directly )?"
    r"(?:include|offers?|supports?|provide|have|allow|available|enable))\s+"
    r"(?:(?:native|built[- ]in|direct|any|the)\s+)*(?:support for\s+)?$",
    re.I,
)
_DENIAL_AFTER = re.compile(
    r"^[\s:–-]+(?:(?:are|is|were|was) )?(?:currently |still |explicitly )?(?:not\b|no longer|"
    r"(?:are|is|were|was)n['’]t|unavailable|unsupported|missing|excluded|discontinued|removed|no$)",
    re.I,
)
_AFFIRMATIVE = re.compile(
    r"\b(?:supports?|includes?|provides?|offers?|bundles?|lists?|has|enables?|features?|allows?)\b", re.I
)
_NEGATED = re.compile(
    r"\b(?:[a-z]+n['’]t|not|no(?![- ]code)|without|lack\w*|excluding|"
    r"excludes?|except|instead of|unlike|never|cannot|unsupported|missing|removed)\b",
    re.I,
)


@lru_cache(maxsize=128)
def _mention(capability: str) -> re.Pattern[str]:
    pattern = {
        "gantt charts": r"gantt charts?",
        "inventory tracking": r"inventory tracking|track(?:ing)? inventory(?: quantity)?",
        "cancellation filters": r"(?:free )?cancellation (?:search )?(?:filters?|option to filter)",
    }.get(capability.casefold(), re.escape(capability))
    return re.compile(rf"(?<!\w){pattern}(?!\w)", re.I)


def assertions(line: str, capability: str) -> Iterator[tuple[Polarity, str]]:
    """Yield exact clauses. A mere mention, question or roadmap is insufficient."""
    if not capability or line.endswith("?") or not _mention(capability).search(line):
        return
    for raw in _CLAUSE.split(line):
        clause = raw.strip(" ,")
        mention = _mention(capability).search(clause)
        if not mention or _UNCERTAIN.search(clause):
            continue
        before, after = clause[: mention.start()], clause[mention.end() :]
        if _DENIAL_BEFORE.search(before) or _DENIAL_AFTER.search(after):
            yield "unsupported", clause
        elif (
            not _NEGATED.search(before)
            and not re.search(
                r"\b(?:excluded|not|unavailable|unsupported|discontinued|removed)\b", after, re.I
            )
            and (
                _AFFIRMATIVE.search(before)
                or (
                    capability.casefold() == "cancellation filters"
                    and re.search(r"\b(?:use|using)\s+(?:[\w.’'-]+\s+){0,3}[“\"]?$", before, re.I)
                )
                or (
                    capability.casefold() == "gantt charts"
                    and re.search(
                        r"\b(?:allows? making|create|turn tasks into clear|with the help of)\s+$",
                        before,
                        re.I,
                    )
                )
                or (
                    capability.casefold() == "inventory tracking"
                    and re.search(r"\b(?:activate|set up)\s+$", before, re.I)
                )
                or (
                    capability.casefold() == "inventory tracking"
                    and re.match(r"^(?:manage and )?track inventory for\b", clause, re.I)
                )
                or re.match(r"^[\s:–-]+(?:(?:are|is) )?(?:included|available|supported|yes)\b", after, re.I)
            )
        ):
            yield "supported", clause
