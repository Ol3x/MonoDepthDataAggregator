from pathlib import Path

import cv2
import numpy as np
import matplotlib
import matplotlib.pyplot as plt
import polyscope as ps

from utils.projective_geometry import get_point_map_from_depth_and_intrinsics

def depth_to_vis_with_mask(depth, depth_mask):

    cmap = matplotlib.colormaps.get_cmap('Spectral')

    H,W = depth.shape
    norm_depth = np.zeros_like(depth)

    norm_depth[depth_mask] = (
        (depth[depth_mask] - depth[depth_mask].min()) / 
        (depth[depth_mask].max() - depth[depth_mask].min())
    )
    return (cmap(norm_depth)[:, :, :3] * 255).astype(np.uint8)

def mask_to_vis(depth_mask):

    colors = np.array([
        [1,0,0],
        [0,1,0],
    ], dtype = np.float32)

    return colors[depth_mask.astype(np.int64)]


if __name__ == "__main__":


    img_path = Path("/mnt/gdrive22tb/datasets/raw/DIODE/val/val/indoors/scene_00020/scan_00185/00020_00185_indoors_090_000.png")

    depth_stem      = img_path.stem + "_depth"
    depth_mask_stem = img_path.stem + "_depth_mask"

    depth_path = (
        img_path.parent / depth_stem
    ).with_suffix(".npy")

    depth_mask_path = (
        img_path.parent / depth_mask_stem
    ).with_suffix(".npy")

    depth_stem      = img_path.stem + "_depth"
    depth_mask_stem = img_path.stem + "_depth_mask"

    depth_path = (
        img_path.parent / depth_stem
    ).with_suffix(".npy")

    depth_mask_path = (
        img_path.parent / depth_mask_stem
    ).with_suffix(".npy")


    img = cv2.imread(img_path, cv2.IMREAD_UNCHANGED)
    img = (img[:,:,::-1] / 255.0).astype(np.float32)

    
    depth = np.load(depth_path).astype(np.float32)

    depth = depth[:,:,0]

    depth_mask = np.load(depth_mask_path).astype(bool)

    vis_depth = depth_to_vis_with_mask(depth, depth_mask)
    vis_mask  = mask_to_vis(depth_mask)
    plt.imshow(vis_depth)
    plt.imshow(img)
    plt.imshow(vis_mask)

    fx = 886.81
    fy = 927.06
    cx = 512.0
    cy = 384.0

    point_map = get_point_map_from_depth_and_intrinsics(
            depth,
            fx, 
            fy,
            cx,
            cy,
    )

    axis_nodes = np.array(
        [
            [0,0,0],
            [1,0,0],
            [0,1,0],
            [0,0,1],
        ]
    )

    axis_edges = np.array(
        [
            [0,1],
            [0,2],
            [0,3],
        ]
    )

    ps.set_navigation_style("first_person")
    ps.set_up_dir("neg_y_up")
    ps.init()
    ps.set_ground_plane_mode("none")   # disable ground plane

    ps.register_point_cloud(
        name = "cam",
        points = np.array([[0,0,0]]),
        enabled = True,
        radius = 0.0001,
        point_render_mode = "sphere",
        transparency = 1.0,
    )

    ps.register_curve_network(
        name = "axis",
        nodes = axis_nodes,
        edges = axis_edges,
        enabled = True,
        radius = 0.00007,
    )

    ps.register_point_cloud(
        name = "pts",
        points = point_map[depth_mask],
        enabled = True,
        radius = 0.0005,
        point_render_mode = "quad",
        transparency = 1.0,
    ).add_color_quantity(
        name="rgb",
        values=img[depth_mask],
        enabled=True,
    )
    ps.show()