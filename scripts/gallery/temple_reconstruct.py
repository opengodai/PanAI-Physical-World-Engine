"""Run the PanAI sparse stage and the published Temple dense fusion settings."""

import argparse
import json
import subprocess
from pathlib import Path

import pycolmap as colmap


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", type=Path)
    parser.add_argument("photos", type=Path)
    parser.add_argument(
        "output", type=Path, help="New directory for the dense workspace and PLY"
    )
    parser.add_argument(
        "--sparse", type=Path, help="Resume from a prior PanAI sparse result"
    )
    args = parser.parse_args()
    engine = args.engine.resolve(strict=True)
    photos = args.photos.resolve(strict=True)
    output = args.output.resolve()
    if output.is_relative_to(photos):
        parser.error("Choose an output directory outside the input photos")
    output.mkdir()
    sparse = (
        args.sparse.resolve(strict=True) if args.sparse else output / "sparse-stage"
    )
    if args.sparse is None:
        subprocess.run(
            [
                engine,
                "reconstruct",
                photos,
                sparse,
                "--max-image-size",
                "1680",
                "--threads",
                "8",
            ],
            check=True,
            timeout=180,
        )
    selected = json.loads((sparse / "result.json").read_text())["selectedModel"]
    selected_model = (sparse / selected).resolve(strict=True)
    if not selected_model.is_relative_to(sparse):
        raise ValueError("The selected COLMAP model must be inside the sparse result")
    dense = output / "dense"
    dense.mkdir()
    colmap.undistort_images(
        output_path=dense,
        input_path=selected_model,
        image_path=photos,
        num_threads=8,
        undistort_options=colmap.UndistortCameraOptions(max_image_size=1152),
    )
    profile = dense / "stereo/patch-match.cfg"
    sources = profile.read_text().splitlines()
    if (
        len(sources) % 2
        or not sources
        or any(line != "__auto__, 20" for line in sources[1::2])
    ):
        raise ValueError("Unexpected COLMAP automatic-neighbor configuration")
    sources[1::2] = ["__auto__, 8"] * (len(sources) // 2)
    profile.write_text("\n".join(sources) + "\n")
    colmap.patch_match_stereo(
        workspace_path=dense,
        options=colmap.PatchMatchOptions(
            gpu_index="0",
            max_image_size=1152,
            geom_consistency=True,
            num_threads=8,
        ),
    )
    ply = output / "tiantan-geometric.ply"
    cloud = colmap.stereo_fusion(
        ply,
        dense,
        input_type="geometric",
        output_type="ply",
        options=colmap.StereoFusionOptions(num_threads=8, min_num_pixels=2),
    )
    count = cloud.num_points3D()
    if not count:
        raise RuntimeError("COLMAP did not fuse any points")
    printed = colmap.Reconstruction()
    printed.import_PLY(ply)
    if printed.num_points3D() != count:
        raise RuntimeError("PLY point count differs from the fused cloud")
    print(f"Verified {count:,} fused points")


if __name__ == "__main__":
    main()
