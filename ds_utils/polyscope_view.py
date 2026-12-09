"""Open a standardized sample in an interactive Polyscope window."""

import argparse

import numpy as np

from .preview import read_preview_arrays


def show_polyscope(archive_path):
    import polyscope as ps

    arrays = read_preview_arrays(archive_path)
    valid = arrays["geometry_valid"]
    if not valid.any():
        raise ValueError("This sample has no valid geometry to display in 3D")
    distances = arrays["range_m"][valid]
    points = arrays["rays"][valid] * distances[:, None]
    colors = arrays["rgb"][valid]
    rays = arrays["rays"]

    # Put the camera frame in front of the valid scene at a sample-scaled
    # distance. Intersect each border ray with a plane perpendicular to the
    # center ray; this works for general central cameras, including rays with
    # nonpositive Z components.
    frame_z = max(float(np.percentile(distances, 10)) * 0.25, 0.1)
    center_ray = rays[rays.shape[0] // 2, rays.shape[1] // 2].astype(np.float64)
    center_ray /= np.linalg.norm(center_ray)
    plane_point = center_ray * frame_z
    border = np.stack((rays[0, 0], rays[0, -1], rays[-1, -1], rays[-1, 0])).astype(np.float64)
    denominators = border @ center_ray
    if np.any(np.abs(denominators) < 1e-8):
        raise ValueError("Image border rays do not form a finite camera frame")
    frame_points = border * (frame_z / denominators)[:, None]
    camera_vertices = np.concatenate((np.zeros((1, 3)), frame_points), axis=0)
    camera_faces = np.asarray(((0, 1, 2), (0, 2, 3), (0, 3, 4), (0, 4, 1)), dtype=np.int32)
    import json
    import subprocess

    monitor_query = """import json
import gi

gi.require_version("Gdk", "3.0")
from gi.repository import Gdk

display = Gdk.Display.get_default()
monitors = []
for index in range(display.get_n_monitors()):
    geometry = display.get_monitor(index).get_geometry()
    monitors.append({
        "x": geometry.x,
        "y": geometry.y,
        "width": geometry.width,
        "height": geometry.height,
        "scale": display.get_monitor(index).get_scale_factor(),
    })
print(json.dumps(monitors))
"""
    try:
        result = subprocess.run(
            ["/usr/bin/python3", "-c", monitor_query],
            check=True, capture_output=True, text=True,
        )
        monitors = json.loads(result.stdout)
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError):
        monitors = []
    width, height = 1280, 800
    if monitors:
        monitor = max(monitors, key=lambda item: item["width"] * item["height"])
        width = monitor["width"] * monitor["scale"]
        height = monitor["height"] * monitor["scale"]

    ps.init()
    ps.set_window_size(width, height)
    cloud = ps.register_point_cloud("Camera points", points)
    cloud.add_color_quantity("RGB", colors, enabled=True)
    cloud.set_radius(0.002, relative=True)
    ps.register_surface_mesh(
        "Camera origin and frame", camera_vertices, camera_faces,
        enabled=True, color=np.asarray((229, 174, 21), dtype=np.float64) / 255.0,
        edge_width=1.0, transparency=0.75,
    )
    ps.set_ground_plane_mode("none")
    ps.set_up_dir("neg_y_up")
    ps.set_front_dir("z_front")
    ps.set_navigation_style("first_person")
    target = points.mean(axis=0)
    distance = max(float(points[:, 2].max() - points[:, 2].min()), 1.0) * 1.5
    camera = (target[0], target[1], target[2] - distance)
    ps.look_at_dir(camera, target, (0.0, -1.0, 0.0))
    view = json.loads(ps.get_view_as_json())
    view["nearClip"] = 0.00001
    view["farClip"] = 10000.0
    ps.set_view_from_json(json.dumps(view))
    ps.show()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    args = parser.parse_args()
    try:
        show_polyscope(args.archive)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"3D view: {exc}\n")


if __name__ == "__main__":
    main()
