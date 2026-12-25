"""Render one page per Markdown section. The release check needs no PDF dependencies."""

import re
from datetime import datetime
from hashlib import sha256
from html import escape
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from check import HISTORY, PDF, check_pdf, check_release, current_version
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics as metrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph

# Keep the original typefaces on macOS and use a standard Linux fallback.
fonts = Path("/System/Library/Fonts/Supplemental")
faces = ("Arial", "Arial Bold", "Georgia", "Georgia Italic", "Georgia Bold")
if not (fonts / "Arial.ttf").exists():
    fonts = Path("/usr/share/fonts/truetype/liberation2")
    faces = (
        "LiberationSans-Regular",
        "LiberationSans-Bold",
        "LiberationSerif-Regular",
        "LiberationSerif-Italic",
        "LiberationSerif-Bold",
    )
for alias, name in zip(("Body", "Bold", "Serif", "SerifIt", "SerifB"), faces, strict=True):
    metrics.registerFont(TTFont(alias, str(fonts / (name + ".ttf"))))
metrics.registerFontFamily("Body", normal="Body", bold="Bold", italic="Body", boldItalic="Bold")
metrics.registerFontFamily("Serif", normal="Serif", bold="SerifB", italic="SerifIt", boldItalic="SerifB")

source = HISTORY.read_text(encoding="utf-8")
version = current_version()
check_release(source, version)
date = source.splitlines()[2].strip("*").split(" · ")[0]
date_label = datetime.strptime(date, "%d %B %Y").strftime("%d %b %Y").upper()
sections = [s.strip().splitlines() for s in source.strip().split("\n---\n")]
W, H = A4
M = 39
U = W - 2 * M
ink = "#102e2a"
text = "#223f39"
soft = "#435f56"
mid = "#006758"
green = "#103e38"
pale = "#e6f4ec"
chalk = "#f6fff9"
white = "#ffffff"
mint = "#acedd5"
line = "#cfdfd7"
tint = "#f4f8f5"
rust = "#924611"
spec = {
    1: [[0.215, 0.38, 0.405]],
    2: [[0.26, 0.74]],
    3: [[0.3, 0.215, 0.485]],
    4: [[0.265, 0.3675, 0.3675], [0.335, 0.22, 0.225, 0.22]],
    5: [[0.358, 0.642]],
    6: [[0.315, 0.17, 0.145, 0.2, 0.17], [0.333, 0.505, 0.162]],
    7: [[0.15, 0.245, 0.605], [0.56, 0.18, 0.26]],
    8: [[0.31, 0.69]],
}
head = ["Decision history"] + [section[0].removeprefix("## ") for section in sections[1:]]
anchors = {re.sub("[^a-z0-9 -]", "", s.lower()).replace(" ", "-"): i for i, s in enumerate(head, 1)}
labels = [
    "Decision history",
    "Product and architecture",
    "Autonomy and routing",
    "Workspace design",
    "Research accuracy",
    "Cost and reliability",
    "Evaluation and submission",
    "Offer checks and review",
]
labels.extend(["Release decisions"] * (len(head) - len(labels)))
buffer = BytesIO()
book = Canvas(buffer, pagesize=A4, pageCompression=1, invariant=1)
book.setAuthor("MarketLens")
book.setTitle(f"MarketLens | Decision history | {version}")
book.setCreator("MarketLens")
book.setKeywords("MarketLens " + sha256(source.encode()).hexdigest())
book.setSubject("Product and architecture decisions, evidence and open approvals")


def fg(c):
    book.setFillColor(HexColor(c))


def box(x, y, w, h, c):
    fg(c)
    book.rect(x, H - y - h, w, h, fill=1, stroke=0)


def rule(x, y, x2, c=line, thick=0.6):
    book.setLineWidth(thick)
    book.setStrokeColor(HexColor(c))
    book.line(x, H - y, x2, H - y)


def drawstr(x, y, s, font="Body", size=9, c=soft, right=False):
    fg(c)
    book.setFont(font, size)
    (book.drawRightString if right else book.drawString)(x, H - y, s)


def makep(s, w, sz, lead=1.32, face="Body", color=text, right=False):
    t = escape(re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", s))
    t = re.sub(r"\*\*(.*?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"^(<b>D[0-9]+\. )", f'<font color="{mid}">' + r"\1", t)
    if t.startswith("<font"):
        t = t.replace("</b>", "</b></font>", 1)
    p = Paragraph(
        t,
        ParagraphStyle(
            "style",
            fontName=face,
            fontSize=sz,
            leading=sz * lead,
            textColor=HexColor(color),
            alignment=TA_RIGHT if right else TA_LEFT,
            spaceBefore=0,
            spaceAfter=0,
            splitLongWords=0,
        ),
    )
    _, h = p.wrap(w, 1600)
    return p, h


def para(s, x, y, w, sz, draw, **kw):
    p, h = makep(s, w, sz, **kw)
    if draw:
        p.drawOn(book, x, H - y - h)
    return h


def header(n):
    book.bookmarkPage(f"p{n}")
    book.addOutlineEntry(
        f"{head[n - 1]}  /  {labels[n - 1]}" if n > 1 else "MarketLens decision history", f"p{n}", 0
    )
    book.saveState()
    book.translate(M + 8, H - 34)
    book.setStrokeColor(HexColor(mid))
    book.setLineWidth(1.72)
    for r in (-44, 44):
        book.saveState()
        book.rotate(r)
        book.ellipse(-4.7, -8.8, 4.7, 8.8)
        book.restoreState()
    fg(mid)
    book.circle(0, 0, 1.8, stroke=0, fill=1)
    book.restoreState()
    drawstr(M + 23, 38, "MarketLens", "Bold", 14, ink)
    drawstr(W - M, 37, f"DECISION HISTORY     /     {date_label}", "Bold", 8.4, mid, True)
    rule(M, 52, W - M)
    if n > 1:
        book.linkRect("", "p1", (M, H - 51, M + 112, H - 20), relative=0, thickness=0)


def footer(n, ev):
    y = H - 67
    rule(M, y, W - M)
    paths = [
        a.split("#")[0].replace("../../", "").replace("../", "docs/")
        for a in re.findall(r"\]\(([^)]+)\)", ev)
    ]
    src = "   ·   ".join(paths)
    drawstr(M, y + 14, "PROJECT SOURCES", "Bold", 7.4, mid)
    para(src, M + 93, y + 6, U - 93, 8.05, True, lead=1.25, color=soft)
    drawstr(M, y + 45, "MARKETLENS     /     " + labels[n - 1].upper(), "Bold", 7.8, soft)
    drawstr(W - M, y + 45, f"{n:02}   /   {len(head):02}", "Bold", 9, mid, True)


def render(n, scale, gap, draw):
    a = [z for z in sections[n - 1] if z.strip()]
    ev = a.pop()
    if not ev.startswith("**Evidence**"):
        raise ValueError(f"End page {n} with an evidence line.")
    if draw:
        header(n)
    if n == 1:
        title = a.pop(0)[2:]
        a.pop(0)  # date is already in the page header
        intro = a.pop(0)
        if draw:
            box(M, 67, U, 116, green)
            drawstr(M + 17, 87, f"PRODUCT AND ENGINEERING      /      V1 TO V{version}", "Bold", 8.5, mint)
            drawstr(M + 17, 120, title, "Serif", 26, white)
        para(intro, M + 17, 132, U - 34, 11.1, draw, color=chalk, lead=1.3)
        y = 198
    else:
        sec = a.pop(0)[3:].strip()
        title = a.pop(0)[4:].strip()
        if sec != head[n - 1] or not title:
            raise ValueError(f"Start page {n} with a section and subtitle.")
        if draw:
            drawstr(M, 77, sec.upper() + "     /     " + labels[n - 1].upper(), "Bold", 9, mid)
        y = 87
        y += para(title, M, y, U, 23.5, draw, face="Serif", color=ink, lead=1.14)
        y += 13
    base = 10.8 * scale
    k = 0
    while a:
        s = a.pop(0)
        if s.startswith(("### ", "## ")):
            if y > 205:
                y += gap * 0.33
            y += para(s.lstrip("# "), M, y, U, 14.2 * scale, draw, face="Bold", lead=1.18, color=green)
            y += gap * 0.65
        elif s.startswith("|"):
            rr = [s]
            while a and a[0].startswith("|"):
                rr.append(a.pop(0))
            aligns = [i.strip().endswith(":") for i in rr[1].split("|")[1:-1]]
            rr.pop(1)
            layout = spec[n][k] if n in spec and k < len(spec[n]) else [1 / len(aligns)] * len(aligns)
            widths = [w * U for w in layout]
            k += 1
            for row_num, row in enumerate(rr):
                cells = [i.strip() for i in row.split("|")[1:-1]]
                if len(cells) != len(widths):
                    raise ValueError(f"Unexpected table shape on page {n}")
                pars = []
                for j, (v, w) in enumerate(zip(cells, widths, strict=True)):
                    face = "Bold" if not row_num or j == 0 or n == 4 and k == 2 and j == 3 else "Body"
                    color = white if not row_num else (mid if j == 0 else text)
                    if n == 4 and k == 2 and j == 3 and row_num > 1:
                        color = mid if row_num == 2 else rust
                    ps, hh = makep(
                        v,
                        w - 16,
                        (9 if not row_num else 10.05) * scale,
                        lead=1.23,
                        face=face,
                        color=color,
                        right=aligns[j],
                    )
                    pars.append((ps, hh, w))
                height = max(p[1] for p in pars) + (11 if not row_num else 12) * scale
                if draw:
                    bg = green if not row_num else (tint if row_num % 2 else white)
                    if n == 6 and k == 2 and row_num == 3:
                        bg = pale
                    box(M, y, U, height, bg)
                    if row_num:
                        rule(M, y + height, W - M)
                    x = M
                    for j, (po, hh, w) in enumerate(pars):
                        po.drawOn(book, x + 8, H - y - (height + hh) / 2)
                        if n == 1 and j == 0 and row_num:
                            target = cells[0].partition("](#")[2].removesuffix(")")
                            book.linkRect(
                                "",
                                f"p{anchors[target]}",
                                (M, H - y - height, W - M, H - y),
                                relative=0,
                                thickness=0,
                            )
                        x += w
                y += height
            y += gap * 1.15
        elif s.startswith("> "):
            pa, hh = makep(s[2:], U - 27, base * 0.973, lead=1.32, color=green)
            if draw:
                box(M, y, U, hh + 19, pale)
                box(M, y, 2.7, hh + 19, mid)
                pa.drawOn(book, M + 13, H - y - hh - 9)
            y += hh + 19 + gap
        elif s.startswith("- ") or re.match(r"^[1-3]\. ", s):
            num = s[0]
            h = para(s[2:] if num == "-" else s[3:], M + 23, y, U - 23, base, draw, lead=1.31, color=text)
            if draw:
                if num == "-":
                    fg(mid)
                    book.circle(M + 7, H - y - base * 0.59, 2.2, stroke=0, fill=1)
                else:
                    drawstr(M + 1, y + base * 0.87, "0" + num, "Bold", base * 0.9, mid)
            y += h + gap * 0.62
        else:
            y += para(s, M, y, U, base, draw, lead=1.34)
            y += gap
    if draw:
        footer(n, ev)
        book.showPage()
    return y - gap


def main():
    # Spacing is linear within a page. Measure two layouts for each size.
    for n in range(1, len(sections) + 1):
        options = []
        for scale in [
            1.045,
            1.025,
            1.01,
            1,
            0.99,
            0.98,
            0.97,
            0.96,
            0.95,
            0.94,
            0.93,
            0.92,
            0.91,
            0.90,
            0.89,
            0.88,
        ]:
            tight = render(n, scale, 5, False)
            step = (render(n, scale, 13, False) - tight) / 8
            for gap in range(5, 14):
                end = tight + (gap - 5) * step
                if end < H - 81:
                    score = abs(H - 91 - end) * 0.2 + abs(gap - 10) * 0.95 + abs(1.015 - scale) * 100
                    options.append((score, scale, gap))
        if not options:
            raise ValueError(f"Shorten or split page {n} to fit the printable area.")
        _, size, gap = min(options)
        if render(n, size, gap, True) >= H - 81:
            raise ValueError(f"Page {n} overlaps the footer.")
    book.save()
    data = buffer.getvalue()
    check_pdf(source, version, data)
    PDF.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=PDF.parent, delete=False) as temp:
        temp.write(data)
    Path(temp.name).replace(PDF)
    print(f"Rendered {len(sections)} pages for MarketLens {version}.")


if __name__ == "__main__":
    main()
