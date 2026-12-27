"""Draw the measured LangGraph worker spans in the offline teaching notebook."""

from PIL import Image, ImageDraw, ImageFont


def worker_timeline(events, *, concurrency: int):
    """Plot spans relative to each stage's first start, ending at the downstream join."""
    nodes = [e for e in events if e["kind"] == "node"]
    groups = [
        ("research", "screen", "#24548f"),
        ("analysis", "verify", "#06665f"),
    ]
    rows = sum(e["name"] in ("research", "analysis") for e in nodes)
    image = Image.new("RGB", (1100, 262 + 41 * rows), "#f8faf9")
    draw = ImageDraw.Draw(image)
    ink, muted = "#10333b", "#415f68"

    def label(x, y, text, size=19, color=ink, anchor="lm"):
        draw.text((x, y), text, font=ImageFont.load_default(size=size), fill=color, anchor=anchor)

    title = "One company at a time" if concurrency == 1 else f"Up to {concurrency} companies at once"
    label(24, 32, title, 29)
    label(24, 67, "Local replay  /  Each panel starts at zero and uses its own millisecond scale.", 19, muted)
    left, right, y = 202, 824, 111
    for stage, join, color in groups:
        jobs = sorted((e for e in nodes if e["name"] == stage), key=lambda e: e["start_ms"])
        start = jobs[0]["start_ms"]
        wait = next(e["start_ms"] for e in nodes if e["name"] == join) - start
        scale = (right - left) / max(wait, 0.001)
        label(24, y, stage.upper(), 20, color)
        label(right, y, f"{join} starts at {wait:.2f} ms", 18, color, "rm")
        label(1072, y, "Start - end (ms)", 17, muted, "rm")
        bottom = y + 41 * len(jobs) + 17
        for part in range(5):
            x = left + (right - left) * part / 4
            draw.line((x, y + 19, x, bottom), fill=color if part == 4 else "#c8d8d8", width=2)
        for event in jobs:
            y += 41
            a = event["start_ms"] - start
            b = a + event["duration_ms"]
            x0, x1 = round(left + a * scale), round(left + b * scale)
            draw.rounded_rectangle((x0, y - 10, max(x0 + 1, x1), y + 10), radius=4, fill=color)
            label(24, y, event["subject"], 20)
            label(1072, y, f"{a:.3f} - {b:.3f}", 19, ink, "rm")
        y += 78
    return image
