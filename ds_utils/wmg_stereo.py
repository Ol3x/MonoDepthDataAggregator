"""Standardize the released left-camera geometry from WMGStereo."""

import argparse
from pathlib import Path
import random
import re

import numpy as np
from PIL import Image

from .sample import validate_sample_arrays
from .storage import StoragePreflightError, preflight_output
from .writer import SampleWriteError, write_sample


_IMAGE_NAME = re.compile(r"^Image_(.+)_0\.png$")
_CATEGORIES = ("Flying", "Indoor", "Nature")
_BASELINE_MAX_M = 0.501


def _read_camera(path: Path) -> tuple[np.ndarray, np.ndarray, tuple[int, int]]:
    with np.load(path, allow_pickle=False) as archive:
        if not {"K", "T", "HW"} <= set(archive.files):
            raise ValueError(f"Camera file lacks K, T or HW: {path}")
        matrix = np.asarray(archive["K"], dtype=np.float64)
        transform = np.asarray(archive["T"], dtype=np.float64)
        dimensions = np.asarray(archive["HW"])
    if dimensions.shape != (2,) or not np.issubdtype(dimensions.dtype, np.integer):
        raise ValueError(f"Camera HW must contain integer height and width: {path}")
    return matrix, transform, (int(dimensions[0]), int(dimensions[1]))


def _camera_model(
    left_k: np.ndarray,
    right_k: np.ndarray,
    left_t: np.ndarray,
    right_t: np.ndarray,
    image_shape: tuple[int, int],
    left_shape: tuple[int, int],
    right_shape: tuple[int, int],
) -> tuple[float, float, float, float, float]:
    if left_shape != image_shape or right_shape != image_shape:
        raise ValueError("Both cameras' published HW must match the image grid")
    if left_k.shape != (3, 3) or right_k.shape != (3, 3):
        raise ValueError("Camera intrinsics must be 3 by 3")
    if not np.isfinite(left_k).all() or not np.isfinite(right_k).all():
        raise ValueError("Camera intrinsics must be finite")
    if not np.allclose(left_k, right_k, rtol=0, atol=1e-9):
        raise ValueError("WMGStereo stereo cameras must have matching intrinsics")
    if not np.allclose(left_k[2], (0, 0, 1), rtol=0, atol=1e-9) or not np.isclose(
        left_k[0, 1], 0, rtol=0, atol=1e-9
    ):
        raise ValueError("Expected the released zero-skew pinhole camera model")
    fx, fy, cx, cy = (float(left_k[0, 0]), float(left_k[1, 1]),
                      float(left_k[0, 2]), float(left_k[1, 2]))
    if not np.isfinite((fx, fy, cx, cy)).all() or fx <= 0 or fy <= 0:
        raise ValueError("Camera focal lengths and principal point must be finite")

    if left_t.shape != (4, 4) or right_t.shape != (4, 4):
        raise ValueError("Camera poses must be 4 by 4")
    if not np.isfinite(left_t).all() or not np.isfinite(right_t).all():
        raise ValueError("Camera poses must be finite")
    if not np.allclose(left_t[3], (0, 0, 0, 1), rtol=0, atol=1e-7) or not np.allclose(
        right_t[3], (0, 0, 0, 1), rtol=0, atol=1e-7
    ):
        raise ValueError("Camera poses must be homogeneous transforms")
    left_r, right_r = left_t[:3, :3], right_t[:3, :3]
    for rotation in (left_r, right_r):
        if (
            not np.allclose(rotation.T @ rotation, np.eye(3), rtol=0, atol=1e-5)
            or not np.isclose(np.linalg.det(rotation), 1, rtol=0, atol=1e-5)
        ):
            raise ValueError("Camera poses must contain proper rotations")
    if not np.allclose(left_r, right_r, rtol=0, atol=1e-6):
        raise ValueError("The released stereo pair must be parallel and rectified")

    baseline_camera = left_r.T @ (right_t[:3, 3] - left_t[:3, 3])
    baseline = float(np.linalg.norm(baseline_camera))
    off_axis = float(np.linalg.norm(baseline_camera[1:]))
    # The paper reports category-specific sampling intervals, but the released
    # camera files contain calibrated 31 mm Indoor baselines. Accept positive
    # measured baselines and record the paper/release discrepancy in the docs.
    if not np.isfinite(baseline) or not 1e-4 <= baseline <= _BASELINE_MAX_M:
        raise ValueError(f"Stereo baseline is outside the released meter range: {baseline}")
    if off_axis > max(1e-5, baseline * 1e-4) or baseline_camera[0] <= 0:
        raise ValueError("Expected camera 1 to be camera 0's right neighbor on the X axis")
    return fx, fy, cx, cy, baseline


def _standardize_arrays(
    rgb_u8: np.ndarray,
    disparity: np.ndarray,
    sky_mask: np.ndarray,
    left_k: np.ndarray,
    right_k: np.ndarray,
    left_t: np.ndarray,
    right_t: np.ndarray,
    left_shape: tuple[int, int],
    right_shape: tuple[int, int],
) -> tuple[dict[str, np.ndarray], dict[str, float]]:
    """Convert rectified left disparity to central-camera metric range."""
    if (
        not isinstance(rgb_u8, np.ndarray)
        or rgb_u8.dtype != np.uint8
        or rgb_u8.ndim != 3
        or rgb_u8.shape[2] != 3
    ):
        raise ValueError("RGB must be a uint8 H by W by 3 array")
    height, width = rgb_u8.shape[:2]
    if disparity.shape != (height, width) or not np.issubdtype(disparity.dtype, np.number):
        raise ValueError("Disparity must be a numeric array on the RGB grid")
    if sky_mask.shape != (height, width) or sky_mask.dtype != np.uint8:
        raise ValueError("Sky mask must be an 8-bit single-channel array on the RGB grid")
    if not np.isin(sky_mask, (0, 255)).all():
        raise ValueError("Sky mask values must be 0 (non-sky) or 255 (sky)")

    fx, fy, cx, cy, baseline = _camera_model(
        left_k, right_k, left_t, right_t, (height, width), left_shape, right_shape
    )
    disp = disparity.astype(np.float64, copy=False)
    rows, cols = np.indices((height, width), dtype=np.float64)
    ray_x = (cols - cx) / fx
    ray_y = (rows - cy) / fy
    rays64 = np.stack((ray_x, ray_y, np.ones_like(ray_x)), axis=-1)
    rays64 /= np.linalg.norm(rays64, axis=-1, keepdims=True)

    valid = (sky_mask == 0) & np.isfinite(disp) & (disp > 0)
    axial_z = np.full((height, width), np.nan, dtype=np.float64)
    axial_z[valid] = fx * baseline / disp[valid]
    ranges64 = axial_z / rays64[..., 2]
    valid &= np.isfinite(ranges64) & (ranges64 > 0)
    range_m = np.full((height, width), np.nan, dtype=np.float32)
    range_m[valid] = ranges64[valid].astype(np.float32)

    arrays = dict(
        rgb=rgb_u8.astype(np.float32) / np.float32(255),
        range_m=range_m,
        rays=rays64.astype(np.float32),
        geometry_valid=valid.astype(bool),
    )
    validate_sample_arrays(**arrays)
    intrinsics = {"fx": fx, "fy": fy, "cx": cx, "cy": cy}
    return arrays, {**intrinsics, "baseline_m": baseline}


def load_frame(raw_root: Path, image_path: Path) -> tuple[dict, dict[str, np.ndarray]]:
    """Load a left RGB frame and return v1 metadata and canonical arrays."""
    raw = Path(raw_root).resolve(strict=True)
    source = Path(image_path)
    if not source.is_absolute():
        source = raw / source
    source = source.resolve(strict=True)
    if not source.is_relative_to(raw):
        raise ValueError("WMGStereo image escapes the configured raw root")
    if source.parent.name != "camera_0" or source.parent.parent.name != "Image":
        raise ValueError("Expected an Image/camera_0 left-camera source file")
    match = _IMAGE_NAME.fullmatch(source.name)
    if match is None:
        raise ValueError(f"Unexpected WMGStereo image name: {source.name}")
    frame_key = match.group(1)
    frames = source.parents[2]

    left_k, left_t, left_shape = _read_camera(
        frames / "camview" / "camera_0" / f"camview_{frame_key}_0.npz"
    )
    right_k, right_t, right_shape = _read_camera(
        frames / "camview" / "camera_1" / f"camview_{frame_key}_1.npz"
    )
    disparity_path = frames / "disparity" / "camera_0" / f"disparity_{frame_key}_0.npy"
    sky_path = frames / "sky_mask" / "camera_0" / f"skymask_{frame_key}_0.png"
    disparity = np.load(disparity_path, allow_pickle=False)
    with Image.open(sky_path) as image:
        sky_mask = np.asarray(image)
    with Image.open(source) as image:
        rgb_u8 = np.asarray(image.convert("RGB"))

    arrays, values = _standardize_arrays(
        rgb_u8, disparity, sky_mask, left_k, right_k, left_t, right_t,
        left_shape, right_shape,
    )
    relative = source.relative_to(raw).as_posix()
    parts = source.relative_to(raw).parts
    frames_index = parts.index("frames")
    hierarchy = list(parts[:frames_index])
    metadata = dict(
        dataset="WMGStereo",
        release="WMGStereo-150k",
        source_id=relative,
        source_path=relative,
        hierarchy=hierarchy,
        adapter_version="1",
        intrinsics={key: values[key] for key in ("fx", "fy", "cx", "cy")},
        preprocessing={
            "camera_model": "rectified parallel pinhole stereo",
            "pixel_coordinates": "integer indices are pixel centers",
            "depth_quantity": "axial Z reconstructed from left disparity",
            "depth_equation": "Z_m = fx_px * baseline_m / disparity_px",
            "metric_baseline_m": values["baseline_m"],
            "geometry_valid": "non-sky, finite positive left disparity, and finite positive reconstructed range",
            "source_fields": {
                "rgb": relative,
                "disparity": disparity_path.relative_to(raw).as_posix(),
                "sky_mask": sky_path.relative_to(raw).as_posix(),
                "left_camera": (frames / "camview" / "camera_0" / f"camview_{frame_key}_0.npz").relative_to(raw).as_posix(),
                "right_camera": (frames / "camview" / "camera_1" / f"camview_{frame_key}_1.npz").relative_to(raw).as_posix(),
            },
            "stereo_matchability_mask": "released valid_*.png is a right-view correspondence mask; not used to invalidate left-view rendered geometry",
        },
    )
    return metadata, arrays


def _image_paths(raw: Path, categories: tuple[str, ...]) -> dict[str, list[Path]]:
    paths = {}
    for category in categories:
        root = raw / category
        if not root.is_dir():
            raise ValueError(f"Missing WMGStereo category directory: {root}")
        # The release is organized category/subset/seed-range/scene/frames.
        # Walk only scene directories and retain one relative path per frame.
        images = []
        for subset in sorted(path for path in root.iterdir() if path.is_dir()):
            for seed_group in sorted(path for path in subset.iterdir() if path.is_dir()):
                for scene in sorted(path for path in seed_group.iterdir() if path.is_dir()):
                    camera_dir = scene / "frames" / "Image" / "camera_0"
                    if camera_dir.is_dir():
                        images.extend(camera_dir.glob("Image_*.png"))
        paths[category] = sorted(path for path in images if _IMAGE_NAME.fullmatch(path.name))
    return paths


def _prepare_output(
    destination: Path, raw_roots: tuple[Path, ...], args, estimated_bytes: int
) -> None:
    preflight_output(
        destination,
        raw_roots=raw_roots,
        expected_mount=args.expected_mount,
        expected_source=args.expected_source,
        expected_mount_root=args.expected_mount_root,
        minimum_free_bytes=estimated_bytes,
    )
    destination.mkdir(parents=True, exist_ok=True)
    preflight_output(
        destination,
        raw_roots=raw_roots,
        expected_mount=args.expected_mount,
        expected_source=args.expected_source,
        expected_mount_root=args.expected_mount_root,
        minimum_free_bytes=estimated_bytes,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--category", choices=_CATEGORIES, action="append",
                        help="category to include; repeat to select multiple (default: all)")
    parser.add_argument("--limit-per-category", type=int,
                        help="deterministically sample at most this many frames per category")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--expected-mount")
    parser.add_argument("--expected-source")
    parser.add_argument("--expected-mount-root", default="/")
    parser.add_argument("--check-only", action="store_true", help="validate without publishing")
    parser.add_argument("--preview", action="store_true", help="render the first processed sample")
    args = parser.parse_args()
    if args.limit_per_category is not None and args.limit_per_category < 1:
        parser.error("--limit-per-category must be positive")
    if not args.check_only and not (args.expected_mount and args.expected_source):
        parser.error("publishing requires --expected-mount and --expected-source")

    try:
        from config import dataset_paths
    except (OSError, ImportError, ValueError) as exc:
        parser.exit(1, f"WMGStereo: {exc}\n")
    paths = dataset_paths.get("WMGStereo")
    if paths is None:
        parser.exit(1, "WMGStereo: configure the dataset in config_local.py\n")
    raw_roots = tuple(entry["raw"] for entry in dataset_paths.values())
    raw = paths["raw"].resolve(strict=True)
    categories = tuple(args.category or _CATEGORIES)
    try:
        selections = _image_paths(raw, categories)
        if args.limit_per_category is not None:
            rng = random.Random(args.seed)
            for category in categories:
                rng.shuffle(selections[category])
                selections[category] = selections[category][:args.limit_per_category]
        print("WMGStereo selected image counts: " + ", ".join(
            f"{category}={len(selections[category])}" for category in categories
        ), flush=True)
        if not args.check_only:
            # The released grid is 1280 × 720. Thirty MB per selected frame
            # conservatively exceeds its canonical uncompressed array sizes.
            estimate = max(1_000_000_000, sum(map(len, selections.values())) * 30_000_000)
            print(f"WMGStereo output preflight reserve: {estimate} bytes", flush=True)
            _prepare_output(paths["std"], raw_roots, args, estimate)
        processed = 0
        failures = []
        first_arrays = None
        for category in categories:
            for image_path in selections[category]:
                try:
                    metadata, arrays = load_frame(raw, image_path)
                    if first_arrays is None:
                        first_arrays = arrays
                    if not args.check_only:
                        write_sample(
                            paths["std"], raw_roots=raw_roots,
                            expected_mount=args.expected_mount,
                            expected_source=args.expected_source,
                            expected_mount_root=args.expected_mount_root,
                            metadata=metadata, **arrays,
                        )
                    processed += 1
                    if processed % 25 == 0:
                        print(f"processed {processed}", flush=True)
                except StoragePreflightError as exc:
                    parser.exit(1, f"WMGStereo storage preflight: {exc}\n")
                except (OSError, KeyError, ValueError, SampleWriteError) as exc:
                    failures.append((image_path.relative_to(raw).as_posix(), type(exc).__name__, str(exc)))
                    print(f"skipped {image_path}: {type(exc).__name__}: {exc}", flush=True)
        print(f"WMGStereo complete: processed={processed}, skipped={len(failures)}", flush=True)
        if args.preview and first_arrays is not None:
            from .preview import show_sample

            show_sample(**first_arrays)
        if failures:
            parser.exit(1, f"WMGStereo: {len(failures)} sample(s) could not be processed\n")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"WMGStereo: {exc}\n")


if __name__ == "__main__":
    main()
