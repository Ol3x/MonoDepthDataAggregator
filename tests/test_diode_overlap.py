"""Read-only camera hypothesis checks with known RGB correspondences."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

from tools.check_diode_overlap import (
    fit_axis_rotation, fit_rotation_3d, focals_from_fov, load_depth, matched_depth_errors,
    reprojection_errors, rgb_matches,
)


class DiodeRegistrationTests(unittest.TestCase):
    def test_full_horizontal_and_vertical_fov_on_native_rectangular_grid(self):
        # A 45-degree half-angle gives a half-width equal to the focal length.
        # A 30-degree half-angle gives a half-height equal to f / sqrt(3).
        np.testing.assert_allclose(focals_from_fov(90, 60), [512, 384 * np.sqrt(3)])
        for angles in [(0, 60), (60, 180), (np.nan, 60), (60, np.inf), (1e-320, 60)]:
            with self.subTest(angles=angles), self.assertRaises(ValueError):
                focals_from_fov(*angles)

    def test_depth_loading_rejects_complex_scalars_before_float_conversion(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "crop.png"
            np.save(path.with_name("crop_depth.npy"), np.full((768, 1024, 1), 3+4j, np.complex64))
            np.save(path.with_name("crop_depth_mask.npy"), np.ones((768, 1024), np.uint8))
            with self.assertRaisesRegex(ValueError, "real numeric depth"):
                load_depth(path)

    def test_depth_hypotheses_at_known_rotated_point(self):
        # A rotation takes (0, 0, 5) to (3, 0, 4). Its range stays 5.
        source = np.array([[512, 384]])
        target = np.array([[632, 384]])
        a = np.zeros((385, 633))
        b = np.zeros_like(a)
        a[384, 512] = 5
        for value, range_error, axial_error in [(4, 0.2, 0), (5, 0, 0.25)]:
            with self.subTest(target_depth=value):
                b[384, 632] = value
                valid, radial, axial = matched_depth_errors(
                    source, target, np.array([2.0]), 160, 80, (a, a > 0), (b, b > 0))
                self.assertEqual(valid, 1)
                np.testing.assert_allclose(radial, [range_error], atol=1e-12)
                np.testing.assert_allclose(axial, [axial_error], atol=1e-12)

    def test_depth_comparison_requires_registration_valid_depths_and_axial_change(self):
        rows = np.arange(380, 387)
        source = np.column_stack((np.full_like(rows, 512), rows))
        target = source.copy()
        target[:6, 0] = 632
        a = np.ones((387, 633))
        b = np.ones_like(a)
        a_valid, b_valid = a > 0, b > 0
        a_valid[380, 512] = False
        b_valid[381, 632] = False
        a[382, 512] = 0
        b[383, 632] = np.inf
        a[384, 512] = np.nan
        errors = np.zeros(len(rows))
        errors[5] = 2.01
        # Only the last match survives, with identical source/target bearings.
        with self.assertRaisesRegex(ValueError, "1 registered and depth-valid"):
            matched_depth_errors(source, target, errors, 160, 80, (a, a_valid), (b, b_valid))

    def test_matches_recover_planted_image_shift_without_depth_or_camera_inputs(self):
        with TemporaryDirectory() as directory:
            first, second = [Path(directory) / f"{name}.png" for name in ("source", "target")]
            noise = np.random.default_rng(42).integers(0, 256, (768, 1024), dtype=np.uint8)
            shifted = np.zeros_like(noise)
            shifted[19:, :-37] = noise[:-19, 37:]
            Image.fromarray(noise).save(first)
            Image.fromarray(shifted).save(second)
            source, target = rgb_matches(first, second)
            self.assertGreater(len(source), 50)
            np.testing.assert_array_equal(target - source, np.tile([-37, 19], (len(source), 1)))

            Image.fromarray(np.zeros_like(noise)).save(second)
            with self.assertRaisesRegex(ValueError, "Too few textured corners"):
                rgb_matches(first, second)

    def test_repeated_texture_refuses_ambiguous_matches(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "repeated.png"
            tile = np.random.default_rng(42).integers(0, 256, (32, 32), dtype=np.uint8)
            Image.fromarray(np.tile(tile, (24, 32))).save(path)
            with self.assertRaisesRegex(ValueError, "Insufficient distinctive RGB matches"):
                rgb_matches(path, path)

    def test_known_camera_rotations_use_the_corresponding_axis_and_sign(self):
        # Optical-axis ray and a 3-4-5 rotation, with different focal lengths.
        center = np.array([[512, 384]])
        angle = np.degrees(np.arctan2(3, 4))
        for axis, target in [("pitch", [512, 444]), ("yaw", [632, 384])]:
            with self.subTest(axis=axis):
                error = reprojection_errors(center, np.array([target]), angle, axis, 160, 80)
                np.testing.assert_allclose(error, 0, atol=1e-10)
        # For a source ray (3/4, -1/2, 1), yaw gives (6/5, -1/2, 7/20).
        error = reprojection_errors(np.array([[632, 344]]),
                                    np.array([[512 + 160 * 24 / 7, 384 - 80 * 10 / 7]]),
                                    angle, "yaw", 160, 80)
        np.testing.assert_allclose(error, 0, atol=1e-10)
        self.assertTrue(np.isinf(reprojection_errors(center, center, 180, "yaw", 160, 80)).all())

    def test_fit_recovers_signed_rotation_and_only_the_active_focal_length(self):
        # Rotate actual 3D points before projecting into two rectangular-pixel cameras.
        # Neither the active focal length nor the signed angle is given to the fit.
        points = np.array([[x, y, 10.] for x in (-2., 0., 1., 3.) for y in (-2., 1., 2.)])
        for axis, active, sign in (("yaw", 1200, 1), ("pitch", 900, -1)):
            with self.subTest(axis=axis):
                i = 0 if axis == "yaw" else 1
                rotated = points.copy()
                rotated[:, i] = (24 * points[:, i] + sign * 7 * points[:, 2]) / 25
                rotated[:, 2] = (24 * points[:, 2] - sign * 7 * points[:, i]) / 25

                def pixels(xyz):
                    return xyz[:, :2] / xyz[:, 2:] * [1200, 900] + [512, 384]

                target = pixels(rotated)
                target[:2] = [[12, 12], [999, 744]]  # spurious corner matches
                focal, angle, errors = fit_axis_rotation(pixels(points), target, axis)
                self.assertEqual(focal, active)
                self.assertAlmostEqual(angle, sign * np.degrees(np.arctan2(7, 24)))
                np.testing.assert_allclose(errors[2:], 0, atol=1e-10)
                self.assertTrue((errors[:2] > 2).all())
        with self.assertRaisesRegex(ValueError, "No median displacement"):
            fit_axis_rotation(pixels(points), pixels(points), "pitch")

    def test_symmetric_columns_leave_focal_length_unconstrained(self):
        rows = np.arange(100, 650, 50)
        source = np.column_stack((np.full_like(rows, 312), rows))
        target = np.column_stack((np.full_like(rows, 712), rows))
        with self.assertRaisesRegex(ValueError, "grid boundary"):
            fit_axis_rotation(source, target, "yaw")

    def test_coupled_rotation_recovers_xyz_orientation_with_false_matches(self):
        points = np.array([[x, y, 10.] for x in (-2., 0., 1., 3.) for y in (-2., 1., 2.)])
        yaw = np.array([[24, 0, 7], [0, 25, 0], [-7, 0, 24]]) / 25
        roll = np.array([[12, -5, 0], [5, 12, 0], [0, 0, 13]]) / 13
        expected = roll @ yaw

        def pixels(xyz):
            return xyz[:, :2] / xyz[:, 2:] * [780, 930] + [512, 384]

        target = pixels((expected @ points.T).T)
        target[[2, 8]] += [[200, -100], [-310, 80]]
        rotation, errors = fit_rotation_3d(pixels(points), target, 780, 930)
        np.testing.assert_allclose(rotation, expected, atol=1e-12)
        # All original matches still count when scoring the robust fit.
        predicted_errors = np.zeros(len(points))
        predicted_errors[[2, 8]] = [np.hypot(200, 100), np.hypot(310, 80)]
        np.testing.assert_allclose(errors, predicted_errors, atol=1e-9)

    def test_coupled_rotation_requires_distinct_bearings_and_finite_focals(self):
        repeated = np.tile([300, 450], (10, 1))
        with self.assertRaisesRegex(ValueError, "Distinct bearing"):
            fit_rotation_3d(repeated, repeated, 1000, 1000)
        with self.assertRaisesRegex(ValueError, "positive finite focal"):
            fit_rotation_3d(repeated, repeated, 1000, np.inf)
