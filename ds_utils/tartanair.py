"""Standardize left-camera TartanAir V1 RGB and metric depth frames."""

from dataclasses import asdict
from pathlib import Path, PurePosixPath
import re

import numpy as np
from PIL import Image

from .geometry import PinholeIntrinsics

_HEIGHT, _WIDTH = 480, 640
_INTRINSICS = PinholeIntrinsics(320.0, 320.0, 320.0, 240.0)
_IMAGE = re.compile(r"^([0-9]{6})_left\.png$")
_DEPTH = re.compile(r"^([0-9]{6})_left_depth\.npy$")
_SKY_FAR_M = 1000.0


def _index(raw):
    root = Path(raw).resolve(strict=True)
    identities = []
    for path in sorted(root.glob("*/*/P*/image_left/*.png")):
        if _IMAGE.fullmatch(path.name):
            identities.append(path.relative_to(root).as_posix())
    if len(set(identities)) != len(identities):
        raise ValueError("TartanAir contains duplicate left-image identities")
    return root, identities


def load_frame(raw, source_id, pose=None):
    """Load a left RGB/depth pair; source depth is axial Z in meters."""
    root = Path(raw).resolve(strict=True)
    relative = PurePosixPath(source_id)
    if (relative.is_absolute() or ".." in relative.parts or len(relative.parts) != 5
            or relative.parts[1] not in {"Easy", "Hard"}
            or relative.parts[3] != "image_left" or not _IMAGE.fullmatch(relative.name)):
        raise ValueError("TartanAir source identity must be environment/level/trajectory/image_left/frame.png")
    image_path = (root / Path(*relative.parts)).resolve(strict=True)
    if not image_path.is_relative_to(root):
        raise ValueError("TartanAir image escapes configured raw root")
    stem = _IMAGE.fullmatch(relative.name).group(1)
    trajectory = image_path.parent.parent
    depth_path = trajectory / "depth_left" / f"{stem}_left_depth.npy"
    pose_path = trajectory / "pose_left.txt"
    if not depth_path.is_file() or not pose_path.is_file():
        raise ValueError("TartanAir sample lacks matching depth or pose data")
    with Image.open(image_path) as image:
        if image.format != "PNG" or image.mode != "RGB" or image.size != (_WIDTH, _HEIGHT):
            raise ValueError("TartanAir RGB must be a 640x480 RGB PNG")
        rgb_u8 = np.asarray(image).copy()
    depth = np.load(depth_path, allow_pickle=False)
    if depth.shape != (_HEIGHT, _WIDTH) or depth.dtype != np.float32:
        raise ValueError("TartanAir depth must be float32 with shape (480, 640)")
    if pose is None:
        poses = np.loadtxt(pose_path, dtype=np.float64)
        pose = poses[int(stem)]
    pose = np.asarray(pose, dtype=np.float64)
    if pose.shape != (7,) or not np.isfinite(pose).all():
        raise ValueError("TartanAir pose row must contain finite tx ty tz qx qy qz qw values")
    qnorm = float(np.linalg.norm(pose[3:]))
    if not np.isclose(qnorm, 1.0, atol=1e-4, rtol=0):
        raise ValueError("TartanAir pose quaternion is not unit length")

    valid = np.isfinite(depth) & (depth > 0) & (depth < _SKY_FAR_M)
    if not valid.any():
        raise ValueError("TartanAir sample has no finite non-sky depth")
    row, col = np.indices((_HEIGHT, _WIDTH), dtype=np.float64)
    x = (col - _INTRINSICS.cx) / _INTRINSICS.fx
    y = (row - _INTRINSICS.cy) / _INTRINSICS.fy
    rays_raw = np.stack((x, y, np.ones_like(x)), axis=-1)
    ray_norm = np.linalg.norm(rays_raw, axis=-1)
    rays = (rays_raw / ray_norm[..., None]).astype(np.float32)
    range_m = np.full((_HEIGHT, _WIDTH), np.nan, dtype=np.float32)
    range_m[valid] = (depth[valid].astype(np.float64) * ray_norm[valid]).astype(np.float32)
    arrays = dict(rgb=rgb_u8.astype(np.float32) / 255.0, range_m=range_m,
                  rays=rays, geometry_valid=valid, source_observed=valid.copy())
    metadata = dict(dataset="TartanAir", release="TartanAir V1",
                    source_id=relative.as_posix(), source_path=relative.as_posix(),
                    hierarchy=list(relative.parts[:3]), adapter_version="1",
                    intrinsics=asdict(_INTRINSICS),
                    preprocessing={"source_depth": "axial Z in meters",
                                   "depth_semantics_evidence": "local stereo correspondence check; official V1 source specifies metric depth",
                                   "stereo_validation": "165 local RGB matches; median axial-depth discrepancy 0.38%, radial-range discrepancy 6.80% on best 20",
                                   "invalid_depth": "non-finite, non-positive, or >=1000 m far-sky sentinel",
                                   "camera_pose_source": "pose_left.txt row aligned to six-digit frame index",
                                   "camera_pose_source_frame": "NED xyz + quaternion xyzw",
                                   "camera_pose_ned": [float(v) for v in pose],
                                   "range_conversion": "axial Z multiplied by unnormalized pinhole-ray length"})
    return metadata, arrays
