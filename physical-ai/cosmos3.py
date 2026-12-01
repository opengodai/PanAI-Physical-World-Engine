"""Cosmos 3 generation conditioned by a verified physical world snapshot."""

import hashlib
from itertools import product
import json
import math
import os
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique = (validation[name] for name in ("record", "scalar", "unique_object"))
SCHEMA = "panai.rigid-world-final-state.v1"
WIDTH, HEIGHT = 448, 256


def rotate(point, orientation):
    x, y, z, w = orientation
    a, b, c = point
    t = 2 * (y * c - z * b), 2 * (z * a - x * c), 2 * (x * b - y * a)
    return (a + w * t[0] + y * t[2] - z * t[1],
            b + w * t[1] + z * t[0] - x * t[2],
            c + w * t[2] + x * t[1] - y * t[0])


def world_boxes(condition):
    record(condition, ("schema", "timeSeconds", "bodies"))
    scalar(condition["timeSeconds"], 0, 1e12)
    raw = condition["bodies"]
    if condition["schema"] != SCHEMA or not isinstance(raw, list) or not 1 <= len(raw) <= 16:
        raise ValueError("Expected a bounded native rigid world state")
    boxes = {}
    for body in raw:
        record(body, ("id", "sizeM", "positionM", "orientationXyzw"))
        name = body["id"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", name) or name in boxes:
            raise ValueError("Expected distinct world asset identifiers")
        size = validation["vector"](body["sizeM"], .01, 10)
        position = validation["vector"](body["positionM"], -1e6, 1e6)
        orientation = body["orientationXyzw"]
        if not isinstance(orientation, list) or len(orientation) != 4:
            raise ValueError("Expected a rigid XYZW quaternion")
        q = [scalar(value, -1.001, 1.001) for value in orientation]
        norm = math.hypot(*q)
        if not math.isclose(norm, 1., abs_tol=1e-3):
            raise ValueError("World pose quaternion is not normalized")
        xyz = [rotate(corner, [value / norm for value in q])
               for corner in product(*[(-extent / 2, extent / 2) for extent in size])]
        boxes[name] = [tuple(value + centre for value, centre in zip(vertex, position, strict=True)) for vertex in xyz]
    return boxes


def render_condition(condition, output):
    from PIL import Image, ImageDraw

    boxes = world_boxes(condition)
    projected = {name: [(x - y, z - .42 * (x + y), x + y + .42 * z) for x, y, z in vertices]
                 for name, vertices in boxes.items()}
    points = [point for vertices in projected.values() for point in vertices]
    xs, ys, _ = zip(*points)
    scale = min((WIDTH - 64) / max(max(xs) - min(xs), .01), (HEIGHT - 64) / max(max(ys) - min(ys), .01))
    centre = ((max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2)
    image = Image.new("RGB", (WIDTH, HEIGHT), (24, 32, 46))
    draw = ImageDraw.Draw(image)
    faces = ((0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5))
    polygons = []
    for name, vertices in projected.items():
        colour = tuple(80 + value % 145 for value in hashlib.sha256(name.encode()).digest()[:3])
        for index, face in enumerate(faces):
            vertices_on_face = [vertices[i] for i in face]
            coords = [(round(WIDTH / 2 + (x - centre[0]) * scale), round(HEIGHT / 2 - (y - centre[1]) * scale))
                      for x, y, _ in vertices_on_face]
            shade = (.71, .82, .93, .76, .67, 1.)[index]
            polygons.append((math.fsum(point[2] for point in vertices_on_face), coords,
                             tuple(round(channel * shade) for channel in colour)))
    for _, points, colour in sorted(polygons, key=lambda entry: entry[0]):
        draw.polygon(points, fill=colour, outline=(233, 241, 248))
    image.save(output)
    return image


def run_job(_backend, device, request):
    import torch
    from diffusers import Cosmos3OmniPipeline
    from diffusers.utils import export_to_video
    from PIL import Image

    case = record(json.loads(request.read_bytes(), object_pairs_hook=unique),
                  ("schemaVersion", "prompt"), ("seed", "numFrames", "worldCondition"))
    prompt, seed, count = case["prompt"], case.get("seed", 42), case.get("numFrames", 9 if "worldCondition" in case else 1)
    if type(case["schemaVersion"]) is not int or case["schemaVersion"] != 1:
        raise ValueError("Expected Cosmos 3 generation schema version 1")
    if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 2000:
        raise ValueError("Expected a Cosmos 3 prompt of 1 to 2000 characters")
    if type(seed) is not int or not 0 <= seed <= 2**32 - 1:
        raise ValueError("Expected a 32-bit unambiguous generation seed")
    if type(count) is not int or count not in (1, 5, 9, 13, 17) or ("worldCondition" in case and count == 1):
        raise ValueError("World-conditioned generation requires a bounded video frame count")
    files = [request.name]
    kwargs = {}
    if "worldCondition" in case:
        kwargs["image"] = render_condition(case["worldCondition"], "condition.png")
        files.append("condition.png")
    checkpoint = Path(os.environ["PANAI_COSMOS_CHECKPOINT"])
    pipeline = Cosmos3OmniPipeline.from_pretrained(checkpoint, dtype=torch.bfloat16,
                                                   local_files_only=True, enable_safety_checker=True)
    pipeline.enable_model_cpu_offload(device=device)
    result = pipeline(prompt=prompt, num_frames=count, height=HEIGHT, width=WIDTH, num_inference_steps=4,
                      generator=torch.Generator(device=device).manual_seed(seed), output_type="pil", **kwargs)
    frames = result.video
    if len(frames) == 1 and isinstance(frames[0], list):
        frames = frames[0]
    if len(frames) != count or any(not isinstance(frame, Image.Image) or frame.size != (WIDTH, HEIGHT) for frame in frames):
        raise RuntimeError("Cosmos 3 returned unexpected frame data")
    frames[-1].save("scene.png")
    files.append("scene.png")
    if count > 1:
        export_to_video(frames, "scene.mp4", fps=24)
        files.append("scene.mp4")
    return {"model": checkpoint.name, "seed": seed, "width": WIDTH, "height": HEIGHT, "frames": count,
            "frameOrigin": "cosmos3-output", "worldConditioned": "worldCondition" in case, "files": files}
