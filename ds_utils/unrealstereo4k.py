"""Standardize calibrated UnrealStereo4K-Q left RGB and disparity pairs."""

from pathlib import Path, PurePosixPath
import re

import numpy as np
from PIL import Image

_SCENE = re.compile(r"^[0-9]{5}$")
_IMAGE = re.compile(r"^[0-9]{5}\.jpg$")
_SIZE = (960, 540)
_FULL_INTRINSICS = np.array(((1920.0, 0.0, 1920.0),
                             (0.0, 1920.0, 1080.0),
                             (0.0, 0.0, 1.0)), dtype=np.float64)
_CALIBRATION_SCALE = 0.25


def _read_camera(path):
    lines = Path(path).read_text(encoding="ascii").splitlines()
    if len(lines) != 2:
        raise ValueError(f"Camera calibration must contain K and a 3x4 transform: {path}")
    intrinsics = np.fromstring(lines[0], sep=" ", dtype=np.float64)
    extrinsics = np.fromstring(lines[1], sep=" ", dtype=np.float64)
    if intrinsics.shape != (9,) or extrinsics.shape != (12,):
        raise ValueError(f"Camera calibration has invalid value counts: {path}")
    return intrinsics.reshape(3, 3), extrinsics.reshape(3, 4)


def _stereo_calibration(left_k, left_e, right_k, right_e):
    if (not np.isfinite(left_k).all() or not np.isfinite(right_k).all()
            or not np.allclose(left_k, _FULL_INTRINSICS, atol=1e-5, rtol=0)
            or not np.allclose(right_k, left_k, atol=1e-8, rtol=0)):
        raise ValueError("UnrealStereo4K intrinsics disagree with the released 3840x2160 camera model")
    for transform in (left_e, right_e):
        rotation = transform[:, :3]
        # The source maps between Unreal and optical coordinates, so its basis
        # has determinant -1. Orthogonality still gives the inverse as R.T.
        if (not np.isfinite(transform).all()
                or not np.allclose(rotation @ rotation.T, np.eye(3), atol=2e-5, rtol=0)):
            raise ValueError("UnrealStereo4K extrinsics must contain finite orthogonal transforms")
    left_r, right_r = left_e[:, :3], right_e[:, :3]
    if not np.allclose(left_r, right_r, atol=2e-6, rtol=0):
        raise ValueError("UnrealStereo4K stereo views must have matching rectified orientation")

    # Recover camera centers from the released orthogonal transforms, then
    # confirm that camera 1 lies along +X in camera 0 coordinates. This also
    # establishes the sign needed by Z = fx * baseline / left disparity.
    left_center = -left_r.T @ left_e[:, 3]
    right_center = -right_r.T @ right_e[:, 3]
    baseline_left = left_r @ (right_center - left_center)
    baseline = float(np.linalg.norm(right_center - left_center))
    if (not np.isfinite(baseline) or not 1e-4 <= baseline <= 2.0
            or baseline_left[0] <= 0
            or np.linalg.norm(baseline_left[1:]) > max(2e-5, baseline * 1e-4)
            or not np.isclose(baseline_left[0], baseline, atol=2e-5, rtol=1e-4)):
        raise ValueError(f"UnrealStereo4K baseline must point along positive left-camera X: {baseline_left}")
    return baseline


def _index(raw):
    root = Path(raw).resolve(strict=True)
    identities = []
    for scene in sorted(root.iterdir()):
        if not scene.is_dir() or not _SCENE.fullmatch(scene.name):
            continue
        image_dir = scene / "Image0"
        disparity_dir = scene / "Disp0"
        calibration0_dir = scene / "Extrinsics0"
        calibration1_dir = scene / "Extrinsics1"
        images = {path.name for path in image_dir.iterdir() if _IMAGE.fullmatch(path.name)}
        disparities = {f"{path.stem}.jpg" for path in disparity_dir.glob("*.npy")}
        calibrations0 = {f"{path.stem}.jpg" for path in calibration0_dir.glob("*.txt")}
        calibrations1 = {f"{path.stem}.jpg" for path in calibration1_dir.glob("*.txt")}
        if not images or any(images != group for group in
                             (disparities, calibrations0, calibrations1)):
            raise ValueError(f"UnrealStereo4K scene {scene.name} RGB/disparity/calibration identities differ")
        for name in sorted(images):
            identities.append(f"{scene.name}/Image0/{name}")
    if not identities:
        raise ValueError("UnrealStereo4K contains no left RGB/disparity/calibration pairs")
    return root, identities


def load_frame(raw, source_id):
    """Convert rectified left disparity into calibrated metric range."""
    root = Path(raw).resolve(strict=True)
    relative = PurePosixPath(source_id)
    if (relative.is_absolute() or ".." in relative.parts or len(relative.parts) != 3
            or not _SCENE.fullmatch(relative.parts[0]) or relative.parts[1] != "Image0"
            or not _IMAGE.fullmatch(relative.name)):
        raise ValueError("UnrealStereo4K identity must be scene/Image0/NNNNN.jpg")
    image_path = (root / Path(*relative.parts)).resolve(strict=True)
    if not image_path.is_relative_to(root):
        raise ValueError("UnrealStereo4K image escapes configured raw root")
    scene, stem = relative.parts[0], relative.stem
    disparity_path = root / scene / "Disp0" / f"{stem}.npy"
    calibration0_path = root / scene / "Extrinsics0" / f"{stem}.txt"
    calibration1_path = root / scene / "Extrinsics1" / f"{stem}.txt"
    if not all(path.is_file() for path in (disparity_path, calibration0_path, calibration1_path)):
        raise ValueError("UnrealStereo4K image lacks matching disparity or stereo calibration")

    with Image.open(image_path) as image:
        if image.format != "JPEG" or image.mode != "RGB" or image.size != _SIZE:
            raise ValueError("UnrealStereo4K-Q RGB must be 960x540 JPEG RGB")
        rgb = np.asarray(image).copy()
    disparity = np.load(disparity_path, allow_pickle=False)
    if disparity.shape != (_SIZE[1], _SIZE[0]) or disparity.dtype != np.float32:
        raise ValueError("UnrealStereo4K-Q disparity must be float32 at 960x540")

    left_k, left_e = _read_camera(calibration0_path)
    right_k, right_e = _read_camera(calibration1_path)
    baseline = _stereo_calibration(left_k, left_e, right_k, right_e)
    intrinsics = left_k.copy()
    intrinsics[:2, :] *= _CALIBRATION_SCALE
    fx, fy, cx, cy = (float(intrinsics[0, 0]), float(intrinsics[1, 1]),
                      float(intrinsics[0, 2]), float(intrinsics[1, 2]))

    valid = np.isfinite(disparity) & (disparity > 0)
    if not valid.any():
        raise ValueError("UnrealStereo4K disparity contains no finite positive targets")
    row, col = np.indices(disparity.shape, dtype=np.float64)
    x, y = (col - cx) / fx, (row - cy) / fy
    raw_rays = np.stack((x, y, np.ones_like(x)), axis=-1)
    ray_length = np.linalg.norm(raw_rays, axis=-1)
    rays = (raw_rays / ray_length[..., None]).astype(np.float32)
    axial_z = np.full(disparity.shape, np.nan, dtype=np.float64)
    axial_z[valid] = fx * baseline / disparity[valid].astype(np.float64)
    range_values = axial_z * ray_length
    valid &= np.isfinite(range_values) & (range_values > 0)
    range_m = np.full(disparity.shape, np.nan, dtype=np.float32)
    range_m[valid] = range_values[valid].astype(np.float32)
    disparity_px = np.where(valid, disparity, np.nan).astype(np.float32)
    arrays = dict(rgb=rgb.astype(np.float32) / np.float32(255), range_m=range_m,
                  rays=rays, geometry_valid=valid, source_observed=valid.copy(),
                  disparity_px=disparity_px)
    metadata = dict(
        dataset="UnrealStereo4K", release="UnrealStereo4K-Q",
        source_id=relative.as_posix(), source_path=relative.as_posix(),
        hierarchy=["UnrealStereo4K-Q", scene], adapter_version="2",
        intrinsics={"fx": fx, "fy": fy, "cx": cx, "cy": cy},
        preprocessing={
            "source_target": "left-camera ground-truth disparity converted to metric axial depth",
            "disparity_units": "quarter-resolution pixels",
            "calibration_source": "per-frame local Extrinsics0/Extrinsics1 text sidecars; sidecar provenance is not described by the dataset card",
            "source_intrinsics_full_resolution": left_k.tolist(),
            "baseline_m": baseline,
            "camera0_extrinsics_3x4": left_e.tolist(),
            "camera1_extrinsics_3x4": right_e.tolist(),
            "camera_rays": "central pinhole rays; full-resolution intrinsics scaled by 1/4 for Q image grid",
            "depth_conversion": "axial Z = fx_px * baseline_m / left disparity_px; Euclidean range = axial Z times pinhole ray length",
            "invalid_disparity": "non-finite or non-positive values",
            "source_image": "Image0 left RGB JPEG",
            "source_disparity": "Disp0 float32 NPY aligned with Image0",
            "source_calibration": "matching frame in Extrinsics0 and Extrinsics1",
            "source_split": "scene 00008 is the out-of-domain test scene; other scene split assignments follow original SMD-Nets filenames",
        },
    )
    return metadata, arrays
