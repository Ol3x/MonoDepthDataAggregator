from pathlib import Path

import numpy as np
import pandas as pd

from utils.projective_geometry import get_e_depth_and_ray_dir_from_point_map
from data_processing.config import standardize_paths
from data_processing.config import TREE_DEPTH, TREE_WIDTH
from data_processing.ds_utils.ds_utils import *
from data_processing.format_and_standardize.standardize_asserts import standardize_asserts


def tonemap_image(
        rgb              : np.ndarray, 
        render_entity_id : np.ndarray,
        gamma            : float = 1/2.2, 
        percentile       : float = 90,
        brightness_nth_percentile_desired : float = 0.8
    ):
    """
    Apply a simple tone mapping operator to an RGB image.
    Assumes inf values denote max luminosity.
    
    Parameters
    ----------
    rgb              : (H x W x 3), values can exceed [0,1].
    render_entity_id : (H x W), with -1 for invalid pixels.
    gamma      : exponent to apply after scaling.
    percentile : Brightness percentile to scale to (default 90th percentile).
    brightness_nth_percentile_desired : Target brightness after scaling for 
                                        the chosen percentile.
    Returns
    -------
        Tone-mapped RGB image, clipped to [0, 1].
    """
    inv_gamma      = 1.0 / gamma
    valid_mask     = render_entity_id != -1
    max_lumin_mask = valid_mask & np.isinf(rgb).any(axis=2)

    if np.count_nonzero(valid_mask) == 0:
        scale = 1.0
    else:
        # Compute brightness using "CCIR601 YIQ" method
        brightness       = 0.3*rgb[:,:,0] + 0.59*rgb[:,:,1] + 0.11*rgb[:,:,2]
        brightness_valid = brightness[valid_mask]
        brightness_valid = np.clip(brightness_valid, 0, 1e6)
        eps = 1e-4
        brightness_nth_percentile_current = np.percentile(brightness_valid, percentile)
        if brightness_nth_percentile_current < eps:
            scale = 0.0
        else:
            scale = np.power(brightness_nth_percentile_desired, inv_gamma) / brightness_nth_percentile_current

    # Apply scale and gamma correction
    rgb = np.power(np.maximum(scale * rgb, 0), gamma)

    rgb[max_lumin_mask] = 1

    return np.clip(rgb, 0, 1)

def point_map_world_to_hypersim_cam(
        point_map_world : np.ndarray,
        R_cam_to_world  : np.ndarray,
        cam_pos         : np.ndarray,
    ):
    """
        Inputs :
            point_map_world : (H,W,3) points
            R_cam_to_world  : (3,3)
            cam_pos         : (3,)
        Returns (H,W,3) points in the HyperSim 
        camera coordinate system (left, up, backward)
    """
    R_world_to_cam = R_cam_to_world.T
    return (point_map_world - cam_pos) @ R_world_to_cam.T

def point_map_hypersim_to_colmap(
        point_map : np.ndarray,
):
    """
    Inputs :
        point_map : (H,W,3) points 
        in the HyperSim camera coordinate system (left, up, backward).
    Returns (H,W,3) points in the colmap camera coordinate system
    with convention (right, down, forward)
    """
    point_map[:,:,1] *= -1
    point_map[:,:,2] *= -1
    return point_map

def standardize_arrays(
            img,
            point_map_world,
            render_entity_id,
            R_cam_to_world,
            cam_pos,
            scale_factor,
):
    """
    Inputs:
            img             : (H,W,3) with positives values that may exceed 1, with possibly inf / missing values
            point_map_world : (H,W,3) points
            render_entity_id: (H,W)   with -1 for invalid pixels
            R_cam_to_world  : (3,3)
            cam_pos         : (3,)
            scale_factor    : float such that x_asset_units * scale_factor = x_meters
    Returns:
        rgb              : (H,W,3) in [0,1] with RGB order
        e_depth             : (H,W) euclidean distances along rays in meters
        ray_dir          : (H,W,3) rays directions in the camera coordinate system
            with convention (right,down,forward) such that each cell contains r in R³ with ||r|| = 1
        rendered         : (H,W) boolean of rendered pixels
    """
    
    assert np.isfinite(point_map_world).all(), "point_map_world np array is not finite before cam/axis/scale transforms"

    point_map = point_map_world_to_hypersim_cam(point_map_world, R_cam_to_world, cam_pos)
    point_map = point_map_hypersim_to_colmap(point_map)
    point_map *= scale_factor

    rendered = (render_entity_id != -1)

    assert rendered.any(), "all pixels are non-rendered according to render_entity_id"

    img = tonemap_image(img, render_entity_id) #TODO CHECK
    
    # Note : with the current approach, ray dirs computed from invalid points will be invalid, therefore 
    # all samples with missing points should be discarded or ray dirs will be corrupted :
    assert np.isfinite(point_map).all(), "point_map_world np array is not finite after cam/axis/scale transforms"
    e_depth, ray_dir = get_e_depth_and_ray_dir_from_point_map(point_map)

    assert np.isfinite(ray_dir).all(), "obtained ray directions obtained with get_e_depth_and_ray_dir_from_point_map contain non finite data"

    point_map_new = e_depth[...,None] * ray_dir

    assert np.isfinite(point_map_new).all(), "point_map_new np array contains non finite data after reconstruction from obtained e_depth and ray_dir"

    e_depth[~rendered] = 0 # Probably useless because samples with non rendered points are indirectly filtered by the first assert of the function.


    depth = point_map[...,-1]
    eps = 1e-2 # 1cm criterion for this first processing step. Stronger criterions may be applied during later stages.
    assert abs(depth.max() - depth.min()) > eps, f"Sample was removed due to only {abs(depth.max() - depth.min())} meters between min and max depth"

    return img, e_depth, ray_dir, rendered

if __name__ == "__main__":

    ds_name = "hypersim"

    # (From the official hypersim repository file metadata_images_split_scene_v1.csv)
    scene_to_split = {
        'ai_001_001': 'train',
        'ai_001_002': 'train',
        'ai_001_003': 'train',
        'ai_001_004': 'train',
        'ai_001_005': 'train',
        'ai_001_006': 'train',
        'ai_001_007': 'train',
        'ai_001_008': 'train',
        'ai_001_009': 'train',
        'ai_001_010': 'test',
        'ai_002_001': 'train',
        'ai_002_002': 'train',
        'ai_002_003': 'train',
        'ai_002_004': 'train',
        'ai_002_005': 'train',
        'ai_002_006': 'train',
        'ai_002_007': 'train',
        'ai_002_008': 'train',
        'ai_002_009': 'train',
        'ai_002_010': 'train',
        'ai_003_001': 'train',
        'ai_003_002': 'train',
        'ai_003_004': 'train',
        'ai_003_005': 'train',
        'ai_003_006': 'train',
        'ai_003_007': 'test',
        'ai_003_008': 'train',
        'ai_003_009': 'train',
        'ai_003_010': 'val',
        'ai_004_001': 'train',
        'ai_004_002': 'train',
        'ai_004_003': 'val',
        'ai_004_004': 'val',
        'ai_004_005': 'train',
        'ai_004_006': 'train',
        'ai_004_007': 'train',
        'ai_004_008': 'train',
        'ai_004_009': 'train',
        'ai_004_010': 'val',
        'ai_005_001': 'test',
        'ai_005_003': 'train',
        'ai_005_004': 'train',
        'ai_005_005': 'val',
        'ai_005_006': 'train',
        'ai_005_007': 'train',
        'ai_005_008': 'train',
        'ai_005_009': 'train',
        'ai_005_010': 'test',
        'ai_006_001': 'train',
        'ai_006_002': 'train',
        'ai_006_003': 'train',
        'ai_006_004': 'train',
        'ai_006_006': 'train',
        'ai_006_007': 'val',
        'ai_006_008': 'train',
        'ai_006_009': 'train',
        'ai_006_010': 'train',
        'ai_007_001': 'val',
        'ai_007_002': 'train',
        'ai_007_004': 'train',
        'ai_007_005': 'train',
        'ai_007_006': 'train',
        'ai_007_007': 'train',
        'ai_007_008': 'train',
        'ai_007_009': 'train',
        'ai_007_010': 'train',
        'ai_008_001': 'train',
        'ai_008_002': 'train',
        'ai_008_003': 'train',
        'ai_008_004': 'train',
        'ai_008_005': 'test',
        'ai_008_006': 'train',
        'ai_008_007': 'test',
        'ai_008_008': 'train',
        'ai_008_009': 'train',
        'ai_008_010': 'train',
        'ai_009_001': 'train',
        'ai_009_002': 'train',
        'ai_009_003': 'train',
        'ai_009_004': 'train',
        'ai_009_005': 'train',
        'ai_009_006': 'train',
        'ai_009_007': 'val',
        'ai_009_008': 'train',
        'ai_009_009': 'val',
        'ai_010_001': 'train',
        'ai_010_002': 'train',
        'ai_010_003': 'test',
        'ai_010_004': 'test',
        'ai_010_005': 'train',
        'ai_010_006': 'train',
        'ai_010_007': 'val',
        'ai_010_008': 'train',
        'ai_010_009': 'train',
        'ai_011_001': 'train',
        'ai_011_003': 'train',
        'ai_011_004': 'train',
        'ai_011_005': 'train',
        'ai_011_006': 'train',
        'ai_011_007': 'test',
        'ai_011_008': 'train',
        'ai_011_009': 'train',
        'ai_011_010': 'train',
        'ai_012_001': 'train',
        'ai_012_004': 'train',
        'ai_012_005': 'val',
        'ai_012_007': 'train',
        'ai_012_009': 'train',
        'ai_012_010': 'train',
        'ai_013_001': 'train',
        'ai_013_002': 'train',
        'ai_013_003': 'train',
        'ai_013_004': 'train',
        'ai_013_007': 'train',
        'ai_013_009': 'train',
        'ai_013_010': 'test',
        'ai_014_003': 'train',
        'ai_014_006': 'test',
        'ai_014_010': 'train',
        'ai_015_001': 'val',
        'ai_015_003': 'train',
        'ai_015_004': 'val',
        'ai_015_005': 'train',
        'ai_015_006': 'train',
        'ai_015_007': 'train',
        'ai_015_008': 'train',
        'ai_015_009': 'train',
        'ai_015_010': 'test',
        'ai_016_001': 'val',
        'ai_016_002': 'train',
        'ai_016_003': 'train',
        'ai_016_004': 'val',
        'ai_016_005': 'train',
        'ai_016_006': 'train',
        'ai_016_007': 'train',
        'ai_016_009': 'train',
        'ai_016_010': 'train',
        'ai_017_001': 'train',
        'ai_017_002': 'train',
        'ai_017_003': 'train',
        'ai_017_004': 'train',
        'ai_017_005': 'train',
        'ai_017_006': 'train',
        'ai_017_007': 'val',
        'ai_017_008': 'train',
        'ai_017_009': 'train',
        'ai_017_010': 'train',
        'ai_018_001': 'test',
        'ai_018_002': 'train',
        'ai_018_003': 'train',
        'ai_018_004': 'train',
        'ai_018_005': 'val',
        'ai_018_006': 'train',
        'ai_018_007': 'train',
        'ai_018_008': 'train',
        'ai_018_009': 'train',
        'ai_018_010': 'train',
        'ai_019_001': 'train',
        'ai_019_002': 'train',
        'ai_019_003': 'train',
        'ai_019_004': 'train',
        'ai_019_006': 'train',
        'ai_019_007': 'train',
        'ai_019_008': 'val',
        'ai_019_009': 'train',
        'ai_021_001': 'test',
        'ai_021_002': 'train',
        'ai_021_003': 'train',
        'ai_021_007': 'train',
        'ai_021_008': 'train',
        'ai_021_009': 'train',
        'ai_021_010': 'train',
        'ai_022_001': 'test',
        'ai_022_002': 'train',
        'ai_022_003': 'test',
        'ai_022_004': 'train',
        'ai_022_005': 'train',
        'ai_022_006': 'test',
        'ai_022_007': 'train',
        'ai_022_009': 'train',
        'ai_022_010': 'val',
        'ai_023_001': 'train',
        'ai_023_002': 'train',
        'ai_023_003': 'val',
        'ai_023_004': 'train',
        'ai_023_005': 'test',
        'ai_023_006': 'train',
        'ai_023_007': 'train',
        'ai_023_008': 'train',
        'ai_023_009': 'train',
        'ai_023_010': 'train',
        'ai_024_001': 'train',
        'ai_024_002': 'test',
        'ai_024_003': 'test',
        'ai_024_004': 'train',
        'ai_024_005': 'test',
        'ai_024_006': 'train',
        'ai_024_007': 'test',
        'ai_024_008': 'train',
        'ai_024_009': 'train',
        'ai_024_010': 'train',
        'ai_024_011': 'train',
        'ai_024_012': 'val',
        'ai_024_013': 'val',
        'ai_024_014': 'train',
        'ai_024_015': 'train',
        'ai_024_016': 'train',
        'ai_024_017': 'train',
        'ai_024_018': 'train',
        'ai_024_019': 'train',
        'ai_026_001': 'train',
        'ai_026_002': 'test',
        'ai_026_003': 'train',
        'ai_026_004': 'train',
        'ai_026_005': 'train',
        'ai_026_006': 'train',
        'ai_026_007': 'train',
        'ai_026_008': 'train',
        'ai_026_009': 'train',
        'ai_026_011': 'train',
        'ai_026_012': 'train',
        'ai_026_013': 'train',
        'ai_026_014': 'train',
        'ai_026_015': 'train',
        'ai_026_016': 'train',
        'ai_026_017': 'train',
        'ai_026_018': 'train',
        'ai_026_019': 'train',
        'ai_026_020': 'train',
        'ai_027_001': 'train',
        'ai_027_003': 'train',
        'ai_027_004': 'train',
        'ai_027_005': 'train',
        'ai_027_006': 'train',
        'ai_027_007': 'train',
        'ai_027_008': 'train',
        'ai_027_009': 'train',
        'ai_027_010': 'train',
        'ai_028_001': 'train',
        'ai_028_002': 'train',
        'ai_028_003': 'train',
        'ai_028_004': 'train',
        'ai_028_005': 'test',
        'ai_028_006': 'test',
        'ai_028_008': 'val',
        'ai_028_009': 'train',
        'ai_029_001': 'train',
        'ai_029_002': 'train',
        'ai_029_003': 'train',
        'ai_029_004': 'train',
        'ai_029_005': 'train',
        'ai_030_001': 'test',
        'ai_030_002': 'train',
        'ai_030_003': 'train',
        'ai_030_004': 'train',
        'ai_030_005': 'train',
        'ai_030_007': 'train',
        'ai_030_008': 'val',
        'ai_030_009': 'train',
        'ai_030_010': 'train',
        'ai_031_001': 'train',
        'ai_031_003': 'train',
        'ai_031_004': 'val',
        'ai_031_006': 'train',
        'ai_031_007': 'train',
        'ai_031_008': 'test',
        'ai_031_009': 'train',
        'ai_031_010': 'val',
        'ai_032_001': 'train',
        'ai_032_002': 'train',
        'ai_032_003': 'train',
        'ai_032_004': 'train',
        'ai_032_005': 'train',
        'ai_032_007': 'val',
        'ai_032_008': 'train',
        'ai_032_009': 'train',
        'ai_033_001': 'train',
        'ai_033_002': 'test',
        'ai_033_004': 'train',
        'ai_033_005': 'train',
        'ai_033_007': 'train',
        'ai_033_008': 'train',
        'ai_033_009': 'train',
        'ai_033_010': 'train',
        'ai_034_001': 'train',
        'ai_034_002': 'test',
        'ai_034_003': 'train',
        'ai_034_005': 'train',
        'ai_035_001': 'test',
        'ai_035_002': 'train',
        'ai_035_003': 'val',
        'ai_035_004': 'val',
        'ai_035_005': 'test',
        'ai_035_006': 'train',
        'ai_035_007': 'train',
        'ai_035_008': 'train',
        'ai_035_009': 'train',
        'ai_035_010': 'train',
        'ai_036_001': 'train',
        'ai_036_002': 'train',
        'ai_036_003': 'train',
        'ai_036_005': 'train',
        'ai_036_006': 'train',
        'ai_036_007': 'train',
        'ai_036_008': 'train',
        'ai_036_010': 'train',
        'ai_037_001': 'train',
        'ai_037_002': 'train',
        'ai_037_003': 'train',
        'ai_037_004': 'train',
        'ai_037_005': 'train',
        'ai_037_006': 'train',
        'ai_037_007': 'train',
        'ai_037_008': 'train',
        'ai_037_009': 'test',
        'ai_037_010': 'train',
        'ai_038_002': 'train',
        'ai_038_004': 'train',
        'ai_038_005': 'train',
        'ai_038_006': 'train',
        'ai_038_007': 'train',
        'ai_038_009': 'val',
        'ai_038_010': 'train',
        'ai_039_002': 'test',
        'ai_039_003': 'val',
        'ai_039_004': 'train',
        'ai_039_005': 'train',
        'ai_039_006': 'train',
        'ai_039_007': 'train',
        'ai_039_008': 'train',
        'ai_039_009': 'train',
        'ai_039_010': 'train',
        'ai_041_001': 'train',
        'ai_041_002': 'test',
        'ai_041_003': 'val',
        'ai_041_004': 'test',
        'ai_041_005': 'train',
        'ai_041_006': 'test',
        'ai_041_007': 'test',
        'ai_041_008': 'train',
        'ai_041_009': 'train',
        'ai_041_010': 'train',
        'ai_042_001': 'train',
        'ai_042_002': 'train',
        'ai_042_003': 'train',
        'ai_042_004': 'train',
        'ai_042_005': 'train',
        'ai_043_002': 'train',
        'ai_043_003': 'train',
        'ai_043_004': 'train',
        'ai_043_005': 'train',
        'ai_043_006': 'train',
        'ai_043_007': 'train',
        'ai_043_008': 'train',
        'ai_043_009': 'train',
        'ai_043_010': 'train',
        'ai_044_001': 'val',
        'ai_044_002': 'train',
        'ai_044_003': 'val',
        'ai_044_004': 'test',
        'ai_044_005': 'train',
        'ai_044_006': 'train',
        'ai_044_007': 'train',
        'ai_044_008': 'train',
        'ai_044_009': 'train',
        'ai_044_010': 'train',
        'ai_045_001': 'train',
        'ai_045_004': 'train',
        'ai_045_005': 'train',
        'ai_045_006': 'train',
        'ai_045_008': 'val',
        'ai_045_010': 'train',
        'ai_046_001': 'train',
        'ai_046_002': 'train',
        'ai_046_003': 'train',
        'ai_046_004': 'train',
        'ai_046_005': 'val',
        'ai_046_006': 'train',
        'ai_046_007': 'train',
        'ai_046_008': 'train',
        'ai_047_001': 'train',
        'ai_047_002': 'train',
        'ai_047_003': 'train',
        'ai_047_004': 'train',
        'ai_047_005': 'train',
        'ai_047_006': 'train',
        'ai_047_007': 'train',
        'ai_047_008': 'train',
        'ai_047_009': 'val',
        'ai_048_001': 'val',
        'ai_048_002': 'train',
        'ai_048_003': 'train',
        'ai_048_004': 'train',
        'ai_048_005': 'train',
        'ai_048_006': 'train',
        'ai_048_007': 'train',
        'ai_048_008': 'test',
        'ai_048_009': 'train',
        'ai_048_010': 'test',
        'ai_050_001': 'train',
        'ai_050_002': 'val',
        'ai_050_003': 'train',
        'ai_050_004': 'train',
        'ai_050_005': 'train',
        'ai_051_001': 'test',
        'ai_051_002': 'train',
        'ai_051_003': 'train',
        'ai_051_004': 'val',
        'ai_051_005': 'train',
        'ai_052_001': 'val',
        'ai_052_002': 'train',
        'ai_052_003': 'val',
        'ai_052_004': 'train',
        'ai_052_005': 'train',
        'ai_052_006': 'train',
        'ai_052_007': 'val',
        'ai_052_008': 'train',
        'ai_052_009': 'test',
        'ai_052_010': 'train',
        'ai_053_001': 'train',
        'ai_053_002': 'train',
        'ai_053_003': 'val',
        'ai_053_004': 'train',
        'ai_053_005': 'val',
        'ai_053_006': 'train',
        'ai_053_007': 'test',
        'ai_053_008': 'train',
        'ai_053_009': 'train',
        'ai_053_010': 'test',
        'ai_053_012': 'train',
        'ai_053_013': 'train',
        'ai_053_014': 'train',
        'ai_053_016': 'train',
        'ai_053_017': 'train',
        'ai_053_018': 'train',
        'ai_053_019': 'train',
        'ai_053_020': 'train',
        'ai_054_001': 'train',
        'ai_054_002': 'train',
        'ai_054_003': 'train',
        'ai_054_004': 'train',
        'ai_054_005': 'test',
        'ai_054_006': 'train',
        'ai_054_007': 'test',
        'ai_054_008': 'train',
        'ai_054_009': 'train',
        'ai_054_010': 'train',
        'ai_055_001': 'train',
        'ai_055_002': 'train',
        'ai_055_003': 'train',
        'ai_055_004': 'train',
        'ai_055_005': 'train',
        'ai_055_006': 'train',
        'ai_055_007': 'train',
        'ai_055_008': 'train',
        'ai_055_009': 'val',
        'ai_055_010': 'train'
    }

    bad_cam_scenes = {
                ('ai_001_002', '00'), # Black void (ambiguous) walls, without masks to identify their location.
                ('ai_001_002', '01'), # Black void (ambiguous) walls, without masks to identify their location.
                ('ai_001_002', '02'), # Black void (ambiguous) walls, without masks to identify their location.
                ('ai_001_002', '03'), # Black void (ambiguous) walls, without masks to identify their location.
                ('ai_002_006', '00'),
                ('ai_003_001', '00'),
                ('ai_003_002', '00'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_003_002', '01'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_003_005', '00'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_003_006', '00'), # Transparent glass is annotated with depth of objects behind.
                ('ai_003_006', '01'), # Transparent glass is annotated with depth of objects behind.

                ('ai_003_008', '00'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_003_008', '01'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_003_009', '00'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_003_010', '00'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_003_010', '01'), # Transparent glass is annotated with depth of a plane behind.

                ('ai_004_006', '00'), # Transparent glass is annotated with depth of objects behind.
                ('ai_004_008', '00'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_004_008', '01'), # Transparent glass is annotated with depth of a plane behind.

                ('ai_006_001', '00'), # Sky present.
                ('ai_006_001', '01'), # Sky present.
                ('ai_006_003', '00'), # Sky present.
                ('ai_006_004', '00'), # Sky present.

                ('ai_007_004', '00'), # Wrong mirrors and windows annotation.
                ('ai_007_004', '02'), # Wrong mirrors and windows annotation.
                ('ai_007_004', '03'), # Wrong mirrors and windows annotation.

                ('ai_007_005', '00'), # Sky present.
                ('ai_007_005', '01'), # Sky present.


                ('ai_007_006', '00'), # Transparent glass is annotated with depth of objects behind.


                ('ai_007_007', '00'), # Sky present.


                ('ai_007_008', '00'), # Weird background plane.
                ('ai_007_008', '01'), # Weird background plane.

                ('ai_010_001', '00'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_010_002', '00'), # Transparent glass is annotated with depth of a plane behind.

                ('ai_010_004', '00'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_010_005', '00'), # Transparent glass is annotated with depth of a plane behind.

                ('ai_010_008', '00'), # Transparent glass is annotated with depth of a plane behind.

                ('ai_010_009', '00'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_010_009', '01'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_010_009', '02'), # Transparent glass is annotated with depth of a plane behind.

                ('ai_012_004', '00'), # Transparent glass is annotated with depth of objects behind.
                ('ai_012_009', '00'), # Transparent glass is annotated with depth of objects behind.

                ('ai_013_007', '00'), # Weird background plane.

                ('ai_015_008', '00'), # Sky present.

                ('ai_016_002', '00'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_016_003', '00'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_016_003', '01'), # Transparent glass is annotated with depth of a plane behind.

                ('ai_016_005', '00'), # Weird background plane.

                ('ai_016_006', '00'), # Transparent glass is annotated with depth of a plane behind.

                ('ai_018_010', '00'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_018_010', '01'), # Transparent glass is annotated with depth of a plane behind.

                ('ai_019_001', '00'), # Transparent glass is annotated with depth of a plane behind.

                ('ai_019_003', '00'), # Transparent glass is annotated with depth of a plane behind.

                ('ai_021_003', '00'), # Transparent glass is annotated with depth of a plane behind.

                ('ai_021_010', '00'), # Flying pixels and wrong rays


                ('ai_023_006', '00'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_023_006', '02'), # Sky is present

                ('ai_023_007', '00'), # Wrong rays
                ('ai_023_007', '01'), # Wrong rays

                ('ai_027_003', '00'), # Wrong light / glass annotation
                ('ai_027_003', '01'), # Wrong light / glass annotation
                ('ai_027_003', '02'), # Wrong light / glass annotation
                ('ai_027_003', '03'), # Wrong light / glass annotation
                ('ai_027_005', '00'), # Transparent glass is annotated with depth of objects behind.

                ('ai_027_009', '01'), # Wrong rays
                ('ai_027_009', '02'), # Wrong rays

                ('ai_027_010', '00'), # Image and depth often don't match

                ('ai_028_002', '00'), # Wrong rays
                ('ai_028_003', '00'), # Wrong rays
                ('ai_028_005', '00'), # Wrong rays

                ('ai_030_001', '00'), # Bizarre window annotation

                ('ai_030_002', '00'), # Wrong rays

                ('ai_030_004', '00'), # Wrong sky annotation

                ('ai_030_009', '00'), # Wrong rays

                ('ai_030_010', '00'), # Transparent glass is annotated with depth of a plane behind.

                ('ai_032_009', '00'), # Wrong rays

                ('ai_033_004', '00'), # Transparent glass is annotated with depth of a plane behind.

                ('ai_033_005', '00'), # Wrong rays
                ('ai_033_010', '00'), # Transparent glass is annotated with depth of objects behind. 

                ('ai_034_001', '00'), # Inconsistent glass annotation
                ('ai_034_001', '01'), # Inconsistent glass annotation
                ('ai_034_001', '02'), # Inconsistent glass annotation

                ('ai_034_002', '00'), # Wrong rays
                ('ai_034_002', '01'), # Wrong rays
                ('ai_034_003', '00'), # Transparent glass is annotated with depth of objects behind. 
                ('ai_034_003', '01'), # Transparent glass is annotated with depth of objects behind. 

                ('ai_035_002', '00'), # Wrong rays

                ('ai_035_004', '00'), # Wrong rays

                ('ai_036_003', '00'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_036_003', '02'), # Transparent glass is annotated with depth of objects behind.
                ('ai_036_003', '03'), # Transparent glass is annotated with depth of objects behind.

                ('ai_036_007', '00'), # Wrong rays
                ('ai_036_008', '00'), # Transparent glass is annotated with depth of objects behind.

                ('ai_037_001', '00'), # Transparent glass is annotated with depth of objects behind.
                ('ai_037_005', '00'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_037_005', '01'), # Transparent glass is annotated with depth of a plane behind.
                ('ai_037_007', '00'), # Transparent glass is annotated with depth of objects behind.

                ('ai_039_002', '00'), # Transparent glass is annotated with depth of objects behind.
                ('ai_039_003', '00'), # Wrong rays                
                ('ai_039_003', '01'), # Wrong rays                
                ('ai_039_005', '00'), # Wrong rays    
                ('ai_039_006', '00'), # Transparent glass is annotated with depth of objects behind.
                ('ai_039_006', '01'), # Transparent glass is annotated with depth of objects behind.
                ('ai_039_010', '00'), # Transparent glass is annotated with depth of objects behind.

                ('ai_042_005', '00'), # Transparent glass is annotated with depth of objects behind.
                ('ai_042_005', '01'), # Transparent glass is annotated with depth of objects behind.
                ('ai_043_003', '00'), # Wrong rays  

                ('ai_043_008', '01'), # Inconsistent glass annotation

                ('ai_043_009', '00'), # Sky is present
                ('ai_043_009', '01'), # Sky is present

                ('ai_044_006', '01'), # Wrong rays

                ('ai_044_008', '01'), # wrong rays
                ('ai_044_009', '00'), # Transparent glass is annotated with depth of objects behind.
                ('ai_044_009', '01'), # Transparent glass is annotated with depth of objects behind.

                ('ai_045_001', '00'), # inconsistent glass annotation

                ('ai_045_001', '01'), # Transparent Closets are annotated with depth of objects inside.
                ('ai_045_001', '02'), # Transparent Closets are annotated with depth of objects inside.
                ('ai_045_001', '03'), # wrong rays

                ('ai_045_005', '00'), # wrong rays
                ('ai_045_005', '01'), # wrong rays
                ('ai_045_005', '02'), # wrong rays
                ('ai_045_005', '03'), # wrong rays


                ('ai_045_008', '01'), # inconsistent glass annotation

                ('ai_045_010', '01'), # wrong rays

                ('ai_045_010', '02'), # sky is present
                ('ai_046_001', '00'), # Transparent glass is annotated with depth of objects behind.
                ('ai_046_003', '00'), # Transparent glass is annotated with depth of objects behind.
                ('ai_046_003', '01'), # Transparent glass is annotated with depth of objects behind.
                ('ai_046_004', '00'), # Transparent glass is annotated with depth of objects behind.
                ('ai_046_005', '00'), # Transparent glass is annotated with depth of objects behind.

                ('ai_047_007', '00'), # wrong rays
                ('ai_048_003', '00'), # Transparent glass is annotated with depth of objects behind.
                ('ai_048_003', '02'), # Transparent glass is annotated with depth of objects behind.
                ('ai_048_003', '03'), # Transparent glass is annotated with depth of objects behind.
                ('ai_048_006', '00'), # Transparent glass is annotated with depth of objects behind.
                ('ai_048_006', '02'), # Transparent glass is annotated with depth of objects behind.
                ('ai_048_006', '03'), # Transparent glass is annotated with depth of objects behind.

                ('ai_050_001', '00'), # wrong rays

                ('ai_050_003', '02'), # Transparent glass is annotated with depth of objects behind.
                ('ai_050_003', '04'), # Transparent glass is annotated with depth of objects behind.
                ('ai_050_004', '00'), # wrong rays
                ('ai_050_004', '02'), # wrong rays
                ('ai_050_004', '03'), # wrong rays
                ('ai_050_004', '04'), # wrong rays

                ('ai_051_002', '00'), # sky is present
                ('ai_051_002', '01'), # wrong rays
                ('ai_051_002', '02'), # sky is present
                ('ai_051_002', '03'), # Transparent glass is annotated with depth of objects behind.
                ('ai_051_002', '04'), # Transparent glass is annotated with depth of objects behind.
                ('ai_051_002', '05'), # wrong rays
                ('ai_051_002', '06'), # Transparent glass is annotated with depth of objects behind.

                ('ai_052_002', '00'), # Transparent glass is annotated with depth of objects behind. (Some cases without windows are intentional but very uncommon interiors).
                ('ai_052_002', '01'), # Transparent glass is annotated with depth of objects behind. (Some cases without windows are intentional but very uncommon interiors).
                ('ai_052_004', '00'), # Curtains have wrong depth.
                ('ai_054_001', '00'), # sky is present
                ('ai_054_001', '01'), # sky is present

                ('ai_054_002', '01'), # wrong rays

                ('ai_054_004', '00'), # wrong rays
                ('ai_054_004', '01'), # wrong rays

                ('ai_054_005', '00'), # wrong rays
                ('ai_054_005', '01'), # wrong rays

                ('ai_054_007', '00'), # wrong rays
                ('ai_054_007', '02'), # wrong rays

                ('ai_054_008', '00'), # wrong rays
                ('ai_055_008', '01'), # Transparent glass is annotated with depth of objects behind. (Some cases without windows are intentional but very uncommon interiors).
                ('ai_055_008', '02'), # Transparent glass is annotated with depth of objects behind. (Some cases without windows are intentional but very uncommon interiors).


                # TODO add reason
                ('ai_004_009', '01'),
                ('ai_013_002', '00'),
                ('ai_013_002', '01'),
                ('ai_016_001', '01'),
                ('ai_032_004', '00'),

                
            }
            # NOTE - For information only, not used in current version
            # ai_052_005 is more outdoor than indoor but not bad quality.
            # ('ai_027_003', '00'), # Some glasses and lights seem to have far plane/sphere depth, probably not rendered but not marked as so. Point clouds have flying pixels and incorrect rays.
            # ('ai_027_003', '01'), # //
            # ('ai_027_003', '02'), # //
            # ('ai_027_003', '03'), # //
            # ('ai_027_003', '04'), # //
            # ('ai_027_003', '06'), # //
            # ('ai_027_003', '05'), # (seems fine but low confidence in this scene)
            # ('ai_027_005', '01'), # //
            # ('ai_027_005', '02'), # //
            # ('ai_027_005', '03'), # //
            # ('ai_027_005', '04'), # //
            # ('ai_030_009', '00'), # Bottles are too far and in wrong rays
            # ('ai_032_002', '00'), # //
            # ('ai_034_001', '01'), # Lots of very small pixel discontinuities without clear visual pattern.
            # ('ai_034_001', '02'), # Bottles are too far.
            # ('ai_034_002', '00'), # Lamps are too far
            # ('ai_034_002', '01'), # Lamps are too far
            # ('ai_035_002', '00'), # Bottles are too far.
            # ('ai_039_003', '00'), # Bottles are too far.
            # ('ai_039_003', '01'), # Bottles are too far.
            # ('ai_039_004', '00'), # Wall visible through shower window interstices has wrong depth.
            # ('ai_039_004', '01'), # Wall visible through shower window interstices has wrong depth.
            # ('ai_039_005', '00'), # Bottles are too far.
            # ('ai_039_009', '00'), # Bottles are too far.
            # ('ai_041_001', '00'), # Lamps have wrong depth.
            # ('ai_041_002', '00'), # Lamps have wrong depth.
            # ('ai_041_002', '01'), # Lamps have wrong depth.
            # ('ai_041_008', '00'), # Transparent objects have wrong depth.
            # ('ai_041_010', '00'), # Some points appear to be on wrong rays.
            # ('ai_042_002', '00'), # Inappropriate background behind stairs.
            # ('ai_042_002', '01'), # Inappropriate background behind stairs.
            # ('ai_044_008', '00'), # Lamps have wrong depth.
            # ('ai_045_001', '03'), # A background/exterior plane is wrongly used inside the interior.
            # ('ai_045_005', '00'), # Some points appear to be on wrong rays.
            # ('ai_045_005', '01'), # Some points appear to be on wrong rays.
            # ('ai_045_005', '02'), # Some points appear to be on wrong rays.
            # ('ai_045_005', '03'), # Some points appear to be on wrong rays.
            # ('ai_045_008', '00'), # Tight discontinuity lines on windows without related visual pattern.
            # ('ai_045_008', '01'), # Tight discontinuity lines on windows without related visual pattern.
            # ('ai_045_010', '00'), # Some points in high luminosity regions appear to be on wrong rays.
            # ('ai_045_010', '01'), # Some points in high luminosity regions appear to be on wrong rays.
            # ('ai_045_010', '02'), # Some points in high luminosity regions appear to be on wrong rays.
            # ('ai_047_007', '00'), # Points on glass reflexions appear to be on wrong rays. Some of the ransparent glass is annotated with depth of objects behind.
            # ('ai_047_009', '00'), # High luminosity areas are too far.
            # ('ai_048_007', '00'), # Lots of very small pixel discontinuities without clear visual pattern.
            # ('ai_048_007', '01'), # Tight discontinuity lines on windows without related visual pattern.
            # ('ai_048_007', '02'), # Tight discontinuity lines on windows without related visual pattern.
            # ('ai_048_007', '03'), # Tight discontinuity lines on windows without related visual pattern.
            # ('ai_050_004', '00'), # Flower Vase is too close.
            # ('ai_050_004', '01'), # Tight discontinuity lines on windows without related visual pattern.
            # ('ai_050_004', '04'), # Flower Vase is too close.
            # ('ai_051_001', '03'), # Very small pixel discontinuities without clear visual pattern.
            # ('ai_051_001', '04'), # Very small pixel discontinuities without clear visual pattern.
            # ('ai_051_002', '05'), # Micro-Wave is too far.
            # ('ai_052_003', '00'), # Very small pixel discontinuities without clear visual pattern.
            # ('ai_052_003', '01'), # Very small pixel discontinuities without clear visual pattern.
            # ('ai_052_004', '01'), # Very small pixel discontinuities without clear visual pattern.
            # ('ai_052_009', '01'), # Very small pixel discontinuities without clear visual pattern.
            # ('ai_052_010', '00'), # Very small pixel discontinuities without clear visual pattern.
            # ('ai_052_010', '01'), # Very small pixel discontinuities without clear visual pattern.
            # ('ai_055_005', '01'), # lamps are two far and corresponding points are on wrong rays.
            # NOTE end

    dataset_paths = standardize_paths[ds_name]

    raw_path = dataset_paths["raw"]

    for split in ["train", "val", "test"]:

        split_scenes = [k for k,v in scene_to_split.items() if v == split]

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

        scenes_dir = raw_path / "evermotion_dataset" / "scenes"
        scenes_paths = sorted(
            [
                p for p in scenes_dir.iterdir() if p.name in split_scenes
            ]
        )

        img_paths = []

        for scene_path in scenes_paths:
            images_path = scene_path / "images"
            images_subdirs = sorted([p for p in images_path.iterdir()])
            
            for images_subdir in images_subdirs:
                if images_subdir.name.endswith("final_hdf5"):
                    scene_id = scene_path.name
                    cam_id = images_subdir.name.split("_")[2]
                    if (scene_id, cam_id) not in bad_cam_scenes:
                        frames_paths = sorted([p for p in images_subdir.iterdir()])
                        
                        for file_path in frames_paths:
                            if file_path.name.endswith("color.hdf5"):
                                img_paths.append(file_path)


        for img_path in img_paths:
            provenance =  img_path.relative_to(raw_path).as_posix()
            if provenance in processed_files or provenance in error_files:
                continue
            try:
                scene_id =     img_path.parts[-4]
                cam_id   =     img_path.parts[-2].split("_")[2]
                frame    = int(img_path.parts[-1].split(".")[1])

                if frame < 10:
                    frame_id = f"000{frame}"
                elif 10 <= frame < 100:
                    frame_id = f"00{frame}"

                scene_path = scenes_dir / scene_id

                point_map_path        = scene_path / "images" / f"scene_cam_{cam_id}_geometry_hdf5" / f"frame.{frame_id}.position.hdf5"
                render_entity_id_path = scene_path / "images" / f"scene_cam_{cam_id}_geometry_hdf5" / f"frame.{frame_id}.render_entity_id.hdf5"
                cam_ori_path          = scene_path / "_detail"/ f"cam_{cam_id}" / "camera_keyframe_orientations.hdf5"
                cam_pos_path          = scene_path / "_detail"/ f"cam_{cam_id}" / "camera_keyframe_positions.hdf5"
                meta_path             = scene_path / "_detail"/ "metadata_scene.csv"

                assert        point_map_path.is_file(), f"no file found for point_map at path {str(point_map_path)}" 
                assert render_entity_id_path.is_file(), f"no file found for render_entity_id at path {str(render_entity_id_path)}"
                assert          cam_ori_path.is_file(), f"no file found for cam_ori at path {str(cam_ori_path)}"
                assert          cam_pos_path.is_file(), f"no file found for cam_pos at path {str(cam_pos_path)}"
                assert             meta_path.is_file(), f"no file found for meta at path {str(meta_path)}"

                img              = read_h5(img_path)
                point_map_world  = read_h5(point_map_path)     
                render_entity_id = read_h5(render_entity_id_path)                           
                R_cam_to_world   = read_h5(cam_ori_path)[frame]
                cam_pos          = read_h5(cam_pos_path)[frame]

                meta = pd.read_csv(meta_path)
                scale_factor = meta.loc[meta['parameter_name'] == "meters_per_asset_unit"]["parameter_value"].values.item()

                img, e_depth, ray_dir, rendered = standardize_arrays(
                    img,
                    point_map_world,
                    render_entity_id,
                    R_cam_to_world,
                    cam_pos,
                    scale_factor,
                )

                assert np.isfinite(img).all(),     "img np.array is not finite following standardize transformations"
                assert np.isfinite(e_depth).all(),    "e_depth np.array is not finite following standardize transformations"
                assert np.isfinite(ray_dir).all(), "ray_dir np.array is not finite following standardize transformations"

                img     =     img.astype(np.float32)
                e_depth    =    e_depth.astype(np.float32)
                ray_dir = ray_dir.astype(np.float32)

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