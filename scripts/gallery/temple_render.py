"""Render a registered photograph beside the geometrically fused Temple point cloud."""

import argparse
from pathlib import Path

import numpy as np
import pycolmap
from PIL import Image, ImageDraw, ImageFont
from scipy.spatial import cKDTree
from temple_review import cloud, project, render

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("dense", type=Path, help="COLMAP undistorted workspace")
parser.add_argument("ply", type=Path, help="Geometrically fused COLMAP point cloud")
parser.add_argument("output", type=Path)
parser.add_argument("--reference", default="013.jpg")
parser.add_argument("--crop", nargs=4, type=float, default=(0.01, 0.21, 0.99, 1.0))
parser.add_argument("--preview", action="store_true")
args = parser.parse_args()
dense = args.dense
if args.output.exists():
    parser.error("Specify a new output path")
left, top, right, bottom = args.crop
if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
    parser.error("Crop must be a nonempty rectangle in normalized image coordinates")
model = pycolmap.Reconstruction(dense / "sparse")
shot = next(image for image in model.images.values() if image.name == args.reference)
source = Image.open(dense / "images" / args.reference).convert("RGB")
record = cloud(args.ply)
transform = shot.cam_from_world().matrix()
calibration = model.camera(shot.camera_id).calibration_matrix()
width, height = source.size
x0, y0, x1, y1 = np.array(args.crop) * [width, height, width, height]
box = np.array([x0, y0, x1, y1]).round().astype(int)
source = source.crop(tuple(box))
source.thumbnail((460, 385), Image.Resampling.LANCZOS)
scale = np.array(source.size) / (box[2:] - box[:2])
pixels, depth = project(record["xyz"], transform, calibration)
valid = (
    (depth > 0)
    & (pixels[:, 0] > x0)
    & (pixels[:, 0] < x1)
    & (pixels[:, 1] > y0)
    & (pixels[:, 1] < y1)
)
rgb = record["rgb"][valid]
xyz = record["xyz"][valid] @ transform[:, :3].T + transform[:, 3]
if len(xyz) < 8:
    parser.error("Fewer than eight points project into the requested crop")
distance = cKDTree(xyz).query(xyz, k=8, workers=6)[0][:, -1]
keep = distance <= np.quantile(distance, 0.986)
xyz, rgb = xyz[keep], rgb[keep]
origin = np.median(xyz, axis=0)


def font(size, bold=False):
    name = "DejaVuSans" + ("-Bold" if bold else "") + ".ttf"
    return ImageFont.truetype(name, size)


frames = []
for i in range(1 if args.preview else 32):
    angle = 0.105 * np.sin(2 * np.pi * i / 32)
    c, s = np.cos(angle), np.sin(angle)
    yaw = np.array(((c, 0, -s), (0, 1, 0), (s, 0, c)))
    posed = (xyz - origin) @ yaw + origin
    proj, zz = project(posed, np.eye(4)[:3], calibration)
    cloud_image = render(source.size, (proj - box[:2]) * scale, zz, rgb)
    slide = Image.new("RGB", (1024, 576), "#101d28")
    draw = ImageDraw.Draw(slide)
    draw.text(
        (39, 24), "PanAI  /  TEMPLE OF HEAVEN", font=font(34, True), fill="#eef8ff"
    )
    draw.text(
        (40, 73),
        "Hall of Prayer for Good Harvests  ·  Beijing  ·  partial exterior",
        font=font(17),
        fill="#a9c0d1",
    )
    slide.paste(
        source, (30 + (465 - source.width) // 2, 98 + (382 - source.height) // 2)
    )
    slide.paste(
        cloud_image, (529 + (465 - source.width) // 2, 98 + (382 - source.height) // 2)
    )
    for x, first, second in (
        (45, "SOURCE PHOTOGRAPH", "Wikimedia Commons · registered view"),
        (
            540,
            "PHOTOGRAMMETRY POINT CLOUD",
            f"{model.num_reg_images()} registered views  ·  {len(record):,} fused points",
        ),
    ):
        draw.text((x, 502), first, font=font(15, True), fill="#eef8ff")
        draw.text((x, 528), second, font=font(14), fill="#a9c0d1")
    frames.append(slide)
if args.preview:
    frames[0].save(args.output)
else:
    frames[0].save(
        args.output,
        save_all=True,
        append_images=frames[1:],
        duration=85,
        loop=0,
        optimize=True,
    )
print(f"Fused {len(record)}, displayed {len(xyz)}, reference {args.reference}")
