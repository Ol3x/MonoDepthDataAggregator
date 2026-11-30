# visualize_std.py
from pathlib import Path
import textwrap

import numpy as np
from numpy.typing import NDArray
import matplotlib.pyplot as plt
from tqdm import tqdm
import pyvista as pv

from data_processing.config import standardize_paths
from utils.depth_to_vis import depth_to_vis


def vertical_fov_from_ray_dir(ray_dir: NDArray[np.float32]) -> float:
    center_ray = ray_dir[ray_dir.shape[0] // 2, ray_dir.shape[1] // 2]
    top_ray = ray_dir[0, ray_dir.shape[1] // 2]
    bottom_ray = ray_dir[-1, ray_dir.shape[1] // 2]

    center_ray = center_ray / np.linalg.norm(center_ray)
    top_ray = top_ray / np.linalg.norm(top_ray)
    bottom_ray = bottom_ray / np.linalg.norm(bottom_ray)

    top_angle = np.arccos(np.clip(np.dot(center_ray, top_ray), -1.0, 1.0))
    bottom_angle = np.arccos(np.clip(np.dot(center_ray, bottom_ray), -1.0, 1.0))

    return float(np.degrees(top_angle + bottom_angle))


def pcd_view(
    pcd: NDArray[np.float32],
    color: NDArray[np.float32],
    image_shape: tuple[int, int],
    camera_pos: NDArray[np.float32],
    cam_view_dir: NDArray[np.float32],
    cam_up_dir: NDArray[np.float32],
    view_angle: float,
):
    def normalize(v, eps=1e-8):
        return v / (np.linalg.norm(v) + eps)

    Hv, Wv = image_shape
    pl = pv.Plotter(off_screen=True, window_size=(Wv, Hv))
    cloud = pv.PolyData(pcd)

    cloud["rgb"] = np.clip(color * 255, 0, 255).astype(np.uint8)

    pl.add_points(
        cloud,
        scalars="rgb",
        rgb=True,
        point_size=5.0,
        render_points_as_spheres=True,
        lighting=False,
    )

    cam_view_dir = normalize(np.asarray(cam_view_dir, dtype=np.float32))
    cam_up_dir = normalize(np.asarray(cam_up_dir, dtype=np.float32))
    camera_pos = np.asarray(camera_pos, dtype=np.float32)

    pl.camera_position = (
        camera_pos,
        camera_pos + cam_view_dir,
        cam_up_dir,
    )
    pl.camera.view_angle = view_angle

    out = pl.screenshot(return_img=True)
    pl.close()
    return out


def provenance_to_str(provenance) -> str:
    if isinstance(provenance, np.ndarray):
        provenance = provenance.item()
    if isinstance(provenance, bytes):
        provenance = provenance.decode("utf-8")
    return str(provenance)


def load_sample(npz_path: Path):
    with np.load(npz_path, allow_pickle=False) as sample:
        return {
            "img": sample["img"],
            "ray_dir": sample["ray_dir"],
            "e_depth": sample["e_depth"],
            "provenance": provenance_to_str(sample["provenance"]),
        }


if __name__ == "__main__":
    max_samples_per_batch = 64

    samples_per_big_col = 16
    n_big_cols = 2
    samples_per_image = samples_per_big_col * n_big_cols
    images_per_batch = max_samples_per_batch // samples_per_image

    ncols_per_sample = 8
    ncols = n_big_cols * ncols_per_sample

    width_ratios_one_sample = [3.5, 1, 1, 1, 1, 1.15, 1.15, 1.25]
    width_ratios = width_ratios_one_sample * n_big_cols

    titles = [
        "provenance",
        "ray depth",
        "z-depth",
        "img",
        "z-depth/img interp",
        "pcd front view",
        "pcd top view",
        "z-depth hist",
    ]

    for ds_name in sorted(standardize_paths):
        print(f"dataset : {ds_name}")
        for split in ["train", "val", "test"]:
            print(f"split {split}")

            std_viz_path = standardize_paths[ds_name]["std_viz"] / split
            std_viz_path.mkdir(parents=True, exist_ok=True)

            std_path = standardize_paths[ds_name]["std"] / split
            files_dir = std_path / "files"

            if not files_dir.exists():
                print(f"[SKIP] no files directory: {files_dir}")
                continue

            for tmp_path in std_viz_path.glob("*.png.tmp"):
                tmp_path.unlink()

            file_paths = sorted(files_dir.rglob("*.npz"))

            batches = [
                file_paths[i : i + max_samples_per_batch]
                for i in range(0, len(file_paths), max_samples_per_batch)
            ]

            for batch_idx, batch_paths in enumerate(batches):
                batch_stem = f"files_{batch_idx:06d}"

                batch_outputs = [
                    std_viz_path / f"{batch_stem}_part{part_idx}.png"
                    for part_idx in range(images_per_batch)
                ]

                if all(p.exists() for p in batch_outputs):
                    continue

                samples = [
                    load_sample(p)
                    for p in tqdm(batch_paths, desc=f"loading {batch_stem}")
                ]

                for part_idx in range(images_per_batch):
                    viz_path = std_viz_path / f"{batch_stem}_part{part_idx}.png"
                    tmp_viz_path = std_viz_path / f"{batch_stem}_part{part_idx}.png.tmp"

                    if viz_path.exists():
                        continue
                    if tmp_viz_path.exists():
                        tmp_viz_path.unlink()

                    fig, axes = plt.subplots(
                        samples_per_big_col,
                        ncols,
                        figsize=(28 * n_big_cols, 2.2 * samples_per_big_col),
                        gridspec_kw={
                            "width_ratios": width_ratios,
                            "wspace": 0.03,
                            "hspace": 0.12,
                        },
                        constrained_layout=False,
                    )

                    fig.subplots_adjust(
                        left=0.002,
                        right=0.998,
                        top=0.985,
                        bottom=0.04,
                        wspace=0.03,
                        hspace=0.12,
                    )

                    try:
                        start = part_idx * samples_per_image
                        end = min(start + samples_per_image, len(samples))

                        for local_sample_idx, sample in enumerate(
                            tqdm(samples[start:end], desc=f"{batch_stem} part {part_idx}")
                        ):
                            big_col = local_sample_idx // samples_per_big_col
                            row = local_sample_idx % samples_per_big_col
                            col_offset = big_col * ncols_per_sample

                            img = sample["img"]
                            ray_dir = sample["ray_dir"]
                            e_depth = sample["e_depth"]
                            provenance = sample["provenance"]

                            point_map = e_depth[..., None] * ray_dir

                            z_depth = point_map[..., -1]
                            ray_depth = ray_dir[..., -1]

                            z_depth_vis = depth_to_vis(z_depth)
                            ray_depth_vis = depth_to_vis(ray_depth)

                            alpha = 0.5
                            interp_img_vis_depth = (
                                (z_depth_vis / 255.0).astype(np.float32) * alpha
                                + (1 - alpha) * img
                            )

                            pcd = point_map.reshape(-1, 3)
                            color = img.reshape(-1, 3)

                            Y = np.array([0, 1, 0])
                            Z = np.array([0, 0, 1])

                            front_view_angle = vertical_fov_from_ray_dir(ray_dir)

                            view_front = pcd_view(
                                pcd,
                                color,
                                image_shape=img.shape[:2],
                                camera_pos=(0, 0, 0),
                                cam_view_dir=Z,
                                cam_up_dir=-Y,
                                view_angle=front_view_angle,
                            )

                            view_top = pcd_view(
                                pcd,
                                color,
                                image_shape=img.shape[:2],
                                camera_pos=(0, -9, 3),
                                cam_view_dir=Y,
                                cam_up_dir=Z,
                                view_angle=80.0,
                            )

                            prov_ax = axes[row, col_offset + 0]
                            prov_ax.axis("off")

                            provenance_str = textwrap.fill(
                                provenance.replace("/", "/ "),
                                width=45,
                                break_long_words=True,
                                break_on_hyphens=False,
                            )

                            prov_ax.text(
                                0.0,
                                1.0,
                                provenance_str,
                                fontsize=20,
                                va="top",
                                ha="left",
                                linespacing=1.2,
                                transform=prov_ax.transAxes,
                                clip_on=False,
                            )

                            panels = [
                                ray_depth_vis,
                                z_depth_vis,
                                img,
                                interp_img_vis_depth,
                                view_front,
                                view_top,
                            ]

                            for local_col, panel in enumerate(panels, start=1):
                                ax = axes[row, col_offset + local_col]
                                ax.imshow(panel)
                                ax.set_aspect("auto")
                                ax.axis("off")

                            assert np.isfinite(z_depth).all(), "z_depth contains non finite data"

                            ax = axes[row, col_offset + 7]
                            ax.hist(z_depth.reshape(-1), bins=100)
                            ax.set_xlabel("Z-depth", fontsize=6, labelpad=1)
                            ax.set_ylabel("Count", fontsize=6, labelpad=1)
                            ax.tick_params(axis="both", labelsize=5, pad=1)

                        for local_sample_idx in range(end - start, samples_per_image):
                            big_col = local_sample_idx // samples_per_big_col
                            row = local_sample_idx % samples_per_big_col
                            col_offset = big_col * ncols_per_sample

                            for local_col in range(ncols_per_sample):
                                axes[row, col_offset + local_col].axis("off")

                        for big_col in range(n_big_cols):
                            col_offset = big_col * ncols_per_sample
                            for local_col, title in enumerate(titles):
                                axes[0, col_offset + local_col].set_title(title)

                        fig.savefig(tmp_viz_path, format="png", dpi=150, bbox_inches="tight")
                        tmp_viz_path.replace(viz_path)
                        print(f"Saved {viz_path}")

                    finally:
                        plt.close(fig)