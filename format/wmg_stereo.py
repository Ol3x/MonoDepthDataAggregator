# wmg_stereo.py
from pathlib import Path
from tqdm import tqdm
import numpy as np
import cv2

from numpy.typing import NDArray

from utils.projective_geometry import get_point_map_from_z_depth_and_intrinsics, get_e_depth_from_point_map, get_ray_dir_from_pinhole_intrinsics
from data_processing.ds_utils.ds_utils import *
from data_processing.config import standardize_paths
from data_processing.format_and_standardize.standardize_asserts import standardize_asserts
from data_processing.config import TREE_DEPTH, TREE_WIDTH

def get_files_list(
        raw_dataset_path : Path, 
        category : str,
        split_min_seed : int,
        split_max_seed : int,
):
    img_files = []
    categ_scenes_path = raw_dataset_path / category
    shard_paths = sorted(list(categ_scenes_path.iterdir()))  
    for shard_path in tqdm(shard_paths, desc=f"Building files list..."):
        seed_bounds = shard_path.name.split("_")[-1]
        first_seed, last_seed = seed_bounds.split("-")
        if (
            int(first_seed) >= split_min_seed and
            int(last_seed)  <= split_max_seed
        ):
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
    
def process_arrays(img_0, K_0, T_0, T_1, disp, sky_mask):
    """
    Inputs:
        img_0    : (H,W,3) integer in [0,255] with BGR order
        K_0      : (3,3) intrinsic matrix for cam 0
        T_0      : (4,4) extrinsic matrix with rotation and translation such that x_world = R x_cam + t
        T_1      : (4,4) extrinsic matrix with rotation and translation such that x_world = R x_cam + t
        disp     : (H,W) disparity
        sky_mask : (H,W,3) with values [0,0,0] (not sky) or [255,255,255] (sky)
    MUST return:
        img              : (H,W,3) in [0,1] with RGB order
        e_depth             : (H,W) euclidean distance along rays in meters in [0,max_e_depth]
        ray_dir          : (H,W,3) rays directions in the camera coordinate system
        with convention (left,down,forward) such that each cell contains r in R³ with ||r|| = 1
    """

    img_0 = process_img(img_0)

    fx_0, fy_0, cx_0, cy_0 = get_params_from_intrinsic_mat(K_0)
    c_0 = get_camera_center_from_extrinsic_mat(T_0)
    c_1 = get_camera_center_from_extrinsic_mat(T_1)

    B = get_baseline_from_camera_centers(c_0, c_1)
    depth_0 = get_depth_from_disp(disp, B, fx_0)

    point_map = get_point_map_from_z_depth_and_intrinsics(depth_0, fx_0, fy_0, cx_0, cy_0)

    e_depth_0 = get_e_depth_from_point_map(point_map)

    H,W = img_0.shape[:2]
    ray_dir_0 = get_ray_dir_from_pinhole_intrinsics(fx_0, fy_0, cx_0, cy_0, H, W)

    rendered = (sky_mask != 255).all(axis=-1)

    e_depth_0[~rendered] = 0
    
    return img_0, e_depth_0, ray_dir_0, rendered

if __name__ == "__main__":

    categories = ["indoor"] # "nature", "flying"

    split_to_seed_bounds = {
        "indoor" : {
            "train" : {
                "min":  0,
                "max": 3270,
            },
            "val" : {
                "min": 3271,
                "max": 3450,
            },
            "test" : {
                "min": 3451,
                "max": 3625,
            },
        },
    }

    for categ in categories:

        ds_name = f"wmg_stereo_{categ}"

        print(f"Processing {ds_name}...")

        dataset_paths = standardize_paths[ds_name]
        raw_path = dataset_paths["raw"]

        for split in ["train", "val", "test"]:

            print(f"--> {split} split")

            std_path = dataset_paths["std"] / split

            std_path.mkdir(parents=True, exist_ok=True)

            processed_files_path = std_path / "processed_files.txt"
            error_files_path     = std_path / "error_files.txt"

            processed_files = load_txt(processed_files_path)
            error_files     = load_error_txt(error_files_path)

            files_path = std_path / "files"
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
                last_dir_path = files_path
                for _ in range(TREE_DEPTH):
                    last_dir_path = sorted(
                        [
                            p for p in last_dir_path.iterdir()
                        ]
                    )[-1]

                last_file_path = sorted(
                    [
                        p for p in last_dir_path.iterdir()
                        if p.suffix == ".npz" and ".tmp" not in str(p)
                    ]
                )[-1]

                dir_ids = [int(idx) for idx in last_file_path.relative_to(files_path).parent.parts]
                file_id = int(last_file_path.stem)
                idx_nd = tuple(dir_ids + [file_id])
                
                idx_1d = np.ravel_multi_index(idx_nd, nd_shape)
                new_idx_1d = idx_1d + 1
                new_idx_nd = np.unravel_index(new_idx_1d, nd_shape)

                new_file_path = (
                    files_path / Path(*(f"{num:02d}" for num in new_idx_nd))
                ).with_suffix(".npz")

            seed_bounds = split_to_seed_bounds[categ][split]
            split_min_seed = seed_bounds["min"]
            split_max_seed = seed_bounds["max"]

            img_paths = get_files_list(
                raw_path,
                categ,
                split_min_seed,
                split_max_seed,
            )

            for img_path in img_paths:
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
                    img, e_depth, ray_dir, rendered = process_arrays(
                        img_0, 
                        K_0, 
                        T_0, 
                        T_1, 
                        disp, 
                        sky_mask,
                    )

                    standardize_asserts(img, e_depth, ray_dir, rendered)

                    new_file_path.parent.mkdir(parents=True, exist_ok=True)
                    tmp_file_path = new_file_path.with_suffix(".tmp.npz")
                    np.savez(
                        tmp_file_path,
                        img=img,
                        ray_dir=ray_dir,
                        e_depth=e_depth,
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