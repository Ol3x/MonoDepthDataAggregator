"""Read-only camera hypothesis checks with known RGB correspondences."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

from tools.check_diode_overlap import reprojection_errors, rgb_matches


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
