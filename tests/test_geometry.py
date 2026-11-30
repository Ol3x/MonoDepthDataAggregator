import math
import unittest

from ds_utils.geometry import PinholeIntrinsics


class PinholeGeometryTests(unittest.TestCase):
    def test_integer_pixel_centers_and_camera_axes(self):
        camera = PinholeIntrinsics(fx=8, fy=4, cx=2, cy=3)
        self.assertEqual(camera.ray(col=2, row=3), (0, 0, 1))
        for col, row, expected in (
            (8, 3, (0.6, 0, 0.8)),
            (2, 0, (0, -0.6, 0.8)),
            (2, 6, (0, 0.6, 0.8)),
        ):
            with self.subTest(col=col, row=row):
                for actual, component in zip(camera.ray(col, row), expected, strict=True):
                    self.assertAlmostEqual(actual, component)

    def test_off_axis_ray_and_range_for_known_3d_point(self):
        camera = PinholeIntrinsics(fx=9, fy=4, cx=1.5, cy=0.5)
        point = (2, 3, 6)
        ray = camera.ray(col=4.5, row=2.5)
        distance = camera.range_from_z(col=4.5, row=2.5, z=6)
        self.assertAlmostEqual(math.hypot(*ray), 1)
        self.assertAlmostEqual(distance, 7)
        for direction, coordinate in zip(ray, point, strict=True):
            self.assertAlmostEqual(distance * direction, coordinate)

    def test_crop_reprojects_known_points_into_non_square_image(self):
        camera = PinholeIntrinsics(fx=12, fy=6, cx=4.5, cy=2.5)
        cropped = camera.cropped(left=3, top=2)
        self.assertEqual(cropped, PinholeIntrinsics(fx=12, fy=6, cx=1.5, cy=0.5))
        # Full-image pixels with distinct X and Y slopes on the Z=12 plane.
        for col, row, x, y in ((3, 2, -1.5, -1), (8, 4, 3.5, 3)):
            with self.subTest(col=col, row=row):
                ray = cropped.ray(col - 3, row - 2)
                self.assertEqual(ray, camera.ray(col, row))
                distance = cropped.range_from_z(col - 3, row - 2, z=12)
                for direction, coordinate in zip(ray, (x, y, 12), strict=True):
                    self.assertAlmostEqual(distance * direction, coordinate)

    def test_crop_and_anisotropic_resize_reconstruct_a_known_point(self):
        camera = PinholeIntrinsics(fx=9, fy=2, cx=4.5, cy=2.25)
        cropped = camera.cropped(left=3, top=2)
        resized = cropped.resized(source_shape=(4, 8), target_shape=(8, 4))
        # (2, 3, 6) projects to (7.5, 3.25) in the original image.
        # The crop puts it at (4.5, 1.25). Relative to the cropped image's
        # upper-left boundary it is 5 columns and 1.75 rows away. Halving
        # that width and doubling that height puts it at target center (2, 3).
        distance = resized.range_from_z(col=2, row=3, z=6)
        self.assertAlmostEqual(distance, 7)
        for direction, coordinate in zip(resized.ray(2, 3), (2, 3, 6), strict=True):
            self.assertAlmostEqual(distance * direction, coordinate)

    def test_resize_preserves_rays_at_the_same_fraction_of_the_image(self):
        camera = PinholeIntrinsics(fx=12, fy=5, cx=1.4, cy=2.1)
        resized = camera.resized(source_shape=(5, 7), target_shape=(3, 11))
        for x_fraction, y_fraction in ((0, 0), (1, 1), (0.37, 0.82)):
            with self.subTest(x_fraction=x_fraction, y_fraction=y_fraction):
                source_ray = camera.ray(x_fraction * 7 - 0.5, y_fraction * 5 - 0.5)
                target_ray = resized.ray(x_fraction * 11 - 0.5, y_fraction * 3 - 0.5)
                for source, target in zip(source_ray, target_ray, strict=True):
                    self.assertAlmostEqual(source, target, places=14)

    def test_identity_resize_and_single_pixel_target(self):
        camera = PinholeIntrinsics(fx=10, fy=5, cx=3, cy=1)
        self.assertEqual(camera.resized(source_shape=(3, 7), target_shape=(3, 7)), camera)
        single_pixel = camera.resized(source_shape=(3, 7), target_shape=(1, 1))
        self.assertAlmostEqual(single_pixel.cx, 0)
        self.assertAlmostEqual(single_pixel.cy, 0)
        for actual, expected in zip(single_pixel.ray(0, 0), (0, 0, 1), strict=True):
            self.assertAlmostEqual(actual, expected)

    def test_resize_preserves_boundary_and_unscaled_principal_coordinates(self):
        camera = PinholeIntrinsics(fx=1, fy=1, cx=-0.5, cy=0.1)
        resized = camera.resized(source_shape=(3, 1), target_shape=(3, 10**17))
        self.assertEqual(resized.cx, -0.5)
        self.assertEqual(resized.cy, 0.1)

    def test_rejects_invalid_resize_shapes_and_unrepresentable_calibration(self):
        camera = PinholeIntrinsics(fx=1, fy=1, cx=0, cy=0)
        for bad_shape in ((0, 4), (4, -2), (True, 4), (4, 2.0), (4,), (4, 2, 1)):
            with self.subTest(bad_shape=bad_shape):
                with self.assertRaisesRegex(ValueError, "source_shape"):
                    camera.resized(source_shape=bad_shape, target_shape=(2, 3))
                with self.assertRaisesRegex(ValueError, "target_shape"):
                    camera.resized(source_shape=(2, 3), target_shape=bad_shape)
        with self.assertRaisesRegex(ValueError, "representable"):
            camera.resized(source_shape=(1, 1), target_shape=(1, 10**400))
        extreme = PinholeIntrinsics(fx=1.7e308, fy=1, cx=0, cy=0)
        with self.assertRaisesRegex(ValueError, "representable"):
            extreme.resized(source_shape=(1, 1), target_shape=(1, 2))

    def test_rejects_invalid_intrinsics(self):
        for values in ((0, 1, 0, 0), (1, -1, 0, 0), (1, 1, math.nan, 0), (math.inf, 1, 0, 0)):
            with self.subTest(values=values), self.assertRaises(ValueError):
                PinholeIntrinsics(*values)

    def test_rejects_invalid_ray_coordinates_and_crop_offsets(self):
        camera = PinholeIntrinsics(fx=1, fy=1, cx=0, cy=0)
        for col, row in ((math.nan, 0), (0, math.inf), (1.7e308, 1.7e308)):
            with self.subTest(col=col, row=row), self.assertRaises(ValueError):
                camera.ray(col, row)
        for left, top in ((0, -1), (0.5, 0), (True, 0)):
            with self.subTest(left=left, top=top), self.assertRaises(ValueError):
                camera.cropped(left=left, top=top)

    def test_rejects_invalid_z_and_unrepresentable_range(self):
        camera = PinholeIntrinsics(fx=1, fy=1, cx=0, cy=0)
        for z in (0, -1, math.nan, math.inf, 1.7e308):
            with self.subTest(z=z), self.assertRaises(ValueError):
                camera.range_from_z(col=2, row=1, z=z)
