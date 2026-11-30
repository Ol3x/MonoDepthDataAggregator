import unittest

import numpy as np

from ds_utils.hypersim import _standardize


class HypersimGeometryTest(unittest.TestCase):
    def setUp(self):
        # Camera-to-world rotates 90 degrees about world Z. Coordinates below
        # are specified in asset units and scene scale is 0.5 m per unit.
        self.orientation = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
        self.center = np.array([10, 20, 30])
        self.world = np.array([[[14, 22, 26], [12, 16, 26], [8, 20, 30]]])
        self.depth = np.array([[3, 3, 1]], np.float32)
        self.entities = np.array([[1, 2, 3]])
        self.color = np.full((1, 3, 3), 0.5)

    def convert(self):
        return _standardize(
            self.color, self.world, self.depth, self.entities,
            self.orientation, self.center, 0.5,
        )

    def test_pose_axes_and_range(self):
        sample = self.convert()
        np.testing.assert_array_equal(sample["geometry_valid"], [[True, True, True]])
        np.testing.assert_allclose(sample["rgb"], 0.8)
        np.testing.assert_allclose(sample["rays"][0, 2], [0, -1, 0])
        points = sample["rays"] * sample["range_m"][..., None]
        np.testing.assert_allclose(points[0, :2], [[1, 2, 2], [-2, 1, 2]])
        np.testing.assert_allclose(points[0, 2], [0, -1, 0])

    def test_rejects_inconsistent_published_range(self):
        self.depth[0, 0] = 6
        with self.assertRaisesRegex(ValueError, "Published range disagrees"):
            self.convert()

    def test_rejects_world_position_at_camera_center(self):
        self.world[0, 2] = self.center
        with self.assertRaisesRegex(ValueError, "cannot establish a ray"):
            self.convert()

    def test_rejects_unrendered_pixels_without_calibration(self):
        self.entities[0, 2] = -1
        with self.assertRaisesRegex(ValueError, "Unrendered pixels require calibrated rays"):
            self.convert()

    def test_calibration_fills_directions_without_filling_depth(self):
        # For a 1 × 3 grid the horizontal centers are -2/3, 0, 2/3.
        # This shifted matrix gives framework vectors (-1, 1, 2),
        # (1, 1, 2), (3, 1, 2), before normalization.
        matrix = np.array([[3, 0, 1], [0, 1, -1], [0, 0, -2]])
        sample = _standardize(
            self.color, np.array([[[-1, 1, 2], [np.nan] * 3, [3, 1, 2]]]),
            np.array([[np.sqrt(6), 99, np.sqrt(14)]]), np.array([[1, -1, 2]]),
            np.diag([1, -1, -1]), np.zeros(3), 1, matrix,
        )
        np.testing.assert_array_equal(sample["geometry_valid"], [[True, False, True]])
        self.assertTrue(np.isnan(sample["range_m"][0, 1]))
        np.testing.assert_allclose(sample["rays"][0, 1], np.array([1, 1, 2]) / np.sqrt(6))

        matrix[0, 2] = 0
        with self.assertRaisesRegex(ValueError, "could not be verified"):
            _standardize(
                self.color, np.array([[[-1, 1, 2], [np.nan] * 3, [3, 1, 2]]]),
                np.array([[np.sqrt(6), 99, np.sqrt(14)]]), np.array([[1, -1, 2]]),
                np.diag([1, -1, -1]), np.zeros(3), 1, matrix,
            )
