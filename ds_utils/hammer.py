"""Standardize one MoGe-formatted HAMMER sample with explicit source assumptions."""

from dataclasses import asdict
import json
from pathlib import Path, PurePosixPath

import numpy as np
from PIL import Image

from .geometry import PinholeIntrinsics


def _index(raw: Path):
    root = Path(raw).resolve(strict=True)
    path = root / ".index.txt"
    names = path.read_text().splitlines()
    result = []
    for name in names:
        rel = PurePosixPath(name)
        if rel.is_absolute() or ".." in rel.parts or not rel.parts:
            raise ValueError(f"unsafe HAMMER index entry: {name!r}")
        directory = root.joinpath(*rel.parts)
        if not (directory / "image.jpg").is_file() or not (directory / "depth.png").is_file():
            raise ValueError(f"incomplete HAMMER sample: {name}")
        result.append(name)
    if len(set(result)) != len(result):
        raise ValueError("HAMMER .index.txt contains duplicate identities")
    return root, result


def load_frame(raw, name):
    """Decode MoGe log depth and convert the assumed axial metric Z to range.

    The local representation stores `unit=1`; mapping that multiplier to meters
    and interpreting depth as axial Z remain source-level assumptions.
    """
    root, names = _index(raw)
    if name not in names:
        raise ValueError(f"{name!r} is absent from HAMMER .index.txt")
    base = (root / name).resolve(strict=True)
    if not base.is_relative_to(root):
        raise ValueError("HAMMER sample escapes the configured raw root")
    rgb_path, depth_path = base / "image.jpg", base / "depth.png"
    with Image.open(rgb_path) as image:
        if image.mode != "RGB":
            raise ValueError("HAMMER image.jpg must be RGB")
        rgb_u8 = np.asarray(image).copy()
    with Image.open(depth_path) as image:
        if image.format != "PNG" or image.mode not in ("I;16", "I"):
            raise ValueError("HAMMER depth must be a 16-bit PNG")
        info = dict(image.info)
        codes = np.asarray(image).astype(np.uint16, copy=True)
    if codes.shape != rgb_u8.shape[:2]:
        raise ValueError("HAMMER RGB and depth grids must match")
    try:
        near, far, unit = (float(info[k]) for k in ("near", "far", "unit"))
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("HAMMER depth PNG must declare near, far and unit") from exc
    if not np.isfinite((near, far, unit)).all() or near <= 0 or far <= near or unit <= 0:
        raise ValueError("invalid HAMMER depth PNG metadata")
    valid = (codes > 0) & (codes < 65535)
    z = np.full(codes.shape, np.nan, dtype=np.float64)
    z[valid] = near * np.exp(((codes[valid].astype(np.float64) - 1) / 65533.0) * np.log(far / near)) * unit
    metadata_raw = json.loads((base / "meta.json").read_text())
    matrix = np.asarray(metadata_raw.get("intrinsics"), dtype=np.float64)
    if matrix.shape != (3, 3) or not np.isfinite(matrix).all():
        raise ValueError("HAMMER normalized intrinsics must be a finite 3x3 matrix")
    h, w = codes.shape
    if not np.allclose(matrix[2], (0, 0, 1), atol=1e-8, rtol=0) or not np.allclose(matrix[[0, 1], [1, 0]], 0, atol=1e-8, rtol=0):
        raise ValueError("HAMMER intrinsics must be zero-skew pinhole calibration")
    calibration = PinholeIntrinsics(float(matrix[0, 0] * w), float(matrix[1, 1] * h),
                                    float(matrix[0, 2] * w), float(matrix[1, 2] * h))
    row, col = np.indices((h, w), dtype=np.float64)
    ray = np.stack(((col - calibration.cx) / calibration.fx,
                    (row - calibration.cy) / calibration.fy,
                    np.ones((h, w))), axis=-1)
    norm = np.linalg.norm(ray, axis=-1)
    rays = (ray / norm[..., None]).astype(np.float32)
    range_m = np.full(codes.shape, np.nan, dtype=np.float32)
    range_m[valid] = (z[valid] * norm[valid]).astype(np.float32)
    arrays = dict(rgb=rgb_u8.astype(np.float32) / 255, range_m=range_m,
                  rays=rays, geometry_valid=valid, source_observed=valid.copy())
    relative = (PurePosixPath(name) / "image.jpg").as_posix()
    hierarchy = list(PurePosixPath(name).parts)
    metadata = dict(dataset="HAMMER", release="Local MoGe-formatted HAMMER subset",
                    source_id=relative, source_path=relative, hierarchy=hierarchy,
                    adapter_version="1", intrinsics=asdict(calibration),
                    preprocessing={"depth_encoding": "MoGe logarithmic uint16 PNG",
                                   "decode": "near * exp(((code-1)/65533)*ln(far/near)) * unit",
                                   "unit_to_meters": "assumed 1 from local PNG metadata; unverified",
                                   "depth_quantity": "assumed axial Z; unverified",
                                   "invalid_codes": [0, 65535],
                                   "camera_intrinsics": "normalized fx/cx by width, fy/cy by height"})
    return metadata, arrays
