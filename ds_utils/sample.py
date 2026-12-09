"""Validation for the spatial arrays in the v1 sample draft."""

import numpy as np


def _require_array(name: str, array: np.ndarray, dtype: type) -> np.ndarray:
    if not isinstance(array, np.ndarray) or np.ma.isMaskedArray(array):
        raise ValueError(f"{name} must be a NumPy array with no implicit mask")
    array = np.asarray(array)
    if array.dtype.type is not dtype:
        raise ValueError(f"{name} must have dtype {np.dtype(dtype).name}")
    return array


def _require_grid(
    name: str, array: np.ndarray, dtype: type, shape: tuple[int, ...]
) -> np.ndarray:
    array = _require_array(name, array, dtype)
    if array.shape != shape:
        raise ValueError(f"{name} must have shape {shape}, got {array.shape}")
    return array


def validate_sample_arrays(
    *,
    rgb: np.ndarray,
    range_m: np.ndarray,
    rays: np.ndarray,
    geometry_valid: np.ndarray,
    source_observed: np.ndarray | None = None,
    depth_filled: np.ndarray | None = None,
    disparity_px: np.ndarray | None = None,
) -> None:
    """Raise ValueError if the arrays violate the v1 spatial contract.

    The inputs are read-only to this function. Validation covers the common
    grid, value domains and mask relationships. Calibration correspondence,
    source conventions and provenance metadata require separate checks.
    """
    rgb = _require_array("rgb", rgb, np.float32)
    if rgb.ndim != 3 or rgb.shape[2] != 3 or 0 in rgb.shape[:2]:
        raise ValueError("rgb must have shape (height, width, 3) with positive height and width")
    grid = rgb.shape[:2]
    range_m = _require_grid("range_m", range_m, np.float32, grid)
    rays = _require_grid("rays", rays, np.float32, rgb.shape)
    geometry_valid = _require_grid("geometry_valid", geometry_valid, np.bool_, grid)
    if source_observed is not None:
        source_observed = _require_grid("source_observed", source_observed, np.bool_, grid)
    if depth_filled is not None:
        depth_filled = _require_grid("depth_filled", depth_filled, np.bool_, grid)
    if disparity_px is not None:
        disparity_px = _require_grid("disparity_px", disparity_px, np.float32, grid)
        if not np.all(np.where(np.isfinite(disparity_px), disparity_px >= 0, np.isnan(disparity_px))):
            raise ValueError("disparity_px must be nonnegative where finite and NaN elsewhere")

    if not np.all((rgb >= 0) & (rgb <= 1)):
        raise ValueError("rgb values must be finite and within [0, 1]")

    valid_range = np.isfinite(range_m) & (range_m > 0)
    if not np.all(np.where(geometry_valid, valid_range, np.isnan(range_m))):
        raise ValueError(
            "range_m must be positive and finite where geometry_valid is true, and NaN elsewhere"
        )

    if not np.isfinite(rays).all():
        raise ValueError("rays must be finite")
    # Accumulate in float64 so even the square of a malformed float32 ray is finite.
    lengths = np.sqrt(np.einsum("...i,...i->...", rays, rays, dtype=np.float64))
    if np.any(np.abs(lengths - 1.0) > 1e-6):
        raise ValueError("rays must have L2 norm within 1e-6 of one")

    if (
        source_observed is not None
        and depth_filled is not None
        and np.any(source_observed & depth_filled)
    ):
        raise ValueError("source_observed and depth_filled cannot both be true at the same pixel")
