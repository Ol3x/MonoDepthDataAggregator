"""Display aligned standardized arrays using the general central camera model."""

from zipfile import ZipFile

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
    cloud = figure.add_subplot(133, projection="3d")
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
    return figure


def show_sample(**arrays):
    from matplotlib import pyplot as plt
    from matplotlib.backend_bases import FigureManagerBase

    figure = sample_figure(**arrays)
    if type(figure.canvas.manager).show is FigureManagerBase.show:
        plt.close(figure)
        raise ValueError("Preview needs an interactive Matplotlib backend and a display")
    plt.show()
