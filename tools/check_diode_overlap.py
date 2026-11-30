"""Compare radial and axial depth hypotheses at RGB matches in two same-scan DIODE crops."""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image


def load_crop(path):
    with Image.open(path) as image:
        rgb = np.array(image.convert("RGB"), dtype=np.float32)
    depth = np.load(path.with_name(path.stem + "_depth.npy"), allow_pickle=False)
    mask = np.load(path.with_name(path.stem + "_depth_mask.npy"), allow_pickle=False)
    if rgb.shape != (768, 1024, 3) or depth.shape != (768, 1024, 1) or mask.shape != rgb.shape[:2]:
        raise ValueError(f"Unexpected crop dimensions at {path}")
    if not np.isin(mask, (0, 1)).all():
        raise ValueError(f"Nonbinary source mask at {path}")
    return rgb, depth[..., 0], mask == 1


def compare(first, second, angle_deg, axis, fx=886.81, fy=927.06):
    """Test a specified single-axis rotation between views sharing a scanner center."""
    rgb_a, depth_a, mask_a = load_crop(first)
    rgb_b, depth_b, mask_b = load_crop(second)
    rows, cols = np.mgrid[8:760:4, 8:1016:4]
    x = (cols - 512) / fx
    y = (rows - 384) / fy
    angle = np.deg2rad(angle_deg)
    # Rotate a ray whose original optical-axis component equals one.
    lateral = x if axis == "yaw" else y
    z = np.cos(angle) - lateral * np.sin(angle)
    rotated = lateral * np.cos(angle) + np.sin(angle)
    if axis == "yaw":
        x = rotated
    else:
        y = rotated
    u = np.rint(512 + fx * x / z).astype(int)
    v = np.rint(384 + fy * y / z).astype(int)
    inside = (z > 0) & (u >= 0) & (v >= 0) & (u < 1024) & (v < 768)
    u, v, rows, cols, z = (field[inside] for field in (u, v, rows, cols, z))
    rgb_difference = np.abs(rgb_a[rows, cols] - rgb_b[v, u]).mean(axis=1)
    valid = mask_a[rows, cols] & mask_b[v, u] & (np.abs(z - 1) > 0.025)
    valid &= (depth_a[rows, cols] > 0) & (depth_b[v, u] > 0)
    if not valid.any():
        raise ValueError("No discriminating valid overlap")
    observed = depth_b[v[valid], u[valid]] / depth_a[rows[valid], cols[valid]]
    return (int(valid.sum()), np.mean(rgb_difference), np.median(abs(observed - 1)),
            np.median(abs(observed / z[valid] - 1)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("axis", choices=("yaw", "pitch"))
    parser.add_argument("angle", type=float, help="signed source-to-target ray rotation in degrees")
    parser.add_argument("--fx", type=float, default=886.81)
    parser.add_argument("--fy", type=float, default=927.06)
    args = parser.parse_args()
    count, rgb, radial, axial = compare(args.first, args.second, args.angle, args.axis, args.fx, args.fy)
    print(f"{count} pixels, RGB MAE={rgb:.2f}/255, median discrepancy: range={radial:.5f}, Z={axial:.5f}")
