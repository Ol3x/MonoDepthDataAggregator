"""Standardize explicitly selected frames from the NYU Depth V2 labeled file."""

import argparse
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path, PurePosixPath

import numpy as np

from .geometry import PinholeIntrinsics
from .sample import validate_sample_arrays
from .writer import write_sample


_FILE = "nyu_depth_v2_labeled.mat"
_HEIGHT, _WIDTH = 480, 640
_MAX_DEPTH_M = 10.0
_INTRINSICS = PinholeIntrinsics(
    5.1885790117450188e2, 5.1946961112127485e2,
    3.2558244941119034e2 - 1, 2.5373616633400465e2 - 1,
)
_DEPTH_FX, _DEPTH_FY = 5.8262448167737955e2, 5.8269103270988637e2
_DEPTH_CX, _DEPTH_CY = 3.1304475870804731e2, 2.3844389626620386e2
# These values reproduce camera_params.m's column-major reshape and inverse
# transpose. The source toolbox uses an inverted camera coordinate convention;
# negating its transformed XYZ gives the framework's right/down/forward axes.
_RAW_ROTATION = -np.array([
    .99997798940829263, .0050518419386157446, .0043011152014118693,
    -.0050359919480810989, .99998051861143999, -.0036879781309514218,
    -.0043196624923060242, .0036662365748484798, .99998394948385538,
]).reshape((3, 3), order="F")
_DEPTH_TO_RGB = np.linalg.inv(_RAW_ROTATION.T)
_DEPTH_TO_RGB_TRANSLATION = np.array([
    2.5031875059141302e-2, -2.9342312935846411e-4, 6.6238747008330102e-4,
])
_RGB_TO_DEPTH = _DEPTH_TO_RGB.T
_RGB_TO_DEPTH_TRANSLATION = _RGB_TO_DEPTH @ _DEPTH_TO_RGB_TRANSLATION


def _standardize(rgb: np.ndarray, raw_depth_m: np.ndarray) -> tuple[dict, dict]:
    """Convert aligned RGB and projected depth-camera Z to a central RGB ray grid.

    The authors' toolbox z-buffers depth-camera axial measurements onto rounded
    RGB pixels. For each valid pixel, intersect its calibrated RGB pixel-center
    ray with the corresponding depth-camera-Z plane. This preserves the source
    measurement while expressing it as Euclidean range from the RGB center.
    """
    rgb = np.asarray(rgb)
    raw_depth_m = np.asarray(raw_depth_m)
    if rgb.shape != (_HEIGHT, _WIDTH, 3) or rgb.dtype != np.uint8:
        raise ValueError("images must be uint8 RGB with shape (480, 640, 3)")
    if raw_depth_m.shape != (_HEIGHT, _WIDTH) or raw_depth_m.dtype.kind != "f":
        raise ValueError("rawDepths must be floating point with shape (480, 640)")
    if not np.isfinite(rgb).all():
        raise ValueError("RGB image contains non-finite values")

    row, col = np.indices((_HEIGHT, _WIDTH), dtype=np.float64)
    x = (col - _INTRINSICS.cx) / _INTRINSICS.fx
    y = (row - _INTRINSICS.cy) / _INTRINSICS.fy
    ray = np.stack((x, y, np.ones_like(x)), axis=-1)
    ray_norm = np.linalg.norm(ray, axis=-1)
    rays = (ray / ray_norm[..., None]).astype(np.float32)

    # In the author toolbox, the source depth point p_d and RGB point p_rgb
    # satisfy p_rgb = R p_d + T. For a pixel-center RGB ray p_rgb=lambda*[x,y,1],
    # solve its depth-camera Z component for lambda. The toolbox's frame points
    # backward, so lambda is negative; the framework point is -p_rgb.
    q = np.einsum("ij,...j->...i", _RGB_TO_DEPTH, ray)
    z_offset = float(_RGB_TO_DEPTH_TRANSLATION[2])
    valid = (
        np.isfinite(raw_depth_m)
        & (raw_depth_m > 0)
        & (raw_depth_m < _MAX_DEPTH_M)
    )
    ray_parameter = np.full(raw_depth_m.shape, np.nan, dtype=np.float64)
    ray_parameter[valid] = (
        raw_depth_m[valid] + z_offset
    ) / q[..., 2][valid]
    if np.any(~np.isfinite(ray_parameter[valid])) or np.any(ray_parameter[valid] >= 0):
        raise ValueError("depth-camera calibration did not place valid points in front of RGB")
    range_m = np.full(raw_depth_m.shape, np.nan, dtype=np.float32)
    range_m[valid] = (-ray_parameter[valid] * ray_norm[valid]).astype(np.float32)

    arrays = {
        "rgb": rgb.astype(np.float32) / 255.0,
        "range_m": range_m,
        "rays": rays,
        "geometry_valid": valid,
        "source_observed": valid.copy(),
    }
    validate_sample_arrays(**arrays)
    return arrays, {"intrinsics": asdict(_INTRINSICS)}


def _field(file, name, index):
    import h5py

    dataset = file.get(name, getlink=True)
    if not isinstance(dataset, h5py.HardLink):
        raise ValueError(f"Expected in-file HDF5 dataset {name}")
    data = file[name]
    if data.is_virtual or data.external:
        raise ValueError(f"Expected non-virtual in-file dataset {name}")
    return data[index]


def _text(file, name, index):
    import h5py

    value = file[name][0, index]
    if not isinstance(value, h5py.Reference):
        raise ValueError(f"Expected an HDF5 string reference in {name}")
    raw = np.asarray(file[value][()]).reshape(-1)
    try:
        if raw.dtype.kind == "u" and raw.dtype.itemsize == 2:
            return "".join(chr(int(code)) for code in raw if code != 0)
        return bytes(raw).decode("utf-8").rstrip("\0")
    except (UnicodeDecodeError, TypeError, ValueError) as exc:
        raise ValueError(f"Invalid UTF-8 string in {name} at index {index}") from exc

@contextmanager
def _open_labeled(raw):
    import h5py

    root = Path(raw).resolve(strict=True)
    path = (root / _FILE).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("The configured labeled file must be a regular file below raw")
    with h5py.File(path, "r") as file:
        expected = {
            "images": (1449, 3, _WIDTH, _HEIGHT),
            "rawDepths": (1449, _WIDTH, _HEIGHT),
        }
        for field, shape in expected.items():
            if field not in file or file[field].shape != shape:
                raise ValueError(f"Unexpected {field} shape; expected {shape}")
        for field in ("scenes", "sceneTypes", "rawRgbFilenames", "rawDepthFilenames"):
            if field not in file or file[field].shape != (1, 1449):
                raise ValueError(f"Unexpected {field} layout")
        yield root, path, file


def _load_frame(file, index):
    if type(index) is not int or not 0 <= index < 1449:
        raise ValueError("NYU labeled frame index must be an integer from 0 to 1448")
    rgb = np.asarray(_field(file, "images", index)).transpose(2, 1, 0)
    raw_depth_m = np.asarray(_field(file, "rawDepths", index)).T
    arrays, calibration = _standardize(rgb, raw_depth_m)

    scene = _text(file, "scenes", index)
    scene_type = _text(file, "sceneTypes", index)
    rgb_source = _text(file, "rawRgbFilenames", index)
    depth_source = _text(file, "rawDepthFilenames", index)
    for label, source in (("RGB", rgb_source), ("depth", depth_source)):
        path = PurePosixPath(source)
        if path.is_absolute() or ".." in path.parts or str(path) != source:
            raise ValueError(f"Invalid {label} source path at labeled index {index}")
    source_hierarchy = PurePosixPath(rgb_source).parts[:-1]
    if not source_hierarchy:
        raise ValueError(f"RGB source filename has no scene hierarchy at index {index}")

    metadata = {
        "dataset": "NYU-Depth-V2",
        "release": "NYU Depth V2 labeled (1,449-frame release)",
        "source_id": rgb_source,
        "source_path": _FILE,
        "hierarchy": list(source_hierarchy),
        "adapter_version": "1",
        "preprocessing": {
            "source_index": index,
            "labeled_scene_name": scene,
            "labeled_scene_type": scene_type,
            "rgb_field": "images",
            "depth_field": "rawDepths",
            "depth_source_path": depth_source,
            "depth_quantity": "depth-camera axial depth in meters, projected to RGB grid",
            "range_conversion": "RGB pixel-center ray intersected with calibrated depth-camera Z plane",
            "validity": "finite rawDepths > 0 and < 10 m; source maximum is treated as censored",
            "pixel_origin": "MATLAB 1-based centers converted to array-index centers",
            "camera_calibration": "author toolbox camera_params.m",
            "filled_depth_used": False,
        },
        **calibration,
    }
    return metadata, arrays


def load_frame(raw, index):
    """Load one labeled frame as validated canonical arrays and provenance."""
    with _open_labeled(raw) as (_, _, file):
        return _load_frame(file, index)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", nargs="*", type=int, help="zero-based labeled frame index")
    parser.add_argument("--all", action="store_true", help="process all 1,449 labeled frames")
    parser.add_argument("--check-only", action="store_true", help="validate without publishing")
    parser.add_argument("--expected-mount")
    parser.add_argument("--expected-source")
    parser.add_argument("--expected-mount-root", default="/")
    args = parser.parse_args()
    if args.all and args.index:
        parser.error("--all cannot be combined with explicit indices")
    if not args.all and not args.index:
        parser.error("provide one or more indices, or use --all")
    if len(set(args.index)) != len(args.index):
        parser.error("frame indices must be unique")
    if not args.check_only and not (args.expected_mount and args.expected_source):
        parser.error("publication requires --expected-mount and --expected-source")

    try:
        from config import dataset_paths

        paths = dataset_paths["NYU-Depth-V2"]
        indices = list(range(1449)) if args.all else args.index
        for index in indices:
            if not 0 <= index < 1449:
                raise ValueError("NYU labeled frame index must be from 0 to 1448")
        raw_roots = [entry["raw"] for entry in dataset_paths.values()]
        with _open_labeled(paths["raw"]) as (_, _, file):
            for index in indices:
                metadata, arrays = _load_frame(file, index)
                valid_count = int(arrays["geometry_valid"].sum())
                print(f"{index}: {metadata['source_id']} ({valid_count} valid pixels)")
                if not args.check_only:
                    print(write_sample(
                        paths["std"], raw_roots=raw_roots,
                        expected_mount=args.expected_mount,
                        expected_source=args.expected_source,
                        expected_mount_root=args.expected_mount_root,
                        metadata=metadata, **arrays,
                    ))
    except (ImportError, KeyError, OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"NYU Depth V2: {exc}\n")


if __name__ == "__main__":
    main()
