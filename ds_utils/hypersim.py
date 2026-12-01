"""Convert explicitly selected Hypersim frames from one scene and camera."""

import argparse
import csv
from pathlib import Path
import re
from zipfile import BadZipFile

import numpy as np

from .sample import validate_sample_arrays
from .storage import StoragePreflightError
from .writer import SampleWriteError, write_sample


def _read(raw, relative, selection=slice(None)):
    import h5py

    path = (raw / relative).resolve(strict=True)
    if not path.is_relative_to(raw):
        raise ValueError(f"Input escapes the configured Hypersim raw root: {relative}")
    with h5py.File(path, "r") as file:
        dataset = file.get("dataset", getlink=True)
        if not isinstance(dataset, h5py.HardLink):
            raise ValueError(f"Expected a local HDF5 dataset in {relative}")
        data = file["dataset"]
        if data.is_virtual or data.external:
            raise ValueError(f"Expected in-file HDF5 storage in {relative}")
        return data[selection]


def _calibration(path, scene, shape, scale):
    with path.open(newline="", encoding="utf-8-sig") as stream:
        rows = [row for row in csv.DictReader(stream) if row["scene_name"] == scene]
    if len(rows) != 1:
        raise ValueError(f"Expected exactly one calibration row for {scene}")
    row = rows[0]
    try:
        dimensions = tuple(float(row[f"settings_output_img_{axis}"]) for axis in ("height", "width"))
        calibration_scale = float(row["settings_units_info_meters_scale"])
        matrix = np.array([
            [float(row[f"M_cam_from_uv_{i}{j}"]) for j in range(3)] for i in range(3)
        ])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Incomplete or invalid camera parameters for {scene}") from exc
    if dimensions != shape or not np.isclose(calibration_scale, scale, rtol=1e-6, atol=0):
        raise ValueError("Calibration grid or scene scale disagrees with the frame")
    if not np.isfinite(matrix).all() or np.linalg.matrix_rank(matrix) != 3:
        raise ValueError("Calibration must contain a finite, full-rank M_cam_from_uv")
    return matrix


def _calibrated_rays(shape, matrix):
    height, width = shape
    u = 2 * (np.arange(width) + 0.5) / width - 1
    v = 1 - 2 * (np.arange(height) + 0.5) / height
    directions = u[None, :, None] * matrix[:, 0] + v[:, None, None] * matrix[:, 1] + matrix[:, 2]
    directions *= (1, -1, -1)
    return directions / np.linalg.norm(directions, axis=-1, keepdims=True)


def _infer_projective_rays(shape, observed_rays, rendered, *, tolerance=0.002):
    """Infer a per-frame projective ray map, validated on held-out pixels."""
    height, width = shape
    flat_indices = np.flatnonzero(rendered)
    heldout_mask = flat_indices % 5 == 0
    training = flat_indices[~heldout_mask]
    validation = flat_indices[heldout_mask]
    if len(training) < 32 or len(validation) < 8:
        raise ValueError("Not enough rendered pixels to infer calibrated rays")

    training = training[np.linspace(
        0, len(training) - 1, min(20_000, len(training)), dtype=np.int64
    )]

    def coordinates(indices):
        row, col = indices // width, indices % width
        return np.column_stack((
            2 * (col + 0.5) / width - 1,
            1 - 2 * (row + 0.5) / height,
            np.ones(len(indices)),
        ))

    observed = observed_rays.reshape(-1, 3)
    points = coordinates(training)
    directions = observed[training].astype(np.float64)
    equations = np.zeros((2 * len(training), 9), dtype=np.float64)
    equations[0::2, :3] = directions[:, 2, None] * points
    equations[0::2, 6:] = -directions[:, 0, None] * points
    equations[1::2, 3:6] = directions[:, 2, None] * points
    equations[1::2, 6:] = -directions[:, 1, None] * points
    _, singular_values, right = np.linalg.svd(equations, full_matrices=False)
    if singular_values[-2] <= singular_values[0] * 1e-10:
        raise ValueError("Rendered directions do not determine a projective ray map")
    matrix = right[-1].reshape(3, 3)
    if np.linalg.matrix_rank(matrix) != 3:
        raise ValueError("Inferred projective ray map is singular")

    indices = np.arange(height * width)
    predicted = coordinates(indices) @ matrix.T
    lengths = np.linalg.norm(predicted, axis=1)
    if not np.all(np.isfinite(lengths) & (lengths > 0)):
        raise ValueError("Inferred projective ray map has invalid pixel directions")
    predicted /= lengths[:, None]
    observed_rendered = observed[flat_indices].astype(np.float64)
    if np.median(np.sum(predicted[flat_indices] * observed_rendered, axis=1)) < 0:
        matrix = -matrix
        predicted = -predicted

    errors = np.linalg.norm(predicted[flat_indices] - observed_rendered, axis=1)
    validation_errors = np.linalg.norm(
        predicted[validation] - observed[validation].astype(np.float64), axis=1
    )
    maximum_error = float(np.max(errors))
    validation_maximum = float(np.max(validation_errors))
    if maximum_error > tolerance:
        raise ValueError(
            "Inferred projective ray map disagrees with rendered directions "
            f"(maximum vector error {maximum_error:.6g} > {tolerance:g})"
        )

    fit = {
        "method": "projective fit to camera-space directions from rendered world positions",
        "coordinate_domain": "normalized pixel centers u=2*(col+0.5)/W-1, v=1-2*(row+0.5)/H",
        "matrix_framework_axes": matrix.tolist(),
        "training_pixels": int(len(training)),
        "validation_pixels": int(len(validation)),
        "validation_max_vector_error": validation_maximum,
        "all_rendered_max_vector_error": maximum_error,
        "acceptance_limit": tolerance,
    }
    return predicted.reshape(height, width, 3).astype(np.float32), fit


def _standardize(color, world, depth, entities, orientation, center, scale, matrix=None):
    if depth.ndim != 2 or entities.shape != depth.shape or (
        color.shape != (*depth.shape, 3) or world.shape != color.shape
    ):
        raise ValueError("Hypersim RGB, depth, position and entity grids must correspond")
    if (
        center.shape != (3,) or not np.isfinite(center).all()
        or orientation.shape != (3, 3)
        or not np.allclose(orientation.T @ orientation, np.eye(3), atol=1e-5)
        or not np.isclose(np.linalg.det(orientation), 1, atol=1e-5)
        or not np.isfinite(scale) or scale <= 0
    ):
        raise ValueError("Expected a finite camera center, proper rotation and positive scene scale")
    if not np.isfinite(color).all() or np.any((entities < -1) | (entities == 0)):
        raise ValueError("Unsupported HDR values or render entity IDs")

    rendered = entities != -1

    offsets = world[rendered].astype(np.float64) - center
    camera = np.linalg.solve(orientation, offsets.T).T
    camera *= (1, -1, -1)
    lengths = np.linalg.norm(camera, axis=-1)
    if not np.all(np.isfinite(lengths) & (lengths > 0)):
        raise ValueError("World positions cannot establish a ray at every pixel in this frame")
    rays = np.empty(world.shape, dtype=np.float32)
    rays[rendered] = camera / lengths[:, None]
    inferred_fit = None
    if matrix is not None:
        calibrated = _calibrated_rays(depth.shape, matrix)
        agreement = np.linalg.norm(rays[rendered] - calibrated[rendered], axis=-1)
        if not rendered.any() or not np.all(agreement <= 0.002):
            raise ValueError("Calibration could not be verified against rendered directions")
        rays[~rendered] = calibrated[~rendered]
    elif not rendered.all():
        inferred, inferred_fit = _infer_projective_rays(depth.shape, rays, rendered)
        rays[~rendered] = inferred[~rendered]

    measured = depth[rendered]
    if not np.all(np.isfinite(measured) & (measured > 0)):
        raise ValueError("Rendered pixels must have positive finite published range")
    expected = np.linalg.norm(offsets, axis=-1) * scale
    if not np.allclose(measured, expected, rtol=0.002, atol=0.001):
        raise ValueError("Published range disagrees with the world positions, camera center or scene scale")
    range_m = depth.astype(np.float32)
    range_m[~rendered] = np.nan

    brightness = color.reshape(-1, 3).astype(np.float64) @ (0.3, 0.59, 0.11)
    percentile = np.percentile(brightness, 90)
    exposure = 0.8 ** 2.2 / percentile if percentile >= 1e-4 else 0.0
    rgb = np.clip(np.maximum(color.astype(np.float32) * exposure, 0) ** (1 / 2.2), 0, 1)
    arrays = dict(
        rgb=rgb.astype(np.float32),
        range_m=range_m,
        rays=rays,
        geometry_valid=rendered,
    )
    validate_sample_arrays(**arrays)
    return arrays, inferred_fit


def load_frame(
    raw: Path, scene: str, camera: str, frame: int, *, camera_parameters: Path | None = None
) -> tuple[dict, dict]:
    """Read one frame, returning v1 metadata and validated spatial arrays."""
    if not re.fullmatch(r"ai_[0-9]{3}_[0-9]{3}", scene) or not re.fullmatch(
        r"cam_[0-9]{2}", camera
    ) or not 0 <= frame <= 9999:
        raise ValueError("Expected scene ai_NNN_NNN, camera cam_NN and frame 0–9999")
    raw = raw.resolve(strict=True)
    base = Path("evermotion_dataset/scenes") / scene
    detail = base / "_detail"
    trajectory = detail / camera
    images = base / "images"
    stem = f"frame.{frame:04d}"
    source = images / f"scene_{camera}_final_hdf5" / f"{stem}.color.hdf5"
    geometry = images / f"scene_{camera}_geometry_hdf5"
    indices = _read(raw, trajectory / "camera_keyframe_frame_indices.hdf5")
    matches = np.flatnonzero(indices == frame)
    if indices.ndim != 1 or matches.size != 1:
        raise ValueError(f"Expected exactly one camera pose for {stem}")
    index = int(matches[0])
    scene_metadata = (raw / detail / "metadata_scene.csv").resolve(strict=True)
    if not scene_metadata.is_relative_to(raw):
        raise ValueError("Scene metadata escapes the configured Hypersim raw root")
    with scene_metadata.open(newline="", encoding="utf-8-sig") as stream:
        scales = [
            float(row["parameter_value"]) for row in csv.DictReader(stream)
            if row["parameter_name"] == "meters_per_asset_unit"
        ]
    if len(scales) != 1:
        raise ValueError("Expected exactly one meters_per_asset_unit in the scene metadata")

    depth = _read(raw, geometry / f"{stem}.depth_meters.hdf5")
    matrix = None if camera_parameters is None else _calibration(
        camera_parameters, scene, depth.shape, scales[0]
    )
    arrays, inferred_fit = _standardize(
        _read(raw, source),
        _read(raw, geometry / f"{stem}.position.hdf5"),
        depth,
        _read(raw, geometry / f"{stem}.render_entity_id.hdf5"),
        _read(raw, trajectory / "camera_keyframe_orientations.hdf5", index),
        _read(raw, trajectory / "camera_keyframe_positions.hdf5", index),
        scales[0],
        matrix,
    )
    metadata = dict(
        dataset="hypersim",
        release="Hypersim public image release (ICCV 2021)",
        source_id=source.as_posix(),
        source_path=source.as_posix(),
        hierarchy=[scene, camera],
        adapter_version="1",
        preprocessing={
            "meters_per_asset_unit": scales[0],
            "range": "published depth_meters",
            "rays": "world positions and camera pose",
            "color": "HDR tone mapped with Hypersim 90th-percentile operator",
        },
    )
    if matrix is not None and not arrays["geometry_valid"].all():
        metadata["adapter_version"] = "2"
        metadata["preprocessing"]["unrendered_ray_matrix"] = matrix.tolist()
    if inferred_fit is not None:
        metadata["adapter_version"] = "3"
        metadata["preprocessing"]["rays"] = (
            "rendered world-position directions; unrendered directions from a "
            "projective central map validated against rendered directions"
        )
        metadata["preprocessing"]["unrendered_ray_fit"] = inferred_fit
    return metadata, arrays


def _convert_frame(args, frame, paths, raw_roots):
    metadata, arrays = load_frame(
        paths["raw"], args.scene, args.camera, frame,
        camera_parameters=args.camera_parameters,
    )
    valid = arrays["geometry_valid"]
    print(f"{metadata['source_id']}: {valid.shape[1]} × {valid.shape[0]}, "
          f"{np.count_nonzero(valid)}/{valid.size} valid pixels", flush=True)
    if not args.check_only:
        archive = write_sample(
            paths["std"], raw_roots=raw_roots,
            expected_mount=args.expected_mount, expected_source=args.expected_source,
            expected_mount_root=args.expected_mount_root, metadata=metadata, **arrays,
        )
        print(archive, flush=True)
    if args.preview:
        from .preview import read_preview_arrays, show_sample

        show_sample(**(arrays if args.check_only else read_preview_arrays(archive)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene")
    parser.add_argument("camera")
    parser.add_argument(
        "frames", metavar="frame", nargs="+", type=int,
        help="explicit frame numbers in processing order",
    )
    parser.add_argument("--expected-mount")
    parser.add_argument("--expected-source")
    parser.add_argument("--expected-mount-root", default="/")
    parser.add_argument("--check-only", action="store_true", help="validate without writing")
    parser.add_argument("--camera-parameters", type=Path, help="authors' metadata_camera_parameters.csv")
    parser.add_argument("--preview", action="store_true", help="open the RGB, range and cloud viewer")
    args = parser.parse_intermixed_args()
    if any(not 0 <= frame <= 9999 for frame in args.frames):
        parser.error("frame numbers must be between 0 and 9999")
    if len(set(args.frames)) != len(args.frames):
        parser.error("frame numbers must be unique")
    if args.preview and len(args.frames) != 1:
        parser.error("--preview requires exactly one frame")
    if not args.check_only and not (args.expected_mount and args.expected_source):
        parser.error("publishing requires --expected-mount and --expected-source")

    try:
        from config import dataset_paths
    except (OSError, ImportError, ValueError) as exc:
        parser.exit(1, f"Hypersim: {exc}\n")
    paths = dataset_paths.get("hypersim")
    if paths is None:
        parser.exit(1, "Hypersim: configure the hypersim dataset in config_local.py\n")

    raw_roots = tuple(entry["raw"] for entry in dataset_paths.values())
    for frame in args.frames:
        try:
            _convert_frame(args, frame, paths, raw_roots)
        except (
            OSError, KeyError, ValueError, ImportError, BadZipFile, StoragePreflightError,
            SampleWriteError,
        ) as exc:
            parser.exit(1, f"Hypersim: {args.scene}/{args.camera}/{frame:04d}: {exc}\n")


if __name__ == "__main__":
    main()
