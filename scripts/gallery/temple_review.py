"""Project genuine COLMAP points back into a registered photo for visual verification."""

import re
import sys
from pathlib import Path

import numpy as np
import pycolmap
from PIL import Image, ImageDraw


def cloud(path):
    header, body = path.read_bytes().split(b"end_header\n", 1)
    count = int(re.search(rb"element vertex (\d+)", header)[1])
    fields = [("xyz", "<f4", 3), ("normal", "<f4", 3), ("rgb", "u1", 3)]
    assert b"format binary_little_endian 1.0" in header
    return np.frombuffer(body, dtype=fields, count=count)


def project(points, matrix, intrinsics):
    xyz = points @ matrix[:, :3].T + matrix[:, 3]
    pixel = xyz @ intrinsics.T
    with np.errstate(divide="ignore", invalid="ignore"):
        coordinates = pixel[:, :2] / pixel[:, 2, None]
    return coordinates, xyz[:, 2]


def render(shape, pixels, depth, colors, radius=1):
    width, height = shape
    valid = (
        np.isfinite(pixels).all(axis=1)
        & (depth > 0)
        & (pixels[:, 0] >= radius + 1)
        & (pixels[:, 0] < width - radius - 1)
        & (pixels[:, 1] >= radius + 1)
        & (pixels[:, 1] < height - radius - 1)
    )
    coords = np.rint(pixels[valid]).astype(np.int32)
    order = np.argsort(depth[valid], kind="stable")
    linear = (coords[:, 1] * width + coords[:, 0])[order]
    colors, distances = colors[valid][order], depth[valid][order]
    nearest = np.full(width * height, np.inf)
    output = np.full((width * height, 3), (16, 29, 40), dtype=np.uint8)
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            indices, first = np.unique(linear + (width * dy + dx), return_index=True)
            closer = distances[first] < nearest[indices]
            output[indices[closer]] = colors[first[closer]]
            nearest[indices[closer]] = distances[first[closer]]
    return Image.fromarray(output.reshape((height, width, 3)))


if __name__ == "__main__":
    dense, output, reference, *paths = sys.argv[1:]
    dense = Path(dense)
    model = pycolmap.Reconstruction(dense / "sparse")
    shot = next(image for image in model.images.values() if image.name == reference)
    matrix = shot.cam_from_world().matrix()
    intrinsics = model.camera(shot.camera_id).calibration_matrix()
    photo = Image.open(dense / "images" / reference).convert("RGB")
    size = np.array(photo.size)
    photo.thumbnail((450, 450), Image.Resampling.LANCZOS)
    review = Image.new(
        "RGB", (photo.width * (len(paths) + 1), photo.height + 24), "#101d28"
    )
    review.paste(photo, (0, 0))
    labels = ImageDraw.Draw(review)
    labels.text((12, photo.height + 4), reference, fill="white")
    for idx, path in enumerate(map(Path, paths), 1):
        record = cloud(path)
        pixels, depth = project(record["xyz"], matrix, intrinsics)
        image = render(
            photo.size, pixels * (np.array(photo.size) / size), depth, record["rgb"]
        )
        review.paste(image, (photo.width * idx, 0))
        labels.text(
            (photo.width * idx + 12, photo.height + 4),
            f"{path.stem}: {len(record):,}",
            fill="white",
        )
    review.save(output)
