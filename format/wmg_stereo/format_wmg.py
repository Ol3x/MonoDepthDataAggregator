# format_wmg.py

from pathlib import Path
import random

from tqdm import tqdm
import cv2
import numpy as np
from numpy.typing import NDArray

from utils.projective_geometry import (
    get_point_map_from_z_depth_and_intrinsics, 
    get_e_depth_from_point_map, 
    get_ray_dir_from_pinhole_intrinsics,
)
from data_processing.ds_utils.ds_utils import *
from data_processing.config import format_paths
from data_processing.config import TREE_DEPTH, TREE_WIDTH
from data_processing.format.format_asserts import format_asserts

def get_files_list(
        raw_dataset_path : Path, 
        category : str,
):
    img_files = []
    categ_scenes_path = raw_dataset_path / category
    shard_paths = sorted(list(categ_scenes_path.iterdir()))  
    for shard_path in tqdm(shard_paths, desc=f"Building files list..."):
        scenes_paths = sorted(list(shard_path.iterdir()))
        for scene_path in scenes_paths:
            frames_0_path = scene_path / "frames" / "Image" / "camera_0"
            files_paths = sorted(list(frames_0_path.iterdir()))
            for file in files_paths:
                img_files.append(file)
    return img_files
    
def get_all_array_paths(img_path):
    frames_path = img_path.parents[2]
    frame_id    = img_path.stem.removeprefix("Image_")[:-2]

    cam_view_0_path = frames_path / "camview"  / "camera_0" / ("camview_"   + frame_id + "_0" + ".npz")
    cam_view_1_path = frames_path / "camview"  / "camera_1" / ("camview_"   + frame_id + "_1" + ".npz")
    disparity_path  = frames_path / "disparity"/ "camera_0" / ("disparity_" + frame_id + "_0" + ".npy")
    sky_mask_path   = frames_path / "sky_mask" / "camera_0" / ("skymask_"   + frame_id + "_0" + ".png")
    assert cam_view_0_path.is_file(), f"no file found at supposed cam view 0 path: {str(cam_view_0_path)}"
    assert cam_view_1_path.is_file(), f"no file found at supposed cam view 1 path: {str(cam_view_1_path)}"
    assert  disparity_path.is_file(), f"no file found at supposed disparity path: {str(disparity_path)}"
    assert   sky_mask_path.is_file(), f"no file found at supposed sky mask path: {str(sky_mask_path)}"

    return img_path, cam_view_0_path, cam_view_1_path, disparity_path, sky_mask_path
    
def load_arrays(img_path, cam_view_0_path, cam_view_1_path, disparity_path, sky_mask_path):

    img_0 = cv2.imread(img_path)
    sky_mask = cv2.imread(sky_mask_path)
    cam_view_0 = np.load(cam_view_0_path)
    cam_view_1 = np.load(cam_view_1_path)
    K_0, T_0 =  cam_view_0["K"], cam_view_0["T"]
    _  , T_1 =  cam_view_1["K"], cam_view_1["T"]
    disp = np.load(disparity_path)

    return img_0, K_0, T_0, T_1, disp, sky_mask

def process_img(
        img : NDArray[np.uint8]
):
    """
    Inputs:
        img : (H,W,3) integer in [0,255] with BGR order
    Returns:
        img : (H,W,3) float in [0,1] with RGB order
    """
    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    img = img.astype(np.float32)
    return img / 255.0

def get_params_from_intrinsic_mat(
        K : NDArray,
):
    """
    K : (3,3) intrinsic matrix
    """
    fx, fy = K[0,0], K[1,1]
    cx, cy = K[0,2], K[1,2]    

    return fx, fy, cx, cy    

def get_camera_center_from_extrinsic_mat(
    T : NDArray,  
):
    """
    T : (4,4) extrinsic matrix with rotation and translation such that x_world = R x_cam + t
    thus cam_pos_world = R cam_pos_cam + t = R @ 0 <=> cam_pos_world = t
    Returns (3,) location of the camera in the world coordinate system
    """ 
    return T[:3,3]

def get_baseline_from_camera_centers(
    C_0 : NDArray,
    C_1 : NDArray,
):
    """
    C_0 : (3,) world position of cam 0
    C_1 : (3,) world position of cam 1
    Computes the baseline with the assumption that the dataset is rectified.
    """
    return np.linalg.norm(C_1 - C_0)

def get_depth_from_disp(
        disp : NDArray,
        B    : float, 
        fx   : float,
):
    """
    Inputs:
        disp  : (H,W) in pixel units
        B     : in meters
        fx    : in pixel units
    Returns:
        depth : (H,W) in meters
    """
    disp  = disp.astype(np.float64)
    eps = 1e-4
    disp = np.clip(disp, eps, None)
    depth = (fx * B) / disp
    return depth
    
def process_arrays(img_0, K_0, T_0, T_1, disp, sky_mask, max_e_depth):
    """
    Inputs:
        img_0    : (H,W,3) integer in [0,255] with BGR order
        K_0      : (3,3) intrinsic matrix for cam 0
        T_0      : (4,4) extrinsic matrix with rotation and translation such that x_world = R x_cam + t
        T_1      : (4,4) extrinsic matrix with rotation and translation such that x_world = R x_cam + t
        disp     : (H,W) disparity
        sky_mask : (H,W,3) with values [0,0,0] (not sky) or [255,255,255] (sky)
    """

    img_0 = process_img(img_0)

    fx_0, fy_0, cx_0, cy_0 = get_params_from_intrinsic_mat(K_0)
    c_0 = get_camera_center_from_extrinsic_mat(T_0)
    c_1 = get_camera_center_from_extrinsic_mat(T_1)

    B = get_baseline_from_camera_centers(c_0, c_1)
    depth_0 = get_depth_from_disp(disp, B, fx_0)

    point_map = get_point_map_from_z_depth_and_intrinsics(depth_0, fx_0, fy_0, cx_0, cy_0)

    e_depth_0 = get_e_depth_from_point_map(point_map)

    valid = e_depth_0 <= max_e_depth

    H,W = img_0.shape[:2]
    ray_dir_0 = get_ray_dir_from_pinhole_intrinsics(fx_0, fy_0, cx_0, cy_0, H, W)

    rendered = (sky_mask != 255).all(axis=-1)

    valid = (
        rendered
        & np.isfinite(disp)
        & (disp > 0)
        & np.isfinite(e_depth_0)
        & (e_depth_0 > 0)
        & (e_depth_0 <= max_e_depth)
    )

    e_depth_0[~valid] = 0.0
    
    return img_0, e_depth_0, ray_dir_0, valid

if __name__ == "__main__":

    ds_name = "WMGStereo-Indoor"
    categ   = "indoor"
    Hd, Wd  = 720, 1280

    # upon visualization of the data, samples with sky mask active or 
    # points farther than 15.0m typically have wrong glass annotation, 
    # leading to wrong boundaries at windows. Therefore, to
    # focus the benchmark on correctly annotated boundaries,
    # samples that have points beyond 15.0 meters are removed.

    max_e_depth_wmg = 15.0 
    wmg_img_shape     = (Hd, Wd, 3)
    wmg_z_depth_shape = (Hd, Wd)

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

    img_paths = get_files_list(
        raw_path,
        categ,
    )

    rng = random.Random(42)
    rng.shuffle(img_paths)

    target_samples = 1000
    saved_samples = 0

    pbar = tqdm(
        total=target_samples,
        desc=f"Formatting {ds_name}",
    )

    img_iter = iter(img_paths)

    while saved_samples < target_samples:
        img_path = next(img_iter, None)

        if img_path is None:
            break
    
        provenance =  img_path.relative_to(raw_path).as_posix()
        if provenance in processed_files or provenance in error_files:
            continue
        try:
            (
                img_path, 
                cam_view_0_path, 
                cam_view_1_path, 
                disparity_path, 
                sky_mask_path,
            ) = get_all_array_paths(img_path)

            img_0, K_0, T_0, T_1, disp, sky_mask = load_arrays(
                img_path, 
                cam_view_0_path, 
                cam_view_1_path, 
                disparity_path, 
                sky_mask_path,
            )
            img, e_depth, rays, valid = process_arrays(
                img_0, 
                K_0,
                T_0, 
                T_1, 
                disp, 
                sky_mask,
                max_e_depth_wmg,
            )

            if not valid.all():
                continue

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
            saved_samples += 1
            pbar.update(1)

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


    pbar.close()

    print(f"Saved {saved_samples}/{target_samples} new samples.")