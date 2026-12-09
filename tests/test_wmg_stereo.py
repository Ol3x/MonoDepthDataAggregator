from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

from ds_utils.wmg_stereo import _standardize_arrays, load_frame


class WMGStereoGeometryTest(unittest.TestCase):
    def setUp(self):
        self.height, self.width = 2, 3
        self.k = np.array([[2.0, 0, 1.0], [0, 2.0, 0.5], [0, 0, 1]])
        self.left = np.eye(4)
        self.right = np.eye(4)
        self.right[0, 3] = 0.1
        self.rgb = np.arange(self.height * self.width * 3, dtype=np.uint8).reshape(
            self.height, self.width, 3
        )
        self.depth_z = np.full((self.height, self.width), 2.0)
        self.disparity = (self.k[0, 0] * 0.1 / self.depth_z).astype(np.float32)
        self.sky = np.zeros((self.height, self.width), dtype=np.uint8)

    def convert(self):
        return _standardize_arrays(
            self.rgb, self.disparity, self.sky, self.k, self.k,
            self.left, self.right, (self.height, self.width),
            (self.height, self.width),
        )

    def test_metric_disparity_becomes_euclidean_range_and_unit_rays(self):
        arrays, camera = self.convert()
        self.assertEqual(camera["baseline_m"], 0.1)
        self.assertEqual(arrays["geometry_valid"].all(), True)
        np.testing.assert_allclose(np.linalg.norm(arrays["rays"], axis=-1), 1, atol=1e-6)
        np.testing.assert_allclose(arrays["range_m"], 2 / arrays["rays"][..., 2], atol=1e-6)
        np.testing.assert_allclose(arrays["rgb"], self.rgb.astype(np.float32) / 255)

    def test_sky_and_invalid_disparity_remain_invalid_nan_range(self):
        self.sky[0, 0] = 255
        self.disparity[0, 1] = 0
        self.disparity[1, 0] = np.nan
        arrays, _ = self.convert()
        np.testing.assert_array_equal(
            arrays["geometry_valid"],
            [[False, False, True], [False, True, True]],
        )
        self.assertTrue(np.isnan(arrays["range_m"][~arrays["geometry_valid"]]).all())

    def test_rejects_reversed_or_nonrectified_camera_pair(self):
        self.right[0, 3] = -0.1
        with self.assertRaisesRegex(ValueError, "right neighbor"):
            self.convert()
        self.right[0, 3] = 0.1
        self.right[1, 3] = 0.01
        with self.assertRaisesRegex(ValueError, "right neighbor"):
            self.convert()


class WMGStereoProvenanceTest(unittest.TestCase):
    def test_load_frame_preserves_full_logical_hierarchy(self):
        with TemporaryDirectory() as temporary:
            raw = Path(temporary)
            frames = raw / "Indoor/indoor/seed_group/scene_hash/frames"
            key = "0_0_0048"
            for camera, translation in ((0, 0), (1, 0.1)):
                folder = frames / "camview" / f"camera_{camera}"
                folder.mkdir(parents=True, exist_ok=True)
                transform = np.eye(4)
                transform[0, 3] = translation
                np.savez(folder / f"camview_{key}_{camera}.npz", K=np.array(
                    [[2., 0, 1.], [0, 2., .5], [0, 0, 1.]]
                ), T=transform, HW=np.array([2, 3], dtype=np.int32))
            for field in ("Image/camera_0", "sky_mask/camera_0", "disparity/camera_0"):
                (frames / field).mkdir(parents=True, exist_ok=True)
            image = frames / "Image/camera_0/Image_0_0_0048_0.png"
            Image.fromarray(np.full((2, 3, 3), 127, dtype=np.uint8)).save(image)
            Image.fromarray(np.zeros((2, 3), dtype=np.uint8)).save(
                frames / "sky_mask/camera_0/skymask_0_0_0048_0.png"
            )
            np.save(frames / "disparity/camera_0/disparity_0_0_0048_0.npy",
                    np.full((2, 3), 0.1, dtype=np.float32))

            metadata, arrays = load_frame(raw, image)

        self.assertEqual(
            metadata["hierarchy"], ["Indoor", "indoor", "seed_group", "scene_hash"]
        )
        self.assertEqual(metadata["source_id"], image.relative_to(raw).as_posix())
        self.assertTrue(arrays["geometry_valid"].all())


if __name__ == "__main__":
    unittest.main()
