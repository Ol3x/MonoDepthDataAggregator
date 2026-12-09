"""Standardize perspective RGB-D frames from Structured3D."""

from dataclasses import asdict
from pathlib import Path, PurePosixPath

import numpy as np
from PIL import Image



def _index(raw):
    root = Path(raw).resolve(strict=True)
    names = sorted(
        path.relative_to(root).as_posix()
        for path in root.glob("*/Structured3D/scene_*/2D_rendering/*/perspective/full/*/rgb_rawlight.png")
    )
    if len(set(names)) != len(names):
        raise ValueError("Structured3D contains duplicate perspective image identities")
    return root, names


def load_frame(raw, source_id):
    """Load metric axial depth and derive calibrated central-camera unit rays."""
    root = Path(raw).resolve(strict=True)
    relative = PurePosixPath(source_id)
    if (relative.is_absolute() or ".." in relative.parts or len(relative.parts) != 9
            or relative.parts[1] != "Structured3D" or not relative.parts[2].startswith("scene_")
            or relative.parts[3] != "2D_rendering" or relative.parts[5:7] != ("perspective", "full")
            or relative.parts[-1] != "rgb_rawlight.png"):
        raise ValueError("Structured3D identity is not a perspective/full RGB sample")
    image_path = (root / Path(*relative.parts)).resolve(strict=True)
    if not image_path.is_relative_to(root):
        raise ValueError("Structured3D image escapes configured raw root")
    frame_dir = image_path.parent
    depth_path = frame_dir / "depth.png"
    pose_path = frame_dir / "camera_pose.txt"
    if not depth_path.is_file() or not pose_path.is_file():
        raise ValueError("Structured3D RGB lacks depth or camera pose")
    with Image.open(image_path) as image:
        if image.format != "PNG" or image.mode not in {"RGB", "RGBA"}:
            raise ValueError("Structured3D RGB must be an RGB or RGBA PNG")
        rgb_source = np.asarray(image).copy()
    if rgb_source.shape[:2] != (720, 1280):
        raise ValueError("Structured3D perspective RGB must be 1280x720")
    rgb_u8 = rgb_source[..., :3]
    with Image.open(depth_path) as image:
        if image.format != "PNG" or image.mode not in {"I;16", "I;16B", "I"}:
            raise ValueError("Structured3D depth must be a 16-bit PNG")
        depth_mm = np.asarray(image).copy()
    if depth_mm.shape != (720, 1280) or not np.issubdtype(depth_mm.dtype, np.integer):
        raise ValueError("Structured3D depth must be an integer 1280x720 image")
    pose = np.loadtxt(pose_path, dtype=np.float64)
    if pose.shape != (12,) or not np.isfinite(pose).all() or int(pose[11]) != 1:
        raise ValueError("Structured3D camera pose must contain 12 finite values and trailing 1")
    forward, up = pose[3:6], pose[6:9]
    if not np.isclose(np.linalg.norm(forward), 1.0, atol=1e-3) or not np.isclose(np.linalg.norm(up), 1.0, atol=1e-3):
        raise ValueError("Structured3D camera view and up vectors must be unit length")
    if abs(float(np.dot(forward, up))) > 1e-3 or not (0 < pose[9] < np.pi / 2 and 0 < pose[10] < np.pi / 2):
        raise ValueError("Structured3D camera basis or half-FOV is invalid")

    row, col = np.indices((720, 1280), dtype=np.float64)
    tan_x, tan_y = np.tan(pose[9]), np.tan(pose[10])
    x = ((col + 0.5) / 1280.0 * 2.0 - 1.0) * tan_x
    y = ((row + 0.5) / 720.0 * 2.0 - 1.0) * tan_y
    raw_rays = np.stack((x, y, np.ones_like(x)), axis=-1)
    ray_length = np.linalg.norm(raw_rays, axis=-1)
    valid = depth_mm > 0
    range_m = np.full((720, 1280), np.nan, dtype=np.float32)
    range_m[valid] = (depth_mm[valid].astype(np.float64) * ray_length[valid] / 1000.0).astype(np.float32)
    rays = (raw_rays / ray_length[..., None]).astype(np.float32)
    arrays = dict(rgb=rgb_u8.astype(np.float32) / 255.0, range_m=range_m, rays=rays,
                  geometry_valid=valid, source_observed=valid.copy())
    hierarchy = list(relative.parts[:5])
    metadata = dict(
        dataset="structured3D", release="Structured3D perspective full",
        source_id=relative.as_posix(), source_path=relative.as_posix(), hierarchy=hierarchy,
        adapter_version="1", preprocessing={
                       "camera_location_mm": pose[:3].tolist(),
                       "camera_forward_world": forward.tolist(),
                       "camera_up_world": up.tolist(),
                       "horizontal_half_fov_rad": float(pose[9]),
                       "vertical_half_fov_rad": float(pose[10]),
                       "source_depth": "axial camera Z in millimeters; zero means no reading",
                       "range_conversion": "axial depth multiplied by calibrated pinhole-ray length",
                       "camera_intrinsics": "centered perspective rays from documented horizontal and vertical half-FOV",
                       "depth_geometry_check": "compare rendered depth against perspective layout plane equations"})
    return metadata, arrays
