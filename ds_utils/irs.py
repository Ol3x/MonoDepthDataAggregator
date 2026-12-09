"""Standardize left-view metric depth from the IRS stereo dataset."""

from pathlib import Path, PurePosixPath
import re

import numpy as np
from PIL import Image

from .geometry import PinholeIntrinsics


_HEIGHT, _WIDTH = 540, 960
_BASELINE_M = 0.1
_INTRINSICS = PinholeIntrinsics(480.0, 480.0, 480.0, 270.0)
_LEFT_IMAGE = re.compile(r"^l_([0-9]{5})\.png$")


def _index(raw):
    root = Path(raw).resolve(strict=True)
    names = sorted(
        path.relative_to(root).as_posix()
        for path in root.rglob("l_*.png")
        if _LEFT_IMAGE.fullmatch(path.name)
    )
    if len(set(names)) != len(names):
        raise ValueError("IRS contains duplicate left-image identities")
    return root, names


def _read_exr(path):
    import OpenEXR

    exr = OpenEXR.File(str(path))
    channels = exr.channels()
    if "G" not in channels:
        raise ValueError("IRS disparity EXR must contain the G channel")
    values = np.asarray(channels["G"].pixels)
    if values.shape != (_HEIGHT, _WIDTH) or values.dtype != np.float32:
        raise ValueError("IRS disparity must be float32 at 960x540")
    return values


def load_frame(raw, source_id):
    """Convert pixel disparity to axial depth using IRS camera calibration."""
    root = Path(raw).resolve(strict=True)
    relative = PurePosixPath(source_id)
    if (relative.is_absolute() or ".." in relative.parts or len(relative.parts) < 3
            or not _LEFT_IMAGE.fullmatch(relative.name)):
        raise ValueError("IRS source identity must name a left PNG within a sequence")
    image_path = (root / Path(*relative.parts)).resolve(strict=True)
    if not image_path.is_relative_to(root):
        raise ValueError("IRS image escapes configured raw root")
    match = _LEFT_IMAGE.fullmatch(image_path.name)
    stem = match.group(1)
    sequence = image_path.parent
    disparity_path = sequence / f"d_{stem}.exr"
    if not disparity_path.is_file():
        raise ValueError("IRS left image lacks its disparity EXR")
    with Image.open(image_path) as image:
        if image.format != "PNG" or image.mode not in {"RGB", "RGBA"} or image.size != (_WIDTH, _HEIGHT):
            raise ValueError("IRS left RGB must be a 960x540 RGB or RGBA PNG")
        rgb_u8 = np.asarray(image).copy()[..., :3]
    disparity_px = _read_exr(disparity_path)
    valid = np.isfinite(disparity_px) & (disparity_px > 0)
    if not valid.any():
        raise ValueError("IRS disparity map contains no positive finite disparity")

    row, col = np.indices((_HEIGHT, _WIDTH), dtype=np.float64)
    x = (col - _INTRINSICS.cx) / _INTRINSICS.fx
    y = (row - _INTRINSICS.cy) / _INTRINSICS.fy
    raw_rays = np.stack((x, y, np.ones_like(x)), axis=-1)
    ray_length = np.linalg.norm(raw_rays, axis=-1)
    axial_z_m = np.full((_HEIGHT, _WIDTH), np.nan, dtype=np.float64)
    axial_z_m[valid] = _INTRINSICS.fx * _BASELINE_M / disparity_px[valid]
    range_m = np.full((_HEIGHT, _WIDTH), np.nan, dtype=np.float32)
    range_m[valid] = (axial_z_m[valid] * ray_length[valid]).astype(np.float32)
    rays = (raw_rays / ray_length[..., None]).astype(np.float32)
    arrays = dict(rgb=rgb_u8.astype(np.float32) / 255.0, range_m=range_m, rays=rays,
                  geometry_valid=valid, source_observed=valid.copy())
    hierarchy = list(relative.parts[:-1])
    metadata = dict(
        dataset="irs", release="IRS",
        source_id=relative.as_posix(), source_path=relative.as_posix(),
        hierarchy=hierarchy, adapter_version="1",
        intrinsics={"fx": 480.0, "fy": 480.0, "cx": 480.0, "cy": 270.0},
        preprocessing={
            "source_depth": "left-image pixel disparity",
            "camera_calibration_source": "official IRS project README: fx=fy=480 px; baseline=0.1 m",
            "range_conversion": "axial Z = fx * baseline / disparity; Euclidean range = Z * pinhole-ray length",
            "invalid_disparity": "non-finite or non-positive values",
        },
    )
    return metadata, arrays
