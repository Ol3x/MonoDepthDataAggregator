"""Standardize one explicitly named undistorted iBims-1 core raw image."""

import argparse
from dataclasses import asdict
from pathlib import Path
import re

import numpy as np
from PIL import Image

from .geometry import PinholeIntrinsics
from .sample import validate_sample_arrays
from .writer import write_sample


CORE = Path("m1455541/ibims1_core_raw/ibims1_core_raw")


def _core_path(raw, path):
    resolved = (raw / CORE / path).resolve()
    if not resolved.is_relative_to(raw):
        raise ValueError(f"source outside the configured raw root: {path}")
    return resolved


def load_frame(raw, name):
    """Read a core image at native resolution using the authors' evaluation masks."""
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
        raise ValueError("expected an image stem from the core imagelist")
    raw = Path(raw).resolve(strict=True)

    if name not in _core_path(raw, "imagelist.txt").read_text().split():
        raise ValueError(f"{name!r} is absent from the core imagelist")

    def image(field, mode):
        with Image.open(_core_path(raw, f"{field}/{name}.png")) as im:
            if im.format != "PNG" or im.mode != mode or im.size != (640, 480):
                raise ValueError(f"unexpected {field} encoding or dimensions for {name}")
            return np.array(im)

    rgb = image("rgb", "RGB").astype(np.float32) / 255
    codes = image("depth", "I;16")
    valid = (codes > 0) & image("mask_invalid", "1") & image("mask_transp", "1")
    fx, fy, cx, cy = map(float, _core_path(raw, f"calib/{name}.txt").read_text().strip().split(","))
    calibration = PinholeIntrinsics(fx, fy, cx - 1, cy - 1)
    row, col = np.indices(codes.shape, dtype=np.float64)
    directions = np.stack(((col - calibration.cx) / fx, (row - calibration.cy) / fy,
                           np.ones_like(row)), axis=-1)
    lengths = np.linalg.norm(directions, axis=-1)
    rays = (directions / lengths[..., None]).astype(np.float32)
    distances = np.full(codes.shape, np.nan, dtype=np.float32)
    distances[valid] = codes[valid] * (50.0 / 65535) * lengths[valid]
    arrays = dict(rgb=rgb, range_m=distances, rays=rays, geometry_valid=valid)
    validate_sample_arrays(**arrays)
    relative = (CORE / "rgb" / f"{name}.png").as_posix()
    metadata = dict(dataset="iBims-1", release="iBims-1 core raw (m1455541)",
                    hierarchy=list((CORE / "rgb").parts), source_id=relative, source_path=relative,
                    intrinsics=asdict(calibration), adapter_version="1",
                    preprocessing=dict(z_m_per_code=50.0 / 65535, source_pixel_origin=1,
                                       validity="positive code AND mask_invalid AND mask_transp"))
    return metadata, arrays


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "image", nargs="*",
        help="explicit core imagelist stems, e.g. corridor_01 (or use --all)",
    )
    parser.add_argument("--all", action="store_true", help="process every stem in the core imagelist")
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--expected-mount")
    parser.add_argument("--expected-source")
    parser.add_argument("--expected-mount-root", default="/")
    args = parser.parse_args()
    if not args.check_only and not (args.expected_mount and args.expected_source):
        parser.error("publication requires --expected-mount and --expected-source")
    try:
        from config import dataset_paths

        paths = dataset_paths["iBims-1"]
        if args.all and args.image:
            parser.error("--all cannot be combined with explicit image stems")
        if not args.all and not args.image:
            parser.error("provide one or more image stems, or use --all")
        names = (_core_path(paths["raw"], "imagelist.txt").read_text().split()
                 if args.all else args.image)
        if len(set(names)) != len(names):
            parser.error("image stems must not be repeated")
        for name in names:
            metadata, arrays = load_frame(paths["raw"], name)
            print(f"{name}: {arrays['geometry_valid'].sum()} valid pixels")
            if not args.check_only:
                print(write_sample(paths["std"], raw_roots=[p["raw"] for p in dataset_paths.values()],
                                   expected_mount=args.expected_mount, expected_source=args.expected_source,
                                   expected_mount_root=args.expected_mount_root, metadata=metadata, **arrays))
    except (KeyError, ValueError, OSError, RuntimeError) as exc:
        parser.exit(1, f"iBims-1: {exc}\n")


if __name__ == "__main__":
    main()
