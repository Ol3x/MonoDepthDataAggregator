"""Contract checks using a non-square grid with independently specified points."""

import math
import unittest

import numpy as np

from ds_utils.geometry import PinholeIntrinsics
from ds_utils.sample import validate_sample_arrays


class SampleArrayTests(unittest.TestCase):
    def setUp(self):
        # Points on Z=6 for fx=2, fy=3 and principal point (1, 0).
        self.points = np.array(
            [[[-3, 0, 6], [0, 0, 6], [3, 0, 6]],
             [[-3, 2, 6], [0, 2, 6], [3, 2, 6]]],
            dtype=np.float64,
        )
        distance = np.array(
            [[math.sqrt(45), 6, math.sqrt(45)],
             [7, math.sqrt(40), 7]],
        )
        geometry_valid = np.array([[True, False, True], [True, True, False]])
        self.arrays = {
            "rgb": np.array(
                [[[0, 0.5, 1], [1, 0, 0], [0, 0, 1]],
                 [[1, 0, 1], [0, 1, 0], [0, 0, 0]]],
                dtype=np.float32,
            ),
            "range_m": np.where(geometry_valid, distance, np.nan).astype(np.float32),
            "rays": (self.points / distance[..., None]).astype(np.float32),
            "geometry_valid": geometry_valid,
        }

    def test_accepts_sample_and_matches_scalar_geometry(self):
        validate_sample_arrays(**self.arrays)
        camera = PinholeIntrinsics(fx=2, fy=3, cx=1, cy=0)
        for row, col in np.ndindex(2, 3):
            np.testing.assert_allclose(
                self.arrays["rays"][row, col], camera.ray(col, row), rtol=0, atol=4e-8
            )
        mask = self.arrays["geometry_valid"]
        reconstructed = self.arrays["range_m"][mask][:, None] * self.arrays["rays"][mask]
        np.testing.assert_allclose(reconstructed, self.points[mask], rtol=0, atol=5e-7)

    def test_accepts_zero_coverage_and_singleton_grid(self):
        arrays = {name: value[:1, :1] for name, value in self.arrays.items()}
        arrays["geometry_valid"] = np.zeros((1, 1), dtype=bool)
        arrays["range_m"] = np.full((1, 1), np.nan, dtype=np.float32)
        validate_sample_arrays(**arrays)

    def test_accepts_read_only_strided_and_byte_swapped_arrays(self):
        arrays = {}
        for field, value in self.arrays.items():
            dtype = value.dtype.newbyteorder("S")
            padded = np.empty((2, 6, *value.shape[2:]), dtype=dtype)
            padded[:, ::2] = value
            arrays[field] = padded[:, ::2]
            arrays[field].flags.writeable = False
        validate_sample_arrays(**arrays)
        for field, original in self.arrays.items():
            np.testing.assert_array_equal(arrays[field], original)

    def test_rejects_missing_dimensions_wrong_grid_and_wrong_types(self):
        bad_inputs = (
            ("rgb", self.arrays["rgb"][:, :, :2]),
            ("rgb", self.arrays["rgb"][:, :0]),
            ("rgb", self.arrays["rgb"].astype(np.uint8)),
            ("rays", self.arrays["rays"].transpose(1, 0, 2)),
            ("rays", self.arrays["rays"].tolist()),
            ("range_m", self.arrays["range_m"].astype(np.float64)),
            ("range_m", self.arrays["range_m"][..., None]),
            ("geometry_valid", self.arrays["geometry_valid"].astype(np.uint8)),
            ("geometry_valid", np.ma.array(self.arrays["geometry_valid"], mask=False)),
            ("source_observed", np.zeros((3, 2), dtype=bool)),
            ("depth_filled", np.zeros((2, 3), dtype=np.uint8)),
        )
        for field, value in bad_inputs:
            with self.subTest(field=field, value_type=type(value), shape=np.shape(value)):
                with self.assertRaisesRegex(ValueError, field):
                    validate_sample_arrays(**{**self.arrays, field: value})

    def test_checks_underlying_dtype_of_ndarray_subclasses(self):
        class ArrayWithReportedDtype(np.ndarray):
            @property
            def dtype(self):
                return np.dtype(np.float32)

        rgb = self.arrays["rgb"].astype(np.uint8).view(ArrayWithReportedDtype)
        with self.assertRaisesRegex(ValueError, "rgb.*dtype"):
            validate_sample_arrays(**{**self.arrays, "rgb": rgb})

    def test_rejects_nonfinite_or_out_of_bounds_rgb(self):
        for invalid in (-0.01, 1.01, np.nan, np.inf, -np.inf):
            with self.subTest(invalid=invalid):
                self.arrays["rgb"][1, 2, 0] = invalid
                with self.assertRaisesRegex(ValueError, "rgb"):
                    validate_sample_arrays(**self.arrays)

    def test_rejects_unusable_valid_depth_and_any_non_nan_invalid_depth(self):
        for pixel, bad_values in (
            ((0, 0), (0, -1, np.nan, np.inf, -np.inf)),
            ((0, 1), (0, -1, 6, np.inf, -np.inf)),
        ):
            for invalid in bad_values:
                with self.subTest(pixel=pixel, invalid=invalid):
                    depth = self.arrays["range_m"].copy()
                    depth[pixel] = invalid
                    with self.assertRaisesRegex(ValueError, "range_m"):
                        validate_sample_arrays(**{**self.arrays, "range_m": depth})

    def test_accepts_non_pinhole_rays_on_both_sides_of_the_camera(self):
        # The directions at column 1 include both an axial ray and a ray in Z=0.
        rays = np.array(
            [[[0, 0, 1], [0, 1, 0], [0.6, 0, -0.8]],
             [[-0.8, 0, -0.6], [0, 0, 1], [-1, 0, 0]]],
            dtype=np.float32,
        )
        ranges = np.array([[2, 3, 5], [np.nan, 6, np.nan]], dtype=np.float32)
        valid = np.array([[True, True, True], [False, True, False]])
        validate_sample_arrays(
            rgb=self.arrays["rgb"], range_m=ranges, rays=rays, geometry_valid=valid
        )
        points = ranges[..., None] * rays
        np.testing.assert_array_equal(points[valid], [[0, 0, 2], [0, 3, 0], [3, 0, -4], [0, 0, 6]])
        self.assertTrue(np.isnan(points[~valid]).all())

    def test_requires_finite_unit_rays_even_at_missing_depth(self):
        for invalid in (
            (0, 0, 0), (0, 0, -1.00001),
            (0, 0, np.finfo(np.float32).max), (np.nan, 0, 1), (0, np.inf, 1),
        ):
            with self.subTest(ray=invalid), np.errstate(over="raise", invalid="raise"):
                self.arrays["rays"][0, 1] = invalid
                with self.assertRaisesRegex(ValueError, "rays"):
                    validate_sample_arrays(**self.arrays)

    def test_provenance_masks_are_optional_and_independent_of_geometry(self):
        observed = np.array([[True, True, False], [False, False, False]])
        filled = np.array([[False, False, True], [False, False, True]])
        validate_sample_arrays(**self.arrays, source_observed=observed)
        validate_sample_arrays(**self.arrays, depth_filled=filled)
        validate_sample_arrays(**self.arrays, source_observed=observed, depth_filled=filled)

        filled[0, 1] = True
        with self.assertRaisesRegex(ValueError, "source_observed.*depth_filled"):
            validate_sample_arrays(**self.arrays, source_observed=observed, depth_filled=filled)
