"""Open a standardized sample in an interactive Polyscope window."""

import argparse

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
    ps.set_ground_plane_mode("none")
    ps.set_up_dir("neg_y_up")
    ps.set_front_dir("z_front")
    ps.set_navigation_style("first_person")
    target = points.mean(axis=0)
    distance = max(float(points[:, 2].max() - points[:, 2].min()), 1.0) * 1.5
    camera = (target[0], target[1], target[2] - distance)
    ps.look_at_dir(camera, target, (0.0, -1.0, 0.0))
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
