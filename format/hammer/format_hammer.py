# format_hammer.py

import json
from pathlib import Path

from tqdm import tqdm
import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import Image

from utils.projective_geometry import (
    get_point_map_from_z_depth_and_intrinsics, 
    get_e_depth_from_point_map, 
    get_ray_dir_from_pinhole_intrinsics,
)
from data_processing.ds_utils.ds_utils import *
from data_processing.config import format_paths
from data_processing.config import TREE_DEPTH, TREE_WIDTH
from data_processing.format.format_asserts import format_asserts
from data_processing.format.hammer.moge_hammer_paths import moge_hammer_paths

def get_moge_files_selection_with_check(
    raw_path : Path, 
    moge_hammer_paths : list[str],
):
    all_paths = []
    # "Naked" samples typically have no depth discontinuities,
    # thus we don't include these for our boundary benchmark
    moge_hammer_paths_non_naked = [
        p for p in moge_hammer_paths if "naked" not in Path(p).parent.name
    ]
    for dir_path in moge_hammer_paths_non_naked:
        img_path     = raw_path / dir_path / "image.jpg"
        z_depth_path = raw_path / dir_path / "depth.png"
        meta_path    = raw_path / dir_path / "meta.json"
        
        assert     img_path.is_file()
        assert z_depth_path.is_file()
        assert    meta_path.is_file()

        all_paths.append((img_path, z_depth_path, meta_path))
    return all_paths

def load_files(
    img_path     : Path, 
    z_depth_path : Path, 
    meta_path    : Path,
):
    img = cv2.imread(
        img_path, 
        cv2.IMREAD_UNCHANGED
    )

    depth_image = Image.open(z_depth_path)

    near = float(depth_image.info["near"])
    far  = float(depth_image.info["far"])

    z_depth = np.array(depth_image)

    with open(meta_path, "r") as f:
        meta = json.load(f)

    return img, z_depth, near, far, meta


def process_sample_data(
    img     : NDArray,
    z_depth : NDArray,
    near    : float,
    far     : float,
    meta    : dict,
):
    img = (img[:,:,::-1] / 255.0).astype(np.float32)
    Hd,Wd,_ = img.shape

    mask_nan = z_depth == 0
    mask_inf = z_depth == 65535

    z_depth = (z_depth.astype(np.float32) - 1.0) / 65533.0
    z_depth = near ** (1.0 - z_depth) * far ** z_depth

    z_depth[mask_nan] = np.nan
    z_depth[mask_inf] = np.inf

    intrinsics = np.array(meta["intrinsics"], dtype=np.float32)
    fx = intrinsics[0, 0] * Wd
    fy = intrinsics[1, 1] * Hd
    cx = intrinsics[0, 2] * Wd
    cy = intrinsics[1, 2] * Hd

    rays = get_ray_dir_from_pinhole_intrinsics(
        fx,
        fy,
        cx,
        cy,
        Hd,
        Wd,
    )

    point_map = get_point_map_from_z_depth_and_intrinsics(
        z_depth, fx, fy, cx, cy,
    )

    e_depth = get_e_depth_from_point_map(point_map)

    valid = np.isfinite(z_depth)

    return img, e_depth, rays, valid

if __name__ == "__main__":

    ds_name = "HAMMER"
    Hd, Wd = 832, 1856
    hammer_img_shape     = (Hd, Wd, 3)
    hammer_z_depth_shape = (Hd, Wd)
    moge_selection_num_files_non_naked = 404

    dataset_paths = format_paths[ds_name]

    raw_path = dataset_paths["raw"]
    fmt_path = dataset_paths["fmt"]
    fmt_path.mkdir(parents=True, exist_ok=True)

    processed_files_path = fmt_path / "processed_files.txt"
    error_files_path     = fmt_path / "error_files.txt"

    processed_files = load_txt(processed_files_path)
    error_files     = load_error_txt(error_files_path)

    files_path = fmt_path / "files"
    files_path.mkdir(parents=True, exist_ok=True)

    nd_shape = tuple([TREE_WIDTH for _ in range(TREE_DEPTH + 1)])
    has_children = any(files_path.iterdir())
    if not has_children :
        new_idx_1d = 0
        new_idx_nd = np.unravel_index(new_idx_1d, nd_shape)
        new_file_path = (
            files_path / Path(*(f"{num:02d}" for num in new_idx_nd))
        ).with_suffix(".npz")
    else:
        last_file_path = files_path
        for _ in range(TREE_DEPTH + 1):
            last_file_path = sorted([p for p in last_file_path.iterdir()])[-1]

        dir_ids = [
            int(idx) for idx in last_file_path.relative_to(files_path).parent.parts
        ]
        file_id = int(last_file_path.stem)
        idx_nd = tuple(dir_ids + [file_id])
        
        idx_1d = np.ravel_multi_index(idx_nd, nd_shape)
        new_idx_1d = idx_1d + 1
        new_idx_nd = np.unravel_index(new_idx_1d, nd_shape)

        new_file_path = (
            files_path / Path(*(f"{num:02d}" for num in new_idx_nd))
        ).with_suffix(".npz")


    selected_paths = get_moge_files_selection_with_check(
        raw_path, moge_hammer_paths,
    )

    assert len(selected_paths) == moge_selection_num_files_non_naked, (
        f"expected {moge_selection_num_files_non_naked} non naked files for MOGE's "
        f"selection of HAMMER files, not {len(selected_paths)}"
    )

    for img_path, z_depth_path, meta_path in tqdm(
        selected_paths, desc=f"Formatting {ds_name}"
    ):
        provenance =  img_path.relative_to(raw_path).as_posix()
        if provenance in processed_files or provenance in error_files:
            continue
        try:
            img, z_depth, near, far, meta = load_files(
                img_path, z_depth_path, meta_path,
            )

            assert img.shape == hammer_img_shape
            assert z_depth.shape == hammer_z_depth_shape

            img, e_depth, rays, valid = process_sample_data(
                img,
                z_depth,
                near,
                far,
                meta,
            )

            format_asserts(img, e_depth, rays, valid)
            new_file_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_file_path = new_file_path.with_suffix(".tmp.npz")
            np.savez(
                tmp_file_path,
                img=img,
                e_depth=e_depth,
                rays=rays,
                valid=valid,
                provenance=provenance,
            )
            tmp_file_path.replace(new_file_path)
            if tmp_file_path.exists():
                tmp_file_path.unlink()
            processed_files.add(provenance)
            append_txt(processed_files_path, [provenance])

            new_idx_1d += 1
            new_idx_nd = np.unravel_index(new_idx_1d, nd_shape)

            new_file_path = (
                files_path / Path(*[f"{num:02d}" for num in new_idx_nd])
            ).with_suffix(".npz")

        except Exception as e:
            if "tmp_file_path" in locals() and tmp_file_path.exists():
                tmp_file_path.unlink()

            append_error_files(error_files_path, provenance, e)
            error_files.add(provenance)
            print(f"[ERROR] {provenance}: {type(e).__name__}: {e}")
            continue