from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

from ds_utils.ibims import CORE, load_frame


class IbimsTests(unittest.TestCase):
    def test_one_based_asymmetric_calibration_scale_and_source_masks(self):
        with TemporaryDirectory() as directory:
            raw = Path(directory)
            core = raw / CORE
            core.mkdir(parents=True)
            (core / "imagelist.txt").write_text("sample\n")
            (core / "calib").mkdir()
            (core / "calib/sample.txt").write_text("4,2,2,2")
            shape = (480, 640)
            rgb = np.zeros((*shape, 3), dtype=np.uint8)
            rgb[3, 5] = (255, 0, 0)
            codes = np.full(shape, 13107, dtype=np.uint16)
            codes[0, 0] = 0
            invalid = np.ones(shape, dtype=bool)
            invalid[0, 1] = False
            transp = np.ones(shape, dtype=bool)
            transp[0, 2] = False
            for field, array in dict(rgb=rgb, depth=codes, mask_invalid=invalid,
                                     mask_transp=transp).items():
                (core / field).mkdir()
                Image.fromarray(array).save(core / field / "sample.png")
            metadata, arrays = load_frame(raw, "sample")
            self.assertEqual(metadata["intrinsics"]["cx"], 1)
            np.testing.assert_equal(arrays["rgb"][3, 5], [1, 0, 0])
            np.testing.assert_allclose(arrays["rays"][3, 5] * arrays["range_m"][3, 5],
                                       [10, 10, 10], rtol=1e-6)
            np.testing.assert_equal(arrays["geometry_valid"][0, :4], [False, False, False, True])
            self.assertTrue(np.isnan(arrays["range_m"][0, :3]).all())

    def test_released_plane_frame_and_normalized_distance(self):
        from unittest.mock import patch
        from ds_utils.ibims_planes import measure

        with TemporaryDirectory() as directory:
            raw = Path(directory)
            folder = raw / CORE / "mask_wall"
            folder.mkdir(parents=True)
            Image.fromarray(np.array([[1, 1, 0]], dtype=np.uint8)).save(folder / "sample.png")
            # 3 * X + 4 * Z(up) + 10 = 0 in release coordinates.
            (folder / "sample.txt").write_text("3,0,4,10,0.6,0,0.8\n")
            arrays = dict(rays=np.array([[[0, 1, 0], [0, 0, 1], [1, 0, 0]]]),
                          range_m=np.array([[2., 3., 4.]]),
                          geometry_valid=np.array([[True, False, True]]))
            with patch("ds_utils.ibims_planes.load_frame", return_value=({}, arrays)):
                report = measure(raw, "sample")
                self.assertEqual(report["issues"], [])
                plane, = report["planes"]
                self.assertEqual(plane["pixels"], 1)
                self.assertAlmostEqual(plane["median_mm"], 400)
                (folder / "sample.txt").unlink()
                self.assertIn("missing equations", measure(raw, "sample")["issues"][0])
