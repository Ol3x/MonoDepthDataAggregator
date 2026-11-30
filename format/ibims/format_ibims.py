# format_ibims.py
from pathlib import Path

import cv2
import numpy as np
from tqdm import tqdm

from utils.projective_geometry import (
    get_point_map_from_z_depth_and_intrinsics, 
    get_e_depth_from_point_map, 
    get_ray_dir_from_pinhole_intrinsics,
)
from data_processing.ds_utils.ds_utils import *
from data_processing.config import format_paths
from data_processing.config import TREE_DEPTH, TREE_WIDTH
from data_processing.format.format_asserts import format_asserts

def get_ibims_img_paths(raw_path = Path):
    img_dir = raw_path / "m1455541" / "ibims1_core_raw" / "ibims1_core_raw" / "rgb"
    img_files = sorted(
        f for f in img_dir.iterdir()
        if f.name.endswith(".png")
    )
    return img_files

def get_array_paths_from_img_path(img_path : Path):
    sample_name = img_path.stem
    grandparent = img_path.parent.parent

    z_depth_dir = grandparent / "depth"
    z_depth_path = z_depth_dir / (sample_name + ".png")

    intrinsics_dir = grandparent / "calib"
    intrinsics_path = intrinsics_dir / (sample_name + ".txt")

    invalid_mask_dir = grandparent / "mask_invalid"
    invalid_mask_path = invalid_mask_dir / (sample_name + ".png")

    transp_mask_dir = grandparent / "mask_transp"
    transp_mask_path = transp_mask_dir / (sample_name + ".png")

    return (
        img_path, 
        z_depth_path, 
        intrinsics_path, 
        invalid_mask_path, 
        transp_mask_path,
    )

def load_arrays(
    img_path : Path,
    z_depth_path : Path,
    intrinsics_path : Path,
    invalid_mask_path : Path,
    transp_mask_path : Path,
):

    img          = cv2.imread(
        img_path,          
        cv2.IMREAD_UNCHANGED,
    ) # (Hd,Wd,3)
    z_depth      = cv2.imread(
        z_depth_path, 
        cv2.IMREAD_UNCHANGED,
    ) # (Hd,Wd)
    invalid_mask = cv2.imread(invalid_mask_path, cv2.IMREAD_UNCHANGED) # (Hd,Wd)
    transp_mask  = cv2.imread(transp_mask_path,  cv2.IMREAD_UNCHANGED) # (Hd,Wd)

    with open(intrinsics_path, "r") as f:
        fx, fy, cx, cy = map(float, f.read().strip().split(","))

    return img, z_depth, invalid_mask, transp_mask, fx, fy, cx, cy

def process_arrays(
    img, 
    z_depth, 
    depth_scale, 
    invalid_mask, 
    transp_mask, 
    fx, 
    fy, 
    cx, 
    cy, 
    Hd, 
    Wd,
):
    
    assert img.shape[:-1] == (Hd,Wd)

    z_depth = z_depth.astype(np.float32) / depth_scale

    img = (img[:,:,::-1] / 255.0).astype(np.float32)

    valid = (invalid_mask == 255) & (transp_mask == 255) & (z_depth >= 0.1)

    rays = get_ray_dir_from_pinhole_intrinsics(
        fx,
        fy,
        cx,
        cy,
        Hd,
        Wd,
    )

    point_map = get_point_map_from_z_depth_and_intrinsics(
        z_depth, fx, fy, cx, cy
    )

    e_depth = get_e_depth_from_point_map(point_map)

    return img, e_depth, rays, valid 

if __name__ == "__main__":

    ds_name = "iBims-1"
    Hd,Wd = 480,640
    depth_scale = 65535/50 # from readme.txt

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
            last_file_path = sorted(
                [p for p in last_file_path.iterdir()]
            )[-1]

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

    img_paths = get_ibims_img_paths(raw_path)

    for img_path in tqdm(img_paths, desc=f"Formatting {ds_name}"):
        provenance =  img_path.relative_to(raw_path).as_posix()
        if provenance in processed_files or provenance in error_files:
            continue
        try:
            (
                img_path, 
                z_depth_path, 
                intrinsics_path, 
                invalid_mask_path, 
                transp_mask_path,
            ) = get_array_paths_from_img_path(img_path)

            (
                img, 
                z_depth, 
                invalid_mask, 
                transp_mask, 
                fx, 
                fy, 
                cx, 
                cy
            ) = load_arrays(
                img_path, 
                z_depth_path, 
                intrinsics_path, 
                invalid_mask_path, 
                transp_mask_path,
            )

            img, e_depth, rays, valid = process_arrays(
                img, 
                z_depth, 
                depth_scale, 
                invalid_mask, 
                transp_mask, 
                fx, 
                fy, 
                cx, 
                cy, 
                Hd, 
                Wd,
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