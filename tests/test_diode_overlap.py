"""Read-only camera hypothesis checks with known RGB correspondences."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

from tools.check_diode_overlap import fit_axis_rotation, reprojection_errors, rgb_matches


class DiodeRegistrationTests(unittest.TestCase):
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
