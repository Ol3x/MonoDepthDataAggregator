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
