"""Standardize one DIODE crop using the locally cross-validated camera model."""

from dataclasses import asdict
from functools import lru_cache
from pathlib import Path, PurePosixPath

import numpy as np
from PIL import Image

from .geometry import PinholeIntrinsics

_HEIGHT, _WIDTH = 768, 1024
# RGB corner correspondences across independent train/validation scans support
# this local extraction's approximately square-pixel 1332 px projection.
_INTRINSICS = PinholeIntrinsics(1332.0, 1332.0, 512.0, 384.0)


@lru_cache(maxsize=1)
def _ray_grid():
    """Cache the fixed DIODE camera grid shared by every crop."""
    row, col = np.indices((_HEIGHT, _WIDTH), dtype=np.float64)
    x = (col - _INTRINSICS.cx) / _INTRINSICS.fx
    y = (row - _INTRINSICS.cy) / _INTRINSICS.fy
    rays_raw = np.stack((x, y, np.ones_like(x)), axis=-1)
    ray_norm = np.linalg.norm(rays_raw, axis=-1)
    rays = (rays_raw / ray_norm[..., None]).astype(np.float32)
    rays.setflags(write=False)
    ray_norm.setflags(write=False)
    return rays, ray_norm


def _index(raw):
    root = Path(raw).resolve(strict=True)
    samples = []
    for image_path in sorted(root.glob("*/*/*/*/*/*.png")):
        stem = image_path.stem
        depth_path = image_path.with_name(stem + "_depth.npy")
        mask_path = image_path.with_name(stem + "_depth_mask.npy")
        if depth_path.is_file() and mask_path.is_file():
            relative = image_path.relative_to(root).as_posix()
            samples.append(relative)
    return root, samples


def load_frame(raw, source_id):
    """Convert a DIODE axial depth map into canonical Euclidean range."""
    root = Path(raw).resolve(strict=True)
    relative = PurePosixPath(source_id)
    if relative.is_absolute() or ".." in relative.parts or relative.suffix.lower() != ".png":
        raise ValueError("DIODE source identity must be a normalized relative PNG path")
    image_path = (root / Path(*relative.parts)).resolve(strict=True)
    if not image_path.is_relative_to(root):
        raise ValueError("DIODE image escapes configured raw root")
    depth_path = image_path.with_name(image_path.stem + "_depth.npy")
    mask_path = image_path.with_name(image_path.stem + "_depth_mask.npy")
    with Image.open(image_path) as image:
        if image.format != "PNG" or image.mode != "RGB":
            raise ValueError("DIODE RGB source must be an RGB PNG")
        rgb_u8 = np.asarray(image).copy()
    depth = np.load(depth_path, allow_pickle=False)
    mask = np.load(mask_path, allow_pickle=False)
    depth = np.asarray(depth)
    if depth.shape == (_HEIGHT, _WIDTH, 1):
        depth = depth[..., 0]
    if depth.shape != (_HEIGHT, _WIDTH) or depth.dtype.kind != "f":
        raise ValueError("DIODE depth must be floating point with shape (768, 1024[, 1])")
    if mask.shape == (_HEIGHT, _WIDTH, 1):
        mask = mask[..., 0]
    if mask.shape != (_HEIGHT, _WIDTH) or not np.isin(mask, (0, 1)).all():
        raise ValueError("DIODE depth mask must be binary with shape (768, 1024[, 1])")
    if rgb_u8.shape != (_HEIGHT, _WIDTH, 3):
        raise ValueError("DIODE RGB must have shape (768, 1024, 3)")
    valid = (mask == 1) & np.isfinite(depth) & (depth > 0)
    if not valid.any():
        raise ValueError("DIODE crop contains no valid positive depth returns")

    rays, ray_norm = _ray_grid()
    # Independent matched-corner comparisons favor axial depth over range for
    # the documented pairs; convert Z to Euclidean distance along each ray.
    range_m = np.full((_HEIGHT, _WIDTH), np.nan, dtype=np.float32)
    range_m[valid] = (depth[valid].astype(np.float64) * ray_norm[valid]).astype(np.float32)
    arrays = dict(rgb=rgb_u8.astype(np.float32) / 255.0, range_m=range_m,
                  rays=rays, geometry_valid=valid, source_observed=valid.copy())

    parts = relative.parts
    if len(parts) != 6 or parts[0] not in {"train", "val", "test"}:
        raise ValueError("unexpected DIODE hierarchy; expected split/domain/scene/scan/image")
    metadata = dict(dataset="DIODE", release="DIODE local depth release",
                    source_id=relative.as_posix(), source_path=relative.as_posix(),
                    hierarchy=list(parts[:-1]), adapter_version="1",
                    intrinsics=asdict(_INTRINSICS),
                    preprocessing={"depth_quantity": "axial Z (supported by sampled cross-view ratios)",
                                   "depth_unit": "meters (DIODE FARO metric depth)",
                                   "depth_validity": "source mask == 1 and finite positive depth",
                                   "camera_model": "central zero-skew pinhole",
                                   "focal_length_evidence": "1332 px from local RGB correspondence transfer checks",
                                   "official_intrinsics_note": "886.81/927.06 px; conflicts with local RGB correspondence measurements",
                                   "pixel_center": "integer coordinates; principal point (512,384)"})
    return metadata, arrays
