"""Measure iBims-1 point-to-plane residuals against the released annotations."""

import argparse
import json

import numpy as np
from PIL import Image

from .ibims import _core_path, load_frame


def measure(raw, name):
    raw = raw.resolve(strict=True)
    _, arrays = load_frame(raw, name)
    points = arrays["rays"] * arrays["range_m"][..., None]
    valid = arrays["geometry_valid"]
    report = dict(image=name, valid_pixels=int(valid.sum()), planes=[], issues=[])
    for kind in ("floor", "wall", "table"):
        mask = _core_path(raw, f"mask_{kind}/{name}.png")
        params = _core_path(raw, f"mask_{kind}/{name}.txt")
        if not mask.exists():
            if params.exists():
                report["issues"].append(f"{kind}: missing mask")
            continue
        with Image.open(mask) as image:
            labels = np.array(image)
        if labels.shape != valid.shape or labels.dtype.kind not in "bui":
            raise ValueError(f"invalid {kind} plane label map")
        ids = set(np.unique(labels).tolist()) - {0}
        if not params.exists():
            if ids:
                report["issues"].append(f"{kind}: missing equations for {sorted(ids)}")
            continue
        equations = np.loadtxt(params, delimiter=",", ndmin=2)
        if equations.shape[1] != 7 or not np.isfinite(equations).all():
            raise ValueError(f"invalid {kind} plane parameters")
        if ids != set(range(1, len(equations) + 1)):
            report["issues"].append(f"{kind}: labels {sorted(ids)} for {len(equations)} equations")
        for index, (a, b, c, d, *_) in enumerate(equations, start=1):
            norm = np.linalg.norm([a, b, c])
            if norm == 0:
                raise ValueError(f"{kind} plane {index} has zero normal")
            xyz = points[(labels == index) & valid]
            if not len(xyz):
                report["issues"].append(f"{kind} plane {index}: no valid points")
                continue
            distances = np.abs(a * xyz[:, 0] + b * xyz[:, 2] - c * xyz[:, 1] + d) / norm
            median, p95 = np.percentile(distances, [50, 95]) * 1000
            report["planes"].append(dict(kind=kind, label=index, pixels=len(xyz),
                                         median_mm=float(median), p95_mm=float(p95)))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", nargs="*", help="explicit stems or the entire core list if omitted")
    args = parser.parse_args()
    from config import dataset_paths

    raw = dataset_paths["iBims-1"]["raw"].resolve(strict=True)
    images = args.images or _core_path(raw, "imagelist.txt").read_text().split()
    failed = False
    for name in images:
        try:
            report = measure(raw, name)
        except (OSError, ValueError) as exc:
            report = dict(image=name, issues=[str(exc)])
        print(json.dumps(report, allow_nan=False))
        failed |= bool(report["issues"])
    if failed:
        parser.exit(1, "Some images have annotation or input issues. See JSON records.\n")


if __name__ == "__main__":
    main()
