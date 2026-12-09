"""Standardize Virtual KITTI 2 RGB and calibrated camera-plane depth."""

from functools import lru_cache
from pathlib import Path, PurePosixPath
import re

import numpy as np
from PIL import Image

_SCENE = re.compile(r"^Scene[0-9]{2}$")
_FRAME = re.compile(r"^rgb_([0-9]{5})\.jpg$")
_DEPTH = re.compile(r"^depth_([0-9]{5})\.png$")
_VARIATIONS = {
    "15-deg-left", "15-deg-right", "30-deg-left", "30-deg-right",
    "clone", "fog", "morning", "overcast", "rain", "sunset",
}


@lru_cache(maxsize=64)
def _calibration(path):
    """Read frame/camera indexed intrinsic and extrinsic sidecar tables."""
    root = Path(path)
    intrinsics = {}
    lines = root.joinpath("intrinsic.txt").read_text(encoding="utf-8").splitlines()
    for line in lines[1:]:
        fields = line.split()
        if not fields:
            continue
        if len(fields) != 6:
            raise ValueError(f"Malformed VKITTI2 intrinsic row in {root / 'intrinsic.txt'}")
        frame, camera = int(fields[0]), int(fields[1])
        values = np.asarray([float(value) for value in fields[2:]], dtype=np.float64)
        if not np.isfinite(values).all() or values[0] <= 0 or values[1] <= 0:
            raise ValueError(f"Invalid VKITTI2 intrinsics for frame {frame}, camera {camera}")
        intrinsics[(frame, camera)] = values

    extrinsics = {}
    path_e = root / "extrinsic.txt"
    if path_e.is_file():
        rows = path_e.read_text(encoding="utf-8").splitlines()
        for line in rows[1:]:
            fields = line.split()
            if not fields:
                continue
            if len(fields) != 18:
                raise ValueError(f"Malformed VKITTI2 extrinsic row in {path_e}")
            frame, camera = int(fields[0]), int(fields[1])
            values = np.asarray([float(value) for value in fields[2:14]], dtype=np.float64)
            if not np.isfinite(values).all():
                raise ValueError(f"Invalid VKITTI2 extrinsics for frame {frame}, camera {camera}")
            extrinsics[(frame, camera)] = values.reshape(3, 4)
    return intrinsics, extrinsics


def _index(raw):
    root = Path(raw).resolve(strict=True)
    identities = []
    for scene in sorted(root.iterdir()):
        if not scene.is_dir() or not _SCENE.fullmatch(scene.name):
            continue
        for variation in sorted(scene.iterdir()):
            if not variation.is_dir() or variation.name not in _VARIATIONS:
                continue
            sequence = variation
            rgb_root, depth_root = sequence / "frames" / "rgb", sequence / "frames" / "depth"
            for camera in ("Camera_0", "Camera_1"):
                rgb_dir, depth_dir = rgb_root / camera, depth_root / camera
                images = {match.group(1) for path in rgb_dir.glob("rgb_*.jpg")
                          if (match := _FRAME.fullmatch(path.name))}
                depths = {match.group(1) for path in depth_dir.glob("depth_*.png")
                          if (match := _DEPTH.fullmatch(path.name))}
                if images != depths:
                    raise ValueError(
                        f"VKITTI2 RGB/depth identities differ in {sequence.relative_to(root)}/{camera} "
                        f"({len(images)} RGB, {len(depths)} depth)"
                    )
                if images:
                    intrinsics, _ = _calibration(str(sequence.resolve()))
                    camera_id = int(camera[-1])
                    missing = [(int(frame), camera_id) for frame in images
                               if (int(frame), camera_id) not in intrinsics]
                    if missing:
                        raise ValueError(f"VKITTI2 missing intrinsic rows in {sequence}: {missing[:3]}")
                    identities.extend(
                        f"{scene.name}/{variation.name}/frames/rgb/{camera}/rgb_{frame}.jpg"
                        for frame in sorted(images)
                    )
    if not identities:
        raise ValueError("VKITTI2 contains no paired RGB/depth samples")
    return root, identities


def load_frame(raw, source_id):
    """Convert centimeter axial Z into Euclidean range on central pinhole rays."""
    root = Path(raw).resolve(strict=True)
    relative = PurePosixPath(source_id)
    match = _FRAME.fullmatch(relative.name)
    if (relative.is_absolute() or ".." in relative.parts or len(relative.parts) != 6
            or not _SCENE.fullmatch(relative.parts[0]) or relative.parts[1] not in _VARIATIONS
            or relative.parts[2:4] != ("frames", "rgb")
            or relative.parts[4] not in {"Camera_0", "Camera_1"}
            or match is None):
        raise ValueError("VKITTI2 identity must be SceneNN/variation/frames/rgb/Camera_N/rgb_NNNNN.jpg")
    image_path = (root / Path(*relative.parts)).resolve(strict=True)
    if not image_path.is_relative_to(root):
        raise ValueError("VKITTI2 image escapes configured raw root")
    scene, variation, _frames, _rgb, camera_name, _filename = relative.parts
    sequence = root / scene / variation
    camera_id = int(camera_name[-1])
    frame = int(match.group(1))
    depth_path = sequence / "frames" / "depth" / camera_name / f"depth_{frame:05d}.png"
    if not depth_path.is_file():
        raise ValueError(f"VKITTI2 RGB lacks matching depth image: {depth_path}")
    with Image.open(image_path) as image:
        if image.format != "JPEG" or image.mode != "RGB":
            raise ValueError("VKITTI2 RGB must be an RGB JPEG")
        rgb = np.asarray(image).copy()
    with Image.open(depth_path) as image:
        if image.format != "PNG" or image.mode not in {"I;16", "I;16B", "I;16L", "I"}:
            raise ValueError("VKITTI2 depth must be a grayscale 16-bit PNG")
        depth_cm = np.asarray(image).copy()
    if depth_cm.shape != rgb.shape[:2] or depth_cm.dtype.kind not in "ui":
        raise ValueError("VKITTI2 RGB/depth dimensions or depth type differ")

    intrinsic_rows, extrinsic_rows = _calibration(str(sequence.resolve()))
    key = (frame, camera_id)
    if key not in intrinsic_rows:
        raise ValueError(f"VKITTI2 calibration lacks frame={frame}, camera={camera_id}")
    fx, fy, cx, cy = map(float, intrinsic_rows[key])
    height, width = depth_cm.shape
    row, col = np.indices((height, width), dtype=np.float64)
    raw_rays = np.stack(((col - cx) / fx, (row - cy) / fy, np.ones((height, width))), axis=-1)
    ray_length = np.linalg.norm(raw_rays, axis=-1)
    rays = (raw_rays / ray_length[..., None]).astype(np.float32)

    # NAVER's far plane is encoded as 65535 (655.35 m), chiefly for sky.
    valid = (depth_cm > 0) & (depth_cm < 65535)
    range_m = np.full((height, width), np.nan, dtype=np.float32)
    axial_z = depth_cm.astype(np.float64) / 100.0
    range_m[valid] = (axial_z[valid] * ray_length[valid]).astype(np.float32)
    arrays = dict(rgb=rgb.astype(np.float32) / np.float32(255), range_m=range_m,
                  rays=rays, geometry_valid=valid, source_observed=valid.copy())
    extrinsics = extrinsic_rows.get(key)
    metadata = dict(
        dataset="vkitti2", release="Virtual KITTI 2",
        source_id=relative.as_posix(), source_path=relative.as_posix(),
        hierarchy=[scene, variation, camera_name], adapter_version="1",
        intrinsics={"fx": fx, "fy": fy, "cx": cx, "cy": cy},
        preprocessing={
            "source_depth": "aligned grayscale 16-bit camera-plane axial Z",
            "source_depth_units": "centimeters; one stored unit equals 0.01 m",
            "depth_conversion": "Euclidean range = axial Z times pinhole ray length",
            "camera_model": "central pinhole from per-frame, per-camera intrinsic.txt rows",
            "invalid_depth": "zero and far-plane sentinel 65535 (655.35 m)",
            "source_camera": camera_name,
            "source_extrinsics_3x4": None if extrinsics is None else extrinsics.tolist(),
            "source_extrinsics_convention": "preserved as published; not used for per-camera backprojection",
        },
    )
    return metadata, arrays
