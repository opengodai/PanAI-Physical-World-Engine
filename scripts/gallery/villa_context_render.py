"""Keep the original villa in frame alongside the separate floor-analysis view."""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageSequence


def render(building_path, field_path, output):
    with Image.open(building_path) as building, Image.open(field_path) as field:
        originals = [f.convert("RGB") for f in ImageSequence.Iterator(building)]
        result = [
            f.convert("RGB")
            for i, f in enumerate(ImageSequence.Iterator(field))
            if i % 2 == 0
        ]
    title = ImageFont.truetype("DejaVuSans-Bold.ttf", 29)
    label = ImageFont.truetype("DejaVuSans-Bold.ttf", 16)
    body = ImageFont.truetype("DejaVuSans.ttf", 15)
    frames = []
    for index, image in enumerate(result):
        view = Image.new("RGB", (1200, 535), "#101e2a")
        draw = ImageDraw.Draw(view)
        draw.text((28, 24), "PanAI  /  STEEL VILLA", font=title, fill="#edf6fb")
        draw.text(
            (28, 77), "FULL BUILDING  /  ARCH-GPT MODEL", font=label, fill="#acbeda"
        )
        draw.text(
            (760, 77), "SECOND-FLOOR SOLVED DISPLACEMENT", font=label, fill="#acbeda"
        )
        full_building = originals[index * len(originals) // len(result)]
        view.paste(ImageOps.contain(full_building, (704, 397)), (28, 107))
        draw.rounded_rectangle((760, 107, 1172, 504), 10, fill="#162a38")
        if image.size != (1120, 640):
            raise ValueError("Expected the PanAI full-floor gallery format")
        isolated = image.crop((260, 121, 860, 521))
        view.paste(ImageOps.contain(isolated, (388, 274)), (772, 134))
        draw.text(
            (775, 414), "99 IFC beams  ·  1,792 elements", font=body, fill="#d8e9f2"
        )
        draw.text(
            (775, 448),
            "Peak vertical displacement  11.619 mm",
            font=body,
            fill="#d8e9f2",
        )
        lower = image.crop((790, 574, 1071, 586))
        view.paste(lower, (776, 477))
        draw.text((1070, 474), "0–11.619 mm", font=body, fill="#aac2d3")
        frames.append(view)
    with output.open("xb") as file:
        frames[0].save(
            file,
            format="GIF",
            save_all=True,
            append_images=frames[1:],
            duration=180,
            loop=0,
            optimize=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("building", type=Path)
    parser.add_argument("floor", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    render(args.building, args.floor, args.output)
