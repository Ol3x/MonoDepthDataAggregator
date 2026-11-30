# format_nyuv2.py
from pathlib import Path

import h5py
import numpy as np
from tqdm import tqdm

from utils.projective_geometry import get_point_map_from_z_depth_and_intrinsics, get_e_depth_from_point_map, get_ray_dir_from_pinhole_intrinsics
from data_processing.ds_utils.ds_utils import *
from data_processing.config import format_paths
from data_processing.config import TREE_DEPTH, TREE_WIDTH
from data_processing.format.format_asserts import format_asserts

if __name__ == "__main__":

    ds_name = "NYU-Depth-V2"
    H_with_borders, W_with_borders = 480, 640
    # NYU Depth V2 Eigen crop
    top, bottom = 45, 471
    left, right = 41, 601

    H_no_borders = bottom - top  # 426
    W_no_borders = right - left  # 560


    fx = 5.1885790117450188e+02
    fy = 5.1946961112127485e+02
    cx = 3.2558244941119034e+02
    cy = 2.5373616633400465e+02

    rays = get_ray_dir_from_pinhole_intrinsics(
        fx,
        fy,
        cx,
        cy,
        H_with_borders,
        W_with_borders,
    )
    rays    =    rays[top:bottom, left:right]
    assert    rays.shape == (H_no_borders, W_no_borders, 3)

    nyu_img_shape   = (3, W_with_borders, H_with_borders)
    nyu_depth_shape =    (W_with_borders, H_with_borders)
    dataset_paths = format_paths[ds_name]

    raw_path = dataset_paths["raw"]
    fmt_path = dataset_paths["fmt"]
    fmt_path.mkdir(parents=True, exist_ok=True)

    mat_path = raw_path / "nyu_depth_v2_labeled.mat"

    with h5py.File(mat_path, 'r') as f:
        images       = f['images']  
        z_depths     = f['depths']
        raw_z_depths = f['rawDepths']

        assert images.shape[1:]     == nyu_img_shape
        assert z_depths.shape[1:]     == nyu_depth_shape
        assert raw_z_depths.shape[1:] == nyu_depth_shape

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

        for idx, (img, z_depth, raw_z_depth) in enumerate(
            tqdm(
                zip(images, z_depths, raw_z_depths),
                total=len(images),
                desc="Processing NYUv2",
            )
        ):
            provenance = f"nyu_v2_{idx:04d}"
            if provenance in processed_files or provenance in error_files:
                continue
            try:
                img = (img.transpose(2,1,0) / 255.0).astype(np.float32)
                z_depth = z_depth.transpose(1,0).astype(np.float32)
                raw_z_depth = raw_z_depth.transpose(1,0)
                valid = raw_z_depth > 0

                point_map = get_point_map_from_z_depth_and_intrinsics(
                    z_depth, fx, fy, cx, cy
                )

                e_depth = get_e_depth_from_point_map(point_map)

                # Croping to remove the white borders pixels

                e_depth = e_depth[top:bottom, left:right]
                valid   =   valid[top:bottom, left:right]
                img     =     img[top:bottom, left:right]
                

                assert e_depth.shape == (H_no_borders, W_no_borders)
                assert   valid.shape == (H_no_borders, W_no_borders)
                assert     img.shape == (H_no_borders, W_no_borders, 3)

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