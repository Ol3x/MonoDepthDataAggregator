"""Standardize UrbanSyn RGB and EXR Z-depth under its published intrinsics."""

from pathlib import Path
from pathlib import PurePosixPath
import json
import re

import numpy as np
from PIL import Image


_FRAME = re.compile(r"^rgb_([0-9]{4})\.png$")
_DEPTH = re.compile(r"^depth_([0-9]{4})\.exr$")
_HEIGHT, _WIDTH = 1024, 2048
_DEPTH_SCALE_M = 1e5


def _index(raw):
    root = Path(raw).resolve(strict=True)
    rgb = {match.group(1) for path in (root / "rgb").glob("rgb_*.png")
           if (match := _FRAME.fullmatch(path.name))}
    depth = {match.group(1) for path in (root / "depth").glob("depth_*.exr")
             if (match := _DEPTH.fullmatch(path.name))}
    if not rgb or rgb != depth:
        raise ValueError(f"UrbanSyn RGB/depth identities differ ({len(rgb)} RGB, {len(depth)} depth)")
    return root, [f"rgb/rgb_{stem}.png" for stem in sorted(rgb)]


def load_frame(raw, source_id):
    """Convert planar Z-depth with the official central pinhole projection.

    UrbanSyn's Octane render uses a finite thin-lens aperture. The canonical
    rays here are its effective chief-ray pinhole model, matching independent
    UrbanSyn preprocessing; optical blur remains an explicit source limitation.
    """
    root = Path(raw).resolve(strict=True)
    relative = PurePosixPath(source_id)
    match = _FRAME.fullmatch(relative.name)
    if (relative.is_absolute() or ".." in relative.parts or len(relative.parts) != 2
            or relative.parts[0] != "rgb" or match is None):
        raise ValueError("UrbanSyn identity must be rgb/rgb_NNNN.png")
    image_path = (root / Path(*relative.parts)).resolve(strict=True)
    if not image_path.is_relative_to(root):
        raise ValueError("UrbanSyn image escapes configured raw root")
    stem = match.group(1)
    depth_path = root / "depth" / f"depth_{stem}.exr"
    if not depth_path.is_file():
        raise ValueError("UrbanSyn RGB lacks its matching depth EXR")

    with Image.open(image_path) as image:
        if image.format != "PNG" or image.mode not in {"RGB", "RGBA"}:
            raise ValueError("UrbanSyn RGB must be an RGB or RGBA PNG")
        rgb_source = np.asarray(image).copy()
    if rgb_source.shape[:2] != (_HEIGHT, _WIDTH):
        raise ValueError("UrbanSyn RGB must be 2048x1024")

    import OpenEXR

    exr = OpenEXR.File(str(depth_path))
    channels = exr.channels()
    if set(channels) != {"Y"}:
        raise ValueError(f"UrbanSyn depth EXR must contain only a Y channel: {sorted(channels)}")
    depth_z = np.asarray(channels["Y"].pixels)
    if depth_z.shape != (_HEIGHT, _WIDTH) or depth_z.dtype != np.float32:
        raise ValueError("UrbanSyn depth must be float32 at 2048x1024")

    camera_json = json.loads((root / "camera_metadata.json").read_text())
    camera = camera_json["parameters"][0]["Camera"]
    header_camera = json.loads(exr.header()["octane"])["renderTarget"]["camera"]
    fx = float(camera["focalLength_mm"]) / float(camera["sensorWidth_mm"]) * _WIDTH
    fy = float(camera["focalLength_mm"]) / float(camera["sensorHeight_mm"]) * _HEIGHT
    if not np.allclose(
        [header_camera["focalLength"], header_camera["sensorWidth"]],
        [camera["focalLength_mm"], camera["sensorWidth_mm"]],
        rtol=1e-5,
    ):
        raise ValueError("UrbanSyn per-frame EXR calibration disagrees with camera_metadata.json")
    if header_camera.get("orthographic") or float(header_camera.get("distortion", 0)) != 0:
        raise ValueError("UrbanSyn frame uses unsupported non-perspective camera projection")

    cx, cy = _WIDTH / 2.0, _HEIGHT / 2.0
    row, col = np.indices((_HEIGHT, _WIDTH), dtype=np.float64)
    x = (col - cx) / fx
    y = (row - cy) / fy
    raw_rays = np.stack((x, y, np.ones_like(x)), axis=-1)
    ray_length = np.linalg.norm(raw_rays, axis=-1)
    rays = (raw_rays / ray_length[..., None]).astype(np.float32)
    valid = np.isfinite(depth_z) & (depth_z > 0)
    range_m = np.full((_HEIGHT, _WIDTH), np.nan, dtype=np.float32)
    range_m[valid] = (depth_z[valid].astype(np.float64) * _DEPTH_SCALE_M
                      * ray_length[valid]).astype(np.float32)
    arrays = dict(rgb=rgb_source[..., :3].astype(np.float32) / 255.0,
                  range_m=range_m, rays=rays, geometry_valid=valid,
                  source_observed=valid.copy())
    aperture = float(header_camera.get("aperture", 0))
    fstop = float(header_camera.get("fstop", 0))
    metadata = dict(
        dataset="UrbanSyn", release="UrbanSyn public release",
        source_id=relative.as_posix(), source_path=relative.as_posix(),
        hierarchy=["UrbanSyn", "rgb"], adapter_version="2",
        intrinsics={"fx": fx, "fy": fy, "cx": cx, "cy": cy},
        preprocessing={
            "source_depth": "single-channel EXR planar camera Z-depth",
            "source_depth_units": "1e5 meters per stored unit, per official UrbanSyn documentation",
            "camera_calibration_source": "official camera_metadata.json, checked against per-frame Octane EXR metadata",
            "camera_model": "central pinhole chief-ray projection used by independent UrbanSyn preprocessing",
            "source_lens": f"Octane {header_camera.get('type')}, aperture={aperture}, f-stop={fstop}; depth-of-field blur may mix surfaces at pixel boundaries",
            "range_conversion": "planar Z-depth multiplied by 1e5 meters per unit and pinhole ray length",
            "invalid_depth": "non-finite or non-positive source Z values",
        })
    return metadata, arrays
