"""Local artwork. Only static, developer-owned vectors can be embedded."""

from base64 import b64encode
from functools import cache

# The browser renders each embedded SVG independently of the page stylesheet.
TEAL = "#006758"
MINT = "#ACEDD5"
MUTED = "#4F665E"
WARNING = "#874400"

BRAND = f'<svg xmlns=\'http://www.w3.org/2000/svg\' width="28" height="28" aria-hidden="true" viewBox="0 0 32 32" fill="none" stroke="{TEAL}" stroke-width="3.1"><ellipse cx="16" cy="16" rx="8.3" ry="15" transform="rotate(43 16 16)"/><ellipse cx="16" cy="16" rx="8.3" ry="15" transform="rotate(-43 16 16)"/><circle fill="{TEAL}" stroke="none" cx="16" cy="16" r="3.3"/></svg>'

PATHS = {
    "book": "M12 5C8 2 4 3 2 4v16c3-1 6-2 10 1 4-3 7-2 10-1V4c-2-1-6-2-10 1v16",
    "go": "M6 18 18 6M6 6h12v12",
    "change": "M3 6h16m-5-4 5 4-5 4M21 18H5m5-4-5 4 5 4",
    "rate": "M4 4h9l9 9-9 9-9-9ZM9 9h.02",
    "cost": "M3 20V10m6 10V4m6 16v-7m6 7V7",
    "gantt": "M3 3v18h18M7 7h9m-6 5h10m-7 5h5",
    "bolt": "m13 2-9 11h7l-1 9 10-12h-8Z",
    "fit": "M3 19v-2c0-3 3-5 6-5s6 2 6 5v2M6 7a3 3 0 1 0 6 0 3 3 0 1 0-6 0M16 4a3 3 0 0 1 0 6m2 3c3 1 3 3 3 6",
    "eye": "M2 12Q12-4 22 12 12 28 2 12ZM9 12a3 3 0 1 1 6 0 3 3 0 0 1-6 0",
    "check": "M21 12a9 9 0 1 1-9-9 9 9 0 0 1 9 9M8 12l3 3 5-6",
    "next": "M9 5l7 7-7 7",
    "flag": "M5 22V4c6-5 8 5 15 0v10c-6 4-10-5-15 0",
    "plan": "M6 3h13v18H6zM4 8h4m-4 8h4m3-8h5m-5 4h5m-5 4h3",
    "alert": "M12 8v5m0 3v.1M12 2 1.5 21h21Z",
    "close": "M5 5l14 14M19 5 5 19",
}

MARKS = {
    "asana": '<g fill="#fa5367"><circle cx="12" cy="6" r="4.8"/><circle cx="5.5" cy="17" r="4.8"/><circle cx="18.5" cy="17" r="4.8"/></g>',
    "clickup": '<path fill="#8a53f6" d="M2 11 12 2l10 9-3 3-7-6-7 6Z"/><path fill="#f04f86" d="m1 16 4-3q7 10 14 0l4 3Q12 31 1 16Z"/>',
    "wrike": '<path fill="#14b981" d="M1 6h12v4H7v7l-6 5ZM9 12l9-8h5v5L9 22Z"/>',
    "monday.com": '<g transform="rotate(29 12 12)"><rect x="2" y="6" rx="2.8" width="5.6" height="15" fill="#fc4168"/><rect x="10" y="3" rx="2.8" width="5.6" height="15" fill="#f5ad1c"/><circle cx="20" cy="12" r="3" fill="#11ba91"/></g>',
}


def _image(svg: str, kind: str) -> str:
    src = b64encode(svg.encode("ascii")).decode("ascii")
    return f'<img alt="" class="{kind}" src="data:image/svg+xml;base64,{src}">'


@cache
def icon(key: str, color: str = MUTED) -> str:
    if key == "brand":
        return _image(BRAND, "brandmark")
    path = PATHS.get(key, PATHS["plan"])
    return _image(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
        f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="{path}"/></svg>',
        "symbol",
    )


def logo(name: str) -> str:
    if mark := MARKS.get(name.casefold()):
        return _image(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{mark}</svg>', "company-mark"
        )
    return ""
