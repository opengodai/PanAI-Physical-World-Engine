"""Fetch and prepare the 31 Temple of Heaven photographs listed in the gallery record."""

import argparse
import hashlib
import re
import subprocess
import time
from io import BytesIO
from pathlib import Path
from urllib.parse import quote, unquote

from PIL import Image, ImageOps

RECORD = Path(__file__).resolve().parents[2] / "docs/temple-of-heaven-reconstruction.md"
PHOTO_ROW = re.compile(
    r"^\| `(\d{3}\.jpg)` \| [^|]+ \| "
    r"\[[^]]+\]\(https://commons\.wikimedia\.org/wiki/File:([^\s)]+)\) \| "
    r"`([0-9a-f]{12})` \|$",
    re.MULTILINE,
)


def download(title):
    # Wikimedia uses the first two MD5 characters of the original filename for storage.
    shard = hashlib.md5(title.encode(), usedforsecurity=False).hexdigest()
    url = f"https://upload.wikimedia.org/wikipedia/commons/{shard[0]}/{shard[:2]}/{quote(title)}"
    return subprocess.run(
        [
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "--connect-timeout",
            "10",
            "--max-time",
            "90",
            "--max-filesize",
            "32000000",
            "--user-agent",
            "PanAI-Photogrammetry/1.0 (https://github.com/opengodai/PanAI-Physical-World-Engine)",
            url,
        ],
        stdout=subprocess.PIPE,
        check=True,
        timeout=95,
    ).stdout


def prepare(raw, name):
    newer = int(name[:3]) >= 100
    limit, quality = (2000, 95) if newer else (1680, 94)
    with Image.open(BytesIO(raw)) as original:
        photo = ImageOps.exif_transpose(original).convert("RGB")
        photo.thumbnail((limit, limit), Image.Resampling.LANCZOS)
        image = BytesIO()
        photo.save(image, format="JPEG", quality=quality)
    return image.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "photos", type=Path, help="Output directory for prepared photographs"
    )
    parser.add_argument(
        "--originals",
        type=Path,
        help="Use local originals named as in the source table",
    )
    args = parser.parse_args()
    rows = PHOTO_ROW.findall(RECORD.read_text(encoding="utf-8"))
    if len(rows) != 31 or len({name for name, _, _ in rows}) != len(rows):
        raise ValueError("The attribution table must identify 31 distinct photographs")
    args.photos.mkdir(parents=True, exist_ok=True)
    for name, title, digest in rows:
        target = args.photos / name
        if target.exists():
            if not hashlib.sha256(target.read_bytes()).hexdigest().startswith(digest):
                raise ValueError(
                    f"{name} differs from the prepared photograph in the gallery record"
                )
            continue
        if args.originals:
            raw = (args.originals / name).read_bytes()
        else:
            raw = download(unquote(title).replace(" ", "_"))
        data = prepare(raw, name)
        if not hashlib.sha256(data).hexdigest().startswith(digest):
            raise ValueError(
                f"{name} differs after preprocessing; check the original image and Pillow encoder"
            )
        with target.open("xb") as file:
            file.write(data)
        if not args.originals:
            time.sleep(1.2)
    print(f"Verified {len(rows)} prepared photographs")


if __name__ == "__main__":
    main()
