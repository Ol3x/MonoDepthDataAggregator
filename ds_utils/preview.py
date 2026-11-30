"""Display aligned standardized arrays using the general central camera model."""

import argparse
from math import floor
from zipfile import BadZipFile, ZipFile

import numpy as np

from .sample import validate_sample_arrays


def read_preview_arrays(path):
    """Read the four display arrays from a local v1 archive."""
    with ZipFile(path) as archive:
        return _read_preview_arrays(archive)


def _read_preview_arrays(archive):
    arrays = {}
    for name in ("rgb", "range_m", "rays", "geometry_valid"):
        with archive.open(f"{name}.npy") as member:
            arrays[name] = np.load(member, allow_pickle=False)
    validate_sample_arrays(**arrays)
    return arrays


def sample_figure(*, rgb, range_m, rays, geometry_valid):
    from matplotlib import pyplot as plt

    figure = plt.figure(figsize=(13, 5), layout="constrained")
    draw_sample(figure, rgb=rgb, range_m=range_m, rays=rays, geometry_valid=geometry_valid)
    return figure


def draw_sample(figure, *, rgb, range_m, rays, geometry_valid, stacked=False):
    """Populate an empty figure and return its pixel-probe callback IDs."""
    validate_sample_arrays(rgb=rgb, range_m=range_m, rays=rays, geometry_valid=geometry_valid)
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
    depth.set_facecolor("0.2")
    heatmap = depth.imshow(np.ma.masked_where(~geometry_valid, range_m), interpolation="nearest")
    depth.set_title("Euclidean range")
    figure.colorbar(heatmap, ax=depth, label="m", shrink=0.65)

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
    cloud.set_title(f"Point cloud{separator}({distances.size:,} points)")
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
        if geometry_valid[row, col]:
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



def open_webgl_sample(*, rgb, range_m, rays, geometry_valid, title="Depth sample"):
    """Open every geometrically valid pixel in a GPU-rendered browser view."""
    import tempfile
    import webbrowser

    import plotly.graph_objects as go

    distances = range_m[geometry_valid]
    points = rays[geometry_valid] * distances[:, None]
    colors = np.rint(np.clip(rgb[geometry_valid], 0, 1) * 255).astype(np.uint8)
    color_strings = [f"rgb({r},{g},{b})" for r, g, b in colors]
    figure = go.Figure(go.Scatter3d(
        x=points[:, 0], y=points[:, 1], z=points[:, 2],
        mode="markers",
        marker={"size": 2, "color": color_strings},
        hovertemplate="X %{x:.3f} m<br>Y %{y:.3f} m<br>Z %{z:.3f} m<extra></extra>",
    ))
    figure.update_layout(
        title=f"{title} · {len(points):,} points",
        scene={
            "xaxis_title": "X right (m)", "yaxis_title": "Y down (m)",
            "zaxis_title": "Z forward (m)", "aspectmode": "data",
            "camera": {"eye": {"x": 0, "y": 0, "z": 2}, "up": {"x": 0, "y": -1, "z": 0}},
        },
        margin={"l": 0, "r": 0, "t": 42, "b": 0},
    )
    handle = tempfile.NamedTemporaryFile(prefix="mdda-sample-", suffix=".html", delete=False)
    handle.close()
    figure.write_html(handle.name, include_plotlyjs="cdn")
    if not webbrowser.open(f"file://{handle.name}"):
        raise RuntimeError("Could not open the sample view in a browser")
    return handle.name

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
