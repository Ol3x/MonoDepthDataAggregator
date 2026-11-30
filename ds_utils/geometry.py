"""Scalar reference for rectified pinhole geometry in the v1 sample draft."""

from dataclasses import dataclass
from math import hypot, isfinite


@dataclass(frozen=True)
class PinholeIntrinsics:
    """Zero-skew calibration in pixels, with the upper-left center at (0, 0)."""

    fx: float
    fy: float
    cx: float
    cy: float

    def __post_init__(self) -> None:
        if not all(isfinite(value) for value in (self.fx, self.fy, self.cx, self.cy)):
            raise ValueError("Pinhole intrinsics must be finite")
        if self.fx <= 0 or self.fy <= 0:
            raise ValueError("Pinhole focal lengths must be positive")

    def ray(self, col: float, row: float) -> tuple[float, float, float]:
        """Return a unit ray in the camera frame (+X right, +Y down, +Z forward).

        Coordinates can be fractional. The caller handles image bounds.
        """
        if not isfinite(col) or not isfinite(row):
            raise ValueError("Pixel coordinates must be finite")
        x = (col - self.cx) / self.fx
        y = (row - self.cy) / self.fy
        length = hypot(x, y, 1)
        if not isfinite(length):
            raise ValueError("Pinhole ray is outside the representable range")
        return x / length, y / length, 1 / length

    def range_from_z(self, col: float, row: float, z: float) -> float:
        """Convert finite positive axial depth in meters to range in meters."""
        if not isfinite(z) or z <= 0:
            raise ValueError("Axial depth must be finite and positive")
        _, _, ray_z = self.ray(col, row)
        distance = z / ray_z
        if not isfinite(distance):
            raise ValueError("Metric range is outside the representable range")
        return distance

    def cropped(self, left: int, top: int) -> "PinholeIntrinsics":
        """Return calibration for an integer crop on the original pixel grid."""
        if any(type(offset) is not int or offset < 0 for offset in (left, top)):
            raise ValueError("Crop offsets must be nonnegative integers")
        return PinholeIntrinsics(self.fx, self.fy, self.cx - left, self.cy - top)
