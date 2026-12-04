"""Replay the PanAI reference-rack trace as a rack elevation and event timeline."""

import argparse
import json
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

STAGES = {"CPU": "#e8bc79", "HBM": "#62bbf4", "Tensor": "#68e0ad", "NVLink": "#c5a0ff"}


@lru_cache
def font(size, bold):
    return ImageFont.truetype(f"DejaVuSans{'-Bold' if bold else ''}.ttf", size)


def frame(trace, now, span):
    image = Image.new("RGB", (1120, 640), "#0e1b27")
    draw = ImageDraw.Draw(image)

    def label(x, y, line, size, color="#e7f2fa", bold=False):
        draw.text((x, y), line, fill=color, font=font(size, bold))

    label(36, 24, "PanAI  /  RACK-SCALE INFERENCE", 33, bold=True)
    label(
        38,
        72,
        "Vera Rubin NVL72 reference  ·  synthetic workload  ·  discrete-event simulation",
        16,
        "#a9bdce",
    )
    runs = trace["runs"]
    reference = next(iter(runs.values()))
    events = reference["events"]
    complete = sum(b["finishUs"] <= now for b in reference["batches"])
    draw.rounded_rectangle((36, 115, 433, 585), 13, fill="#142735")
    label(56, 132, "LOGICAL RACK", 18, bold=True)
    label(
        56,
        159,
        f"{trace['cpuCount']} CPU slots  /  {trace['gpuCount']} GPU workers",
        15,
        "#a9bdce",
    )
    # Each logical slot visualizes one host and two GPU workers. The wireframe is conceptual.
    draw.polygon(
        (
            (76, 224),
            (103, 201),
            (382, 201),
            (354, 224),
            (354, 506),
            (382, 483),
            (382, 201),
        ),
        fill="#234252",
        outline="#446070",
    )
    draw.rectangle((76, 224, 354, 506), fill="#111d28", outline="#577d8d", width=2)
    busy = {
        (e["stage"], e["device"]) for e in events if e["startUs"] <= now < e["endUs"]
    }
    for unit in range(trace["cpuCount"]):
        col, row = unit % 4, unit // 4
        x, y = 92 + 65 * col, 238 + 28 * row
        draw.rounded_rectangle((x, y, x + 55, y + 22), 3, fill="#254554")
        draw.rectangle(
            (x + 4, y + 5, x + 15, y + 16),
            fill=STAGES["CPU"] if ("CPU", unit) in busy else "#635b50",
        )
        for offset in range(2):
            gpu = 2 * unit + offset
            color = next(
                (STAGES[s] for s in ("HBM", "Tensor") if (s, gpu) in busy), "#476576"
            )
            draw.rectangle(
                (x + 20 + 15 * offset, y + 4, x + 32 + 15 * offset, y + 17), fill=color
            )
    draw.rounded_rectangle(
        (76, 515, 354, 545), 5, fill="#594582" if ("NVLink", 0) in busy else "#2b3654"
    )
    label(89, 521, "SHARED NVLINK FABRIC", 13, bold=True)
    label(56, 554, "Logical topology and activity", 15, "#a9bdce")

    draw.rounded_rectangle((452, 115, 1084, 585), 13, fill="#142735")
    label(
        475,
        132,
        f"REFERENCE RUN  /  {complete:02d} OF 27 BATCHES COMPLETE",
        18,
        bold=True,
    )
    label(475, 160, f"Simulated clock {now / 1000:.3f} ms", 15, "#a9bdce")
    label(905, 160, f"View 0–{span / 1000:.2f} ms", 13, "#a9bdce")
    left, right = 584, 1055
    for row, (stage, color) in enumerate(STAGES.items()):
        y = 208 + row * 38
        label(475, y - 1, stage, 15, color, True)
        draw.rectangle((left, y, right, y + 17), fill="#273e4d")
        for event in events:
            if event["stage"] != stage or event["startUs"] >= span:
                continue
            start = left + (right - left) * event["startUs"] / span
            end = left + (right - left) * min(event["endUs"], span) / span
            draw.rectangle(
                (start, y, end, y + 17),
                fill=color if event["startUs"] <= now else "#3a5060",
            )
    cursor = left + (right - left) * now / span
    draw.line((cursor, 201, cursor, 343), fill="#f5efff", width=2)
    label(475, 367, "P95 BATCH LATENCY  /  SAME WORKLOAD", 16, bold=True)
    max_ms = max(r["p95LatencyUs"] for r in runs.values())
    for row, (name, run) in enumerate(runs.items()):
        y = 405 + row * 44
        label(475, y, name, 14, "#bfd4e3")
        length = 300 * run["p95LatencyUs"] / max_ms
        draw.rounded_rectangle(
            (660, y, 660 + length, y + 17),
            4,
            fill=("#6bc8b5", "#62bbf4", "#af8def")[row],
        )
        label(672 + length, y, f"{run['p95LatencyUs'] / 1000:.2f} ms", 14)
    label(
        475,
        550,
        f"Tensor busy {reference['tensorUtilization']:.1%}   /   Fabric service busy {reference['fabricUtilization']:.1%}",
        14,
        "#aac2d3",
    )
    label(
        36,
        605,
        "Modeled timing · public bandwidth ceilings · no hardware measurements",
        15,
        "#a9bdce",
    )
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    trace = json.loads(args.trace.read_text())
    finish = next(iter(trace["runs"].values()))["makespanUs"]
    times = [(i * 18, 360) for i in range(13)] + [
        (i * finish / 23, finish) for i in range(3, 24)
    ]
    frames = [frame(trace, now, span) for now, span in times]
    with args.output.open("xb") as output:
        frames[0].save(
            output,
            format="GIF",
            save_all=True,
            append_images=frames[1:],
            duration=[160] * (len(frames) - 1) + [1100],
            loop=0,
            optimize=True,
        )


if __name__ == "__main__":
    main()
