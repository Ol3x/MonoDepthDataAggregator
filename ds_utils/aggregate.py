"""Freeze project processing settings or audit their effect on a frozen selection."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
from zipfile import BadZipFile

from .geometry import PinholeIntrinsics
from .manifest import iter_samples, verify_manifest


def _settings(recipe):
    if (not isinstance(recipe, dict) or set(recipe) != {
        "version", "manifest", "crop", "min_valid_fraction"
    } or type(recipe["version"]) is not int or recipe["version"] != 1):
        raise ValueError("expected a version 1 aggregation recipe")
    crop = recipe["crop"]
    if crop is not None and (
        not isinstance(crop, list) or len(crop) != 4
        or any(type(n) is not int for n in crop)
        or min(crop[:2]) < 0 or min(crop[2:]) < 1
    ):
        raise ValueError("crop must be null or [left, top, positive width, positive height]")
    minimum = recipe["min_valid_fraction"]
    if type(minimum) not in (float, int) or not 0 <= minimum <= 1:
        raise ValueError("min_valid_fraction must lie within [0, 1]")
    return crop, minimum


def iter_project_samples(recipe, roots, *, on_excluded=None):
    """Yield verified, transformed samples meeting the recipe's post-crop coverage."""
    crop, minimum = _settings(recipe)
    for metadata, arrays in iter_samples(recipe["manifest"], roots):
        if "disparity_px" in arrays and not arrays["geometry_valid"].any():
            if on_excluded is not None:
                on_excluded(metadata, 0.0)
            continue
        if crop is not None:
            left, top, width, height = crop
            rows, cols = arrays["geometry_valid"].shape
            if left + width > cols or top + height > rows:
                raise ValueError(f"crop exceeds {cols}x{rows} source {metadata['source_id']!r}")
            arrays = {
                field: values[top:top + height, left:left + width]
                for field, values in arrays.items()
            }
            if "intrinsics" in metadata:
                calibration = PinholeIntrinsics(**metadata["intrinsics"])
                metadata["intrinsics"] = asdict(calibration.cropped(left, top))
        valid_fraction = float(arrays["geometry_valid"].mean())
        if valid_fraction < minimum:
            if on_excluded is not None:
                on_excluded(metadata, valid_fraction)
            continue
        yield metadata, arrays


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    freeze = modes.add_parser("freeze", help="print a recipe containing the frozen manifest")
    freeze.add_argument("manifest", type=Path)
    freeze.add_argument("--crop", type=int, nargs=4, metavar=("LEFT", "TOP", "WIDTH", "HEIGHT"))
    freeze.add_argument("--min-valid-fraction", type=float, default=0)
    audit = modes.add_parser("audit", help="print one JSON decision per candidate sample")
    audit.add_argument("recipe", type=Path)
    args = parser.parse_args()
    try:
        from config import dataset_paths

        roots = {name: paths["std"] for name, paths in dataset_paths.items()}
        if args.mode == "freeze":
            manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
            recipe = dict(version=1, manifest=manifest, crop=args.crop,
                          min_valid_fraction=args.min_valid_fraction)
            _settings(recipe)
            verify_manifest(manifest, roots)
            print(json.dumps(recipe, indent=2, sort_keys=True, allow_nan=False))
            return
        recipe = json.loads(args.recipe.read_text(encoding="utf-8"))

        def report(metadata, fraction, included):
            record = {k: metadata[k] for k in ("dataset", "release", "source_id")}
            print(json.dumps(dict(record, included=included, valid_fraction=fraction)))

        for metadata, arrays in iter_project_samples(
            recipe, roots, on_excluded=lambda m, f: report(m, f, False)
        ):
            report(metadata, float(arrays["geometry_valid"].mean()), True)
    except (BadZipFile, EOFError, KeyError, OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f"Aggregation: {exc}\n")


if __name__ == "__main__":
    main()
