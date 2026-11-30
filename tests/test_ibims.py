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
