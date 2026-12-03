"""Render CPU, SIMT GPU and TPU-style tensor datapaths from a passing PanAI RTL log."""

import argparse
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


@lru_cache
def font(size, bold=False, mono=False):
    name = "DejaVuSansMono" if mono else "DejaVuSans"
    return ImageFont.truetype(f"{name}{'-Bold' if bold else ''}.ttf", size)


def render(log, output):
    if output.exists():
        raise FileExistsError(output)
    state = log.read_text().splitlines()
    cpu = [line.split(",")[1:] for line in state if line.startswith("CPU,")]
    gpu = [
        list(map(int, line.split(",")[1:])) for line in state if line.startswith("GPU,")
    ]
    tpu = [
        list(map(int, line.split(",")[1:])) for line in state if line.startswith("TPU,")
    ]
    if (len(cpu), len(gpu), len(tpu), "PANAI_ARCHITECTURES_PASS" in state) != (
        17,
        48,
        1408,
        True,
    ):
        raise ValueError("Expected the complete passing reference architecture trace")

    images = []
    for position in range(22):
        frame = Image.new("RGB", (1152, 654), "#0e1b27")
        canvas = ImageDraw.Draw(frame)

        def text(
            x,
            y,
            label,
            size,
            shade="#edf6ff",
            *,
            bold=False,
            mono=False,
            anchor=None,
            draw=canvas,
        ):
            draw.text((x, y), str(label), shade, font(size, bold, mono), anchor=anchor)

        text(36, 25, "PanAI  /  COMPUTE CHIP ARCHITECTURES", 32, bold=True)
        text(
            37,
            74,
            "CPU instruction retirement  ·  GPU lane divergence  ·  TPU-style matrix multiplication",
            16,
            "#aec8df",
        )
        for x, color, heading, caption in (
            (35, "#60bde1", "CPU", "32-bit RISC-V instruction subset"),
            (405, "#a3d87b", "GPU", "8-lane SIMT execution unit"),
            (775, "#f3b565", "TPU", "8 × 8 systolic INT8 / INT32 array"),
        ):
            canvas.rounded_rectangle(
                (x, 120, x + 342, 594), 16, fill="#182c3a", outline=color, width=2
            )
            canvas.line((x + 16, 213, x + 326, 213), fill="#375266", width=1)
            text(x + 17, 136, heading, 31, color, bold=True)
            text(x + 18, 183, caption, 15, "#adc3d6")
        # CPU: only written registers are updated from the actual retirement trace.
        selected = min(16, position * 17 // 22)
        _, pc, word, wb, rd, _, _ = cpu[selected]
        opcode = int(word, 16) & 127
        label = {
            0x03: "LOAD WORD",
            0x13: "ADD IMMEDIATE",
            0x23: "STORE WORD",
            0x33: "REGISTER ALU",
            0x63: "BRANCH",
            0x73: "BREAK",
        }[opcode]
        text(55, 232, label, 18, "#76d5ff", bold=True)
        text(
            55,
            262,
            f"PC 0x{int(pc):04X}   •   STEP {selected + 1:02}/17",
            14,
            mono=True,
        )
        text(55, 292, f"Instruction 0x{word.upper()}", 14, "#b9cfe3", mono=True)
        registers = [0] * 9
        for row in cpu[: selected + 1]:
            if row[3] == "1":
                registers[int(row[4])] = int(row[5])
        for index in range(1, 9):
            x = 56 + ((index - 1) % 4) * 76
            y = 327 + ((index - 1) // 4) * 62
            update = wb == "1" and index == int(rd)
            canvas.rounded_rectangle(
                (x, y, x + 66, y + 51), 5, fill="#206282" if update else "#243c4d"
            )
            text(x + 33, y + 13, f"x{index}", 11, "#aed5ea", anchor="mm", mono=True)
            text(x + 33, y + 35, registers[index], 16, anchor="mm", mono=True)
        text(55, 472, "Decoded operations", 14, "#9eb9cc", bold=True)
        text(55, 500, "ALU · load/store · control flow", 15)
        text(55, 543, "Invalid opcode rejection tested", 13, "#a9bbc9")

        # GPU: states come from the eight independently predicated lane results.
        step = min(5, position * 6 // 22)
        lanes = [row for row in gpu if row[0] == step]
        operation = {
            0: "COMPARE / SET PREDICATE",
            1: "ADD / THEN PATH",
            2: "MUL / ELSE PATH",
            3: "ACCUMULATE",
        }[lanes[0][1]]
        text(425, 232, operation, 16, "#bcee9c", bold=True)
        text(
            425,
            263,
            f"ISSUE {step + 1:02}/06   •   ACTIVE {sum(r[3] for r in lanes)}/8",
            14,
            mono=True,
        )
        for _, _, index, active, value in lanes:
            y = 300 + 31 * index
            canvas.rounded_rectangle(
                (425, y, 725, y + 24), 4, fill="#345739" if active else "#263843"
            )
            text(436, y + 12, f"LANE {index}", 12, mono=True, anchor="lm")
            text(
                630,
                y + 12,
                "ACTIVE" if active else "MASKED",
                11,
                "#c0e4ac" if active else "#96acb8",
                anchor="rm",
            )
            text(713, y + 12, value, 14, mono=True, anchor="rm")
        text(425, 558, "Masked lanes preserve their values", 13, "#a9bbc9")

        # TPU: each cell shows both the valid MAC and the observed partial sum.
        tiles = [row for row in tpu if row[0] == position]
        text(795, 232, "MATRIX PRODUCT  A × B", 18, "#ffce91", bold=True)
        text(
            795,
            263,
            f"TICK {position + 1:02}/22   •   ACTIVE {sum(r[3] for r in tiles)}/64",
            14,
            mono=True,
        )
        for _, row, col, active, value in tiles:
            x = 796 + 37 * col
            y = 296 + 30 * row
            canvas.rounded_rectangle(
                (x, y, x + 33, y + 26), 3, fill="#ac6229" if active else "#334551"
            )
            text(x + 16, y + 13, value, 11, mono=True, anchor="mm")
        text(795, 543, "INT8 input · INT32 accumulation", 13, "#dfc6ac")
        text(795, 566, "1,408 per-cycle cell checks", 13, "#a9bbc9")
        text(
            36,
            615,
            "PanAI HDL runner  /  Native Verilator trace  /  Separate test sequences displayed side by side",
            14,
            "#9eb5c7",
        )
        images.append(frame)
    images[0].save(
        output,
        save_all=True,
        append_images=images[1:],
        duration=[250] * 21 + [650],
        loop=0,
        optimize=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("simulation_log", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    render(args.simulation_log, args.output)
