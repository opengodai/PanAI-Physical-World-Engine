"""Render PNG frames from the INT8 RTL simulation log."""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("simulation_log", type=Path)
parser.add_argument("frames", type=Path, help="New output directory")
args = parser.parse_args()
log = args.simulation_log.read_text().splitlines()
samples = [tuple(map(int, s.split(",")[1:])) for s in log if s.startswith("TILE,")]
inputs = [tuple(map(int, s.split(",")[1:])) for s in log if s.startswith("INPUT,")]
if len(samples) != 640 or len(inputs) != 64 or "PANAI_PASS" not in log:
    parser.error("Expected the complete, passing INT8 testbench log")
args.frames.mkdir()

for test in (0, 1):
    for cycle in range(10):
        image = Image.new("RGB", (1024, 576), "#101d28")
        draw = ImageDraw.Draw(image)

        def txt(
            x, y, label, size, color="#eef8ff", bold=False, anchor=None, *, canvas=draw
        ):
            face = "DejaVuSans" + ("-Bold" if bold else "") + ".ttf"
            canvas.text(
                (x, y), label, color, ImageFont.truetype(face, size), anchor=anchor
            )

        txt(36, 24, "PanAI  /  INT8 COMPUTE ARRAY", 32, bold=True)
        txt(
            38,
            72,
            "4 × 4 systolic dataflow  ·  signed INT8 inputs  ·  INT32 accumulation",
            17,
            "#a9c0d1",
        )
        draw.rounded_rectangle(
            (52, 121, 488, 509), 18, fill="#162d3a", outline="#40918e", width=2
        )
        current = {
            (r, c): (active, value)
            for t, s, r, c, active, value in samples
            if (t, s) == (test, cycle)
        }
        for lane in range(4):
            v = 133 + 82 * lane
            draw.line((v, 135, v, 486), "#519a9e", width=4)
            draw.line((70, v + 48, 469, v + 48), "#c68654", width=4)
        for (r, c), (active, value) in current.items():
            x, y = 133 + 82 * c, 181 + 82 * r
            draw.rounded_rectangle(
                (x - 32, y - 32, x + 32, y + 32),
                9,
                fill="#087772" if active else "#203e4b",
                outline="#91fff0" if active else "#53818e",
                width=2,
            )
            txt(
                x, y, str(value), 14 if abs(value) > 999 else 21, bold=True, anchor="mm"
            )
        txt(60, 527, "A → east", 15, "#ffb578", True)
        txt(177, 527, "B ↓ south", 15, "#9ce6e0", True)
        txt(322, 527, "Active MAC", 15, "#a7fff1", True)
        draw.rounded_rectangle(
            (521, 121, 985, 509), 18, fill="#172837", outline="#385665", width=2
        )
        for x, index, title in ((554, 3, "A  /  INPUT"), (783, 4, "B  /  WEIGHT")):
            txt(x, 149, title, 16, "#b1cfdd", True)
            for item in inputs:
                case, r, c, *_ = item
                if case == test:
                    txt(
                        x + 19 + 41 * c, 194 + 30 * r, str(item[index]), 19, anchor="mm"
                    )
        draw.line((551, 309, 955, 309), fill="#416071", width=1)
        txt(553, 331, "CLOCK", 16, "#a6bfcc", True)
        txt(553, 359, f"{cycle + 1:02d} / 10", 34, bold=True)
        txt(783, 331, "ACTIVE MACs", 16, "#a6bfcc", True)
        txt(783, 359, f"{sum(a for a, _ in current.values()):02d} / 16", 34, bold=True)
        txt(553, 429, "VERILATOR  /  LOGICAL DATAFLOW", 15, "#b2dedc", True)
        txt(553, 457, "640 cycle and tile checks passed", 16)
        image.save(args.frames / f"chip-{test * 10 + cycle:02d}.png")
