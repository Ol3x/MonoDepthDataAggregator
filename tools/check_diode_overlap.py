"""Test a camera or depth hypothesis on two overlapping crops from one DIODE scan."""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image


def load_depth(path):
    depth = np.load(path.with_name(path.stem + "_depth.npy"), allow_pickle=False)
    mask = np.load(path.with_name(path.stem + "_depth_mask.npy"), allow_pickle=False)
    if depth.shape != (768, 1024, 1) or mask.shape != (768, 1024):
        raise ValueError(f"Unexpected crop dimensions at {path}")
    if depth.dtype.kind not in "iuf":
        raise ValueError(f"Expected real numeric depth at {path}, got {depth.dtype}")
    if not np.isin(mask, (0, 1)).all():
        raise ValueError(f"Nonbinary source mask at {path}")
    return depth[..., 0], mask == 1


def load_crop(path):
    with Image.open(path) as image:
        rgb = np.array(image.convert("RGB"), dtype=np.float32)
    if rgb.shape != (768, 1024, 3):
        raise ValueError(f"Unexpected crop dimensions at {path}")
    return rgb, *load_depth(path)


def _project(cols, rows, angle_deg, axis, fx, fy):
    """Project source pixels under the specified DIODE camera hypothesis."""
    if axis not in ("pitch", "yaw"):
        raise ValueError("axis must be pitch or yaw")
    if not np.isfinite([fx, fy, angle_deg]).all() or min(fx, fy) <= 0:
        raise ValueError("Expected finite angle and positive finite focal lengths")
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
    with np.errstate(divide="ignore", invalid="ignore"):
        return 512 + fx * x / z, 384 + fy * y / z, z


def _features(path):
    """One well-localized corner per textured tile, with a normalized intensity patch."""
    with Image.open(path) as image:
        if image.size != (1024, 768):
            raise ValueError(f"Unexpected crop dimensions at {path}")
        gray = np.asarray(image.convert("L"), dtype=np.float32)
    dy, dx = np.gradient(gray)

    def local_sum(field):
        windows = np.lib.stride_tricks.sliding_window_view(field, (5, 5))
        return windows.sum(axis=(-2, -1))

    # Minimum eigenvalue of the gradient structure tensor over a 5x5 neighborhood.
    xx, yy, xy = (local_sum(field) for field in (dx * dx, dy * dy, dx * dy))
    strength = np.pad((xx + yy - np.hypot(xx - yy, 2 * xy)) / 2, 2)
    radius = 7
    coords, descriptors = [], []
    interior = strength[radius:-radius, radius:-radius]
    for row in range(0, interior.shape[0], 32):
        for col in range(0, interior.shape[1], 32):
            tile = interior[row:row + 32, col:col + 32]
            i, j = np.unravel_index(tile.argmax(), tile.shape)
            if tile[i, j] < 100:
                continue
            v, u = radius + row + i, radius + col + j
            patch = gray[v - radius:v + radius + 1, u - radius:u + radius + 1].ravel()
            patch = patch - patch.mean()
            coords.append((u, v))
            descriptors.append(patch / np.linalg.norm(patch))
    if len(coords) < 2:
        raise ValueError(f"Too few textured corners at {path}")
    return np.array(coords), np.array(descriptors)


def rgb_matches(first, second):
    """Match corners using only image intensities, before testing any camera parameters."""
    a, features_a = _features(first)
    b, features_b = _features(second)
    correlations = features_a @ features_b.T
    best_b = correlations.argmax(axis=1)
    best_a = correlations.argmax(axis=0)
    # Require reciprocal, distinctive matches on both sides.
    score = correlations[np.arange(len(a)), best_b]
    runner_a = np.partition(correlations, -2, axis=1)[:, -2]
    runner_b = np.partition(correlations, -2, axis=0)[-2, :]
    keep = ((best_a[best_b] == np.arange(len(a))) & (score >= 0.9)
            & (score - runner_a >= 0.04) & (score - runner_b[best_b] >= 0.04))
    if keep.sum() < 8:
        raise ValueError(f"Insufficient distinctive RGB matches ({keep.sum()}, need at least 8)")
    return a[keep], b[best_b[keep]]


def reprojection_errors(source, target, angle_deg, axis, fx, fy):
    """Pixel errors on the fixed matches. A non-forward projection counts as infinite error."""
    u, v, z = _project(*source.T, angle_deg, axis, fx, fy)
    return np.where(z > 0, np.hypot(u - target[:, 0], v - target[:, 1]), np.inf)


def fit_axis_rotation(source, target, axis):
    """Fit the active focal length and single-axis rotation on fixed RGB matches."""
    if axis not in ("pitch", "yaw"):
        raise ValueError("axis must be pitch or yaw")
    index, center = (0, 512) if axis == "yaw" else (1, 384)
    a = source[:, index] - center
    b = target[:, index] - center
    if np.median(b - a) == 0:
        raise ValueError("No median displacement along the fitted rotation axis")

    # For pure yaw or pitch, the angle in the active plane changes by a constant.
    # The perpendicular focal length cancels from the target pixel prediction.
    best_error = np.inf
    best = None
    endpoint_errors = []
    for focal in range(256, 4097, 4):
        angle = np.degrees(np.median(np.arctan2(b, focal) - np.arctan2(a, focal)))
        errors = reprojection_errors(source, target, angle, axis, focal, focal)
        median = np.median(errors)
        if focal in (256, 4096):
            endpoint_errors.append(median)
        if median < best_error:
            best_error = median
            best = focal, angle, errors
    # The same angle/focal tradeoff can explain correspondences confined to a
    # symmetric pair of columns (or rows) at every focal length. Roundoff must
    # not turn an indistinguishable endpoint into a fitted interior solution.
    if best is None or np.isclose(best_error, min(endpoint_errors), rtol=1e-12, atol=1e-9):
        raise ValueError("Cannot distinguish an interior fit from the focal grid boundary")
    return best


def focals_from_fov(horizontal, vertical):
    """Convert full, symmetric rectilinear FOV angles on the 1024 × 768 DIODE grid."""
    angles = np.array([horizontal, vertical], dtype=np.float64)
    if not ((angles > 0) & (angles < 180)).all():
        raise ValueError("Both field-of-view angles must be between 0 and 180 degrees")
    with np.errstate(over="ignore", divide="ignore"):
        focal = np.array([512, 384]) / np.tan(np.deg2rad(angles) / 2)
    if not np.isfinite(focal).all():
        raise ValueError("Field of view gives an unrepresentable focal length")
    return tuple(focal)


def _unit_bearings(pixels, fx, fy):
    """Rectilinear DIODE hypothesis with principal point (512, 384)."""
    if not np.isfinite([fx, fy]).all() or min(fx, fy) <= 0:
        raise ValueError("Expected positive finite focal lengths")
    xy = (pixels - [512, 384]) / [fx, fy]
    rays = np.column_stack((xy, np.ones(len(xy))))
    return rays / np.linalg.norm(rays, axis=1, keepdims=True)


def _rotation_errors(bearings, target, rotation, fx, fy):
    rotated = bearings @ rotation.T
    with np.errstate(divide="ignore", invalid="ignore"):
        pixels = rotated[:, :2] / rotated[:, 2:] * [fx, fy] + [512, 384]
    return np.where(rotated[:, 2] > 0, np.linalg.norm(pixels - target, axis=1), np.inf)


def fit_rotation_3d(source, target, fx, fy):
    """Estimate a proper source-to-target rotation at fixed intrinsics."""
    a, b = _unit_bearings(source, fx, fy), _unit_bearings(target, fx, fy)
    keep = np.ones(len(a), dtype=bool)
    for _ in range(5):
        covariance = b[keep].T @ a[keep]
        if np.linalg.matrix_rank(covariance) < 2:
            raise ValueError("Distinct bearing directions needed to constrain a rotation")
        u, _, vt = np.linalg.svd(covariance)
        # Reflection is outside the camera rotation model.
        if np.linalg.det(u @ vt) < 0:
            u[:, -1] *= -1
        rotation = u @ vt
        errors = _rotation_errors(a, target, rotation, fx, fy)
        median = np.median(errors)
        if not np.isfinite(median):
            raise ValueError("Too few forward projections to estimate rotation")
        deviation = np.median(abs(errors - median))
        inliers = errors <= max(2, median + 3 * deviation)
        if np.array_equal(inliers, keep):
            break
        keep = inliers
    return rotation, errors


def _report_matches(errors):
    print(f"{len(errors)} RGB matches, median error={np.median(errors):.2f} px, "
          f"within 2 px={np.count_nonzero(errors <= 2)}/{len(errors)}")


def matched_depth_errors(source, target, errors, fx, fy, first_depth, second_depth):
    """Compare range and Z at matched corner centers using a frozen RGB registration."""
    first, first_valid = first_depth
    second, second_valid = second_depth
    u, v = source.T
    x, y = target.T
    a = first[v, u].astype(np.float64)
    b = second[y, x].astype(np.float64)
    valid = ((errors <= 2) & first_valid[v, u] & second_valid[y, x]
             & np.isfinite(a) & np.isfinite(b) & (a > 0) & (b > 0))
    # At a common scanner center the range cancels in Z_target / Z_source.
    axial_ratio = _unit_bearings(target, fx, fy)[:, 2] / _unit_bearings(source, fx, fy)[:, 2]
    keep = valid & (np.abs(axial_ratio - 1) > 0.025)
    if not keep.any():
        raise ValueError(f"No discriminating matched depths ({valid.sum()} registered and depth-valid)")
    observed = b[keep] / a[keep]
    return int(valid.sum()), np.abs(observed - 1), np.abs(observed / axial_ratio[keep] - 1)


def compare(first, second, angle_deg, axis, fx=886.81, fy=927.06):
    """Test a specified single-axis rotation between views sharing a scanner center."""
    rgb_a, depth_a, mask_a = load_crop(first)
    rgb_b, depth_b, mask_b = load_crop(second)
    rows, cols = np.mgrid[8:760:4, 8:1016:4]
    projected_u, projected_v, z = _project(cols, rows, angle_deg, axis, fx, fy)
    u = np.rint(projected_u)
    v = np.rint(projected_v)
    inside = (z > 0) & (u >= 0) & (v >= 0) & (u < 1024) & (v < 768)
    u, v = u[inside].astype(int), v[inside].astype(int)
    rows, cols, z = rows[inside], cols[inside], z[inside]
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
    parser.add_argument("axis", choices=("yaw", "pitch", "fit-3d"),
                        help="single rotation axis, or fit a 3D rotation with --fx and --fy or --fov-deg")
    parser.add_argument("angle", type=float, nargs="?", help="signed source-to-target ray rotation in degrees")
    parser.add_argument("--fx", type=float, help="horizontal focal length (default 886.81)")
    parser.add_argument("--fy", type=float, help="vertical focal length (default 927.06)")
    parser.add_argument("--fov-deg", type=float, nargs=2, metavar=("HORIZONTAL", "VERTICAL"),
                        help="specify fit-3d intrinsics as full rectilinear fields of view in degrees")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fit-rotation", action="store_true",
                      help="estimate the active focal length and rotation using only RGB matches")
    mode.add_argument("--rgb-matches", action="store_true",
                      help="report pixel reprojection errors on independently matched RGB corners")
    parser.add_argument("--test-pair", nargs=2, type=Path, metavar=("SOURCE", "TARGET"),
                        help="score the frozen fit-3d rotation on another ordered RGB pair")
    parser.add_argument("--compare-depth", action="store_true",
                        help="compare range and axial depth at registered --test-pair RGB corners")
    args = parser.parse_args()
    if args.fov_deg is not None:
        if args.axis != "fit-3d" or args.fx is not None or args.fy is not None:
            parser.error("--fov-deg requires fit-3d and cannot be combined with --fx or --fy")
        try:
            args.fx, args.fy = focals_from_fov(*args.fov_deg)
        except ValueError as exc:
            parser.error(str(exc))
        print(f"FOV hypothesis: fx={args.fx:.3f} px, fy={args.fy:.3f} px")
    if args.compare_depth and (args.axis != "fit-3d" or not args.test_pair):
        parser.error("--compare-depth requires fit-3d and --test-pair")
    if args.axis == "fit-3d":
        if (args.fx is None or args.fy is None or args.angle is not None
                or args.fit_rotation or args.rgb_matches):
            parser.error("fit-3d requires --fx and --fy or --fov-deg and takes no angle or single-axis mode")
        try:
            a, b = rgb_matches(args.first, args.second)
            rotation, errors = fit_rotation_3d(a, b, args.fx, args.fy)
            print("Source-to-target rotation (+X right, +Y down, +Z forward):")
            print(np.array2string(rotation, precision=9))
            print("Fit:", end=" ")
            _report_matches(errors)
            if args.test_pair:
                a, b = rgb_matches(*args.test_pair)
                bearings = _unit_bearings(a, args.fx, args.fy)
                print("Transfer:", end=" ")
                errors = _rotation_errors(bearings, b, rotation, args.fx, args.fy)
                _report_matches(errors)
                if args.compare_depth:
                    valid, radial, axial = matched_depth_errors(
                        a, b, errors, args.fx, args.fy, *(load_depth(path) for path in args.test_pair))
                    print(f"{valid} registered and depth-valid, {len(radial)} with predicted Z change >2.5%, "
                          f"median relative discrepancy: range={np.median(radial):.5f}, Z={np.median(axial):.5f}")
        except (OSError, ValueError) as exc:
            parser.exit(1, f"Overlap check: {exc}\n")
        parser.exit()
    if args.test_pair:
        parser.error("--test-pair requires fit-3d")
    if args.fit_rotation:
        if any(value is not None for value in (args.angle, args.fx, args.fy)):
            parser.error("--fit-rotation takes no angle or focal length")
    elif args.angle is None:
        parser.error("supply a rotation angle or use --fit-rotation")
    fx = 886.81 if args.fx is None else args.fx
    fy = 927.06 if args.fy is None else args.fy
    if args.rgb_matches or args.fit_rotation:
        try:
            a, b = rgb_matches(args.first, args.second)
            if args.fit_rotation:
                focal, angle, errors = fit_axis_rotation(a, b, args.axis)
                label = "fx" if args.axis == "yaw" else "fy"
                print(f"{label}={focal} px, {args.axis}={angle:.6f} deg")
            else:
                errors = reprojection_errors(a, b, args.angle, args.axis, fx, fy)
        except (OSError, ValueError) as exc:
            parser.exit(1, f"RGB registration: {exc}\n")
        _report_matches(errors)
        parser.exit()
    count, rgb, radial, axial = compare(args.first, args.second, args.angle, args.axis, fx, fy)
    print(f"{count} pixels, RGB MAE={rgb:.2f}/255, median discrepancy: range={radial:.5f}, Z={axial:.5f}")
