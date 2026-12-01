import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from ds_utils.nyu import (
    _HEIGHT,
    _INTRINSICS,
    _RGB_TO_DEPTH,
    _RGB_TO_DEPTH_TRANSLATION,
    _WIDTH,
    _standardize,
    load_frame,
)


class NyuGeometryTests(unittest.TestCase):
    def test_depth_camera_axial_measurement_becomes_rgb_center_range(self):
        rgb = np.zeros((_HEIGHT, _WIDTH, 3), dtype=np.uint8)
        rgb[200, 300] = (255, 128, 0)
        z = np.zeros((_HEIGHT, _WIDTH), dtype=np.float32)
        z[200, 300] = 2.5
        z[10, 10] = 10.0  # Author toolbox's maximum is treated as censored.

        arrays, calibration = _standardize(rgb, z)
        self.assertEqual(calibration["intrinsics"]["cx"], _INTRINSICS.cx)
        self.assertEqual(calibration["intrinsics"]["cy"], _INTRINSICS.cy)
        np.testing.assert_allclose(arrays["rgb"][200, 300], [1, 128 / 255, 0])
        self.assertEqual(arrays["geometry_valid"][200, 300], True)
        self.assertEqual(arrays["source_observed"][200, 300], True)
        self.assertFalse(arrays["geometry_valid"][10, 10])
        self.assertFalse(arrays["source_observed"][10, 10])
        self.assertTrue(np.isnan(arrays["range_m"][10, 10]))
        self.assertTrue(np.isnan(arrays["range_m"][0, 0]))

        # Transform a canonical RGB-camera point back to the source depth frame.
        row, col = 200, 300
        point_rgb = arrays["rays"][row, col] * arrays["range_m"][row, col]
        source_point = _RGB_TO_DEPTH @ (-point_rgb) - _RGB_TO_DEPTH_TRANSLATION
        self.assertAlmostEqual(float(source_point[2]), 2.5, places=5)
        np.testing.assert_allclose(
            np.linalg.norm(point_rgb), arrays["range_m"][row, col], rtol=1e-6
        )

    def test_invalid_depth_is_not_filled_and_rays_cover_full_grid(self):
        rgb = np.zeros((_HEIGHT, _WIDTH, 3), dtype=np.uint8)
        z = np.full((_HEIGHT, _WIDTH), np.nan, dtype=np.float32)
        arrays, _ = _standardize(rgb, z)
        self.assertEqual(arrays["rays"].shape, (_HEIGHT, _WIDTH, 3))
        self.assertFalse(arrays["geometry_valid"].any())
        self.assertFalse(arrays["source_observed"].any())
        self.assertTrue(np.isfinite(arrays["rays"]).all())
        self.assertTrue(np.isnan(arrays["range_m"]).all())


@unittest.skipUnless(find_spec("h5py"), "requires optional h5py dependency")
class NyuLabeledFileTests(unittest.TestCase):
    def test_reads_matlab_axis_order_and_preserves_both_scene_names(self):
        import h5py

        with TemporaryDirectory() as directory:
            raw = Path(directory)
            with h5py.File(raw / "nyu_depth_v2_labeled.mat", "w") as file:
                images = file.create_dataset(
                    "images", shape=(1449, 3, 640, 480), dtype="u1",
                    chunks=(1, 3, 640, 480), compression="gzip",
                )
                image = np.zeros((3, 640, 480), dtype=np.uint8)
                image[0, 5, 7] = 255
                images[0] = image
                depths = file.create_dataset(
                    "rawDepths", shape=(1449, 640, 480), dtype="f4",
                    chunks=(1, 640, 480), compression="gzip",
                )
                depth = np.zeros((640, 480), dtype=np.float32)
                depth[5, 7] = 2.5
                depths[0] = depth

                references = {}
                file.create_group("strings")
                for field, value in {
                    "scenes": "living_room_0000",
                    "sceneTypes": "living_room",
                    "rawRgbFilenames": "bedroom_0010/r-test.ppm",
                    "rawDepthFilenames": "bedroom_0010/d-test.pgm",
                }.items():
                    chars = file.create_dataset(
                        "strings/" + field,
                        data=np.fromiter(map(ord, value), dtype=np.uint16)[:, None],
                    )
                    references[field] = chars.ref
                for field, reference in references.items():
                    values = np.empty((1, 1449), dtype=h5py.ref_dtype)
                    values[...] = h5py.Reference()
                    values[0, 0] = reference
                    file.create_dataset(field, data=values, dtype=h5py.ref_dtype)

            metadata, arrays = load_frame(raw, 0)
            self.assertEqual(metadata["source_id"], "bedroom_0010/r-test.ppm")
            self.assertEqual(metadata["hierarchy"], ["bedroom_0010"])
            self.assertEqual(metadata["preprocessing"]["labeled_scene_name"], "living_room_0000")
            self.assertEqual(metadata["preprocessing"]["labeled_scene_type"], "living_room")
            np.testing.assert_array_equal(arrays["rgb"][7, 5], [1, 0, 0])
            self.assertTrue(arrays["geometry_valid"][7, 5])
            self.assertEqual(arrays["source_observed"].sum(), 1)


if __name__ == "__main__":
    unittest.main()
