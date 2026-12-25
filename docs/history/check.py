"""Verify that the decision history covers the current release. Requires Python 3.11+."""

import re
import tomllib
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HISTORY = ROOT / "docs/history/MarketLens-decisions.md"
PDF = ROOT / "output/pdf/MarketLens-decisions.pdf"


def current_version() -> str:
    with (ROOT / "pyproject.toml").open("rb") as f:
        return str(tomllib.load(f)["project"]["version"])


def check_release(source: str, version: str) -> None:
    """A planned version in the narrative cannot count as a completed entry."""
    sections = re.split(r"^## Release (\S+)[ \t]*$", source, flags=re.MULTILINE)
    releases = sections[1::2]
    if not releases or releases[-1] != version or len(releases) != len(set(releases)):
        raise ValueError(f"Expected one final '## Release {version}' section and no duplicate releases.")
    if f"through V{version}**" not in source.partition("\n---\n")[0]:
        raise ValueError("Update the date and version in the summary.")
    for release, entry in zip(releases, sections[2::2], strict=True):
        for marker in (
            r"\*\*D\d{2,}\. ",
            r"\*\*Verified\.\*\* ",
            r"\*\*Still open\.\*\* ",
            r"\*\*Evidence\*\* · ",
        ):
            if not re.search(r"^" + marker + r"\S.+", entry, flags=re.MULTILINE):
                raise ValueError(f"Incomplete decision, verification, gaps or evidence in {release}.")
    ids = [int(s) for s in re.findall(r"^\*\*D(\d+)\.", source, re.MULTILINE)]
    if ids != list(range(1, len(ids) + 1)):
        raise ValueError("Preserve decision IDs and append the next sequential ID.")


def check_pdf(source: str, version: str, pdf: bytes) -> None:
    digest = sha256(source.encode()).hexdigest()
    if (
        not pdf.startswith(b"%PDF-")
        or not pdf.rstrip().endswith(b"%%EOF")
        or f"/Keywords (MarketLens {digest})".encode() not in pdf
        or f"/Title (MarketLens | Decision history | {version})".encode() not in pdf
    ):
        raise ValueError("Regenerate the decision PDF from the current Markdown with render.py.")


def main() -> None:
    version = current_version()
    source = HISTORY.read_text(encoding="utf-8")
    check_release(source, version)
    check_pdf(source, version, PDF.read_bytes())
    print(f"MarketLens {version} has a release entry and a matching PDF.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as error:
        raise SystemExit(str(error)) from error
