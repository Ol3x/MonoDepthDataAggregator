"""Display aligned standardized arrays using the general central camera model."""

import argparse
from math import floor
from zipfile import BadZipFile, ZipFile

import numpy as np

from .sample import validate_sample_arrays


def read_preview_arrays(path):
    """Read the four display arrays from a local v1 archive."""
    with ZipFile(path) as archive:
        arrays = {}
        for name in ("rgb", "range_m", "rays", "geometry_valid"):
            with archive.open(f"{name}.npy") as member:
                arrays[name] = np.load(member, allow_pickle=False)
    validate_sample_arrays(**arrays)
    return arrays


def sample_figure(*, rgb, range_m, rays, geometry_valid):
    from matplotlib import pyplot as plt

    validate_sample_arrays(rgb=rgb, range_m=range_m, rays=rays, geometry_valid=geometry_valid)
    figure = plt.figure(figsize=(13, 5), layout="constrained")
    image = figure.add_subplot(131)
    depth = figure.add_subplot(132, sharex=image, sharey=image)
    cloud = figure.add_subplot(133, projection="3d", computed_zorder=False)
    image.imshow(rgb, interpolation="nearest")
    image.set_title("RGB")
    depth.set_facecolor("0.2")
    heatmap = depth.imshow(np.ma.masked_where(~geometry_valid, range_m), interpolation="nearest")
    depth.set_title("Euclidean range")
    figure.colorbar(heatmap, ax=depth, label="m", shrink=0.65)

    indices = np.flatnonzero(geometry_valid)
    indices = indices[::max(1, (indices.size + 19999) // 20000)]
    distances = range_m.ravel()[indices]
    points = rays.reshape(-1, 3)[indices] * distances[:, None]
    colors = rgb.reshape(-1, 3)[indices]
    cloud.scatter(*points.T, c=colors, s=1, depthshade=False)
    if indices.size:
        span = np.ptp(points, axis=0)
        cloud.set_box_aspect(np.maximum(span, max(float(span.max()) * 0.01, 1e-6)))
    cloud.set(xlabel="X right (m)", ylabel="Y down (m)", zlabel="Z forward (m)")
    cloud.set_title(f"Point cloud ({indices.size:,} points)")

    markers = [
        axis.plot([], [], marker="+", color="white", markeredgewidth=2, markersize=12)[0]
        for axis in (image, depth)
    ]
    # A separate artist can highlight pixels omitted from the sampled cloud.
    point_marker, = cloud.plot(
        [], [], [], marker="o", markerfacecolor="none", markeredgecolor="magenta",
        markeredgewidth=2, markersize=9, linestyle="none", zorder=10,
    )
    status = figure.suptitle("Click RGB or range to inspect a pixel. Escape clears it.")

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
        if geometry_valid[row, col]:
            distance = range_m[row, col]
            x, y, z = rays[row, col] * distance
            point_marker.set_data_3d([x], [y], [z])
            status.set_text(f"{label}   Range {distance:.3f} m   XYZ ({x:.3f}, {y:.3f}, {z:.3f}) m")
        else:
            point_marker.set_data_3d([], [], [])
            status.set_text(f"{label}   Missing range")
        figure.canvas.draw_idle()

    def clear_pixel(event):
        if event.key == "escape":
            for marker in markers:
                marker.set_data([], [])
            point_marker.set_data_3d([], [], [])
            status.set_text("Click RGB or range to inspect a pixel. Escape clears it.")
            figure.canvas.draw_idle()

    figure.canvas.mpl_connect("button_press_event", inspect_pixel)
    figure.canvas.mpl_connect("key_press_event", clear_pixel)
    return figure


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
    parser.add_argument("archive", help="standardized sample ZIP archive")
    args = parser.parse_args()
    try:
        show_sample(**read_preview_arrays(args.archive))
    except (BadZipFile, EOFError, ImportError, KeyError, OSError, ValueError) as exc:
        parser.exit(1, f"Preview {args.archive}: {exc}\n")


if __name__ == "__main__":
    main()
