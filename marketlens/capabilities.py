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


# A named plan can add a capability directly or in an enumerated list.
# A reference such as "adds a guide to ..." does not assert availability.
_PLAN_ADDS = re.compile(
    r"(?:[\w-]+ ){0,3}(?:plan|tier|edition|subscription)"
    r"(?: is (?:designed|intended|built) for [^.;!?]{1,120} and)? adds "
    r"(?:(?:(?:useful|new|advanced) )?(?:tools|features) (?:like|such as|including) )?"
    r"(?:(?:[\w/-]+ ){0,4}[\w/-]+, (?:and )?){0,12}"
    r"(?:(?:[\w/-]+ ){0,4}[\w/-]+ and )?",
    re.I,
)


def _affirmative(before: str, after: str, product: str) -> bool:
    if product:
        owner = rf"{re.escape(product)}(?:['’]s)? "
        if re.search(r"\b(?:plan|tier|edition|subscription)\b.*\badds ", before, re.I):
            # Do not let a generic word such as "features" bypass ownership,
            # or infer support from "adds Gantt chart tutorials".
            named = re.match(rf"(?:the )?{owner}", before, re.I)
            return bool(
                named
                and _PLAN_ADDS.fullmatch(before[named.end() :])
                and re.match(r"(?:$|,| (?:and|or|for|on)\b)", after, re.I)
            )
        if re.fullmatch(rf"use {owner}(?:online |native |built-in )?", before, re.I):
            return bool(re.match(r" (?:tool|view|software) to \w+", after, re.I))
    return bool(_AFFIRMATIVE.search(before))


def _gantt_instruction(before: str, after: str) -> bool:
    """Require a direct operation on the product, without an external tool."""
    return bool(
        re.fullmatch(
            r"(?:you can )?(?:create interactive|view (?:your )?(?:tasks|projects|boards) as) "
            r"|(?:easily )?(?:turn|convert) [\w, -]{1,100} (?:that |which )?you can view as ",
            before,
            re.I,
        )
        and re.match(r"(?:$|,| (?:and|or|for|to)\b)", after, re.I)
        and not re.search(r"\b(?:via|plugin|integration|third[- ]party|add-on)\b", after, re.I)
    )


def assertions(line: str, capability: str, *, product: str = "") -> Iterator[tuple[Polarity, str]]:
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
                _affirmative(before, after, product)
                or (
                    capability.casefold() == "cancellation filters"
                    and re.search(r"\b(?:use|using)\s+(?:[\w.’'-]+\s+){0,3}[“\"]?$", before, re.I)
                )
                or (
                    capability.casefold() == "gantt charts"
                    and (
                        (product and _gantt_instruction(before, after))
                        or re.search(
                            r"\b(?:allows? making|create|turn tasks into clear|with the help of)\s+$",
                            before,
                            re.I,
                        )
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
