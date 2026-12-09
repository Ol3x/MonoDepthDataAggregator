"""Display aligned standardized arrays using the general central camera model."""

import argparse
from math import floor
from zipfile import BadZipFile

import numpy as np

from .sample import validate_sample_arrays
from .sample_io import open_sample, read_arrays


def read_preview_arrays(path, *, cancel_event=None):
    """Read canonical spatial arrays from a local v2 NPZ sample."""
    with open_sample(path) as archive:
        return _read_preview_arrays(archive, cancel_event=cancel_event)


def _read_preview_arrays(archive, *, cancel_event=None):
    arrays = read_arrays(archive, cancel_event=cancel_event)
    return {name: value for name, value in arrays.items()
            if name in {"rgb", "range_m", "rays", "geometry_valid", "disparity_px"}}


def depth_to_viz(depth, valid):
    """Colorize one depth image with per-sample 1st/99th percentile scaling."""
    from matplotlib import colormaps

    depth = np.asarray(depth)
    valid = np.asarray(valid, dtype=bool)
    viz = np.zeros((*depth.shape, 3), dtype=np.uint8)
    if valid.any():
        minimum, maximum = np.percentile(depth[valid], (1, 99))
        normalized = np.clip((depth - minimum) / max(maximum - minimum, 1e-8), 0, 1)
        viz[valid] = (colormaps["Spectral"](normalized[valid])[..., :3] * 255).astype(np.uint8)
    return viz


def sample_figure(*, rgb, range_m, rays, geometry_valid, disparity_px=None):
    from matplotlib import pyplot as plt

    figure = plt.figure(figsize=(13, 5), layout="constrained")
    draw_sample(figure, rgb=rgb, range_m=range_m, rays=rays,
                geometry_valid=geometry_valid, disparity_px=disparity_px)
    return figure


def draw_sample(figure, *, rgb, range_m, rays, geometry_valid, disparity_px=None, stacked=False):
    """Populate an empty figure and return its pixel-probe callback IDs."""
    validate_sample_arrays(rgb=rgb, range_m=range_m, rays=rays, geometry_valid=geometry_valid)
    has_geometry = bool(np.asarray(geometry_valid).any())
    if disparity_px is not None:
        disparity_px = np.asarray(disparity_px)
        if disparity_px.shape != np.asarray(range_m).shape:
            raise ValueError("disparity_px must match the sample pixel grid")
    use_disparity = not has_geometry and disparity_px is not None
    depth_values = disparity_px if use_disparity else range_m
    display_valid = np.isfinite(depth_values) if use_disparity else geometry_valid
    if stacked:
        grid = figure.add_gridspec(2, 2, width_ratios=(1, 1.25))
        image_slot, depth_slot, cloud_slot = grid[0, 0], grid[1, 0], grid[:, 1]
    else:
        grid = figure.add_gridspec(1, 3)
        image_slot, depth_slot, cloud_slot = grid[0, 0], grid[0, 1], grid[0, 2]
    image = figure.add_subplot(image_slot)
    depth = figure.add_subplot(depth_slot, sharex=image, sharey=image)
    # Look along +Z with +X right and +Y down in the initial view.
    cloud = figure.add_subplot(
        cloud_slot, projection="3d", elev=-90, azim=-90, computed_zorder=False,
    )
    image.imshow(rgb, interpolation="nearest")
    image.set_title("RGB")
    depth.imshow(depth_to_viz(-depth_values if use_disparity else depth_values, display_valid), interpolation="nearest")
    depth.set_title("Stereo disparity (Q pixels; near red)" if use_disparity
                    else "Euclidean range (Spectral, 1–99%)")

    distances = range_m[geometry_valid]
    points = rays[geometry_valid] * distances[:, None]
    colors = rgb[geometry_valid]
    cloud.scatter(*points.T, c=colors, s=1, linewidths=0, depthshade=False)
    if distances.size:
        span = np.ptp(points, axis=0)
        aspect = np.maximum(span, max(float(span.max()) * 0.01, 1e-6))
        cloud.set_box_aspect(aspect, zoom=0.66 if stacked else 1)
    elif stacked:
        cloud.set_box_aspect(None, zoom=0.66)
    cloud.set(xlabel="X right (m)", ylabel="Y down (m)", zlabel="Z forward (m)")
    separator = "\n" if stacked else " "
    cloud.set_title("No calibrated point cloud" if use_disparity
                    else f"Point cloud{separator}({distances.size:,} points)")
    if stacked:
        from matplotlib.ticker import MaxNLocator

        cloud.tick_params(labelsize=10, pad=0)
        for axis in (cloud.xaxis, cloud.yaxis, cloud.zaxis):
            axis.set_major_locator(MaxNLocator(nbins=4))
            axis.label.set_fontsize(10)
            axis.labelpad = 1

    markers = [
        axis.plot([], [], marker="+", color="white", markeredgewidth=2, markersize=12)[0]
        for axis in (image, depth)
    ]
    # Draw the probe above the cloud so it remains visible among nearby points.
    point_marker, = cloud.plot(
        [], [], [], marker="o", markerfacecolor="none", markeredgecolor="magenta",
        markeredgewidth=2, markersize=9, linestyle="none", zorder=10,
    )
    hint = "Click RGB or range to inspect a pixel. Escape clears it."
    if stacked:
        hint = "Click RGB or range to inspect a pixel\nEscape clears the probe"
    status = figure.suptitle(hint, fontsize=11 if stacked else None)

    def inspect_pixel(event):
        if event.button != 1 or event.inaxes not in (image, depth):
            return
        toolbar = event.canvas.toolbar
        if toolbar and toolbar.mode:
            return
        col, row = floor(event.xdata + 0.5), floor(event.ydata + 0.5)
        if not (0 <= row < range_m.shape[0] and 0 <= col < range_m.shape[1]):
            return
        for marker in markers:
            marker.set_data([col], [row])
        label = f"Pixel ({col}, {row})"
        if use_disparity and display_valid[row, col]:
            status.set_text(f"{label}   Disparity {disparity_px[row, col]:.3f} px (higher = nearer)")
        elif geometry_valid[row, col]:
            distance = range_m[row, col]
            x, y, z = rays[row, col] * distance
            point_marker.set_data_3d([x], [y], [z])
            separator = "\n" if stacked else "   "
            status.set_text(f"{label}   Range {distance:.3f} m{separator}XYZ ({x:.3f}, {y:.3f}, {z:.3f}) m")
        else:
            point_marker.set_data_3d([], [], [])
            status.set_text(f"{label}   Missing range")
        figure.canvas.draw_idle()

    def clear_pixel(event):
        if event.key == "escape":
            for marker in markers:
                marker.set_data([], [])
            point_marker.set_data_3d([], [], [])
            status.set_text(hint)
            figure.canvas.draw_idle()

    return (
        figure.canvas.mpl_connect("button_press_event", inspect_pixel),
        figure.canvas.mpl_connect("key_press_event", clear_pixel),
    )



def open_polyscope_sample(archive_path):
    """Launch the independent Polyscope viewer process for a standardized sample."""
    import os
    import subprocess
    import sys
    import time

    command = [sys.executable, "-m", "ds_utils.polyscope_view", str(archive_path)]
    display = os.environ.get("DISPLAY")
    displays = [display] if display else []
    alternate = ":1" if display != ":1" else ":0"
    if os.path.exists(f"/tmp/.X11-unix/X{alternate[1:]}"):
        displays.append(alternate)
    if not displays:
        raise RuntimeError("No local X11 display is available for Polyscope")

    failures = []
    for candidate in displays:
        environment = os.environ.copy()
        environment["DISPLAY"] = candidate
        process = subprocess.Popen(
            command, env=environment, stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, text=True,
        )
        deadline = time.monotonic() + 1.5
        while process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        if process.poll() is None:
            return process
        failures.append(f"{candidate}: {process.stderr.read().strip()}")
    raise RuntimeError("Polyscope could not open a graphics context. " + " | ".join(failures))


def show_sample(**arrays):
    from matplotlib import pyplot as plt
    from matplotlib.backend_bases import FigureManagerBase

    figure = sample_figure(**arrays)
    if type(figure.canvas.manager).show is FigureManagerBase.show:
        plt.close(figure)
        raise ValueError("Preview needs an interactive Matplotlib backend and a display")
    plt.show()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", help="standardized sample .npz file")
    args = parser.parse_args()
    try:
        show_sample(**read_preview_arrays(args.archive))
    except (BadZipFile, EOFError, ImportError, KeyError, OSError, ValueError) as exc:
        parser.exit(1, f"Preview {args.archive}: {exc}\n")


if __name__ == "__main__":
    main()
