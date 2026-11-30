# structured3D.py
import numpy as np
import cv2
from pathlib import Path

from data_processing.ds_utils.ds_utils import *
from utils.projective_geometry import *
from data_processing.config import standardize_paths
from data_processing.config import TREE_DEPTH, TREE_WIDTH
from data_processing.format_and_standardize.standardize_asserts import standardize_asserts

def get_st3d_intrinsics(Hd, Wd, xfov, yfov):
    cx = Wd / 2.0
    cy = Hd / 2.0
    fx = cx / np.tan(xfov)
    fy = cy / np.tan(yfov)

    return fx, fy, cx, cy

def get_data_from_paths_st3d(
        img_path   : Path,
        depth_path : Path,
        pose_path  : Path
):
    """
    Returns:
        img : (H,W,3)
    """

    img = cv2.imread(str(img_path), cv2.IMREAD_UNCHANGED) # (Hd,Wd,4) BGRA uint8
    assert img is not None
    assert img.ndim == 3
    assert img.shape[-1] >= 3

    img = img[..., :3] # (Hd,Wd,3) BGR, a is only ones so it is useless

    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB) # (Hd,Wd,3) RGB int in [0,255]
    img = (img / 255.0).astype(np.float32) # (Hd,Wd,3) RGB float in [0,1]

    depth = cv2.imread(str(depth_path), cv2.IMREAD_UNCHANGED) # (Hd,Wd) milimeters
    assert depth is not None
    assert depth.ndim == 2

    depth = depth.astype(np.float32) / 1000.0 # (Hd,Wd) meters

    vals = np.loadtxt(str(pose_path)).astype(float)
    assert vals.shape[0] >= 11, f"Expected at least 11 pose values, got {vals.shape[0]}"
    xfov = vals[9]   # half horizontal FoV, radians
    yfov = vals[10]  # half vertical FoV, radians

    Hd,Wd = img.shape[:2]
    assert depth.shape == (Hd, Wd)
    
    fx, fy, cx, cy = get_st3d_intrinsics(Hd, Wd, xfov, yfov)
    point_map = get_point_map_from_depth_and_intrinsics(
        depth,
        fx,
        fy,
        cx,
        cy,
    )
    rendered = (depth != 0)

    intrinsics = fx, fy, cx, cy

    return img, depth, point_map, rendered, intrinsics


if __name__ == "__main__":

    ds_name = "structured3D"

    # Official splits from the structured3d repository
    train_start = 0
    train_stop  = 2999
    val_start   = 3000
    val_stop    = 3249
    test_start  = 3250
    test_stop   = 3499

    train_scenes = [
        f"scene_{i:05d}" for i in range(train_start, train_stop+1)
    ]

    val_scenes = [
        f"scene_{i:05d}" for i in range(val_start, val_stop+1)
    ]

    test_scenes = [
        f"scene_{i:05d}" for i in range(test_start, test_stop+1)
    ]

    scene_to_split = {}
    for s in train_scenes:
        scene_to_split[s] = "train"
    for s in val_scenes:
        scene_to_split[s] = "val"
    for s in test_scenes:
        scene_to_split[s] = "test"

    
    dataset_paths = standardize_paths[ds_name]
    raw_path = dataset_paths["raw"]

    for split in ["train", "val", "test"]:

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


        parts_paths =  sorted([p for p in raw_path.iterdir() if p.is_dir()])

        for part_path in parts_paths:
            scenes_dir = part_path / "Structured3D"
            scenes_paths = sorted([p for p in scenes_dir.iterdir() if p.is_dir()])

            for scene_path in scenes_paths :
                if scene_to_split[scene_path.name] == split:
                    frames_dir = scene_path / "2D_rendering"
                    frames_paths = sorted([p for p in frames_dir.iterdir() if p.is_dir()])

                    for frame_path in frames_paths:
                        cams_dir = frame_path / "perspective" / "full"
                        cams_paths = sorted([p for p in cams_dir.iterdir() if p.is_dir()])

                        for cam_path in cams_paths:
                            img_path   = cam_path / "rgb_rawlight.png"
                            provenance =  img_path.relative_to(raw_path).as_posix()
                            if provenance in processed_files or provenance in error_files:
                                continue

                            try:
                                pose_path  = cam_path / "camera_pose.txt"
                                depth_path = cam_path / "depth.png"

                                assert img_path.exists()
                                assert pose_path.exists()
                                assert depth_path.exists()

                                img, depth, point_map, rendered, intrinsics = get_data_from_paths_st3d(
                                    img_path,
                                    depth_path,
                                    pose_path,
                                )
                                assert np.isfinite(img).all()
                                assert np.isfinite(depth).all()
                                assert np.isfinite(point_map).all()
                                assert np.isfinite(np.array(intrinsics)).all()

                                assert rendered.dtype == bool

                                e_depth = get_e_depth_from_point_map(point_map)
                                e_depth[~rendered] = 0

                                fx, fy, cx, cy = intrinsics
                                Hd,Wd = depth.shape

                                ray_dir = get_ray_dir_from_pinhole_intrinsics(
                                    fx,
                                    fy,
                                    cx,
                                    cy,
                                    Hd,
                                    Wd,
                                ).astype(np.float32)

                                standardize_asserts(img, e_depth, ray_dir, rendered)

                                new_file_path.parent.mkdir(parents=True, exist_ok=True)
                                np.savez(
                                    new_file_path,
                                    img=img,
                                    ray_dir=ray_dir,
                                    e_depth=e_depth,
                                    provenance=provenance,
                                )

                                processed_files.add(provenance)
                                append_txt(processed_files_path, [provenance])

                                new_idx_1d += 1
                                new_idx_nd = np.unravel_index(new_idx_1d, nd_shape)

                                new_file_path = (
                                    files_path / Path(*[f"{num:02d}" for num in new_idx_nd])
                                ).with_suffix(".npz")

                            except Exception as e:
                                append_error_files(error_files_path, provenance, e)
                                error_files.add(provenance)
                                print(f"[ERROR] {provenance}: {type(e).__name__}: {e}")
                                continue