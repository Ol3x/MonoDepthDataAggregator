# format_diode.py
from pathlib import Path

import cv2
import numpy as np

from utils.projective_geometry import (
    get_point_map_from_z_depth_and_intrinsics, 
    get_e_depth_from_point_map, 
    get_ray_dir_from_pinhole_intrinsics,
)

from data_processing.ds_utils.ds_utils import *
from data_processing.config import format_paths
from data_processing.config import TREE_DEPTH, TREE_WIDTH
from data_processing.format.format_asserts import format_asserts

def get_diode_img_paths(raw_path : Path):
    img_paths = [] 

    for split in ["val"]: # Following MOGE2 Benchmark : only including val samples
        # only processing indoor for this project
        indoor_path = raw_path / split / split / "indoors"
        scenes_paths = sorted(
            [p for p in indoor_path.iterdir() if p.is_dir()]
        )
        for scene_path in scenes_paths:
            scans_paths = sorted(
                [p for p in scene_path.iterdir() if p.is_dir()]
            )

            for scan_path in scans_paths:
                scan_img_paths = sorted(
                    [
                        f for f in scan_path.iterdir() 
                        if str(f).endswith(".png") 
                        and f.is_file()
                    ]
                )
                img_paths.extend(scan_img_paths)

    return img_paths

if __name__ == "__main__":

    ds_name = "DIODE-Indoor"
    Hd, Wd = 768, 1024
    diode_img_shape   = (Hd, Wd, 3)
    diode_z_depth_shape = (Hd, Wd, 1)
    diode_valid_shape = (Hd, Wd)

    fx, fy, cx, cy = 886.81, 927.06, 512, 384

    rays = get_ray_dir_from_pinhole_intrinsics(
        fx,
        fy,
        cx,
        cy,
        Hd,
        Wd,
    )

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

        dir_ids = [int(idx) for idx in last_file_path.relative_to(files_path).parent.parts]
        file_id = int(last_file_path.stem)
        idx_nd = tuple(dir_ids + [file_id])
        
        idx_1d = np.ravel_multi_index(idx_nd, nd_shape)
        new_idx_1d = idx_1d + 1
        new_idx_nd = np.unravel_index(new_idx_1d, nd_shape)

        new_file_path = (
            files_path / Path(*(f"{num:02d}" for num in new_idx_nd))
        ).with_suffix(".npz")

    
    img_paths = get_diode_img_paths(raw_path)
    for img_path in img_paths:
        provenance =  img_path.relative_to(raw_path).as_posix()
        if provenance in processed_files or provenance in error_files:
            continue
        try:
            z_depth_stem = img_path.stem + "_depth"
            valid_stem = img_path.stem + "_depth_mask"

            z_depth_path = (
                img_path.parent / z_depth_stem
            ).with_suffix(".npy")

            valid_path = (
                img_path.parent / valid_stem
            ).with_suffix(".npy")

            assert img_path.is_file(),   f"no file found at {str(img_path)}"
            assert z_depth_path.is_file(), f"no file found at {str(z_depth_path)}"
            assert valid_path.is_file(), f"no file found at {str(valid_path)}"

            img = cv2.imread(img_path, cv2.IMREAD_UNCHANGED)
            assert img is not None, f"cv2 failed to read {str(img_path)}"
            img = (img[:,:,::-1] / 255.0).astype(np.float32)

            assert img.shape == diode_img_shape, f"""
            expected img shape to be {diode_img_shape}, got {img.shape}
            """
            
            z_depth = np.load(z_depth_path).astype(np.float32)

            assert z_depth.shape == diode_z_depth_shape, f"""
            expected z_depth shape to be {diode_z_depth_shape}, got {z_depth.shape}
            """

            z_depth = z_depth[:,:,0]

            valid = np.load(valid_path).astype(bool)
            assert valid.shape == diode_valid_shape, f"""
            expected valid shape to be {diode_valid_shape}, got
            {valid.shape}
            """

            point_map = get_point_map_from_z_depth_and_intrinsics(
                z_depth, fx, fy, cx, cy
            )

            e_depth = get_e_depth_from_point_map(point_map)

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