"""Scalar reference for rectified pinhole geometry in the v1 sample draft."""

from dataclasses import dataclass
from math import hypot, isfinite


def _resize_pixel_center(coordinate: float, scale: float) -> float:
    if scale == 1:
        return coordinate
    return (coordinate + 0.5) * scale - 0.5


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
        """Return calibration for an integer crop with no resize."""
        if any(type(offset) is not int or offset < 0 for offset in (left, top)):
            raise ValueError("Crop offsets must be nonnegative integers")
        return PinholeIntrinsics(self.fx, self.fy, self.cx - left, self.cy - top)

    def resized(
        self, *, source_shape: tuple[int, int], target_shape: tuple[int, int]
    ) -> "PinholeIntrinsics":
        """Return calibration for a full-image resize that maps image boundaries.

        Shapes are (height, width). Each axis uses the half-pixel convention.
        For a crop followed by a resize, pass the cropped shape as the source.
        """
        for name, shape in (("source_shape", source_shape), ("target_shape", target_shape)):
            if (
                not isinstance(shape, tuple)
                or len(shape) != 2
                or any(type(size) is not int or size <= 0 for size in shape)
            ):
                raise ValueError(f"{name} must be a (height, width) tuple of positive integers")

        source_height, source_width = source_shape
        target_height, target_width = target_shape
        try:
            scale_x = target_width / source_width
            scale_y = target_height / source_height
            return PinholeIntrinsics(
                fx=self.fx * scale_x,
                fy=self.fy * scale_y,
                cx=_resize_pixel_center(self.cx, scale_x),
                cy=_resize_pixel_center(self.cy, scale_y),
            )
        except (OverflowError, ValueError) as exc:
            raise ValueError("Resized pinhole calibration is outside the representable range") from exc
